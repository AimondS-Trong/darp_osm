from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    BASE_SEED,
    DEFAULT_ZONE_POLICY,
    DEPOT_TB,
    LOAD_PROFILES,
    MAX_SEATS,
    NEW_GENERATED_DIR,
    NEW_RESULTS_DIR,
    NUM_SEEDS,
    SAFE_TRIP_MIN,
    SLOT_HOURS,
    TURNAROUND_PREP_MIN,
    VEHICLES_PER_ZONE_PER_SIDE,
    ZONE_IDS,
)
from data_generator import generate_scaled_datasets
from metrics import (
    aggregate_day_metrics,
    build_baseline_vs_scale_comparison,
    build_breakdown_by_load,
    build_summary_table,
)
from osrm_matrix import OSRMMatrixClient
from plot_charts import generate_all_charts
from solvers import select_orders_fcfs, solve_trip

SCENARIOS = ("S0", "S1", "S2")


def _init_scaled_fleet(hubs: dict[str, dict]) -> list[dict]:
    """Initialize 18 vehicles: 3 zones x (3 TB cars at DEPOT_TB + 3 HN cars at zone hub)."""
    fleet: list[dict] = []
    start_ready = float(SLOT_HOURS[0] * 60)
    for z in ZONE_IDS:
        for idx in range(1, VEHICLES_PER_ZONE_PER_SIDE + 1):
            fleet.append(
                {
                    "car_id": f"{z}_TB_{idx}",
                    "zone": z,
                    "city": "TB",
                    "loc": dict(DEPOT_TB),
                    "ready_time_min": start_ready,
                }
            )
        for idx in range(1, VEHICLES_PER_ZONE_PER_SIDE + 1):
            fleet.append(
                {
                    "car_id": f"{z}_HN_{idx}",
                    "zone": z,
                    "city": "HN",
                    "loc": dict(hubs[z]),
                    "ready_time_min": start_ready,
                }
            )
    return fleet


def _assert_trip_invariants(accepted_orders: list[dict], res: dict, prev_ready_min: float) -> None:
    if float(res["start_time_min"]) + 1e-6 < float(prev_ready_min):
        raise AssertionError("Vehicle departed before ready_time_min")
    k = len(accepted_orders)
    if k == 0:
        return
    if int(res["served_orders"]) != k:
        raise AssertionError(f"Expected {k} served orders, got {res['served_orders']}")
    events = res["stop_events"]
    if len(events) != 2 * k:
        raise AssertionError(f"Expected {2 * k} stop events, got {len(events)}")
    seen_pickups: set[int] = set()
    dropoff_started = False
    last_arr = float(res["start_time_min"])
    for ev in events:
        if float(ev["arrival_min"]) + 1e-6 < last_arr:
            raise AssertionError("Non-monotonic arrival time")
        last_arr = float(ev["arrival_min"])
        if int(ev["onboard_after"]) < 0 or int(ev["onboard_after"]) > MAX_SEATS:
            raise AssertionError(f"Seat invariant violated: {ev['onboard_after']}")
        pos = int(ev["order_pos"])
        if ev["stop_type"] == "PICKUP":
            if dropoff_started:
                raise AssertionError("Pickup occurred after dropoff phase started")
            seen_pickups.add(pos)
        else:
            dropoff_started = True
            if pos not in seen_pickups:
                raise AssertionError(f"Dropoff before pickup for order_pos={pos}")


def simulate_single_day(
    day_data: dict,
    scenario: str,
    osrm: OSRMMatrixClient,
    zone_policy: str = DEFAULT_ZONE_POLICY,
) -> tuple[dict, list[dict]]:
    """Simulate 96 trips (16 hours x 2 directions x 3 zones) across 18 cars for one day."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")

    fleet = _init_scaled_fleet(osrm.hubs)
    orders_by_bucket: dict[tuple[int, str, str], list[dict]] = {}
    for raw_ord in day_data.get("orders", []):
        ord_copy = dict(raw_ord)
        ord_copy["is_spill"] = False
        key = (int(ord_copy["slot_hour"]), str(ord_copy["direction"]), str(ord_copy["hn_zone"]))
        orders_by_bucket.setdefault(key, []).append(ord_copy)

    schedule_slots = [(h, d) for h in SLOT_HOURS for d in ("TB_TO_HN", "HN_TO_TB")]
    trip_results: list[dict] = []

    for step_idx, (hour, direction) in enumerate(schedule_slots):
        origin_city = "TB" if direction == "TB_TO_HN" else "HN"
        dest_city = "HN" if direction == "TB_TO_HN" else "TB"
        scheduled_min = float(hour * 60)

        # Pass 1: Same-zone FCFS assignment to earliest-ready vehicle in each zone
        zone_state: dict[str, dict] = {}
        overflow_pool: list[dict] = []
        for z in ZONE_IDS:
            cands = [c for c in fleet if c["zone"] == z and c["city"] == origin_city]
            if not cands:
                raise RuntimeError(f"No car available at {origin_city} in zone={z}, hour={hour}")
            car = min(cands, key=lambda c: (c["ready_time_min"], c["car_id"]))
            bucket = orders_by_bucket.get((hour, direction, z), [])
            accepted, rejected = select_orders_fcfs(bucket, max_seats=MAX_SEATS, slot_hour=hour)
            used_seats = sum(int(o["seats"]) for o in accepted)

            # Separate eligible overflow (rejected due to 6-seat cap vs late booking cutoff)
            cutoff = hour * 60.0 - 60.0
            for r in rejected:
                if float(r["booking_time_min"]) <= cutoff + 1e-9:
                    overflow_pool.append(r)

            zone_state[z] = {
                "car": car,
                "accepted": list(accepted),
                "rejected": list(rejected),
                "used_seats": used_seats,
            }

        # Pass 2: Conditional cross-zone overflow if recipient trip duration stays <= SAFE_TRIP_MIN (160 min)
        if zone_policy == "overflow" and overflow_pool:
            overflow_pool.sort(key=lambda o: (float(o["booking_time_min"]), str(o["request_id"])))
            for ord_item in overflow_pool:
                src_zone = str(ord_item["hn_zone"])
                seats = int(ord_item["seats"])
                best_choice: tuple[float, str] | None = None

                for z in ZONE_IDS:
                    if z == src_zone:
                        continue
                    zs = zone_state[z]
                    if zs["used_seats"] + seats > MAX_SEATS:
                        continue
                    car = zs["car"]
                    cand_orders = zs["accepted"] + [ord_item]
                    start_t = max(scheduled_min, float(car["ready_time_min"]))
                    dest_hub = osrm.hubs[z] if dest_city == "HN" else DEPOT_TB
                    test_res = solve_trip(
                        scenario=scenario,
                        direction=direction,
                        slot_hour=hour,
                        zone=z,
                        start_loc=car["loc"],
                        start_time_min=start_t,
                        cascade_delay_min=max(0.0, float(car["ready_time_min"]) - scheduled_min),
                        accepted_orders=cand_orders,
                        rejected_orders=[],
                        osrm=osrm,
                        dest_hub=dest_hub,
                    )
                    if float(test_res["duration_min"]) <= SAFE_TRIP_MIN:
                        if best_choice is None or float(test_res["duration_min"]) < best_choice[0]:
                            best_choice = (float(test_res["duration_min"]), z)

                if best_choice is not None:
                    _, target_z = best_choice
                    ord_item["is_spill"] = True
                    zone_state[target_z]["accepted"].append(ord_item)
                    zone_state[target_z]["used_seats"] += seats
                    zone_state[src_zone]["rejected"] = [
                        r for r in zone_state[src_zone]["rejected"] if r["request_id"] != ord_item["request_id"]
                    ]

        # Pass 3: Solve final routes and advance all 3 cars
        remaining_dest_slots = sum(
            1 for _, d in schedule_slots[step_idx + 1 :] if ("TB" if d == "TB_TO_HN" else "HN") == dest_city
        )

        for z in ZONE_IDS:
            zs = zone_state[z]
            car = zs["car"]
            prev_ready_min = float(car["ready_time_min"])
            accepted = zs["accepted"]
            rejected = zs["rejected"]
            dest_hub = osrm.hubs[z] if dest_city == "HN" else DEPOT_TB

            reposition_dist_km = 0.0
            reposition_time_min = 0.0
            move_vehicle = True

            if len(accepted) == 0:
                zone_cars_at_dest = sum(1 for c in fleet if c["zone"] == z and c["city"] == dest_city)
                if zone_cars_at_dest < remaining_dest_slots:
                    reposition_dist_km, reposition_time_min = osrm.get_pair(
                        str(car["loc"]["point_id"]), str(dest_hub["point_id"])
                    )
                else:
                    move_vehicle = False

            cascade_delay_min = max(0.0, prev_ready_min - scheduled_min) if move_vehicle else 0.0
            actual_start_min = max(scheduled_min, prev_ready_min)

            res = solve_trip(
                scenario=scenario,
                direction=direction,
                slot_hour=hour,
                zone=z,
                start_loc=car["loc"],
                start_time_min=actual_start_min,
                cascade_delay_min=cascade_delay_min,
                accepted_orders=accepted,
                rejected_orders=rejected,
                osrm=osrm,
                reposition_dist_km=reposition_dist_km,
                reposition_time_min=reposition_time_min,
                dest_hub=dest_hub,
            )
            _assert_trip_invariants(accepted, res, prev_ready_min)

            if move_vehicle:
                car["city"] = dest_city
                car["loc"] = res["end_loc"]
                car["ready_time_min"] = float(res["end_time_min"]) + TURNAROUND_PREP_MIN

            res["car_id"] = car["car_id"]
            res["scheduled_min"] = scheduled_min
            res["prev_ready_min"] = prev_ready_min
            res["scenario"] = scenario
            trip_results.append(res)

    summary = aggregate_day_metrics(
        trip_results=trip_results,
        scenario=scenario,
        load_profile=str(day_data["load_profile"]),
        seed=int(day_data["seed"]),
        zone_policy=zone_policy,
    )
    return summary, trip_results


def _format_sample_trip_rows(trips: list[dict]) -> list[dict]:
    rows = []
    for t in trips:
        rows.append(
            {
                "scenario": t["scenario"],
                "slot_hour": t["slot_hour"],
                "direction": t["direction"],
                "zone": t["zone"],
                "car_id": t["car_id"],
                "scheduled_min": round(t["scheduled_min"], 2),
                "prev_ready_min": round(t["prev_ready_min"], 2),
                "start_time_min": round(t["start_time_min"], 2),
                "end_time_min": round(t["end_time_min"], 2),
                "cascade_delay_min": round(t["cascade_delay_min"], 2),
                "pickup_phase_min": round(t["pickup_phase_min"], 2),
                "duration_min": round(t["duration_min"], 2),
                "cycle_with_prep_min": round(t["cycle_with_prep_min"], 2),
                "on_time_3h": t["on_time_3h"],
                "repositioned": t["repositioned"],
                "served_orders": t["served_orders"],
                "rejected_orders": t["rejected_orders"],
                "served_seats": t["served_seats"],
                "rejected_seats": t["rejected_seats"],
                "spilled_orders": t["spilled_orders"],
                "spilled_seats": t["spilled_seats"],
                "total_km": round(t["total_km"], 3),
                "deadhead_km": round(t["deadhead_km"], 3),
                "loaded_km": round(t["loaded_km"], 3),
                "seat_km": round(t["seat_km"], 3),
                "deadhead_ratio_pct": round(t["deadhead_ratio_pct"], 2),
                "seat_km_load_factor_pct": round(t["seat_km_load_factor_pct"], 2),
                "operating_cost_vnd": round(t["operating_cost_vnd"], 0),
                "trip_avg_excess_min": round(t["trip_avg_excess_min"], 2),
                "trip_p95_excess_min": round(t["trip_p95_excess_min"], 2),
                "trip_max_excess_min": round(t["trip_max_excess_min"], 2),
                "stop_sequence": " -> ".join(f"{s[0][0]}{s[1]}" for s in t["stop_sequence"]),
            }
        )
    return rows


def _format_sample_pax_rows(trips: list[dict]) -> list[dict]:
    rows = []
    for t in trips:
        for p in t["passenger_results"]:
            rows.append(
                {
                    "scenario": t["scenario"],
                    "slot_hour": t["slot_hour"],
                    "direction": t["direction"],
                    "zone": t["zone"],
                    "car_id": t["car_id"],
                    "request_id": p["request_id"],
                    "seats": p["seats"],
                    "is_spill": p["is_spill"],
                    "estimated_pickup_min": round(p["estimated_pickup_min"], 2),
                    "estimated_dropoff_min": round(p["estimated_dropoff_min"], 2),
                    "direct_time_min": round(p["direct_time_min"], 2),
                    "ride_time_min": round(p["ride_time_min"], 2),
                    "excess_ride_min": round(p["excess_ride_min"], 2),
                    "detour_factor": round(p["detour_factor"], 3),
                }
            )
    return rows


def run_full_experiment(zone_policy: str = DEFAULT_ZONE_POLICY, make_charts: bool = True) -> dict:
    t0 = time.perf_counter()
    NEW_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    osrm = OSRMMatrixClient()
    generate_scaled_datasets(osrm=osrm, force=False)

    daily_rows: list[dict] = []
    sample_trip_rows: list[dict] = []
    sample_pax_rows: list[dict] = []

    for profile in LOAD_PROFILES.keys():
        for offset in range(NUM_SEEDS):
            seed = BASE_SEED + offset
            day_path = NEW_GENERATED_DIR / f"day_{profile}_seed_{seed}.json"
            day_data = json.loads(day_path.read_text(encoding="utf-8"))
            is_sample = (profile == "MEDIUM" and seed == BASE_SEED)

            for scen in SCENARIOS:
                summary, trips = simulate_single_day(
                    day_data=day_data,
                    scenario=scen,
                    osrm=osrm,
                    zone_policy=zone_policy,
                )
                daily_rows.append(summary)
                if is_sample:
                    sample_trip_rows.extend(_format_sample_trip_rows(trips))
                    sample_pax_rows.extend(_format_sample_pax_rows(trips))

    daily_df = pd.DataFrame(daily_rows).sort_values(["load_profile", "seed", "scenario"]).reset_index(drop=True)
    summary_df = build_summary_table(daily_df)
    breakdown_df = build_breakdown_by_load(daily_df)
    compare_df = build_baseline_vs_scale_comparison(daily_df)
    sample_trips_df = pd.DataFrame(sample_trip_rows)
    sample_pax_df = pd.DataFrame(sample_pax_rows)

    summary_df.to_csv(NEW_RESULTS_DIR / "bang_tong_hop_kpi_18xe.csv", index=False, encoding="utf-8-sig")
    breakdown_df.to_csv(NEW_RESULTS_DIR / "phan_ra_3_muc_tai_18xe.csv", index=False, encoding="utf-8-sig")
    compare_df.to_csv(NEW_RESULTS_DIR / "so_sanh_goc_6xe_vs_moi_18xe.csv", index=False, encoding="utf-8-sig")
    daily_df.to_csv(NEW_RESULTS_DIR / "ket_qua_chi_tiet_60_ngay_18xe.csv", index=False, encoding="utf-8-sig")
    sample_trips_df.to_csv(NEW_RESULTS_DIR / "nhat_ky_96_luot_mau.csv", index=False, encoding="utf-8-sig")
    sample_pax_df.to_csv(NEW_RESULTS_DIR / "kpi_hanh_khach_mau.csv", index=False, encoding="utf-8-sig")

    charts = generate_all_charts(daily_df=daily_df, output_dir=NEW_RESULTS_DIR) if make_charts else []
    elapsed = time.perf_counter() - t0
    return {
        "daily_rows": len(daily_df),
        "elapsed_sec": round(elapsed, 2),
        "summary": summary_df,
        "compare": compare_df,
        "charts": [str(p) for p in charts],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run 60-day scaled 18-car 3-zone x2.5 experiment.")
    parser.add_argument("--policy", choices=["overflow", "strict"], default=DEFAULT_ZONE_POLICY)
    parser.add_argument("--skip-charts", action="store_true")
    args = parser.parse_args()

    res = run_full_experiment(zone_policy=args.policy, make_charts=not args.skip_charts)
    print(f"Completed {res['daily_rows']} daily runs in {res['elapsed_sec']}s")
    print("\n=== TONG HOP KPI 18 XE (60 NGAY · x2.5 KHACH · TRAN VUNG <=160P) ===")
    print(res["summary"].to_string(index=False))
    print("\n=== SO SANH GOC (6 XE · 1x) vs MOI (18 XE · 3 VUNG · 2.5x) ===")
    print(res["compare"][res["compare"]["Phạm vi"] == "ALL"].to_string(index=False))
