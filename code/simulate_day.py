from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
from pathlib import Path

import pandas as pd

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from as_is_solver import select_orders_fcfs, solve_trip_asis
from config import (
    BASE_SEED,
    DEPOT_HN,
    DEPOT_TB,
    GENERATED_DIR,
    LOAD_PROFILES,
    MAX_SEATS,
    NUM_SEEDS,
    RESULTS_DIR,
    SLOT_HOURS,
    TURNAROUND_PREP_MIN,
    VEHICLES_PER_SIDE,
)
from data_generator import generate_all_datasets
from metrics import (
    aggregate_day_metrics,
    build_breakdown_by_load,
    build_table_7_1,
    write_styled_excel,
)
from osrm_client import OSRMClient, get_default_client
from plot_charts import generate_all_charts
from to_be_ortools_solver import solve_trip_ortools
from validator import assert_valid_trip

SCENARIOS = ("S0", "S1", "S2")


def _init_fleet() -> list[dict]:
    fleet: list[dict] = []
    for idx in range(1, VEHICLES_PER_SIDE + 1):
        fleet.append(
            {
                "car_id": f"XE_TB_{idx}",
                "city": "TB",
                "loc": dict(DEPOT_TB),
                "ready_time_min": float(SLOT_HOURS[0] * 60),
            }
        )
    for idx in range(1, VEHICLES_PER_SIDE + 1):
        fleet.append(
            {
                "car_id": f"XE_HN_{idx}",
                "city": "HN",
                "loc": dict(DEPOT_HN),
                "ready_time_min": float(SLOT_HOURS[0] * 60),
            }
        )
    return fleet


def simulate_single_day(
    day_data: dict,
    scenario: str,
    osrm: OSRMClient | None = None,
    time_limit_ms: int = 400,
) -> tuple[dict, list[dict]]:
    """Simulate 32 sequential trips across 6 vehicles for one day under S0, S1, or S2."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")

    client = osrm or get_default_client()
    fleet = _init_fleet()

    orders_by_slot: dict[tuple[int, str], list[dict]] = {}
    for order in day_data.get("orders", []):
        key = (int(order["slot_hour"]), str(order["direction"]))
        orders_by_slot.setdefault(key, []).append(order)

    schedule_slots = [(h, d) for h in SLOT_HOURS for d in ("TB_TO_HN", "HN_TO_TB")]
    trip_results: list[dict] = []

    for step_idx, (hour, direction) in enumerate(schedule_slots):
        origin_city = "TB" if direction == "TB_TO_HN" else "HN"
        dest_city = "HN" if direction == "TB_TO_HN" else "TB"

        candidates = [c for c in fleet if c["city"] == origin_city]
        if not candidates:
            raise RuntimeError(
                f"No vehicle available at {origin_city} for hour={hour}, direction={direction}"
            )
        car = min(candidates, key=lambda c: (c["ready_time_min"], c["car_id"]))
        prev_ready_min = float(car["ready_time_min"])
        scheduled_min = float(hour * 60)

        slot_orders = orders_by_slot.get((hour, direction), [])
        accepted_orders, rejected_orders = select_orders_fcfs(
            slot_orders,
            max_seats=MAX_SEATS,
            slot_hour=hour,
        )

        remaining_dest_slots = sum(
            1
            for _, d in schedule_slots[step_idx + 1 :]
            if ("TB" if d == "TB_TO_HN" else "HN") == dest_city
        )
        cars_at_dest = sum(1 for c in fleet if c["city"] == dest_city)

        reposition_dist_km = 0.0
        reposition_time_min = 0.0
        move_vehicle = True

        if len(accepted_orders) == 0:
            need_reposition = cars_at_dest < remaining_dest_slots
            if need_reposition:
                dest_depot = DEPOT_HN if dest_city == "HN" else DEPOT_TB
                d_mat, t_mat = client.get_table([car["loc"], dest_depot])
                reposition_dist_km = float(d_mat[0, 1])
                reposition_time_min = float(t_mat[0, 1])
            else:
                move_vehicle = False

        if move_vehicle:
            cascade_delay_min = max(0.0, prev_ready_min - scheduled_min)
            actual_start_min = max(scheduled_min, prev_ready_min)
        else:
            cascade_delay_min = 0.0
            actual_start_min = max(scheduled_min, prev_ready_min)

        if scenario == "S0":
            res = solve_trip_asis(
                direction=direction,
                slot_hour=hour,
                start_loc=car["loc"],
                start_time_min=actual_start_min,
                cascade_delay_min=cascade_delay_min,
                trip_orders=slot_orders,
                osrm=client,
                reposition_dist_km=reposition_dist_km,
                reposition_time_min=reposition_time_min,
                preselected=(accepted_orders, rejected_orders),
            )
        else:
            res = solve_trip_ortools(
                direction=direction,
                slot_hour=hour,
                start_loc=car["loc"],
                start_time_min=actual_start_min,
                cascade_delay_min=cascade_delay_min,
                trip_orders=slot_orders,
                mode=scenario,
                osrm=client,
                reposition_dist_km=reposition_dist_km,
                reposition_time_min=reposition_time_min,
                preselected=(accepted_orders, rejected_orders),
                time_limit_ms=time_limit_ms,
            )

        assert_valid_trip(accepted_orders, res, prev_ready_min=prev_ready_min)

        if move_vehicle:
            car["city"] = dest_city
            car["loc"] = res["end_loc"]
            car["ready_time_min"] = float(res["end_time_min"]) + TURNAROUND_PREP_MIN

        res["car_id"] = car["car_id"]
        res["scheduled_min"] = scheduled_min
        res["prev_ready_min"] = prev_ready_min
        res["scenario"] = scenario
        trip_results.append(res)

    day_summary = aggregate_day_metrics(
        trip_results=trip_results,
        scenario=scenario,
        load_profile=str(day_data["load_profile"]),
        seed=int(day_data["seed"]),
    )
    return day_summary, trip_results


def _run_day_bundle(args: tuple[str, int, str, int]) -> list[tuple[dict, list[dict] | None]]:
    """Worker function: simulate S0, S1, S2 for one (profile, seed) day file."""
    profile, seed, osrm_url, time_limit_ms = args
    day_path = GENERATED_DIR / f"day_{profile}_seed_{seed}.json"
    day_data = json.loads(day_path.read_text(encoding="utf-8"))

    client = OSRMClient(base_url=osrm_url)
    pool_path = GENERATED_DIR / "point_pool.json"
    if pool_path.exists():
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        client.prewarm_points([DEPOT_TB, DEPOT_HN] + pool["TB"] + pool["HN"])

    is_sample_day = profile == "MEDIUM" and seed == BASE_SEED
    outputs = []
    for scenario in SCENARIOS:
        summary, trips = simulate_single_day(
            day_data=day_data,
            scenario=scenario,
            osrm=client,
            time_limit_ms=time_limit_ms,
        )
        outputs.append((summary, trips if is_sample_day else None))
    return outputs


def _format_sample_trip_rows(trips: list[dict]) -> list[dict]:
    rows = []
    for t in trips:
        rows.append(
            {
                "scenario": t["scenario"],
                "slot_hour": t["slot_hour"],
                "direction": t["direction"],
                "car_id": t["car_id"],
                "scheduled_min": round(t["scheduled_min"], 2),
                "prev_ready_min": round(t["prev_ready_min"], 2),
                "start_time_min": round(t["start_time_min"], 2),
                "end_time_min": round(t["end_time_min"], 2),
                "cascade_delay_min": round(t["cascade_delay_min"], 2),
                "duration_min": round(t["duration_min"], 2),
                "cycle_with_prep_min": round(t["cycle_with_prep_min"], 2),
                "on_time_3h": t["on_time_3h"],
                "repositioned": t["repositioned"],
                "served_orders": t["served_orders"],
                "rejected_orders": t["rejected_orders"],
                "served_seats": t["served_seats"],
                "rejected_seats": t["rejected_seats"],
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
                    "car_id": t["car_id"],
                    "request_id": p["request_id"],
                    "seats": p["seats"],
                    "estimated_pickup_min": round(p["estimated_pickup_min"], 2),
                    "estimated_dropoff_min": round(p["estimated_dropoff_min"], 2),
                    "direct_time_min": round(p["direct_time_min"], 2),
                    "ride_time_min": round(p["ride_time_min"], 2),
                    "excess_ride_min": round(p["excess_ride_min"], 2),
                    "detour_factor": round(p["detour_factor"], 3),
                }
            )
    return rows


def run_full_experiment(
    workers: int | None = None,
    time_limit_ms: int = 400,
    make_charts: bool = True,
) -> dict:
    """Run all 60 days × 3 scenarios, export CSV/XLSX tables, and generate Chapter VII charts."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    client = get_default_client()

    # Ensure generated datasets exist
    sample_file = GENERATED_DIR / f"day_MEDIUM_seed_{BASE_SEED}.json"
    if not sample_file.exists():
        generate_all_datasets(osrm=client)

    tasks = [
        (profile, BASE_SEED + offset, client.base_url, time_limit_ms)
        for profile in LOAD_PROFILES.keys()
        for offset in range(NUM_SEEDS)
    ]

    max_workers = workers or min(os.cpu_count() or 4, 8)
    daily_rows: list[dict] = []
    sample_trip_rows: list[dict] = []
    sample_pax_rows: list[dict] = []

    if max_workers <= 1:
        results_iter = map(_run_day_bundle, tasks)
        for bundle in results_iter:
            for summary, sample_trips in bundle:
                daily_rows.append(summary)
                if sample_trips is not None:
                    sample_trip_rows.extend(_format_sample_trip_rows(sample_trips))
                    sample_pax_rows.extend(_format_sample_pax_rows(sample_trips))
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
            for bundle in executor.map(_run_day_bundle, tasks):
                for summary, sample_trips in bundle:
                    daily_rows.append(summary)
                    if sample_trips is not None:
                        sample_trip_rows.extend(_format_sample_trip_rows(sample_trips))
                        sample_pax_rows.extend(_format_sample_pax_rows(sample_trips))

    daily_df = pd.DataFrame(daily_rows).sort_values(
        ["load_profile", "seed", "scenario"]
    ).reset_index(drop=True)
    table_7_1_df = build_table_7_1(daily_df)
    breakdown_df = build_breakdown_by_load(daily_df)
    sample_trips_df = pd.DataFrame(sample_trip_rows)
    sample_pax_df = pd.DataFrame(sample_pax_rows)

    table_7_1_df.to_csv(RESULTS_DIR / "bang_7_1_tong_hop_kpi.csv", index=False, encoding="utf-8-sig")
    daily_df.to_csv(RESULTS_DIR / "ket_qua_chi_tiet_60_ngay.csv", index=False, encoding="utf-8-sig")
    sample_trips_df.to_csv(RESULTS_DIR / "nhat_ky_32_luot_mau.csv", index=False, encoding="utf-8-sig")
    sample_pax_df.to_csv(RESULTS_DIR / "kpi_hanh_khach_mau.csv", index=False, encoding="utf-8-sig")

    write_styled_excel(
        {
            "Bang_7_1_Tong_Hop": table_7_1_df,
            "Phan_Ra_3_Muc_Tai": breakdown_df,
            "Ket_Qua_60_Ngay": daily_df,
            "Nhat_Ky_32_Luot_Mau": sample_trips_df,
            "KPI_Hanh_Khach_Mau": sample_pax_df,
        },
        RESULTS_DIR / "Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx",
    )

    chart_paths = []
    if make_charts:
        chart_paths = generate_all_charts(daily_df=daily_df, output_dir=RESULTS_DIR)

    return {
        "daily_rows": len(daily_df),
        "charts": [str(p) for p in chart_paths],
        "table_7_1": table_7_1_df,
    }


def run_single_sample(profile: str = "MEDIUM", seed: int = BASE_SEED) -> None:
    """Run S0, S1, S2 on a single day and print summary KPI comparison."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    client = get_default_client()
    day_path = GENERATED_DIR / f"day_{profile}_seed_{seed}.json"
    if not day_path.exists():
        generate_all_datasets(osrm=client)
    day_data = json.loads(day_path.read_text(encoding="utf-8"))

    pool_path = GENERATED_DIR / "point_pool.json"
    if pool_path.exists():
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        client.prewarm_points([DEPOT_TB, DEPOT_HN] + pool["TB"] + pool["HN"])

    summaries = []
    trip_rows = []
    pax_rows = []
    for scen in SCENARIOS:
        s, trips = simulate_single_day(day_data, scen, osrm=client)
        summaries.append(s)
        trip_rows.extend(_format_sample_trip_rows(trips))
        pax_rows.extend(_format_sample_pax_rows(trips))

    pd.DataFrame(trip_rows).to_csv(RESULTS_DIR / "nhat_ky_32_luot_mau.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(pax_rows).to_csv(RESULTS_DIR / "kpi_hanh_khach_mau.csv", index=False, encoding="utf-8-sig")
    print(pd.DataFrame(summaries)[["scenario", "served_pax", "total_km_day", "cost_per_pax_vnd", "avg_excess_ride_min", "p95_excess_ride_min", "on_time_3h_pct"]])


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate DARP fleet across 1 day or 60-day matrix.")
    parser.add_argument("--mode", choices=["sample", "full"], default="full")
    parser.add_argument("--profile", choices=list(LOAD_PROFILES.keys()), default="MEDIUM")
    parser.add_argument("--seed", type=int, default=BASE_SEED)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--time-limit-ms", type=int, default=400)
    parser.add_argument("--skip-charts", action="store_true")
    args = parser.parse_args()

    if args.mode == "sample":
        run_single_sample(profile=args.profile, seed=args.seed)
    else:
        res = run_full_experiment(
            workers=args.workers,
            time_limit_ms=args.time_limit_ms,
            make_charts=not args.skip_charts,
        )
        print(f"Completed {res['daily_rows']} daily runs.")
        print(res["table_7_1"].to_string(index=False))


if __name__ == "__main__":
    main()
