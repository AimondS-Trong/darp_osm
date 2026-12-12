from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests
from shapely.geometry import shape

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from as_is_solver import select_orders_fcfs
from config import DEPOT_HN, DEPOT_TB, GENERATED_DIR, GEO_DIR, MAX_SEATS, RESULTS_DIR
from metrics import write_styled_excel
from osrm_client import OSRMClient, get_default_client
from simulate_day import simulate_single_day
from validator import assert_valid_trip


def _min_to_hhmm(t_min: float) -> str:
    total_m = int(round(t_min))
    hh = (total_m // 60) % 24
    mm = total_m % 60
    return f"{hh:02d}:{mm:02d}"


def _fetch_osrm_route_coords(base_url: str, pts: list[tuple[float, float]]) -> list[list[float]]:
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in pts)
    url = f"{base_url.rstrip('/')}/route/v1/driving/{coord_str}"
    resp = requests.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RuntimeError(f"OSRM /route failed: {payload}")
    return payload["routes"][0]["geometry"]["coordinates"]


def _build_stop_rows(
    trip_label: str,
    scenario: str,
    trip_res: dict,
    accepted_orders: list[dict],
) -> list[dict]:
    start_loc = trip_res["start_loc"]
    rows = [
        {
            "trip_label": trip_label,
            "scenario": scenario,
            "step_order": 0,
            "stop_code": "START",
            "stop_type": "START",
            "request_id": "-",
            "seats": 0,
            "point_id": start_loc.get("point_id", "DEPOT"),
            "area": start_loc.get("area", start_loc.get("city", "")),
            "street": start_loc.get("street", ""),
            "lat": round(float(start_loc["lat"]), 6),
            "lon": round(float(start_loc["lon"]), 6),
            "leg_km": 0.0,
            "leg_min": 0.0,
            "arrival_min": round(float(trip_res["start_time_min"]), 2),
            "arrival_hhmm": _min_to_hhmm(float(trip_res["start_time_min"])),
            "onboard_after": 0,
        }
    ]
    for step_idx, ev in enumerate(trip_res["stop_events"], start=1):
        pos = int(ev["order_pos"])
        order = accepted_orders[pos]
        loc = order["pickup"] if ev["stop_type"] == "PICKUP" else order["dropoff"]
        code_prefix = "P" if ev["stop_type"] == "PICKUP" else "D"
        rows.append(
            {
                "trip_label": trip_label,
                "scenario": scenario,
                "step_order": step_idx,
                "stop_code": f"{code_prefix}{pos}",
                "stop_type": ev["stop_type"],
                "request_id": ev["request_id"],
                "seats": int(order["seats"]),
                "point_id": loc.get("point_id", ""),
                "area": loc.get("area", ""),
                "street": loc.get("street", ""),
                "lat": round(float(loc["lat"]), 6),
                "lon": round(float(loc["lon"]), 6),
                "leg_km": round(float(ev["leg_km"]), 3),
                "leg_min": round(float(ev["leg_min"]), 2),
                "arrival_min": round(float(ev["arrival_min"]), 2),
                "arrival_hhmm": _min_to_hhmm(float(ev["arrival_min"])),
                "onboard_after": int(ev["onboard_after"]),
            }
        )
    return rows


def _build_pax_rows(
    trip_label: str,
    scenario: str,
    trip_res: dict,
    accepted_orders: list[dict],
) -> list[dict]:
    order_map = {o["request_id"]: (idx, o) for idx, o in enumerate(accepted_orders)}
    rows = []
    for p in trip_res["passenger_results"]:
        pos, order = order_map[p["request_id"]]
        pk = order["pickup"]
        dp = order["dropoff"]
        rows.append(
            {
                "trip_label": trip_label,
                "scenario": scenario,
                "order_pos": pos,
                "request_id": p["request_id"],
                "seats": int(p["seats"]),
                "pickup_point": f"{pk.get('point_id', '')} ({pk.get('area', '')})",
                "pickup_lat": round(float(pk["lat"]), 6),
                "pickup_lon": round(float(pk["lon"]), 6),
                "dropoff_point": f"{dp.get('point_id', '')} ({dp.get('area', '')})",
                "dropoff_lat": round(float(dp["lat"]), 6),
                "dropoff_lon": round(float(dp["lon"]), 6),
                "pickup_min": round(float(p["estimated_pickup_min"]), 2),
                "pickup_hhmm": _min_to_hhmm(float(p["estimated_pickup_min"])),
                "dropoff_min": round(float(p["estimated_dropoff_min"]), 2),
                "dropoff_hhmm": _min_to_hhmm(float(p["estimated_dropoff_min"])),
                "direct_time_min": round(float(p["direct_time_min"]), 2),
                "ride_time_min": round(float(p["ride_time_min"]), 2),
                "excess_ride_min": round(float(p["excess_ride_min"]), 2),
                "detour_factor": round(float(p["detour_factor"]), 3),
            }
        )
    return rows


def _draw_poly(ax: plt.Axes, geom, facecolor: str, edgecolor: str, lw: float) -> None:
    for g in (geom.geoms if hasattr(geom, "geoms") else [geom]):
        x, y = g.exterior.xy
        ax.fill(x, y, facecolor=facecolor, edgecolor=edgecolor, linewidth=lw, zorder=1)


def _compute_non_overlapping_offsets(
    coords: list[tuple[float, float, str]],
    span_x: float,
    span_y: float,
) -> list[tuple[float, float]]:
    """Assign clean radial label offsets so nearby stops never collide visually."""
    candidates = [
        (0.030, 0.025),
        (-0.075, 0.025),
        (0.030, -0.045),
        (-0.075, -0.045),
        (0.045, 0.000),
        (-0.095, 0.000),
        (0.000, 0.045),
        (0.000, -0.055),
    ]
    placed: list[tuple[float, float]] = []
    offsets: list[tuple[float, float]] = []

    for lat, lon, _ in coords:
        best_dx, best_dy = candidates[0][0] * span_x, candidates[0][1] * span_y
        best_score = -1.0
        for cx, cy in candidates:
            dx = cx * span_x
            dy = cy * span_y
            tx = lon + dx
            ty = lat + dy
            min_dist = min(
                [
                    (((tx - px) / span_x) ** 2 + ((ty - py) / span_y) ** 2) ** 0.5
                    for px, py in placed
                ]
                + [(((tx - olon) / span_x) ** 2 + ((ty - olat) / span_y) ** 2) ** 0.5 for olat, olon, _ in coords]
            )
            if min_dist > best_score:
                best_score = min_dist
                best_dx, best_dy = dx, dy
        placed.append((lon + best_dx, lat + best_dy))
        offsets.append((best_dx, best_dy))
    return offsets


def _plot_city_panel(
    ax: plt.Axes,
    city: str,
    pts_seq: list[tuple[float, float, str]],
    route_coords: list[list[float]],
    tb_poly,
    hn_12: list,
    title: str,
    line_color: str,
    is_pickup_phase: bool,
    k: int,
) -> None:
    if city == "TB":
        _draw_poly(ax, tb_poly, "#EEF4FF", "#64748B", 1.2)
        xlim = (106.294, 106.402)
        ylim = (20.405, 20.506)
    else:
        for g in hn_12:
            _draw_poly(ax, g, "#EEF4FF", "#94A3B8", 0.8)
        xlim = (105.702, 105.948)
        ylim = (20.910, 21.112)

    rx = [c[0] for c in route_coords]
    ry = [c[1] for c in route_coords]
    ax.plot(rx, ry, color=line_color, linewidth=2.3, alpha=0.88, zorder=3)

    if is_pickup_phase:
        visible = [(idx, pts_seq[idx]) for idx in range(0, k + 1)]
    else:
        visible = [(idx, pts_seq[idx]) for idx in range(k + 1, len(pts_seq))]

    span_x = xlim[1] - xlim[0]
    span_y = ylim[1] - ylim[0]
    offsets = _compute_non_overlapping_offsets([p for _, p in visible], span_x, span_y)

    for (step_num, (lat, lon, label)), (dx, dy) in zip(visible, offsets):
        is_start = label == "START"
        marker = "s" if is_start else "o"
        msize = 120 if is_start else 235
        mcolor = "#0F172A" if is_start else line_color
        ax.scatter(
            [lon],
            [lat],
            s=msize,
            c=mcolor,
            marker=marker,
            edgecolors="white",
            linewidths=1.5,
            zorder=5,
        )
        if not is_start:
            ax.text(
                lon,
                lat,
                str(step_num),
                color="white",
                fontsize=8.5,
                fontweight="bold",
                ha="center",
                va="center",
                zorder=6,
            )

        tag = "Xuất phát" if is_start else f"{step_num}:{label}"
        ax.annotate(
            tag,
            xy=(lon, lat),
            xytext=(lon + dx, lat + dy),
            fontsize=8.2,
            fontweight="bold",
            color="#0F172A",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#CBD5E1", alpha=0.92),
            arrowprops=dict(arrowstyle="-", color="#64748B", lw=0.7, shrinkA=0, shrinkB=4),
            zorder=7,
        )

    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_title(title, fontsize=10.5, fontweight="bold", pad=8)
    ax.set_xlabel("Kinh độ (lon)", fontsize=9)
    ax.set_ylabel("Vĩ độ (lat)", fontsize=9)
    ax.grid(True, linestyle="--", alpha=0.35)


def _render_trip_slide_figure(
    trip_label: str,
    direction: str,
    res_s0: dict,
    res_s2: dict,
    accepted_orders: list[dict],
    osrm: OSRMClient,
    tb_poly,
    hn_12: list,
    out_path: Path,
) -> None:
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    k = len(accepted_orders)

    def _seq_pts(res: dict) -> list[tuple[float, float, str]]:
        sl = res["start_loc"]
        pts = [(float(sl["lat"]), float(sl["lon"]), "START")]
        for st, pos in res["stop_sequence"]:
            o = accepted_orders[pos]
            loc = o["pickup"] if st == "PICKUP" else o["dropoff"]
            lbl = f"{'P' if st == 'PICKUP' else 'D'}{pos}"
            pts.append((float(loc["lat"]), float(loc["lon"]), lbl))
        return pts

    pts_s0 = _seq_pts(res_s0)
    pts_s2 = _seq_pts(res_s2)
    route_s0 = _fetch_osrm_route_coords(osrm.base_url, [(p[0], p[1]) for p in pts_s0])
    route_s2 = _fetch_osrm_route_coords(osrm.base_url, [(p[0], p[1]) for p in pts_s2])

    origin_city = "TB" if direction == "TB_TO_HN" else "HN"
    dest_city = "HN" if direction == "TB_TO_HN" else "TB"
    origin_name = "TP Thái Bình" if origin_city == "TB" else "Nội thành Hà Nội"
    dest_name = "Nội thành Hà Nội" if dest_city == "HN" else "TP Thái Bình"

    seq0_str = " → ".join(f"{'P' if s == 'PICKUP' else 'D'}{p}" for s, p in res_s0["stop_sequence"])
    seq2_str = " → ".join(f"{'P' if s == 'PICKUP' else 'D'}{p}" for s, p in res_s2["stop_sequence"])

    fig, axes = plt.subplots(2, 2, figsize=(15, 11.4), dpi=200)
    _plot_city_panel(
        axes[0, 0],
        origin_city,
        pts_s0,
        route_s0,
        tb_poly,
        hn_12,
        f"S0 (AS-IS): Pha đón tại {origin_name}\n(START → {seq0_str.split(' → D')[0]})",
        "#DC2626",
        True,
        k,
    )
    _plot_city_panel(
        axes[0, 1],
        origin_city,
        pts_s2,
        route_s2,
        tb_poly,
        hn_12,
        f"S2 (OR-Tools DARP): Pha đón tại {origin_name}\n(START → {seq2_str.split(' → D')[0]})",
        "#059669",
        True,
        k,
    )
    _plot_city_panel(
        axes[1, 0],
        dest_city,
        pts_s0,
        route_s0,
        tb_poly,
        hn_12,
        (
            f"S0 (AS-IS): Pha trả tại {dest_name} "
            f"(TB: {res_s0['trip_avg_excess_min']:.1f}p | P95: {res_s0['trip_p95_excess_min']:.1f}p | Max: {res_s0['trip_max_excess_min']:.1f}p)\n"
            f"Tổng: {res_s0['total_km']:.2f} km | {res_s0['duration_min']:.1f} phút | {res_s0['operating_cost_vnd']:,.0f} đ"
        ),
        "#DC2626",
        False,
        k,
    )
    _plot_city_panel(
        axes[1, 1],
        dest_city,
        pts_s2,
        route_s2,
        tb_poly,
        hn_12,
        (
            f"S2 (OR-Tools DARP): Pha trả tại {dest_name} "
            f"(TB: {res_s2['trip_avg_excess_min']:.1f}p | P95: {res_s2['trip_p95_excess_min']:.1f}p | Max: {res_s2['trip_max_excess_min']:.1f}p)\n"
            f"Tổng: {res_s2['total_km']:.2f} km | {res_s2['duration_min']:.1f} phút | {res_s2['operating_cost_vnd']:,.0f} đ"
        ),
        "#059669",
        False,
        k,
    )

    dkm = res_s2["total_km"] - res_s0["total_km"]
    ddur = res_s2["duration_min"] - res_s0["duration_min"]
    dcost = res_s2["operating_cost_vnd"] - res_s0["operating_cost_vnd"]
    dp95 = res_s2["trip_p95_excess_min"] - res_s0["trip_p95_excess_min"]
    fig.suptitle(
        f"{trip_label} ({res_s0['car_id']}, {k} đơn / {res_s0['served_seats']} khách)\n"
        f"S2 vs S0: {dkm:+.2f} km | {ddur:+.1f} phút chạy | {dcost:+,.0f} đ | {dp95:+.1f} phút đi vòng P95",
        fontsize=12.5,
        fontweight="bold",
        y=0.985,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.94])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def export_chained_case_study(
    profile: str = "HIGH",
    seed: int = 2034,
    car_id: str = "XE_HN_1",
    slot1: tuple[int, str] = (7, "TB_TO_HN"),
    slot2: tuple[int, str] = (10, "HN_TO_TB"),
) -> dict:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    client = get_default_client()
    pool = json.loads((GENERATED_DIR / "point_pool.json").read_text(encoding="utf-8"))
    client.prewarm_points([DEPOT_TB, DEPOT_HN] + pool["TB"] + pool["HN"])

    day_data = json.loads((GENERATED_DIR / f"day_{profile}_seed_{seed}.json").read_text(encoding="utf-8"))
    tb_poly = shape(json.loads((GEO_DIR / "tp_thai_binh.geojson").read_text(encoding="utf-8"))["features"][0]["geometry"])
    hn_12 = [
        shape(f["geometry"])
        for f in json.loads((GEO_DIR / "noi_thanh_ha_noi_12_quan.geojson").read_text(encoding="utf-8"))["features"]
    ]

    orders_by_slot: dict[tuple[int, str], list[dict]] = {}
    for o in day_data["orders"]:
        orders_by_slot.setdefault((int(o["slot_hour"]), str(o["direction"])), []).append(o)

    acc1, _ = select_orders_fcfs(orders_by_slot[slot1], MAX_SEATS, slot1[0])
    acc2, _ = select_orders_fcfs(orders_by_slot[slot2], MAX_SEATS, slot2[0])

    trips_by_scen: dict[str, dict[tuple[int, str], dict]] = {}
    day_summaries: dict[str, dict] = {}
    for scen in ("S0", "S1", "S2"):
        day_sum, trip_list = simulate_single_day(day_data, scen, osrm=client)
        day_summaries[scen] = day_sum
        trips_by_scen[scen] = {}
        for t in trip_list:
            key = (int(t["slot_hour"]), str(t["direction"]))
            if key in (slot1, slot2):
                if t["car_id"] != car_id:
                    raise RuntimeError(f"Expected {car_id} for {scen} {key}, got {t['car_id']}")
                assert_valid_trip(acc1 if key == slot1 else acc2, t, prev_ready_min=t["prev_ready_min"])
                trips_by_scen[scen][key] = t

    # Verify consistency against ket_qua_chi_tiet_60_ngay.csv if present
    csv_60 = RESULTS_DIR / "ket_qua_chi_tiet_60_ngay.csv"
    if csv_60.exists():
        df60 = pd.read_csv(csv_60)
        for scen in ("S0", "S1", "S2"):
            row = df60[(df60["load_profile"] == profile) & (df60["seed"] == seed) & (df60["scenario"] == scen)]
            if not row.empty:
                assert int(row.iloc[0]["served_pax"]) == int(day_summaries[scen]["served_pax"])
                assert abs(float(row.iloc[0]["total_km_day"]) - day_summaries[scen]["total_km_day"]) < 5.0

    summary_rows = []
    stop_rows = []
    pax_rows = []
    labels = {
        slot1: f"Chuyến 1 ({slot1[0]:02d}:00 {slot1[1]})",
        slot2: f"Chuyến 2 ({slot2[0]:02d}:00 {slot2[1]})",
    }
    acc_map = {slot1: acc1, slot2: acc2}

    for slot_key in (slot1, slot2):
        lbl = labels[slot_key]
        for scen in ("S0", "S1", "S2"):
            t = trips_by_scen[scen][slot_key]
            summary_rows.append(
                {
                    "Chuyến": lbl,
                    "Kịch bản": scen,
                    "Xe": t["car_id"],
                    "Đơn / Khách": f"{t['served_orders']} / {t['served_seats']}",
                    "Trễ dây chuyền (phút)": round(t["cascade_delay_min"], 2),
                    "Bắt đầu (HH:MM)": _min_to_hhmm(t["start_time_min"]),
                    "Kết thúc (HH:MM)": _min_to_hhmm(t["end_time_min"]),
                    "Thời gian chạy (phút)": round(t["duration_min"], 2),
                    "Tổng km": round(t["total_km"], 3),
                    "Km rỗng": round(t["deadhead_km"], 3),
                    "Chi phí (đồng)": round(t["operating_cost_vnd"], 0),
                    "Đi vòng TB (phút)": round(t["trip_avg_excess_min"], 2),
                    "Đi vòng P95 (phút)": round(t["trip_p95_excess_min"], 2),
                    "Đi vòng Max (phút)": round(t["trip_max_excess_min"], 2),
                    "Thứ tự dừng": " -> ".join(f"{'P' if s == 'PICKUP' else 'D'}{p}" for s, p in t["stop_sequence"]),
                }
            )
            stop_rows.extend(_build_stop_rows(lbl, scen, t, acc_map[slot_key]))
            pax_rows.extend(_build_pax_rows(lbl, scen, t, acc_map[slot_key]))

    for scen in ("S0", "S1", "S2"):
        t1 = trips_by_scen[scen][slot1]
        t2 = trips_by_scen[scen][slot2]
        summary_rows.append(
            {
                "Chuyến": "Tổng cộng 2 chiều (Chuyến 1 + Chuyến 2)",
                "Kịch bản": scen,
                "Xe": car_id,
                "Đơn / Khách": f"{t1['served_orders'] + t2['served_orders']} / {t1['served_seats'] + t2['served_seats']}",
                "Trễ dây chuyền (phút)": round(t1["cascade_delay_min"] + t2["cascade_delay_min"], 2),
                "Bắt đầu (HH:MM)": _min_to_hhmm(t1["start_time_min"]),
                "Kết thúc (HH:MM)": _min_to_hhmm(t2["end_time_min"]),
                "Thời gian chạy (phút)": round(t1["duration_min"] + t2["duration_min"], 2),
                "Tổng km": round(t1["total_km"] + t2["total_km"], 3),
                "Km rỗng": round(t1["deadhead_km"] + t2["deadhead_km"], 3),
                "Chi phí (đồng)": round(t1["operating_cost_vnd"] + t2["operating_cost_vnd"], 0),
                "Đi vòng TB (phút)": round((t1["trip_avg_excess_min"] + t2["trip_avg_excess_min"]) / 2.0, 2),
                "Đi vòng P95 (phút)": round(max(t1["trip_p95_excess_min"], t2["trip_p95_excess_min"]), 2),
                "Đi vòng Max (phút)": round(max(t1["trip_max_excess_min"], t2["trip_max_excess_min"]), 2),
                "Thứ tự dừng": "Khép kín 2 chiều",
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    stops_df = pd.DataFrame(stop_rows)
    pax_df = pd.DataFrame(pax_rows)

    # Side-by-side passenger comparison (S0 vs S1 vs S2)
    sbs_rows = []
    for slot_key in (slot1, slot2):
        lbl = labels[slot_key]
        sub_p = pax_df[pax_df["trip_label"] == lbl]
        by_scen_req = {
            sc: sub_p[sub_p["scenario"] == sc].set_index("request_id") for sc in ("S0", "S1", "S2")
        }
        for order in acc_map[slot_key]:
            rid = order["request_id"]
            r0 = by_scen_req["S0"].loc[rid]
            r1 = by_scen_req["S1"].loc[rid]
            r2 = by_scen_req["S2"].loc[rid]
            sbs_rows.append(
                {
                    "Chuyến": lbl,
                    "Mã đơn": rid,
                    "Ghế": int(r0["seats"]),
                    "Điểm đón": r0["pickup_point"],
                    "Tọa độ đón": f"{r0['pickup_lat']:.6f}, {r0['pickup_lon']:.6f}",
                    "Điểm trả": r0["dropoff_point"],
                    "Tọa độ trả": f"{r0['dropoff_lat']:.6f}, {r0['dropoff_lon']:.6f}",
                    "Direct (phút)": r0["direct_time_min"],
                    "S0 Lên→Xuống": f"{r0['pickup_hhmm']} ({r0['pickup_min']:.1f}) → {r0['dropoff_hhmm']} ({r0['dropoff_min']:.1f})",
                    "S0 Ngồi / Đi vòng": f"{r0['ride_time_min']:.1f}p (+{r0['excess_ride_min']:.1f}p)",
                    "S1 Lên→Xuống": f"{r1['pickup_hhmm']} ({r1['pickup_min']:.1f}) → {r1['dropoff_hhmm']} ({r1['dropoff_min']:.1f})",
                    "S1 Ngồi / Đi vòng": f"{r1['ride_time_min']:.1f}p (+{r1['excess_ride_min']:.1f}p)",
                    "S2 Lên→Xuống": f"{r2['pickup_hhmm']} ({r2['pickup_min']:.1f}) → {r2['dropoff_hhmm']} ({r2['dropoff_min']:.1f})",
                    "S2 Ngồi / Đi vòng": f"{r2['ride_time_min']:.1f}p (+{r2['excess_ride_min']:.1f}p)",
                    "Chênh đi vòng S2-S0 (phút)": round(float(r2["excess_ride_min"] - r0["excess_ride_min"]), 2),
                }
            )
    sbs_df = pd.DataFrame(sbs_rows)

    excel_path = RESULTS_DIR / "case_study_chuyen_dien_hinh.xlsx"
    write_styled_excel(
        {
            "Tong_Quan_2_Chuyen": summary_df,
            "So_Sanh_Khach_S0_S1_S2": sbs_df,
            "Lo_Trinh_Toa_Do": stops_df,
            "Chi_Tiet_Khach_Tung_KB": pax_df,
        },
        excel_path,
    )

    png1 = RESULTS_DIR / "slide_chuyen_1_S0_vs_S2.png"
    png2 = RESULTS_DIR / "slide_chuyen_2_S0_vs_S2.png"
    _render_trip_slide_figure(
        f"Chuyến 1: {slot1[0]:02d}:00 TB → HN ({profile}, seed={seed})",
        slot1[1],
        trips_by_scen["S0"][slot1],
        trips_by_scen["S2"][slot1],
        acc1,
        client,
        tb_poly,
        hn_12,
        png1,
    )
    _render_trip_slide_figure(
        f"Chuyến 2: {slot2[0]:02d}:00 HN → TB ({profile}, seed={seed})",
        slot2[1],
        trips_by_scen["S0"][slot2],
        trips_by_scen["S2"][slot2],
        acc2,
        client,
        tb_poly,
        hn_12,
        png2,
    )

    md_path = RESULTS_DIR / "SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md"
    _write_slide_markdown(md_path, profile, seed, car_id, summary_df, stops_df, sbs_df)

    return {
        "excel": str(excel_path),
        "markdown": str(md_path),
        "png1": str(png1),
        "png2": str(png2),
    }


def _df_to_markdown(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    body = []
    for _, row in df.iterrows():
        vals = [str(row[c]).replace("|", "\\|") for c in df.columns]
        body.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *body])


def _write_slide_markdown(
    md_path: Path,
    profile: str,
    seed: int,
    car_id: str,
    summary_df: pd.DataFrame,
    stops_df: pd.DataFrame,
    sbs_df: pd.DataFrame,
) -> None:
    trip_labels = [lbl for lbl in summary_df["Chuyến"].unique() if "Tổng cộng" not in lbl]
    t1_lbl, t2_lbl = trip_labels[0], trip_labels[1]
    tot_lbl = [lbl for lbl in summary_df["Chuyến"].unique() if "Tổng cộng" in lbl][0]

    def _row(chuyen: str, scen: str) -> pd.Series:
        return summary_df[(summary_df["Chuyến"] == chuyen) & (summary_df["Kịch bản"] == scen)].iloc[0]

    r1_s0, r1_s1, r1_s2 = _row(t1_lbl, "S0"), _row(t1_lbl, "S1"), _row(t1_lbl, "S2")
    r2_s0, r2_s1, r2_s2 = _row(t2_lbl, "S0"), _row(t2_lbl, "S1"), _row(t2_lbl, "S2")
    rt_s0, rt_s1, rt_s2 = _row(tot_lbl, "S0"), _row(tot_lbl, "S1"), _row(tot_lbl, "S2")

    lines = [
        f"# DỮ LIỆU SLIDE: CẶP CHUYẾN ĐIỂN HÌNH 2 CHIỀU ({profile}, seed={seed}, Xe {car_id})",
        "",
        f"Tài liệu trích xuất trực tiếp từ dữ liệu chạy thực tế trên bản đồ đường ô tô OSRM (`{profile}, seed={seed}`), "
        f"theo dõi liên hoàn **cùng một xe `{car_id}`** thực hiện **{t1_lbl} ({r1_s0['Đơn / Khách']} đơn/khách)** "
        f"và **{t2_lbl} ngay sau đó ({r2_s0['Đơn / Khách']} đơn/khách)** — tổng cả chu kỳ `{rt_s0['Đơn / Khách']}` đơn/khách.",
        "",
        "---",
        "",
        "## 1. Bảng tổng hợp so sánh kết quả 3 phương pháp (Chuyến 1, Chuyến 2 & Tổng 2 chiều)",
        "",
        _df_to_markdown(summary_df),
        "",
        "---",
        "",
        "## 2. Lộ trình chi tiết dạng Thứ tự & Tọa độ `(lat, lon)` để đưa lên Slide",
        "",
    ]

    for trip_label in summary_df["Chuyến"].unique():
        if "Tổng cộng" in trip_label:
            continue
        lines.append(f"### {trip_label}")
        lines.append("")
        for scen in ("S0", "S1", "S2"):
            sub_s = stops_df[(stops_df["trip_label"] == trip_label) & (stops_df["scenario"] == scen)]
            seq_txt = " → ".join(sub_s["stop_code"].tolist())
            lines.append(f"#### Kịch bản `{scen}`: `{seq_txt}`")
            lines.append("")
            disp = sub_s[
                [
                    "step_order",
                    "stop_code",
                    "stop_type",
                    "request_id",
                    "seats",
                    "point_id",
                    "area",
                    "lat",
                    "lon",
                    "leg_km",
                    "leg_min",
                    "arrival_hhmm",
                    "arrival_min",
                    "onboard_after",
                ]
            ]
            lines.append(_df_to_markdown(disp))
            lines.append("")

    t1_dkm = r1_s2["Tổng km"] - r1_s0["Tổng km"]
    t1_dcost = r1_s2["Chi phí (đồng)"] - r1_s0["Chi phí (đồng)"]
    t1_dp95 = r1_s2["Đi vòng P95 (phút)"] - r1_s0["Đi vòng P95 (phút)"]
    t1_dmax_s0 = r1_s2["Đi vòng Max (phút)"] - r1_s0["Đi vòng Max (phút)"]
    t1_dmax_s1 = r1_s2["Đi vòng Max (phút)"] - r1_s1["Đi vòng Max (phút)"]
    t1_early = r1_s0["Thời gian chạy (phút)"] - r1_s2["Thời gian chạy (phút)"]

    t2_dkm = r2_s2["Tổng km"] - r2_s0["Tổng km"]
    t2_dcost = r2_s2["Chi phí (đồng)"] - r2_s0["Chi phí (đồng)"]
    t2_dp95 = r2_s2["Đi vòng P95 (phút)"] - r2_s0["Đi vòng P95 (phút)"]

    tot_dkm = rt_s2["Tổng km"] - rt_s0["Tổng km"]
    tot_ddur = rt_s2["Thời gian chạy (phút)"] - rt_s0["Thời gian chạy (phút)"]
    tot_dcost = rt_s2["Chi phí (đồng)"] - rt_s0["Chi phí (đồng)"]

    lines.extend(
        [
            "---",
            "",
            "## 3. Thời gian lên xe – xuống xe & đi vòng của từng hành khách (`S0` vs `S1` vs `S2`)",
            "",
            _df_to_markdown(sbs_df),
            "",
            "---",
            "",
            "## 4. Điểm nhấn thuyết trình cho Slide (Takeaways)",
            "",
            f"- **{t1_lbl} ({r1_s0['Đơn / Khách']} đơn/khách):** Xuất phát cùng giờ `{r1_s0['Bắt đầu (HH:MM)']}` từ cùng điểm. "
            f"`S0` (Nearest Neighbor) chỉ giảm khoảng cách bước kế tiếp nên đi `{r1_s0['Tổng km']:.2f} km` (`{r1_s0['Chi phí (đồng)']:,.0f} đ`), "
            f"đẩy hành khách chịu đi vòng P95 `{r1_s0['Đi vòng P95 (phút)']:.2f} phút`. "
            f"`S1` (OR-Tools chi phí) cắt xuống `{r1_s1['Tổng km']:.2f} km` nhưng lại đẩy một khách lên đỉnh đi vòng `{r1_s1['Đi vòng Max (phút)']:.2f} phút` (tệ hơn `S0`). "
            f"**`S2` (OR-Tools cân bằng) cắt `{t1_dkm:+.2f} km` (`{t1_dcost:+,.0f} đ` so với `S0`), "
            f"vừa hạ đi vòng P95 xuống `{r1_s2['Đi vòng P95 (phút)']:.2f} phút` (`{t1_dp95:+.2f} phút`) "
            f"và Max xuống `{r1_s2['Đi vòng Max (phút)']:.2f} phút` (`{t1_dmax_s0:+.2f} phút` so với `S0`, `{t1_dmax_s1:+.2f} phút` so với `S1`).**",
            f"- **Hiệu ứng dây chuyền sang {t2_lbl} ({r2_s0['Đơn / Khách']} đơn/khách):** Vì Chuyến 1 về sớm hơn `{t1_early:.1f} phút`, "
            f"trễ đầu chuyến chiều về giảm từ `{r2_s0['Trễ dây chuyền (phút)']:.1f} phút` (`S0`) xuống còn `{r2_s2['Trễ dây chuyền (phút)']:.1f} phút` (`S2`). "
            f"Ở chiều về, **`S2` tiếp tục cắt `{t2_dkm:+.2f} km` (`{t2_dcost:+,.0f} đ`), về đích sớm hơn `{-tot_ddur:.1f} phút` "
            f"(`{r2_s2['Kết thúc (HH:MM)']}` thay vì `{r2_s0['Kết thúc (HH:MM)']}`), "
            f"và giảm P95 đi vòng chiều về từ `{r2_s0['Đi vòng P95 (phút)']:.2f} phút` xuống `{r2_s2['Đi vòng P95 (phút)']:.2f} phút` (`{t2_dp95:+.2f} phút`).**",
            f"- **Tổng hiệu quả 2 chiều trên cùng 1 xe `{car_id}` ({rt_s0['Đơn / Khách']} đơn/khách):** "
            f"So với `S0`, **`S2` đạt `{tot_dkm:+.2f} km`**, **`{tot_ddur:+.1f} phút` chạy**, **`{tot_dcost:+,.0f} đồng`** chi phí vận hành "
            f"và cắt trần đi vòng cực đại trên toàn chu kỳ khép kín từ `{rt_s0['Đi vòng Max (phút)']:.2f} phút` (`S0`) / `{rt_s1['Đi vòng Max (phút)']:.2f} phút` (`S1`) "
            f"xuống còn **`{rt_s2['Đi vòng Max (phút)']:.2f} phút`** (`S2`).",
            "",
            "### Ảnh bản đồ đối chiếu trực quan kèm theo:",
            "- `data/results/slide_chuyen_1_S0_vs_S2.png`",
            "- `data/results/slide_chuyen_2_S0_vs_S2.png`",
            "- `data/results/case_study_chuyen_dien_hinh.xlsx`",
        ]
    )
    md_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export 2-direction chained DARP case study for slides.")
    parser.add_argument("--profile", default="HIGH")
    parser.add_argument("--seed", type=int, default=2034)
    parser.add_argument("--car-id", default="XE_HN_1")
    args = parser.parse_args()
    out = export_chained_case_study(profile=args.profile, seed=args.seed, car_id=args.car_id)
    print("Exported:", out)


if __name__ == "__main__":
    main()
