from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    COST_PER_KM,
    COST_PER_MIN,
    DEPOT_TB,
    HN_PEAK_MULTIPLIER,
    HN_PEAK_WINDOWS,
    LOAD_PROFILES,
    MAX_SEATS,
    ORIG_DAILY_CSV,
    STOP_SERVICE_MIN,
    TARGET_CYCLE_MIN,
    TOLL_PER_TRIP,
    TURNAROUND_PREP_MIN,
)


def compute_operating_cost_vnd(total_km: float, duration_min: float) -> float:
    toll_vnd = TOLL_PER_TRIP if total_km > 0.0 else 0.0
    return float(COST_PER_KM * total_km + COST_PER_MIN * duration_min + toll_vnd)


def _is_in_hn_peak(time_min: float) -> bool:
    return any(w_start <= time_min <= w_end for w_start, w_end in HN_PEAK_WINDOWS)


def _node_city(idx: int, num_orders: int, direction: str) -> str:
    if direction == "TB_TO_HN":
        return "TB" if idx <= num_orders else "HN"
    if direction == "HN_TO_TB":
        return "HN" if idx <= num_orders else "TB"
    raise ValueError(f"Unknown direction: {direction}")


def evaluate_trip_metrics(
    algorithm: str,
    direction: str,
    slot_hour: int,
    zone: str,
    start_loc: dict,
    start_time_min: float,
    cascade_delay_min: float,
    accepted_orders: list[dict],
    rejected_orders: list[dict],
    stop_sequence: list[tuple[str, int]],
    dist_km_mat: np.ndarray,
    time_min_mat: np.ndarray,
    reposition_dist_km: float = 0.0,
    reposition_time_min: float = 0.0,
    dest_hub: dict | None = None,
) -> dict:
    """Evaluate exact trip-level KPIs consistent with original metrics.py."""
    k = len(accepted_orders)
    rejected_seats = int(sum(int(o["seats"]) for o in rejected_orders))

    if k == 0:
        total_km = float(reposition_dist_km)
        deadhead_km = float(reposition_dist_km)
        duration_min = float(reposition_time_min)
        has_repos = total_km > 0.0 or duration_min > 0.0
        cycle_with_prep_min = (duration_min + TURNAROUND_PREP_MIN) if has_repos else 0.0
        end_time_min = float(start_time_min) + duration_min
        operating_cost_vnd = compute_operating_cost_vnd(total_km, duration_min)
        deadhead_ratio_pct = 100.0 * deadhead_km / max(1e-6, total_km) if has_repos else 0.0
        on_time_3h = 1 if (float(cascade_delay_min) == 0.0 and cycle_with_prep_min <= TARGET_CYCLE_MIN) else 0
        end_loc = dict(dest_hub if dest_hub is not None else DEPOT_TB) if has_repos else dict(start_loc)

        return {
            "algorithm": algorithm,
            "direction": direction,
            "slot_hour": int(slot_hour),
            "zone": zone,
            "start_time_min": float(start_time_min),
            "end_time_min": float(end_time_min),
            "cascade_delay_min": float(cascade_delay_min),
            "duration_min": float(duration_min),
            "pickup_phase_min": 0.0,
            "cycle_with_prep_min": float(cycle_with_prep_min),
            "on_time_3h": int(on_time_3h),
            "repositioned": bool(has_repos),
            "total_km": float(total_km),
            "deadhead_km": float(deadhead_km),
            "loaded_km": 0.0,
            "seat_km": 0.0,
            "deadhead_ratio_pct": float(deadhead_ratio_pct),
            "seat_km_load_factor_pct": 0.0,
            "operating_cost_vnd": float(operating_cost_vnd),
            "served_orders": 0,
            "rejected_orders": len(rejected_orders),
            "served_seats": 0,
            "rejected_seats": rejected_seats,
            "spilled_orders": 0,
            "spilled_seats": 0,
            "trip_avg_excess_min": 0.0,
            "trip_p95_excess_min": 0.0,
            "trip_max_excess_min": 0.0,
            "start_loc": dict(start_loc),
            "end_loc": end_loc,
            "stop_sequence": [],
            "stop_events": [],
            "passenger_results": [],
        }

    curr_idx = 0
    curr_time = float(start_time_min)
    onboard = 0
    total_km = 0.0
    deadhead_km = 0.0
    loaded_km = 0.0
    seat_km = 0.0
    last_pickup_end = float(start_time_min)
    pickup_time: dict[int, float] = {}
    dropoff_time: dict[int, float] = {}
    stop_events: list[dict] = []

    for stop_type, order_pos in stop_sequence:
        next_idx = (1 + order_pos) if stop_type == "PICKUP" else (1 + k + order_pos)
        leg_km = float(dist_km_mat[curr_idx, next_idx])
        leg_min = float(time_min_mat[curr_idx, next_idx])

        if (
            _node_city(curr_idx, k, direction) == "HN"
            and _node_city(next_idx, k, direction) == "HN"
            and _is_in_hn_peak(curr_time)
        ):
            leg_min *= HN_PEAK_MULTIPLIER

        total_km += leg_km
        if onboard == 0:
            deadhead_km += leg_km
        else:
            loaded_km += leg_km
            seat_km += onboard * leg_km

        curr_time += leg_min
        arrival_time = curr_time
        seats_delta = int(accepted_orders[order_pos]["seats"])

        if stop_type == "PICKUP":
            pickup_time[order_pos] = arrival_time
            onboard += seats_delta
            last_pickup_end = arrival_time + STOP_SERVICE_MIN
        else:
            dropoff_time[order_pos] = arrival_time
            onboard -= seats_delta

        stop_events.append(
            {
                "stop_type": stop_type,
                "order_pos": int(order_pos),
                "request_id": accepted_orders[order_pos]["request_id"],
                "node_idx": int(next_idx),
                "leg_km": float(leg_km),
                "leg_min": float(leg_min),
                "arrival_min": float(arrival_time),
                "onboard_after": int(onboard),
            }
        )
        curr_time += STOP_SERVICE_MIN
        curr_idx = next_idx

    end_time_min = curr_time
    duration_min = end_time_min - float(start_time_min)
    pickup_phase_min = last_pickup_end - float(start_time_min)
    cycle_with_prep_min = duration_min + TURNAROUND_PREP_MIN
    operating_cost_vnd = compute_operating_cost_vnd(total_km, duration_min)
    deadhead_ratio_pct = 100.0 * deadhead_km / max(1e-6, total_km)
    seat_km_load_factor_pct = 100.0 * seat_km / max(1e-6, MAX_SEATS * total_km)
    on_time_3h = 1 if (float(cascade_delay_min) == 0.0 and cycle_with_prep_min <= TARGET_CYCLE_MIN) else 0

    last_order_pos = curr_idx - 1 - k
    end_loc = dict(accepted_orders[last_order_pos]["dropoff"])

    passenger_results: list[dict] = []
    for i, order in enumerate(accepted_orders):
        est_pickup = float(pickup_time[i])
        est_dropoff = float(dropoff_time[i])
        ride_time_min = est_dropoff - est_pickup
        direct_time_min = float(order["direct_time_min"])
        excess_ride_min = max(0.0, ride_time_min - direct_time_min)
        detour_factor = ride_time_min / max(1.0, direct_time_min)
        passenger_results.append(
            {
                "request_id": order["request_id"],
                "seats": int(order["seats"]),
                "is_spill": bool(order.get("is_spill", False)),
                "estimated_pickup_min": est_pickup,
                "estimated_dropoff_min": est_dropoff,
                "direct_time_min": direct_time_min,
                "ride_time_min": float(ride_time_min),
                "excess_ride_min": float(excess_ride_min),
                "detour_factor": float(detour_factor),
            }
        )

    seat_weights = [p["seats"] for p in passenger_results]
    excess_weighted = np.repeat([p["excess_ride_min"] for p in passenger_results], seat_weights)
    spilled_orders = sum(1 for o in accepted_orders if o.get("is_spill"))
    spilled_seats = sum(int(o["seats"]) for o in accepted_orders if o.get("is_spill"))

    return {
        "algorithm": algorithm,
        "direction": direction,
        "slot_hour": int(slot_hour),
        "zone": zone,
        "start_time_min": float(start_time_min),
        "end_time_min": float(end_time_min),
        "cascade_delay_min": float(cascade_delay_min),
        "duration_min": float(duration_min),
        "pickup_phase_min": float(pickup_phase_min),
        "cycle_with_prep_min": float(cycle_with_prep_min),
        "on_time_3h": int(on_time_3h),
        "repositioned": True,
        "total_km": float(total_km),
        "deadhead_km": float(deadhead_km),
        "loaded_km": float(loaded_km),
        "seat_km": float(seat_km),
        "deadhead_ratio_pct": float(deadhead_ratio_pct),
        "seat_km_load_factor_pct": float(seat_km_load_factor_pct),
        "operating_cost_vnd": float(operating_cost_vnd),
        "served_orders": k,
        "rejected_orders": len(rejected_orders),
        "served_seats": int(sum(seat_weights)),
        "rejected_seats": rejected_seats,
        "spilled_orders": spilled_orders,
        "spilled_seats": spilled_seats,
        "trip_avg_excess_min": float(np.mean(excess_weighted)),
        "trip_p95_excess_min": float(np.percentile(excess_weighted, 95)),
        "trip_max_excess_min": float(np.max(excess_weighted)),
        "start_loc": dict(start_loc),
        "end_loc": end_loc,
        "stop_sequence": list(stop_sequence),
        "stop_events": stop_events,
        "passenger_results": passenger_results,
    }


def aggregate_day_metrics(
    trip_results: list[dict],
    scenario: str,
    load_profile: str,
    seed: int,
    zone_policy: str,
) -> dict:
    total_km_day = float(sum(t["total_km"] for t in trip_results))
    total_deadhead_km = float(sum(t["deadhead_km"] for t in trip_results))
    total_seat_km = float(sum(t["seat_km"] for t in trip_results))
    total_cost_vnd = float(sum(t["operating_cost_vnd"] for t in trip_results))
    served_pax = int(sum(t["served_seats"] for t in trip_results))
    rejected_pax = int(sum(t["rejected_seats"] for t in trip_results))
    spilled_orders = int(sum(t["spilled_orders"] for t in trip_results))
    spilled_seats = int(sum(t["spilled_seats"] for t in trip_results))

    all_pax = [p for t in trip_results for p in t["passenger_results"]]
    if all_pax:
        seats_arr = [int(p["seats"]) for p in all_pax]
        excess_all = np.repeat([p["excess_ride_min"] for p in all_pax], seats_arr)
        detour_all = np.repeat([p["detour_factor"] for p in all_pax], seats_arr)
        avg_excess_ride_min = float(np.mean(excess_all))
        avg_detour_factor = float(np.mean(detour_all))
        p95_excess_ride_min = float(np.percentile(excess_all, 95))
        max_excess_ride_min = float(np.max(excess_all))
    else:
        avg_excess_ride_min = 0.0
        avg_detour_factor = 1.0
        p95_excess_ride_min = 0.0
        max_excess_ride_min = 0.0

    hn_trips = [t for t in trip_results if t["direction"] == "HN_TO_TB" and t["served_orders"] > 0]
    avg_hn_pickup_min = float(np.mean([t["pickup_phase_min"] for t in hn_trips])) if hn_trips else 0.0
    active_trips = sum(1 for t in trip_results if t["served_orders"] > 0)
    empty_repos_trips = sum(1 for t in trip_results if t["served_orders"] == 0 and t["repositioned"])

    return {
        "scenario": scenario,
        "zone_policy": zone_policy,
        "load_profile": load_profile,
        "seed": int(seed),
        "num_trips": len(trip_results),
        "active_trips": active_trips,
        "empty_reposition_trips": empty_repos_trips,
        "served_pax": served_pax,
        "rejected_pax": rejected_pax,
        "spilled_orders": spilled_orders,
        "spilled_seats": spilled_seats,
        "total_cost_vnd": total_cost_vnd,
        "total_deadhead_km": total_deadhead_km,
        "total_seat_km": total_seat_km,
        "total_km_day": total_km_day,
        "km_per_pax": float(total_km_day / max(1, served_pax)),
        "cost_per_pax_vnd": float(total_cost_vnd / max(1, served_pax)),
        "deadhead_ratio_pct": float(100.0 * total_deadhead_km / max(1e-6, total_km_day)),
        "seat_km_load_factor_pct": float(100.0 * total_seat_km / max(1e-6, MAX_SEATS * total_km_day)),
        "avg_hn_pickup_min": avg_hn_pickup_min,
        "avg_excess_ride_min": avg_excess_ride_min,
        "avg_detour_factor": avg_detour_factor,
        "p95_excess_ride_min": p95_excess_ride_min,
        "max_excess_ride_min": max_excess_ride_min,
        "on_time_3h_pct": float(100.0 * np.mean([t["on_time_3h"] for t in trip_results])),
        "avg_cascade_delay_min": float(np.mean([t["cascade_delay_min"] for t in trip_results])),
        "demand_fulfillment_pct": float(100.0 * served_pax / max(1, served_pax + rejected_pax)),
    }


KPI_SPECS = [
    ("total_km_day", "Tổng quãng đường ngày", "km"),
    ("served_pax", "Số khách phục vụ/ngày", "khách"),
    ("cost_per_pax_vnd", "Chi phí bình quân/hành khách", "đồng/khách"),
    ("km_per_pax", "Quãng đường bình quân/khách", "km/khách"),
    ("deadhead_ratio_pct", "Tỷ lệ chạy rỗng (Deadhead)", "%"),
    ("seat_km_load_factor_pct", "Hệ số lấp đầy ghế-km", "%"),
    ("avg_hn_pickup_min", "Pha đón nội thành Hà Nội", "phút"),
    ("avg_excess_ride_min", "Thời gian đi vòng trung bình", "phút"),
    ("avg_detour_factor", "Hệ số đi vòng trung bình", "lần"),
    ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút"),
    ("max_excess_ride_min", "Thời gian đi vòng tối đa", "phút"),
    ("on_time_3h_pct", "Tỷ lệ đúng chu kỳ 3 giờ", "%"),
    ("avg_cascade_delay_min", "Độ trễ dây chuyền trung bình", "phút"),
    ("demand_fulfillment_pct", "Tỷ lệ đáp ứng nhu cầu", "%"),
]

SCENARIO_COLUMNS = {
    "S0": "S0 – AS-IS (18 xe)",
    "S1": "S1 – DARP chi phí (18 xe)",
    "S2": "S2 – DARP cân bằng (18 xe)",
}


def _fmt_ms(series: pd.Series, key: str) -> str:
    m = float(series.mean())
    s = float(series.std(ddof=1)) if len(series) > 1 else 0.0
    if key == "cost_per_pax_vnd":
        return f"{m:,.0f} ± {s:,.0f}"
    return f"{m:.2f} ± {s:.2f}"


def build_summary_table(daily_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for kpi_key, label, unit in KPI_SPECS:
        row = {"Chỉ số KPI": label, "Đơn vị": unit}
        means = {}
        for sc, col in SCENARIO_COLUMNS.items():
            sub = daily_df.loc[daily_df["scenario"] == sc, kpi_key]
            means[sc] = float(sub.mean()) if len(sub) > 0 else 0.0
            row[col] = _fmt_ms(sub, kpi_key) if len(sub) > 0 else "N/A"
        b0, v2 = means.get("S0", 0.0), means.get("S2", 0.0)
        row["Mức thay đổi S2 so với S0"] = "N/A" if abs(b0) < 1e-12 else f"{((v2 - b0) / abs(b0)) * 100.0:+.2f}%"
        rows.append(row)
    return pd.DataFrame(rows)


def build_breakdown_by_load(daily_df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for prof in LOAD_PROFILES.keys():
        sub = daily_df[daily_df["load_profile"] == prof]
        if sub.empty:
            continue
        tbl = build_summary_table(sub)
        tbl.insert(0, "Mức tải", prof)
        parts.append(tbl)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def build_baseline_vs_scale_comparison(
    scale_daily_df: pd.DataFrame,
    orig_daily_csv: Path = ORIG_DAILY_CSV,
) -> pd.DataFrame:
    """Compare original 6-car S2 (1x demand) vs new 18-car S2 (3 zones, x2.5 demand) across 60 days."""
    orig_df = pd.read_csv(orig_daily_csv)
    orig_df["km_per_pax"] = orig_df["total_km_day"] / orig_df["served_pax"].clip(lower=1)

    orig_s2 = orig_df[orig_df["scenario"] == "S2"]
    scale_s2 = scale_daily_df[scale_daily_df["scenario"] == "S2"]

    compare_specs = [
        ("served_pax", "Số khách phục vụ/ngày", "khách"),
        ("demand_fulfillment_pct", "Tỷ lệ đáp ứng nhu cầu", "%"),
        ("cost_per_pax_vnd", "Chi phí bình quân/hành khách", "đồng/khách"),
        ("km_per_pax", "Quãng đường bình quân/khách", "km/khách"),
        ("deadhead_ratio_pct", "Tỷ lệ chạy rỗng (Deadhead)", "%"),
        ("seat_km_load_factor_pct", "Hệ số lấp đầy ghế-km", "%"),
        ("avg_excess_ride_min", "Thời gian đi vòng trung bình", "phút"),
        ("avg_detour_factor", "Hệ số đi vòng trung bình", "lần"),
        ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút"),
        ("max_excess_ride_min", "Thời gian đi vòng tối đa", "phút"),
        ("on_time_3h_pct", "Tỷ lệ đúng chu kỳ 3 giờ", "%"),
        ("avg_cascade_delay_min", "Độ trễ dây chuyền trung bình", "phút"),
    ]

    rows = []
    for scope in ["ALL", "LOW", "MEDIUM", "HIGH"]:
        o_sub = orig_s2 if scope == "ALL" else orig_s2[orig_s2["load_profile"] == scope]
        n_sub = scale_s2 if scope == "ALL" else scale_s2[scale_s2["load_profile"] == scope]
        for key, label, unit in compare_specs:
            om = float(o_sub[key].mean())
            nm = float(n_sub[key].mean())
            pct = ((nm - om) / abs(om)) * 100.0 if abs(om) > 1e-12 else 0.0
            rows.append(
                {
                    "Phạm vi": scope,
                    "Chỉ số KPI": label,
                    "Đơn vị": unit,
                    "Gốc S2 (6 xe · 1x)": _fmt_ms(o_sub[key], key),
                    "Mới S2 (18 xe · 3 vùng · 2.5x)": _fmt_ms(n_sub[key], key),
                    "Chênh lệch (%)": f"{pct:+.2f}%",
                }
            )
    return pd.DataFrame(rows)
