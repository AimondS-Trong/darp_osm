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
    DEPOT_HN,
    DEPOT_TB,
    HN_PEAK_MULTIPLIER,
    HN_PEAK_WINDOWS,
    LOAD_PROFILES,
    MAX_SEATS,
    STOP_SERVICE_MIN,
    TARGET_CYCLE_MIN,
    TOLL_PER_TRIP,
    TURNAROUND_PREP_MIN,
)


def compute_operating_cost_vnd(total_km: float, duration_min: float) -> float:
    """Compute operating cost = distance cost + time cost + highway toll when moving."""
    toll_vnd = TOLL_PER_TRIP if total_km > 0.0 else 0.0
    return float(COST_PER_KM * total_km + COST_PER_MIN * duration_min + toll_vnd)


def _is_in_hn_peak(time_min: float) -> bool:
    """Return True if time_min falls inside any configured Hanoi peak window."""
    return any(w_start <= time_min <= w_end for w_start, w_end in HN_PEAK_WINDOWS)


def _node_city(idx: int, num_orders: int, direction: str) -> str:
    """Return 'TB' or 'HN' for matrix node index 0..2k."""
    if direction == "TB_TO_HN":
        return "TB" if idx <= num_orders else "HN"
    if direction == "HN_TO_TB":
        return "HN" if idx <= num_orders else "TB"
    raise ValueError(f"Unknown direction: {direction}")


def _extract_dropoff_loc(order: dict) -> dict:
    """Return dropoff location dict from an order."""
    if "dropoff" in order and isinstance(order["dropoff"], dict):
        return dict(order["dropoff"])
    return {
        "lat": float(order["dropoff_lat"]),
        "lon": float(order["dropoff_lon"]),
        "area": order.get("dropoff_area", ""),
        "city": order.get("dropoff_city", ""),
    }


def evaluate_trip_metrics(
    algorithm: str,
    direction: str,
    slot_hour: int,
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
) -> dict:
    """Single source of truth for trip-level KPIs across S0, S1, and S2."""
    k = len(accepted_orders)
    rejected_seats = int(sum(int(o["seats"]) for o in rejected_orders))

    if k == 0:
        total_km = float(reposition_dist_km)
        deadhead_km = float(reposition_dist_km)
        loaded_km = 0.0
        seat_km = 0.0
        duration_min = float(reposition_time_min)
        has_reposition = total_km > 0.0 or duration_min > 0.0
        cycle_with_prep_min = (duration_min + TURNAROUND_PREP_MIN) if has_reposition else 0.0
        end_time_min = float(start_time_min) + duration_min
        operating_cost_vnd = compute_operating_cost_vnd(total_km, duration_min)
        deadhead_ratio_pct = 100.0 * deadhead_km / max(1e-6, total_km)
        seat_km_load_factor_pct = 0.0
        on_time_3h = 1 if (float(cascade_delay_min) == 0.0 and cycle_with_prep_min <= TARGET_CYCLE_MIN) else 0
        dest_depot = DEPOT_HN if direction == "TB_TO_HN" else DEPOT_TB
        end_loc = dict(dest_depot) if has_reposition else dict(start_loc)

        return {
            "algorithm": algorithm,
            "direction": direction,
            "slot_hour": int(slot_hour),
            "start_time_min": float(start_time_min),
            "end_time_min": float(end_time_min),
            "cascade_delay_min": float(cascade_delay_min),
            "duration_min": float(duration_min),
            "cycle_with_prep_min": float(cycle_with_prep_min),
            "on_time_3h": int(on_time_3h),
            "repositioned": bool(has_reposition),
            "total_km": float(total_km),
            "deadhead_km": float(deadhead_km),
            "loaded_km": float(loaded_km),
            "seat_km": float(seat_km),
            "deadhead_ratio_pct": float(deadhead_ratio_pct),
            "seat_km_load_factor_pct": float(seat_km_load_factor_pct),
            "operating_cost_vnd": float(operating_cost_vnd),
            "served_orders": 0,
            "rejected_orders": len(rejected_orders),
            "served_seats": 0,
            "rejected_seats": rejected_seats,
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
    pickup_time: dict[int, float] = {}
    dropoff_time: dict[int, float] = {}
    stop_events: list[dict] = []

    for stop_type, order_pos in stop_sequence:
        if stop_type == "PICKUP":
            next_idx = 1 + order_pos
        elif stop_type == "DROPOFF":
            next_idx = 1 + k + order_pos
        else:
            raise ValueError(f"Invalid stop_type: {stop_type}")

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
    cycle_with_prep_min = duration_min + TURNAROUND_PREP_MIN
    operating_cost_vnd = compute_operating_cost_vnd(total_km, duration_min)
    deadhead_ratio_pct = 100.0 * deadhead_km / max(1e-6, total_km)
    seat_km_load_factor_pct = 100.0 * seat_km / max(1e-6, MAX_SEATS * total_km)
    on_time_3h = 1 if (float(cascade_delay_min) == 0.0 and cycle_with_prep_min <= TARGET_CYCLE_MIN) else 0

    last_order_pos = curr_idx - 1 - k
    end_loc = _extract_dropoff_loc(accepted_orders[last_order_pos])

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
    trip_avg_excess_min = float(np.mean(excess_weighted))
    trip_p95_excess_min = float(np.percentile(excess_weighted, 95))
    trip_max_excess_min = float(np.max(excess_weighted))
    served_seats = int(sum(seat_weights))

    return {
        "algorithm": algorithm,
        "direction": direction,
        "slot_hour": int(slot_hour),
        "start_time_min": float(start_time_min),
        "end_time_min": float(end_time_min),
        "cascade_delay_min": float(cascade_delay_min),
        "duration_min": float(duration_min),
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
        "served_seats": served_seats,
        "rejected_seats": rejected_seats,
        "trip_avg_excess_min": trip_avg_excess_min,
        "trip_p95_excess_min": trip_p95_excess_min,
        "trip_max_excess_min": trip_max_excess_min,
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
) -> dict:
    """Aggregate 32 daily trips into the 11 KPIs of Table 7.1."""
    total_km_day = float(sum(t["total_km"] for t in trip_results))
    total_deadhead_km = float(sum(t["deadhead_km"] for t in trip_results))
    total_seat_km = float(sum(t["seat_km"] for t in trip_results))
    total_cost_vnd = float(sum(t["operating_cost_vnd"] for t in trip_results))
    served_pax = int(sum(t["served_seats"] for t in trip_results))
    rejected_pax = int(sum(t["rejected_seats"] for t in trip_results))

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

    on_time_3h_pct = float(100.0 * np.mean([t["on_time_3h"] for t in trip_results])) if trip_results else 0.0
    avg_cascade_delay_min = float(np.mean([t["cascade_delay_min"] for t in trip_results])) if trip_results else 0.0

    return {
        "scenario": scenario,
        "load_profile": load_profile,
        "seed": int(seed),
        "num_trips": len(trip_results),
        "served_pax": served_pax,
        "rejected_pax": rejected_pax,
        "total_cost_vnd": total_cost_vnd,
        "total_deadhead_km": total_deadhead_km,
        "total_seat_km": total_seat_km,
        "total_km_day": total_km_day,
        "cost_per_pax_vnd": float(total_cost_vnd / max(1, served_pax)),
        "deadhead_ratio_pct": float(100.0 * total_deadhead_km / max(1e-6, total_km_day)),
        "seat_km_load_factor_pct": float(100.0 * total_seat_km / max(1e-6, MAX_SEATS * total_km_day)),
        "avg_excess_ride_min": avg_excess_ride_min,
        "avg_detour_factor": avg_detour_factor,
        "p95_excess_ride_min": p95_excess_ride_min,
        "max_excess_ride_min": max_excess_ride_min,
        "on_time_3h_pct": on_time_3h_pct,
        "avg_cascade_delay_min": avg_cascade_delay_min,
        "demand_fulfillment_pct": float(100.0 * served_pax / max(1, served_pax + rejected_pax)),
    }


KPI_SPECS = [
    ("total_km_day", "Tổng quãng đường ngày", "km"),
    ("cost_per_pax_vnd", "Chi phí bình quân/hành khách", "đồng/khách"),
    ("deadhead_ratio_pct", "Tỷ lệ chạy rỗng (Deadhead)", "%"),
    ("seat_km_load_factor_pct", "Hệ số lấp đầy ghế-km", "%"),
    ("avg_excess_ride_min", "Thời gian đi vòng trung bình", "phút"),
    ("avg_detour_factor", "Hệ số đi vòng trung bình", "lần"),
    ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút"),
    ("max_excess_ride_min", "Thời gian đi vòng tối đa", "phút"),
    ("on_time_3h_pct", "Tỷ lệ đúng chu kỳ 3 giờ", "%"),
    ("avg_cascade_delay_min", "Độ trễ dây chuyền trung bình", "phút"),
    ("demand_fulfillment_pct", "Tỷ lệ đáp ứng nhu cầu", "%"),
]

SCENARIO_COLUMNS = {
    "S0": "S0 – AS-IS",
    "S1": "S1 – DARP ưu tiên chi phí",
    "S2": "S2 – DARP cân bằng chất lượng",
}


def _format_mean_std(series: pd.Series, col_key: str) -> str:
    """Format mean ± sample std (ddof=1) according to specification."""
    mean_val = float(series.mean())
    std_val = float(series.std(ddof=1)) if len(series) > 1 else 0.0
    if col_key == "cost_per_pax_vnd":
        return f"{mean_val:,.0f} ± {std_val:,.0f}"
    return f"{mean_val:.2f} ± {std_val:.2f}"


def build_table_7_1(daily_df: pd.DataFrame) -> pd.DataFrame:
    """Build summary Table 7.1 across 60 days × 3 scenarios (180 rows)."""
    rows = []
    for kpi_key, kpi_label, unit in KPI_SPECS:
        row: dict[str, str] = {"Chỉ số KPI": kpi_label, "Đơn vị": unit}
        means: dict[str, float] = {}
        for scen_code, col_name in SCENARIO_COLUMNS.items():
            sub = daily_df.loc[daily_df["scenario"] == scen_code, kpi_key]
            means[scen_code] = float(sub.mean()) if len(sub) > 0 else 0.0
            row[col_name] = _format_mean_std(sub, kpi_key) if len(sub) > 0 else "N/A"

        base_s0 = means.get("S0", 0.0)
        val_s2 = means.get("S2", 0.0)
        if abs(base_s0) < 1e-12:
            pct_str = "+0.00%" if abs(val_s2 - base_s0) < 1e-12 else "N/A"
        else:
            pct_change = ((val_s2 - base_s0) / abs(base_s0)) * 100.0
            pct_str = f"{pct_change:+.2f}%"
        row["Mức thay đổi S2 so với S0"] = pct_str
        rows.append(row)

    return pd.DataFrame(rows)


def build_breakdown_by_load(daily_df: pd.DataFrame) -> pd.DataFrame:
    """Build KPI comparison table separated by LOW, MEDIUM, HIGH load profiles."""
    parts = []
    for profile in LOAD_PROFILES.keys():
        sub_df = daily_df[daily_df["load_profile"] == profile]
        if sub_df.empty:
            continue
        tbl = build_table_7_1(sub_df)
        tbl.insert(0, "Mức tải", profile)
        parts.append(tbl)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def write_styled_excel(sheets: dict[str, pd.DataFrame], out_path: Path | str) -> Path:
    """Write multiple DataFrames to an .xlsx workbook formatted in Times New Roman."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with pd.ExcelWriter(target, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            safe_name = sheet_name[:31]
            df.to_excel(writer, sheet_name=safe_name, index=False)
            ws = writer.sheets[safe_name]

            header_font = Font(name="Times New Roman", size=11, bold=True, color="FFFFFF")
            body_font = Font(name="Times New Roman", size=11)
            header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
            thin_side = Side(style="thin", color="D9D9D9")
            border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

            for col_idx in range(1, ws.max_column + 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border

            for row_idx in range(2, ws.max_row + 1):
                for col_idx in range(1, ws.max_column + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.font = body_font
                    cell.border = border
                    cell.alignment = Alignment(vertical="center")

            for col_idx in range(1, ws.max_column + 1):
                col_letter = get_column_letter(col_idx)
                max_len = 0
                for row_idx in range(1, min(ws.max_row + 1, 200)):
                    val = ws.cell(row=row_idx, column=col_idx).value
                    if val is not None:
                        max_len = max(max_len, len(str(val)))
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 45)

            ws.freeze_panes = "A2"

    return target

