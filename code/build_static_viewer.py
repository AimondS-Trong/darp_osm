from __future__ import annotations

import csv
import json
import math
import statistics
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
GEO_DIR = DATA_DIR / "geo"
GENERATED_DIR = DATA_DIR / "generated"
RESULTS_DIR = DATA_DIR / "results"
WEB_DIR = PROJECT_ROOT / "web"

DEPOT_TB = {"point_id": "DEPOT_TB", "area": "Bãi xe TP Thái Bình", "street": "TP Thái Bình", "lat": 20.446300, "lon": 106.336600}
DEPOT_HN = {"point_id": "DEPOT_HN", "area": "Bãi xe Nội thành Hà Nội", "street": "Nội thành Hà Nội", "lat": 20.980500, "lon": 105.841500}

SCENARIOS = [
    {
        "id": "S0",
        "name": "S0 – AS-IS",
        "subtitle": "FCFS + Nearest Neighbor 2 pha",
    },
    {
        "id": "S1",
        "name": "S1 – DARP ưu tiên chi phí",
        "subtitle": "OR-Tools tối thiểu hóa chi phí",
    },
    {
        "id": "S2",
        "name": "S2 – DARP cân bằng chất lượng",
        "subtitle": "OR-Tools + trần đi vòng & phạt trễ",
    },
]

KPI_SPECS = [
    ("total_km_day", "Tổng quãng đường ngày", "km", 2, "lower"),
    ("cost_per_pax_vnd", "Chi phí bình quân/hành khách", "đồng/khách", 0, "lower"),
    ("deadhead_ratio_pct", "Tỷ lệ chạy rỗng (Deadhead)", "%", 2, "lower"),
    ("seat_km_load_factor_pct", "Hệ số lấp đầy ghế-km", "%", 2, "neutral"),
    ("avg_excess_ride_min", "Thời gian đi vòng trung bình", "phút", 2, "lower"),
    ("avg_detour_factor", "Hệ số đi vòng trung bình", "lần", 2, "lower"),
    ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút", 2, "lower"),
    ("max_excess_ride_min", "Thời gian đi vòng tối đa", "phút", 2, "lower"),
    ("on_time_3h_pct", "Tỷ lệ đúng chu kỳ 3 giờ", "%", 2, "higher"),
    ("avg_cascade_delay_min", "Độ trễ dây chuyền trung bình", "phút", 2, "lower"),
    ("demand_fulfillment_pct", "Tỷ lệ đáp ứng nhu cầu", "%", 2, "neutral"),
]


def _decimate_ring(ring: list[list[float]], max_pts: int = 55) -> list[list[float]]:
    if len(ring) <= max_pts:
        return [[round(c[0], 4), round(c[1], 4)] for c in ring]
    step = max(1, math.ceil(len(ring) / max_pts))
    sampled = [ring[i] for i in range(0, len(ring), step)]
    if sampled[-1] != ring[-1]:
        sampled.append(ring[-1])
    return [[round(c[0], 4), round(c[1], 4)] for c in sampled]


def _extract_polygon_rings(geometry: dict, max_pts: int = 55) -> list[list[list[float]]]:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates", [])
    rings: list[list[list[float]]] = []
    if gtype == "Polygon" and coords:
        rings.append(_decimate_ring(coords[0], max_pts=max_pts))
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly:
                rings.append(_decimate_ring(poly[0], max_pts=max_pts))
    return rings


def load_geo_polygons() -> dict:
    tb_raw = json.loads((GEO_DIR / "tp_thai_binh.geojson").read_text(encoding="utf-8"))
    hn_raw = json.loads((GEO_DIR / "noi_thanh_ha_noi_12_quan.geojson").read_text(encoding="utf-8"))

    tb_polys = []
    for feat in tb_raw.get("features", []):
        tb_polys.append(
            {
                "name": feat.get("properties", {}).get("name", "TP Thái Bình"),
                "rings": _extract_polygon_rings(feat["geometry"], max_pts=70),
            }
        )

    hn_polys = []
    for feat in hn_raw.get("features", []):
        hn_polys.append(
            {
                "name": feat.get("properties", {}).get("name", "Quận Hà Nội"),
                "rings": _extract_polygon_rings(feat["geometry"], max_pts=45),
            }
        )

    return {"TB": tb_polys, "HN": hn_polys}


def load_benchmark_stats() -> dict:
    rows = list(csv.DictReader(open(RESULTS_DIR / "ket_qua_chi_tiet_60_ngay.csv", encoding="utf-8-sig")))
    profiles = ["ALL", "LOW", "MEDIUM", "HIGH"]
    out: dict[str, dict] = {}

    for prof in profiles:
        subset = rows if prof == "ALL" else [r for r in rows if r["load_profile"] == prof]
        by_scen: dict[str, list[dict]] = {"S0": [], "S1": [], "S2": []}
        for r in subset:
            by_scen[r["scenario"]].append(r)

        kpi_rows = []
        for key, label, unit, decimals, better in KPI_SPECS:
            entry = {
                "key": key,
                "label": label,
                "unit": unit,
                "decimals": decimals,
                "better": better,
                "values": {},
            }
            means = {}
            for sc in ("S0", "S1", "S2"):
                vals = [float(r[key]) for r in by_scen[sc]]
                m = statistics.mean(vals)
                sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
                means[sc] = m
                if decimals == 0:
                    fmt = f"{m:,.0f} ± {sd:,.0f}"
                else:
                    fmt = f"{m:.{decimals}f} ± {sd:.{decimals}f}"
                entry["values"][sc] = {"mean": round(m, 4), "std": round(sd, 4), "text": fmt}

            m0 = means["S0"]
            m2 = means["S2"]
            pct_s2_s0 = 0.0 if abs(m0) < 1e-12 else ((m2 - m0) / abs(m0)) * 100.0
            entry["delta_s2_s0"] = f"{pct_s2_s0:+.2f}%"
            entry["delta_s2_s0_num"] = round(pct_s2_s0, 2)
            kpi_rows.append(entry)

        out[prof] = {
            "days": len(by_scen["S0"]),
            "kpis": kpi_rows,
        }
    return out


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def load_sample_day_scenarios() -> dict:
    day_data = json.loads((GENERATED_DIR / "day_MEDIUM_seed_2026.json").read_text(encoding="utf-8"))
    order_map = {o["request_id"]: o for o in day_data["orders"]}

    trip_rows = list(csv.DictReader(open(RESULTS_DIR / "nhat_ky_32_luot_mau.csv", encoding="utf-8-sig")))
    pax_rows = list(csv.DictReader(open(RESULTS_DIR / "kpi_hanh_khach_mau.csv", encoding="utf-8-sig")))
    day_60_rows = list(csv.DictReader(open(RESULTS_DIR / "ket_qua_chi_tiet_60_ngay.csv", encoding="utf-8-sig")))
    sample_day_60 = {
        r["scenario"]: r
        for r in day_60_rows
        if r["load_profile"] == "MEDIUM" and int(r["seed"]) == 2026
    }

    pax_by_trip: dict[tuple[str, int, str], list[dict]] = {}
    for p in pax_rows:
        key = (p["scenario"], int(p["slot_hour"]), p["direction"])
        pax_by_trip.setdefault(key, []).append(p)

    trips_by_scen: dict[str, list[dict]] = {"S0": [], "S1": [], "S2": []}
    for t in trip_rows:
        trips_by_scen[t["scenario"]].append(t)

    scenarios_out: dict[str, dict] = {}
    for sc_meta in SCENARIOS:
        sc = sc_meta["id"]
        car_locs = {
            "XE_TB_1": dict(DEPOT_TB),
            "XE_TB_2": dict(DEPOT_TB),
            "XE_TB_3": dict(DEPOT_TB),
            "XE_HN_1": dict(DEPOT_HN),
            "XE_HN_2": dict(DEPOT_HN),
            "XE_HN_3": dict(DEPOT_HN),
        }

        reconstructed_trips: list[dict] = []
        all_passengers_flat: list[dict] = []

        sorted_trips = sorted(
            trips_by_scen[sc],
            key=lambda r: (int(r["slot_hour"]), 0 if r["direction"] == "TB_TO_HN" else 1),
        )

        for idx, t in enumerate(sorted_trips):
            slot_hour = int(t["slot_hour"])
            direction = t["direction"]
            car_id = t["car_id"]
            repositioned = t["repositioned"].strip().lower() == "true"
            start_loc = dict(car_locs[car_id])

            plist = pax_by_trip.get((sc, slot_hour, direction), [])
            seq_tokens = [tok.strip() for tok in t["stop_sequence"].split("->") if tok.strip()]

            trip_pax: list[dict] = []
            for p_idx, p in enumerate(plist):
                src = order_map[p["request_id"]]
                pax_obj = {
                    "order_pos": p_idx,
                    "request_id": p["request_id"],
                    "slot_hour": slot_hour,
                    "direction": direction,
                    "car_id": car_id,
                    "seats": int(p["seats"]),
                    "booking_time_min": int(src["booking_time_min"]),
                    "pickup_id": src["pickup"]["point_id"],
                    "pickup_area": src["pickup"]["area"],
                    "pickup_street": src["pickup"].get("street", ""),
                    "pickup_lat": round(float(src["pickup"]["lat"]), 6),
                    "pickup_lon": round(float(src["pickup"]["lon"]), 6),
                    "dropoff_id": src["dropoff"]["point_id"],
                    "dropoff_area": src["dropoff"]["area"],
                    "dropoff_street": src["dropoff"].get("street", ""),
                    "dropoff_lat": round(float(src["dropoff"]["lat"]), 6),
                    "dropoff_lon": round(float(src["dropoff"]["lon"]), 6),
                    "estimated_pickup_min": round(float(p["estimated_pickup_min"]), 2),
                    "estimated_dropoff_min": round(float(p["estimated_dropoff_min"]), 2),
                    "direct_km": round(float(src["direct_km"]), 2),
                    "direct_time_min": round(float(p["direct_time_min"]), 2),
                    "ride_time_min": round(float(p["ride_time_min"]), 2),
                    "excess_ride_min": round(float(p["excess_ride_min"]), 2),
                    "detour_factor": round(float(p["detour_factor"]), 3),
                }
                trip_pax.append(pax_obj)
                all_passengers_flat.append(pax_obj)

            stops: list[dict] = [
                {
                    "step": 0,
                    "code": "START",
                    "type": "START",
                    "request_id": "-",
                    "seats": 0,
                    "point_id": start_loc.get("point_id", "DEPOT"),
                    "area": start_loc.get("area", ""),
                    "street": start_loc.get("street", ""),
                    "lat": round(float(start_loc["lat"]), 6),
                    "lon": round(float(start_loc["lon"]), 6),
                    "arrival_min": round(float(t["start_time_min"]), 2),
                    "onboard_after": 0,
                    "city": "TB" if start_loc["lat"] < 20.7 else "HN",
                }
            ]

            onboard = 0
            for step_num, tok in enumerate(seq_tokens, start=1):
                is_pickup = tok.startswith("P")
                pos = int(tok[1:])
                px = trip_pax[pos]
                if is_pickup:
                    onboard += px["seats"]
                    lat = px["pickup_lat"]
                    lon = px["pickup_lon"]
                    pid = px["pickup_id"]
                    area = px["pickup_area"]
                    street = px["pickup_street"]
                    arr = px["estimated_pickup_min"]
                else:
                    onboard -= px["seats"]
                    lat = px["dropoff_lat"]
                    lon = px["dropoff_lon"]
                    pid = px["dropoff_id"]
                    area = px["dropoff_area"]
                    street = px["dropoff_street"]
                    arr = px["estimated_dropoff_min"]

                stops.append(
                    {
                        "step": step_num,
                        "code": tok,
                        "type": "PICKUP" if is_pickup else "DROPOFF",
                        "request_id": px["request_id"],
                        "seats": px["seats"],
                        "point_id": pid,
                        "area": area,
                        "street": street,
                        "lat": lat,
                        "lon": lon,
                        "arrival_min": arr,
                        "onboard_after": onboard,
                        "city": "TB" if lat < 20.7 else "HN",
                    }
                )

            if len(trip_pax) == 0 and repositioned:
                dest_depot = dict(DEPOT_HN if direction == "TB_TO_HN" else DEPOT_TB)
                stops.append(
                    {
                        "step": 1,
                        "code": "REPOS",
                        "type": "REPOSITION",
                        "request_id": "-",
                        "seats": 0,
                        "point_id": dest_depot["point_id"],
                        "area": dest_depot["area"],
                        "street": dest_depot["street"],
                        "lat": round(dest_depot["lat"], 6),
                        "lon": round(dest_depot["lon"], 6),
                        "arrival_min": round(float(t["end_time_min"]), 2),
                        "onboard_after": 0,
                        "city": "HN" if direction == "TB_TO_HN" else "TB",
                    }
                )
                end_loc = dest_depot
            elif len(stops) > 1:
                last = stops[-1]
                end_loc = {
                    "point_id": last["point_id"],
                    "area": last["area"],
                    "street": last["street"],
                    "lat": last["lat"],
                    "lon": last["lon"],
                }
            else:
                end_loc = start_loc

            if repositioned:
                car_locs[car_id] = dict(end_loc)

            reconstructed_trips.append(
                {
                    "trip_idx": idx,
                    "trip_id": f"{slot_hour:02d}_{direction}",
                    "slot_hour": slot_hour,
                    "direction": direction,
                    "car_id": car_id,
                    "scheduled_min": float(t["scheduled_min"]),
                    "prev_ready_min": float(t["prev_ready_min"]),
                    "start_time_min": float(t["start_time_min"]),
                    "end_time_min": float(t["end_time_min"]),
                    "cascade_delay_min": float(t["cascade_delay_min"]),
                    "duration_min": float(t["duration_min"]),
                    "cycle_with_prep_min": float(t["cycle_with_prep_min"]),
                    "on_time_3h": int(t["on_time_3h"]),
                    "repositioned": repositioned,
                    "served_orders": int(t["served_orders"]),
                    "rejected_orders": int(t["rejected_orders"]),
                    "served_seats": int(t["served_seats"]),
                    "rejected_seats": int(t["rejected_seats"]),
                    "total_km": float(t["total_km"]),
                    "deadhead_km": float(t["deadhead_km"]),
                    "loaded_km": float(t["loaded_km"]),
                    "seat_km": float(t["seat_km"]),
                    "deadhead_ratio_pct": float(t["deadhead_ratio_pct"]),
                    "seat_km_load_factor_pct": float(t["seat_km_load_factor_pct"]),
                    "operating_cost_vnd": float(t["operating_cost_vnd"]),
                    "trip_avg_excess_min": float(t["trip_avg_excess_min"]),
                    "trip_p95_excess_min": float(t["trip_p95_excess_min"]),
                    "trip_max_excess_min": float(t["trip_max_excess_min"]),
                    "stop_sequence": t["stop_sequence"],
                    "stops": stops,
                    "passengers": trip_pax,
                }
            )

        # Day summary from authoritative 60-day CSV row (fallback computed)
        r60 = sample_day_60.get(sc)
        if r60 is not None:
            summary = {
                "total_km_day": round(float(r60["total_km_day"]), 2),
                "total_cost_vnd": round(float(r60["total_cost_vnd"]), 0),
                "cost_per_pax_vnd": round(float(r60["cost_per_pax_vnd"]), 0),
                "deadhead_ratio_pct": round(float(r60["deadhead_ratio_pct"]), 2),
                "seat_km_load_factor_pct": round(float(r60["seat_km_load_factor_pct"]), 2),
                "avg_excess_ride_min": round(float(r60["avg_excess_ride_min"]), 2),
                "avg_detour_factor": round(float(r60["avg_detour_factor"]), 3),
                "p95_excess_ride_min": round(float(r60["p95_excess_ride_min"]), 2),
                "max_excess_ride_min": round(float(r60["max_excess_ride_min"]), 2),
                "on_time_3h_pct": round(float(r60["on_time_3h_pct"]), 2),
                "on_time_count": sum(tr["on_time_3h"] for tr in reconstructed_trips),
                "avg_cascade_delay_min": round(float(r60["avg_cascade_delay_min"]), 2),
                "demand_fulfillment_pct": round(float(r60["demand_fulfillment_pct"]), 2),
                "served_pax": int(r60["served_pax"]),
                "rejected_pax": int(r60["rejected_pax"]),
                "served_orders": sum(tr["served_orders"] for tr in reconstructed_trips),
                "rejected_orders": sum(tr["rejected_orders"] for tr in reconstructed_trips),
            }
        else:
            excess_weighted = sorted(
                px["excess_ride_min"] for px in all_passengers_flat for _ in range(px["seats"])
            )
            served_pax = sum(tr["served_seats"] for tr in reconstructed_trips)
            rejected_pax = sum(tr["rejected_seats"] for tr in reconstructed_trips)
            tot_km = sum(tr["total_km"] for tr in reconstructed_trips)
            tot_dh = sum(tr["deadhead_km"] for tr in reconstructed_trips)
            tot_sk = sum(tr["seat_km"] for tr in reconstructed_trips)
            tot_cost = sum(tr["operating_cost_vnd"] for tr in reconstructed_trips)
            summary = {
                "total_km_day": round(tot_km, 2),
                "total_cost_vnd": round(tot_cost, 0),
                "cost_per_pax_vnd": round(tot_cost / max(1, served_pax), 0),
                "deadhead_ratio_pct": round(100.0 * tot_dh / max(1e-6, tot_km), 2),
                "seat_km_load_factor_pct": round(100.0 * tot_sk / max(1e-6, 6.0 * tot_km), 2),
                "avg_excess_ride_min": round(statistics.mean(excess_weighted), 2),
                "avg_detour_factor": round(
                    statistics.mean(
                        px["detour_factor"] for px in all_passengers_flat for _ in range(px["seats"])
                    ),
                    3,
                ),
                "p95_excess_ride_min": round(_percentile(excess_weighted, 95), 2),
                "max_excess_ride_min": round(max(excess_weighted), 2),
                "on_time_3h_pct": round(100.0 * sum(tr["on_time_3h"] for tr in reconstructed_trips) / 32.0, 2),
                "on_time_count": sum(tr["on_time_3h"] for tr in reconstructed_trips),
                "avg_cascade_delay_min": round(
                    sum(tr["cascade_delay_min"] for tr in reconstructed_trips) / 32.0, 2
                ),
                "demand_fulfillment_pct": round(100.0 * served_pax / max(1, served_pax + rejected_pax), 2),
                "served_pax": served_pax,
                "rejected_pax": rejected_pax,
                "served_orders": sum(tr["served_orders"] for tr in reconstructed_trips),
                "rejected_orders": sum(tr["rejected_orders"] for tr in reconstructed_trips),
            }

        scenarios_out[sc] = {
            "meta": sc_meta,
            "summary": summary,
            "trips": reconstructed_trips,
        }

    return scenarios_out


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mô phỏng Điều phối Xe ghép DARP (Thái Bình ↔ Hà Nội)</title>
  <style>
    :root {
      color-scheme: light;
      --bg-page: #f1f5f9;
      --bg-surface: #ffffff;
      --bg-subtle: #f8fafc;
      --bg-muted: #e2e8f0;
      --text-primary: #0f172a;
      --text-secondary: #475569;
      --text-muted: #64748b;
      --border-light: #cbd5e1;
      --border-subtle: #e2e8f0;
      --accent-s0: #dc2626;
      --accent-s0-soft: #fef2f2;
      --accent-s1: #2563eb;
      --accent-s1-soft: #eff6ff;
      --accent-s2: #059669;
      --accent-s2-soft: #ecfdf5;
      --scen-accent: var(--accent-s2);
      --scen-soft: var(--accent-s2-soft);
      --focus-ring: #1d4ed8;
      --peak-bg: rgba(245, 158, 11, 0.14);
      --peak-border: rgba(217, 119, 6, 0.45);
      --radius-sm: 6px;
      --radius-md: 10px;
      --radius-lg: 14px;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.06);
      --shadow-md: 0 4px 12px rgba(15, 23, 42, 0.07);
      --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    *, *::before, *::after {
      box-sizing: border-box;
    }

    html {
      font-size: 16px;
      -webkit-text-size-adjust: 100%;
    }

    body {
      margin: 0;
      font-family: var(--font-sans);
      background: var(--bg-page);
      color: var(--text-primary);
      line-height: 1.5;
      min-block-size: 100dvh;
    }

    body[data-scenario="S0"] {
      --scen-accent: var(--accent-s0);
      --scen-soft: var(--accent-s0-soft);
    }

    body[data-scenario="S1"] {
      --scen-accent: var(--accent-s1);
      --scen-soft: var(--accent-s1-soft);
    }

    body[data-scenario="S2"] {
      --scen-accent: var(--accent-s2);
      --scen-soft: var(--accent-s2-soft);
    }

    .visually-hidden:where(:not(:focus-within, :active)) {
      position: absolute !important;
      clip-path: inset(50%) !important;
      overflow: hidden !important;
      inline-size: 1px !important;
      block-size: 1px !important;
      margin: -1px !important;
      padding: 0 !important;
      border: 0 !important;
      white-space: nowrap !important;
    }

    .skip-link:focus-visible {
      position: fixed;
      inset-block-start: 0.75rem;
      inset-inline-start: 0.75rem;
      z-index: 100;
      background: var(--text-primary);
      color: #ffffff;
      padding-block: 0.5rem;
      padding-inline: 1rem;
      border-radius: var(--radius-sm);
      text-decoration: none;
      font-weight: 600;
    }

    :where(a:any-link, button, input, select, [tabindex]):focus-visible {
      outline: 3px solid var(--focus-ring);
      outline-offset: 2px;
    }

    button, select, input {
      font: inherit;
      color: inherit;
    }

    .page-shell {
      max-inline-size: 1520px;
      margin-inline: auto;
      padding-block: 1rem 2rem;
      padding-inline: clamp(0.75rem, 2vw, 1.5rem);
      display: grid;
      gap: 1rem;
    }

    /* Header & Scenario Selector */
    .app-header {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding-block: 1rem;
      padding-inline: 1.25rem;
      box-shadow: var(--shadow-sm);
      display: grid;
      gap: 0.85rem;
    }

    .header-top {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-start;
      gap: 0.75rem 1.25rem;
    }

    .brand-block {
      min-inline-size: 0;
    }

    .brand-block h1 {
      margin: 0;
      font-size: clamp(1.2rem, 2.2vw, 1.55rem);
      line-height: 1.25;
      letter-spacing: -0.01em;
    }

    .dataset-badges {
      display: flex;
      flex-wrap: wrap;
      gap: 0.45rem;
      align-items: center;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      padding-block: 0.25rem;
      padding-inline: 0.65rem;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      background: var(--bg-subtle);
      border: 1px solid var(--border-light);
      color: var(--text-secondary);
    }

    .pill-accent {
      background: var(--scen-soft);
      border-color: var(--scen-accent);
      color: var(--scen-accent);
    }

    /* Scenario Tablist */
    .scenario-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      border-block-start: 1px solid var(--border-subtle);
      padding-block-start: 0.75rem;
    }

    .scenario-tablist {
      display: flex;
      flex-wrap: nowrap;
      overflow-x: auto;
      gap: 0.5rem;
      max-inline-size: 100%;
      padding-block-end: 2px;
      scrollbar-gutter: stable;
    }

    .scenario-tab {
      position: relative;
      flex: none;
      display: inline-flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 0.1rem;
      min-block-size: 44px;
      min-inline-size: 170px;
      padding-block: 0.55rem 0.65rem;
      padding-inline: 0.9rem;
      border: 1px solid var(--border-light);
      border-radius: var(--radius-md);
      background: var(--bg-subtle);
      color: var(--text-secondary);
      cursor: pointer;
      text-align: start;
    }

    .scenario-tab:hover {
      background: #f1f5f9;
      color: var(--text-primary);
    }

    .scenario-tab[aria-selected="true"] {
      background: var(--scen-soft);
      border-color: var(--scen-accent);
      color: var(--text-primary);
    }

    /* Mandatory non-color-only indicator using border on ::after */
    .scenario-tab[aria-selected="true"]::after {
      content: "";
      position: absolute;
      inset-inline: 0.5rem;
      inset-block-end: 0;
      border-block-end: 3px solid var(--scen-accent);
    }

    .scenario-tab-title {
      font-size: 0.92rem;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
    }

    .scenario-tab-sub {
      font-size: 0.76rem;
      color: var(--text-secondary);
    }

    .dot {
      inline-size: 9px;
      block-size: 9px;
      border-radius: 50%;
      display: inline-block;
      flex: none;
    }

    /* Main Layout */
    .main-stack {
      display: grid;
      gap: 1rem;
      min-inline-size: 0;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 0.75rem;
    }

    .kpi-card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-inline-start: 4px solid var(--scen-accent);
      border-radius: var(--radius-md);
      padding-block: 0.75rem;
      padding-inline: 0.9rem;
      box-shadow: var(--shadow-sm);
      display: grid;
      gap: 0.2rem;
    }

    .kpi-label {
      font-size: 0.78rem;
      font-weight: 600;
      color: var(--text-secondary);
    }

    .kpi-val {
      font-size: 1.25rem;
      font-weight: 800;
      font-variant-numeric: tabular-nums;
      color: var(--text-primary);
    }

    .kpi-diff {
      font-size: 0.76rem;
      font-weight: 600;
      color: var(--text-muted);
    }

    .kpi-diff.good { color: #047857; }
    .kpi-diff.warn { color: #b45309; }

    /* Dispatch Workspace Grid */
    .workspace-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.55fr) minmax(320px, 1fr);
      gap: 1rem;
      align-items: start;
    }

    @media (width < 1040px) {
      .workspace-grid {
        grid-template-columns: minmax(0, 1fr);
      }
    }

    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 1rem;
      box-shadow: var(--shadow-sm);
      min-inline-size: 0;
    }

    .card-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 0.65rem;
      margin-block-end: 0.75rem;
    }

    .card-title {
      margin: 0;
      font-size: 1.05rem;
      font-weight: 700;
    }

    /* Playback Controls */
    .replay-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.65rem;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding-block: 0.55rem;
      padding-inline: 0.75rem;
      margin-block-end: 0.75rem;
    }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.35rem;
      min-block-size: 32px;
      min-inline-size: 32px;
      padding-block: 0.35rem;
      padding-inline: 0.75rem;
      border-radius: var(--radius-sm);
      border: 1px solid var(--border-light);
      background: var(--bg-surface);
      color: var(--text-primary);
      font-size: 0.84rem;
      font-weight: 600;
      cursor: pointer;
    }

    .btn:hover {
      background: #e2e8f0;
    }

    .btn-primary {
      background: var(--scen-accent);
      border-color: var(--scen-accent);
      color: #ffffff;
    }

    .btn-primary:hover {
      filter: brightness(0.92);
      background: var(--scen-accent);
    }

    .btn-chip {
      min-block-size: 28px;
      padding-block: 0.2rem;
      padding-inline: 0.55rem;
      font-size: 0.76rem;
    }

    .btn-chip[aria-pressed="true"] {
      background: var(--scen-soft);
      border-color: var(--scen-accent);
      color: var(--scen-accent);
    }

    .clock-readout {
      font-family: var(--font-mono);
      font-size: 1.05rem;
      font-weight: 800;
      padding-block: 0.2rem;
      padding-inline: 0.55rem;
      border-radius: var(--radius-sm);
      background: var(--text-primary);
      color: #ffffff;
      font-variant-numeric: tabular-nums;
    }

    .slider-wrap {
      flex: 1 1 200px;
      display: flex;
      align-items: center;
      gap: 0.5rem;
      min-inline-size: 180px;
    }

    .slider-wrap input[type="range"] {
      inline-size: 100%;
      accent-color: var(--scen-accent);
      min-block-size: 24px;
      cursor: pointer;
    }

    .control-field {
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      font-size: 0.82rem;
      font-weight: 600;
      color: var(--text-secondary);
    }

    .control-field select,
    .control-field input[type="search"] {
      min-block-size: 30px;
      padding-block: 0.2rem;
      padding-inline: 0.5rem;
      border: 1px solid var(--border-light);
      border-radius: var(--radius-sm);
      background: var(--bg-surface);
      color: var(--text-primary);
      font-size: 0.84rem;
    }

    /* Map SVG */
    .map-frame {
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      background: #f8fafc;
      overflow: hidden;
    }

    .map-svg {
      display: block;
      inline-size: 100%;
      block-size: auto;
      aspect-ratio: 960 / 470;
    }

    .map-legend {
      display: flex;
      flex-wrap: wrap;
      gap: 0.65rem 1.1rem;
      margin-block-start: 0.65rem;
      font-size: 0.78rem;
      color: var(--text-secondary);
    }

    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
    }

    /* Fleet Cards & Trip Inspector */
    .side-stack {
      display: grid;
      gap: 1rem;
      min-inline-size: 0;
    }

    .fleet-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.55rem;
    }

    @media (width < 520px) {
      .fleet-grid {
        grid-template-columns: minmax(0, 1fr);
      }
    }

    .car-card {
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding-block: 0.55rem;
      padding-inline: 0.7rem;
      background: var(--bg-subtle);
      display: grid;
      gap: 0.25rem;
      text-align: start;
      cursor: pointer;
    }

    .car-card:hover {
      border-color: var(--border-light);
      background: #f1f5f9;
    }

    .car-card[data-active="true"] {
      border-color: var(--scen-accent);
      background: var(--scen-soft);
    }

    .car-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.4rem;
      font-weight: 700;
      font-size: 0.86rem;
    }

    .car-badge {
      font-size: 0.72rem;
      font-weight: 700;
      padding-block: 0.1rem;
      padding-inline: 0.45rem;
      border-radius: 999px;
      background: var(--bg-surface);
      border: 1px solid var(--border-light);
    }

    .car-meta {
      font-size: 0.76rem;
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .seat-dots {
      display: inline-flex;
      gap: 3px;
      align-items: center;
    }

    .seat-dot {
      inline-size: 8px;
      block-size: 8px;
      border-radius: 2px;
      background: var(--border-light);
    }

    .seat-dot.filled {
      background: var(--scen-accent);
    }

    .inspector-box {
      display: grid;
      gap: 0.65rem;
    }

    .inspector-summary {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
      gap: 0.45rem;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.6rem;
      font-size: 0.78rem;
    }

    .inspector-summary strong {
      display: block;
      font-size: 0.92rem;
      color: var(--text-primary);
    }

    .seq-strip {
      font-family: var(--font-mono);
      font-size: 0.76rem;
      background: #f1f5f9;
      padding-block: 0.4rem;
      padding-inline: 0.6rem;
      border-radius: var(--radius-sm);
      overflow-x: auto;
      white-space: nowrap;
    }

    .stop-list {
      list-style: none;
      margin: 0;
      padding: 0;
      max-block-size: 230px;
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
      display: grid;
      gap: 0.35rem;
    }

    .stop-item {
      display: grid;
      grid-template-columns: auto 1fr auto;
      gap: 0.5rem;
      align-items: center;
      padding-block: 0.35rem;
      padding-inline: 0.55rem;
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      font-size: 0.78rem;
    }

    .stop-code {
      font-family: var(--font-mono);
      font-weight: 700;
      font-size: 0.73rem;
      padding-block: 0.1rem;
      padding-inline: 0.38rem;
      border-radius: 4px;
      color: #ffffff;
    }

    .stop-code.START { background: #0f172a; }
    .stop-code.PICKUP { background: #0284c7; }
    .stop-code.DROPOFF { background: #059669; }
    .stop-code.REPOSITION { background: #64748b; }

    /* Gantt Timeline */
    .gantt-card {
      display: grid;
      gap: 0.65rem;
    }

    .gantt-scroller {
      overflow-x: auto;
      scrollbar-gutter: stable;
      padding-block-end: 0.25rem;
    }

    .gantt-inner {
      min-inline-size: 860px;
      position: relative;
      display: grid;
      gap: 0.35rem;
    }

    .gantt-axis {
      display: grid;
      grid-template-columns: 92px 1fr;
      align-items: end;
      font-size: 0.73rem;
      color: var(--text-muted);
      font-family: var(--font-mono);
    }

    .gantt-axis-track {
      position: relative;
      block-size: 20px;
      border-block-end: 1px solid var(--border-light);
    }

    .gantt-tick {
      position: absolute;
      inset-block-end: 3px;
      transform: translateX(-50%);
    }

    .gantt-rows {
      position: relative;
      display: grid;
      gap: 0.35rem;
    }

    .gantt-row {
      display: grid;
      grid-template-columns: 92px 1fr;
      align-items: center;
      gap: 0.4rem;
    }

    .gantt-car-label {
      font-size: 0.8rem;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
    }

    .gantt-track {
      position: relative;
      block-size: 32px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      overflow: hidden;
    }

    .peak-band {
      position: absolute;
      inset-block: 0;
      background: var(--peak-bg);
      border-inline: 1px dashed var(--peak-border);
      pointer-events: none;
    }

    .gantt-bar-btn {
      position: absolute;
      inset-block: 3px;
      border: 1px solid rgba(15, 23, 42, 0.2);
      border-radius: 4px;
      padding-inline: 4px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.7rem;
      font-weight: 700;
      color: #ffffff;
      cursor: pointer;
      overflow: hidden;
      white-space: nowrap;
      min-inline-size: 24px;
    }

    .gantt-bar-btn.dir-tb { background: #0284c7; }
    .gantt-bar-btn.dir-hn { background: #7c3aed; }
    .gantt-bar-btn.empty-repos { background: #64748b; }
    .gantt-bar-btn.selected {
      outline: 2.5px solid #0f172a;
      outline-offset: 1px;
      z-index: 4;
    }

    .gantt-delay {
      position: absolute;
      inset-block: 6px;
      background: repeating-linear-gradient(
        -45deg,
        #f59e0b,
        #f59e0b 4px,
        #fef3c7 4px,
        #fef3c7 8px
      );
      border: 1px solid #d97706;
      border-radius: 3px 0 0 3px;
      pointer-events: none;
    }

    .gantt-prep {
      position: absolute;
      inset-block: 7px;
      background: #cbd5e1;
      border-radius: 0 3px 3px 0;
      pointer-events: none;
    }

    .gantt-playhead {
      position: absolute;
      inset-block: 0;
      inline-size: 2px;
      background: var(--scen-accent);
      pointer-events: none;
      z-index: 6;
    }

    /* Bottom Tabs (Modern Web Guidance compliant: hidden="until-found", inner wrapper, same grid cell) */
    .tabs-card {
      padding: 0;
      overflow: hidden;
    }

    .tablist-row {
      display: flex;
      flex-wrap: nowrap;
      overflow-x: auto;
      gap: 0.25rem;
      padding-inline: 1rem;
      padding-block-start: 0.5rem;
      border-block-end: 1px solid var(--border-subtle);
      background: var(--bg-subtle);
    }

    .data-tab {
      position: relative;
      flex: none;
      min-block-size: 40px;
      padding-block: 0.5rem;
      padding-inline: 0.9rem;
      border: 0;
      background: transparent;
      color: var(--text-secondary);
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
    }

    .data-tab:hover {
      color: var(--text-primary);
    }

    .data-tab[aria-selected="true"] {
      color: var(--scen-accent);
    }

    .data-tab[aria-selected="true"]::after {
      content: "";
      position: absolute;
      inset-inline: 0.35rem;
      inset-block-end: 0;
      border-block-end: 3px solid var(--scen-accent);
    }

    .tabpanel-stack {
      display: grid;
    }

    .tabpanel-stack > [role="tabpanel"] {
      grid-area: 1 / 1;
      min-inline-size: 0;
    }

    /* Never style padding/border/margin/bg directly on hidden="until-found" panel */
    .panel-body {
      padding: 1rem;
      display: grid;
      gap: 0.75rem;
    }

    .filter-toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.65rem 1rem;
    }

    /* Responsive Accessible Data Table */
    .table-wrapper {
      overflow: auto;
      max-inline-size: 100%;
      max-block-size: min(470px, 68dvh);
      container-type: inline-size;
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
      background: var(--bg-surface);
    }

    table {
      inline-size: 100%;
      border-collapse: separate;
      border-spacing: 0;
      font-size: 0.82rem;
      font-variant-numeric: tabular-nums;
    }

    caption {
      text-align: start;
      padding-block: 0.55rem;
      padding-inline: 0.75rem;
      font-weight: 700;
      font-size: 0.84rem;
      color: var(--text-secondary);
      background: var(--bg-subtle);
      border-block-end: 1px solid var(--border-subtle);
    }

    thead {
      position: sticky;
      inset-block-start: 0;
      z-index: 2;
      background: #f1f5f9;
    }

    th, td {
      padding-block: 0.5rem;
      padding-inline: 0.65rem;
      border-block-end: 1px solid var(--border-subtle);
      text-align: start;
      white-space: nowrap;
    }

    thead th {
      font-weight: 700;
      color: var(--text-primary);
      border-block-end: 2px solid var(--border-light);
      background: #f1f5f9;
    }

    tbody th {
      position: sticky;
      inset-inline-start: 0;
      z-index: 1;
      background: var(--bg-surface);
      font-weight: 700;
      border-inline-end: 1px solid var(--border-subtle);
    }

    tbody tr:hover td,
    tbody tr:hover th {
      background: #f8fafc;
    }

    tbody tr.active-row td,
    tbody tr.active-row th {
      background: var(--scen-soft);
    }

    .num {
      text-align: end;
    }

    .badge-ok {
      display: inline-block;
      padding: 0.1rem 0.45rem;
      border-radius: 999px;
      background: #dcfce7;
      color: #166534;
      font-weight: 700;
      font-size: 0.73rem;
    }

    .badge-late {
      display: inline-block;
      padding: 0.1rem 0.45rem;
      border-radius: 999px;
      background: #fee2e2;
      color: #991b1b;
      font-weight: 700;
      font-size: 0.73rem;
    }

    .badge-repos {
      display: inline-block;
      padding: 0.1rem 0.45rem;
      border-radius: 999px;
      background: #e2e8f0;
      color: #334155;
      font-weight: 700;
      font-size: 0.73rem;
    }

    @container (width < 680px) {
      .table-wrapper table,
      .table-wrapper thead,
      .table-wrapper tbody,
      .table-wrapper tr,
      .table-wrapper th,
      .table-wrapper td {
        display: block;
      }

      .table-wrapper thead {
        display: none;
      }

      .table-wrapper tr {
        margin-block-end: 0.9rem;
        border: 1px solid var(--border-light);
        border-radius: var(--radius-sm);
        overflow: hidden;
      }

      .table-wrapper tbody th {
        position: sticky;
        inset-block-start: 0;
        z-index: 2;
        background: #f1f5f9;
        border-inline-end: 0;
        border-block-end: 1px solid var(--border-light);
      }

      .table-wrapper td {
        white-space: normal;
        text-align: start;
        display: flex;
        justify-content: space-between;
        gap: 0.75rem;
      }

      .table-wrapper td::before {
        content: attr(data-label) ": ";
        font-weight: 700;
        color: var(--text-secondary);
        flex: 0 0 auto;
      }
    }

    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }
    }
  </style>
</head>
<body data-scenario="S2">
  <a href="#main-content" class="skip-link visually-hidden">Chuyển đến nội dung chính</a>
  <div id="live-announcer" class="visually-hidden" aria-live="polite" aria-atomic="true"></div>

  <div class="page-shell">
    <header class="app-header">
      <div class="header-top">
        <div class="brand-block">
          <h1>Điều phối Xe ghép Liên tỉnh DARP (Thái Bình ↔ Hà Nội)</h1>
        </div>
        <div class="dataset-badges">
          <span class="pill">6 xe (3 TB + 3 HN)</span>
          <span class="pill">6 ghế/xe</span>
          <span class="pill pill-accent" id="active-scenario-pill">Kịch bản: S2</span>
        </div>
      </div>

      <div class="scenario-bar">
        <div class="scenario-tablist" role="tablist" focusgroup="tablist nomemory" aria-label="Chọn kịch bản điều phối xe">
          <button type="button" class="scenario-tab" role="tab" id="scen-tab-S0" data-scen="S0" aria-selected="false" tabindex="-1">
            <span class="scenario-tab-title"><span class="dot" style="background:#dc2626"></span>S0 – AS-IS</span>
            <span class="scenario-tab-sub">FCFS + Nearest Neighbor 2 pha</span>
          </button>
          <button type="button" class="scenario-tab" role="tab" id="scen-tab-S1" data-scen="S1" aria-selected="false" tabindex="-1">
            <span class="scenario-tab-title"><span class="dot" style="background:#2563eb"></span>S1 – DARP chi phí</span>
            <span class="scenario-tab-sub">OR-Tools tối thiểu hóa chi phí</span>
          </button>
          <button type="button" class="scenario-tab" role="tab" id="scen-tab-S2" data-scen="S2" aria-selected="true" tabindex="0" focusgroupstart>
            <span class="scenario-tab-title"><span class="dot" style="background:#059669"></span>S2 – DARP cân bằng</span>
            <span class="scenario-tab-sub">OR-Tools + trần đi vòng &amp; phạt trễ</span>
          </button>
        </div>
      </div>
    </header>

    <main id="main-content" class="main-stack" tabindex="-1">
      <section aria-labelledby="kpi-heading">
        <h2 id="kpi-heading" class="visually-hidden">Chỉ số hiệu suất trong ngày theo kịch bản</h2>
        <div class="kpi-grid" id="daily-kpi-grid"></div>
      </section>

      <section class="workspace-grid" aria-labelledby="dispatch-heading">
        <h2 id="dispatch-heading" class="visually-hidden">Bản đồ điều phối và chi tiết đội xe</h2>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Bản đồ Điều phối &amp; Lộ trình Xe (OSRM thực tế)</h3>
            <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
              <button type="button" class="btn btn-chip" id="view-fleet-btn" aria-pressed="true">Toàn đội 6 xe (Live)</button>
              <button type="button" class="btn btn-chip" id="view-trip-btn" aria-pressed="false">Lộ trình chuyến đang chọn</button>
            </div>
          </div>

          <div class="replay-bar">
            <button type="button" class="btn btn-primary" id="play-toggle-btn" aria-pressed="false">▶ Phát mô phỏng</button>
            <span class="clock-readout" id="clock-display">07:00</span>
            <div class="slider-wrap">
              <label for="time-slider" class="visually-hidden">Thời điểm trong ngày (phút từ 00:00)</label>
              <input id="time-slider" type="range" min="240" max="1440" step="1" value="420">
            </div>
            <label class="control-field" for="speed-select">
              Tốc độ
              <select id="speed-select">
                <option value="1">1 phút/s</option>
                <option value="3" selected>3 phút/s</option>
                <option value="8">8 phút/s</option>
                <option value="15">15 phút/s</option>
              </select>
            </label>
            <div style="display:flex;gap:0.3rem;flex-wrap:wrap">
              <button type="button" class="btn btn-chip jump-time-btn" data-min="240">04:00</button>
              <button type="button" class="btn btn-chip jump-time-btn" data-min="420">07:00</button>
              <button type="button" class="btn btn-chip jump-time-btn" data-min="720">12:00</button>
              <button type="button" class="btn btn-chip jump-time-btn" data-min="1020">17:00</button>
            </div>
          </div>

          <div class="map-frame">
            <svg id="dispatch-map" class="map-svg" viewBox="0 0 960 470" role="img" aria-labelledby="map-svg-title">
              <title id="map-svg-title">Bản đồ mô phỏng điều phối xe ghép giữa TP Thái Bình cũ, hành lang cao tốc và 12 quận Nội thành Hà Nội</title>
              <defs>
                <marker id="arrow-head" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="currentColor"></path>
                </marker>
              </defs>
              <g id="layer-backdrop"></g>
              <g id="layer-polygons"></g>
              <g id="layer-corridor"></g>
              <g id="layer-routes"></g>
              <g id="layer-stops"></g>
              <g id="layer-vehicles"></g>
            </svg>
          </div>

          <div class="map-legend">
            <span class="legend-item"><span class="dot" style="background:#0f172a"></span> Bãi xe (Depot TB / HN)</span>
            <span class="legend-item"><span class="dot" style="background:#0284c7"></span> Điểm đón (P) / Chiều TB → HN</span>
            <span class="legend-item"><span class="dot" style="background:#059669"></span> Điểm trả (D)</span>
            <span class="legend-item"><span class="dot" style="background:#7c3aed"></span> Chiều HN → TB</span>
            <span class="legend-item"><span class="dot" style="background:#64748b"></span> Điều xe rỗng / Chờ bến</span>
          </div>
        </div>

        <div class="side-stack">
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">Trạng thái 6 xe lúc <span id="fleet-clock-label">07:00</span></h3>
              <span class="pill" id="active-cars-count">6/6 sẵn sàng</span>
            </div>
            <div class="fleet-grid" id="fleet-cards"></div>
          </div>

          <div class="card inspector-box">
            <div class="card-header" style="margin-block-end:0">
              <h3 class="card-title">Chi tiết chuyến đang chọn</h3>
              <label class="control-field" for="trip-select">
                Lượt
                <select id="trip-select"></select>
              </label>
            </div>
            <div class="inspector-summary" id="trip-inspector-summary"></div>
            <div class="seq-strip" id="trip-stop-seq"></div>
            <ul class="stop-list" id="trip-stop-list" aria-label="Danh sách điểm dừng của chuyến"></ul>
          </div>
        </div>
      </section>

      <section class="card gantt-card" aria-labelledby="gantt-heading">
        <div class="card-header" style="margin-block-end:0">
          <h3 id="gantt-heading" class="card-title">Biểu đồ Gantt Điều phối 6 Xe (04:00 – 24:00)</h3>
          <div class="map-legend" style="margin-block-start:0">
            <span class="legend-item"><span class="dot" style="background:#0284c7"></span> TB → HN</span>
            <span class="legend-item"><span class="dot" style="background:#7c3aed"></span> HN → TB</span>
            <span class="legend-item"><span class="dot" style="background:#f59e0b"></span> Trễ dây chuyền</span>
            <span class="legend-item"><span class="dot" style="background:#cbd5e1"></span> Nghỉ chuẩn bị 20p</span>
            <span class="legend-item"><span class="dot" style="background:rgba(245,158,11,0.55)"></span> Cao điểm HN (07–09h, 16h30–19h)</span>
          </div>
        </div>
        <div class="gantt-scroller">
          <div class="gantt-inner" id="gantt-container"></div>
        </div>
      </section>

      <section class="card tabs-card" aria-labelledby="data-tabs-heading">
        <h2 id="data-tabs-heading" class="visually-hidden">Bảng dữ liệu chi tiết và đối chứng 60 ngày</h2>
        <div class="tablist-row" role="tablist" focusgroup="tablist nomemory" aria-label="Bảng dữ liệu điều phối">
          <button type="button" class="data-tab" role="tab" id="tab-trips" aria-selected="true" tabindex="0" focusgroupstart>Nhật ký 32 lượt</button>
          <button type="button" class="data-tab" role="tab" id="tab-pax" aria-selected="false" tabindex="-1">Chi tiết hành khách (118 đơn)</button>
          <button type="button" class="data-tab" role="tab" id="tab-bench" aria-selected="false" tabindex="-1">Đối chứng 60 ngày (Bảng 7.1)</button>
        </div>

        <div class="tabpanel-stack">
          <div id="panel-trips" role="tabpanel" aria-labelledby="tab-trips" tabindex="0">
            <div class="panel-body">
              <div class="filter-toolbar">
                <label class="control-field" for="filter-car">
                  Lọc theo xe
                  <select id="filter-car">
                    <option value="ALL">Tất cả 6 xe</option>
                    <option value="XE_TB_1">XE_TB_1</option>
                    <option value="XE_TB_2">XE_TB_2</option>
                    <option value="XE_TB_3">XE_TB_3</option>
                    <option value="XE_HN_1">XE_HN_1</option>
                    <option value="XE_HN_2">XE_HN_2</option>
                    <option value="XE_HN_3">XE_HN_3</option>
                  </select>
                </label>
                <label class="control-field" for="filter-dir">
                  Chiều đi
                  <select id="filter-dir">
                    <option value="ALL">Cả 2 chiều</option>
                    <option value="TB_TO_HN">TB → HN</option>
                    <option value="HN_TO_TB">HN → TB</option>
                  </select>
                </label>
              </div>
              <div tabindex="0" role="region" aria-labelledby="cap-trips" class="table-wrapper">
                <table>
                  <caption id="cap-trips">Nhật ký vận hành 32 lượt trong ngày mẫu MEDIUM (seed 2026)</caption>
                  <thead>
                    <tr>
                      <th scope="col">Giờ</th>
                      <th scope="col">Chiều</th>
                      <th scope="col">Xe</th>
                      <th scope="col">Thực tế</th>
                      <th scope="col" class="num">Trễ DC (p)</th>
                      <th scope="col" class="num">Khách</th>
                      <th scope="col" class="num">Km (Rỗng)</th>
                      <th scope="col" class="num">Chi phí (đ)</th>
                      <th scope="col" class="num">Đi vòng TB / P95</th>
                      <th scope="col">Chu kỳ 3h</th>
                      <th scope="col">Thứ tự dừng</th>
                    </tr>
                  </thead>
                  <tbody id="tbody-trips"></tbody>
                </table>
              </div>
            </div>
          </div>

          <div id="panel-pax" role="tabpanel" aria-labelledby="tab-pax" hidden="until-found">
            <div class="panel-body">
              <div class="filter-toolbar">
                <label class="control-field" for="filter-pax-search">
                  Tìm mã đơn / khu vực
                  <input id="filter-pax-search" type="search" placeholder="VD: M_2026_TB_07 hoặc Long Biên">
                </label>
                <label class="control-field" for="filter-pax-trip">
                  Lọc theo lượt
                  <select id="filter-pax-trip">
                    <option value="ALL">Tất cả 118 đơn</option>
                  </select>
                </label>
              </div>
              <div tabindex="0" role="region" aria-labelledby="cap-pax" class="table-wrapper">
                <table>
                  <caption id="cap-pax">Chi tiết hành trình 118 đơn (143 khách) được phục vụ</caption>
                  <thead>
                    <tr>
                      <th scope="col">Mã đơn</th>
                      <th scope="col">Lượt &amp; Xe</th>
                      <th scope="col" class="num">Ghế</th>
                      <th scope="col">Điểm đón</th>
                      <th scope="col">Điểm trả</th>
                      <th scope="col">Lên → Xuống</th>
                      <th scope="col" class="num">Direct (p)</th>
                      <th scope="col" class="num">Ngồi (p)</th>
                      <th scope="col" class="num">Đi vòng (p)</th>
                      <th scope="col" class="num">Hệ số</th>
                    </tr>
                  </thead>
                  <tbody id="tbody-pax"></tbody>
                </table>
              </div>
            </div>
          </div>

          <div id="panel-bench" role="tabpanel" aria-labelledby="tab-bench" hidden="until-found">
            <div class="panel-body">
              <div class="filter-toolbar">
                <label class="control-field" for="filter-bench-load">
                  Tập dữ liệu đối chứng
                  <select id="filter-bench-load">
                    <option value="ALL">Toàn cục 60 ngày (Bảng 7.1)</option>
                    <option value="LOW">Mức tải LOW (20 ngày)</option>
                    <option value="MEDIUM">Mức tải MEDIUM (20 ngày)</option>
                    <option value="HIGH">Mức tải HIGH (20 ngày)</option>
                  </select>
                </label>
              </div>
              <div tabindex="0" role="region" aria-labelledby="cap-bench" class="table-wrapper">
                <table>
                  <caption id="cap-bench">Bảng đối chứng KPI giữa S0, S1 và S2 trên tập thực nghiệm 60 ngày</caption>
                  <thead>
                    <tr>
                      <th scope="col">Chỉ số KPI</th>
                      <th scope="col">Đơn vị</th>
                      <th scope="col" class="num">S0 – AS-IS</th>
                      <th scope="col" class="num">S1 – DARP chi phí</th>
                      <th scope="col" class="num">S2 – DARP cân bằng</th>
                      <th scope="col" class="num">Thay đổi S2 vs S0</th>
                    </tr>
                  </thead>
                  <tbody id="tbody-bench"></tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>

  <script id="darp-data" type="application/json">__DARP_JSON__</script>
  <script>
    (function () {
      "use strict";

      const DATA = JSON.parse(document.getElementById("darp-data").textContent);

      const CAR_COLORS = {
        XE_TB_1: "#0284c7",
        XE_TB_2: "#0d9488",
        XE_TB_3: "#2563eb",
        XE_HN_1: "#7c3aed",
        XE_HN_2: "#db2777",
        XE_HN_3: "#ea580c",
      };

      const CAR_ORDER = ["XE_TB_1", "XE_TB_2", "XE_TB_3", "XE_HN_1", "XE_HN_2", "XE_HN_3"];

      const state = {
        scenario: "S2",
        currentTimeMin: 420,
        playing: false,
        speed: 3,
        mapMode: "fleet", // "fleet" | "trip"
        selectedTripIdx: 6, // 07:00 TB_TO_HN
        filterCar: "ALL",
        filterDir: "ALL",
        filterPaxTrip: "ALL",
        filterPaxSearch: "",
        benchLoad: "ALL",
      };

      let animFrameId = null;
      let lastTs = null;

      // Dual-city SVG projection (960x470)
      // TB panel: x 24..344, y 46..436
      // Corridor: x 344..616
      // HN panel: x 616..936, y 46..436
      const TB_BOUNDS = { minLon: 106.292, maxLon: 106.402, minLat: 20.400, maxLat: 20.506 };
      const HN_BOUNDS = { minLon: 105.702, maxLon: 105.950, minLat: 20.910, maxLat: 21.115 };
      const TB_BOX = { x0: 24, y0: 48, w: 316, h: 386 };
      const HN_BOX = { x0: 620, y0: 48, w: 316, h: 386 };

      function projectPoint(lat, lon) {
        const isTB = lat < 20.7;
        const b = isTB ? TB_BOUNDS : HN_BOUNDS;
        const box = isTB ? TB_BOX : HN_BOX;
        const x = box.x0 + ((lon - b.minLon) / (b.maxLon - b.minLon)) * box.w;
        const y = box.y0 + ((b.maxLat - lat) / (b.maxLat - b.minLat)) * box.h;
        return { x, y, city: isTB ? "TB" : "HN" };
      }

      function minToHHMM(m) {
        const total = Math.max(0, Math.round(m));
        const hh = Math.floor(total / 60);
        const mm = total % 60;
        return String(hh).padStart(2, "0") + ":" + String(mm).padStart(2, "0");
      }

      function fmtVnd(v) {
        return Math.round(v).toLocaleString("en-US");
      }

      function escapeHtml(str) {
        return String(str)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }

      function announce(msg) {
        document.getElementById("live-announcer").textContent = msg;
      }

      function getActiveScenario() {
        return DATA.scenarios[state.scenario];
      }

      // 1. Render static geo backdrop & polygons once
      function initMapBase() {
        const svgNS = "http://www.w3.org/2000/svg";
        const backdrop = document.getElementById("layer-backdrop");
        const polys = document.getElementById("layer-polygons");
        const corridor = document.getElementById("layer-corridor");

        function el(tag, attrs, parent) {
          const node = document.createElementNS(svgNS, tag);
          for (const [k, v] of Object.entries(attrs || {})) {
            node.setAttribute(k, String(v));
          }
          if (parent) parent.appendChild(node);
          return node;
        }

        // Panel backgrounds
        el("rect", { x: 14, y: 14, width: 336, height: 442, rx: 12, fill: "#ffffff", stroke: "#cbd5e1" }, backdrop);
        el("rect", { x: 610, y: 14, width: 336, height: 442, rx: 12, fill: "#ffffff", stroke: "#cbd5e1" }, backdrop);
        el("rect", { x: 362, y: 120, width: 236, height: 220, rx: 12, fill: "#f1f5f9", stroke: "#cbd5e1", "stroke-dasharray": "4 4" }, backdrop);

        const t1 = el("text", { x: 182, y: 36, "text-anchor": "middle", fill: "#0f172a", "font-size": 14, "font-weight": 700 }, backdrop);
        t1.textContent = "TP Thái Bình cũ (100 điểm đón/trả)";
        const t2 = el("text", { x: 778, y: 36, "text-anchor": "middle", fill: "#0f172a", "font-size": 14, "font-weight": 700 }, backdrop);
        t2.textContent = "Nội thành Hà Nội (12 quận · 150 điểm)";
        const t3 = el("text", { x: 480, y: 148, "text-anchor": "middle", fill: "#334155", "font-size": 12.5, "font-weight": 700 }, corridor);
        t3.textContent = "Hành lang Cao tốc liên tỉnh (~106 km)";

        // Corridor lanes
        el("line", { x1: 350, y1: 195, x2: 610, y2: 195, stroke: "#0284c7", "stroke-width": 4, "stroke-dasharray": "8 6", opacity: 0.45 }, corridor);
        const ltb = el("text", { x: 480, y: 183, "text-anchor": "middle", fill: "#0369a1", "font-size": 11, "font-weight": 700 }, corridor);
        ltb.textContent = "Chiều TB → HN (16 lượt/ngày)";

        el("line", { x1: 610, y1: 275, x2: 350, y2: 275, stroke: "#7c3aed", "stroke-width": 4, "stroke-dasharray": "8 6", opacity: 0.45 }, corridor);
        const lhn = el("text", { x: 480, y: 298, "text-anchor": "middle", fill: "#6d28d9", "font-size": 11, "font-weight": 700 }, corridor);
        lhn.textContent = "Chiều HN → TB (16 lượt/ngày)";

        // Polygons
        for (const poly of DATA.geo.TB) {
          for (const ring of poly.rings) {
            const pts = ring.map(([lon, lat]) => {
              const p = projectPoint(lat, lon);
              return p.x.toFixed(1) + "," + p.y.toFixed(1);
            }).join(" ");
            el("polygon", { points: pts, fill: "#eef4ff", stroke: "#64748b", "stroke-width": 1.3 }, polys);
          }
        }
        for (const poly of DATA.geo.HN) {
          for (const ring of poly.rings) {
            const pts = ring.map(([lon, lat]) => {
              const p = projectPoint(lat, lon);
              return p.x.toFixed(1) + "," + p.y.toFixed(1);
            }).join(" ");
            el("polygon", { points: pts, fill: "#eef4ff", stroke: "#94a3b8", "stroke-width": 0.9 }, polys);
          }
        }

        // Depots
        const dTB = projectPoint(DATA.depots.TB.lat, DATA.depots.TB.lon);
        const dHN = projectPoint(DATA.depots.HN.lat, DATA.depots.HN.lon);
        for (const [dp, lbl] of [[dTB, "Bãi xe TB"], [dHN, "Bãi xe HN"]]) {
          el("rect", { x: dp.x - 5, y: dp.y - 5, width: 10, height: 10, fill: "#0f172a", stroke: "#ffffff", "stroke-width": 1.5 }, polys);
          const dt = el("text", { x: dp.x, y: dp.y - 9, "text-anchor": "middle", fill: "#0f172a", "font-size": 10.5, "font-weight": 700 }, polys);
          dt.textContent = lbl;
        }
      }

      // Compute vehicle state at time tMin
      function getVehicleSnapshotAt(trips, carId, tMin) {
        const carTrips = trips.filter((tr) => tr.car_id === carId);
        const initCity = carId.startsWith("XE_TB") ? "TB" : "HN";
        const initDepot = initCity === "TB" ? DATA.depots.TB : DATA.depots.HN;
        let lastLoc = { lat: initDepot.lat, lon: initDepot.lon, area: initDepot.area, city: initCity };

        for (const tr of carTrips) {
          if (!tr.repositioned) continue;
          const startT = tr.start_time_min;
          const endT = tr.end_time_min;
          const prepEndT = endT + 20.0;

          if (tMin < startT) {
            return {
              car_id: carId,
              status: tr.scheduled_min <= tMin && tr.cascade_delay_min > 0 ? "Trễ dây chuyền" : "Chờ xuất phát",
              city: lastLoc.city,
              onboard: 0,
              lat: lastLoc.lat,
              lon: lastLoc.lon,
              corridorProgress: null,
              direction: tr.direction,
              trip: tr,
            };
          }

          if (tMin >= startT && tMin <= endT) {
            const stops = tr.stops;
            // Locate current segment
            for (let i = 0; i < stops.length - 1; i++) {
              const a = stops[i];
              const b = stops[i + 1];
              const depA = i === 0 ? a.arrival_min : a.arrival_min + 3.0;
              const arrB = b.arrival_min;
              if (tMin <= depA && i > 0) {
                const pos = projectPoint(a.lat, a.lon);
                return {
                  car_id: carId,
                  status: a.type === "PICKUP" ? `Đang đón ${a.code}` : `Đang trả ${a.code}`,
                  city: a.city,
                  onboard: a.onboard_after,
                  lat: a.lat,
                  lon: a.lon,
                  x: pos.x,
                  y: pos.y,
                  corridorProgress: null,
                  direction: tr.direction,
                  trip: tr,
                };
              }
              if (tMin >= depA && tMin <= arrB) {
                const frac = arrB > depA ? (tMin - depA) / (arrB - depA) : 1.0;
                const crossCity = a.city !== b.city;
                if (crossCity) {
                  // Animate through city edge -> highway corridor -> destination city edge
                  const pA = projectPoint(a.lat, a.lon);
                  const pB = projectPoint(b.lat, b.lon);
                  const laneY = tr.direction === "TB_TO_HN" ? 195 : 275;
                  const edgeTB = 340;
                  const edgeHN = 620;
                  let x, y, segLabel;
                  if (frac < 0.18) {
                    const f = frac / 0.18;
                    const targetX = tr.direction === "TB_TO_HN" ? edgeTB : edgeHN;
                    x = pA.x + (targetX - pA.x) * f;
                    y = pA.y + (laneY - pA.y) * f;
                    segLabel = tr.direction === "TB_TO_HN" ? "Ra cao tốc TB→HN" : "Ra cao tốc HN→TB";
                  } else if (frac <= 0.82) {
                    const f = (frac - 0.18) / 0.64;
                    const startX = tr.direction === "TB_TO_HN" ? edgeTB : edgeHN;
                    const endX = tr.direction === "TB_TO_HN" ? edgeHN : edgeTB;
                    x = startX + (endX - startX) * f;
                    y = laneY;
                    segLabel = tr.direction === "TB_TO_HN" ? "Trên cao tốc TB → HN" : "Trên cao tốc HN → TB";
                  } else {
                    const f = (frac - 0.82) / 0.18;
                    const startX = tr.direction === "TB_TO_HN" ? edgeHN : edgeTB;
                    x = startX + (pB.x - startX) * f;
                    y = laneY + (pB.y - laneY) * f;
                    segLabel = b.type === "REPOSITION" ? "Vào bãi đỗ" : `Tới ${b.area}`;
                  }
                  return {
                    car_id: carId,
                    status: tr.served_seats === 0 ? "Điều rỗng liên tỉnh" : segLabel,
                    city: "CORRIDOR",
                    onboard: a.onboard_after,
                    lat: a.lat + (b.lat - a.lat) * frac,
                    lon: a.lon + (b.lon - a.lon) * frac,
                    x,
                    y,
                    corridorProgress: frac,
                    direction: tr.direction,
                    trip: tr,
                  };
                } else {
                  const pA = projectPoint(a.lat, a.lon);
                  const pB = projectPoint(b.lat, b.lon);
                  return {
                    car_id: carId,
                    status: tr.served_seats === 0 ? "Điều rỗng" : `Chạy nội vùng (${a.city})`,
                    city: a.city,
                    onboard: a.onboard_after,
                    lat: a.lat + (b.lat - a.lat) * frac,
                    lon: a.lon + (b.lon - a.lon) * frac,
                    x: pA.x + (pB.x - pA.x) * frac,
                    y: pA.y + (pB.y - pA.y) * frac,
                    corridorProgress: null,
                    direction: tr.direction,
                    trip: tr,
                  };
                }
              }
            }
            const lastStop = stops[stops.length - 1];
            const pos = projectPoint(lastStop.lat, lastStop.lon);
            return {
              car_id: carId,
              status: "Trả khách cuối",
              city: lastStop.city,
              onboard: 0,
              lat: lastStop.lat,
              lon: lastStop.lon,
              x: pos.x,
              y: pos.y,
              corridorProgress: null,
              direction: tr.direction,
              trip: tr,
            };
          }

          const endStop = tr.stops[tr.stops.length - 1];
          lastLoc = { lat: endStop.lat, lon: endStop.lon, area: endStop.area, city: endStop.city };

          if (tMin > endT && tMin < prepEndT) {
            const pos = projectPoint(lastLoc.lat, lastLoc.lon);
            return {
              car_id: carId,
              status: "Nghỉ chuẩn bị (20p)",
              city: lastLoc.city,
              onboard: 0,
              lat: lastLoc.lat,
              lon: lastLoc.lon,
              x: pos.x,
              y: pos.y,
              corridorProgress: null,
              direction: tr.direction,
              trip: tr,
            };
          }
        }

        const pos = projectPoint(lastLoc.lat, lastLoc.lon);
        return {
          car_id: carId,
          status: "Nghỉ tại bãi",
          city: lastLoc.city,
          onboard: 0,
          lat: lastLoc.lat,
          lon: lastLoc.lon,
          x: pos.x,
          y: pos.y,
          corridorProgress: null,
          direction: null,
          trip: carTrips[carTrips.length - 1] || null,
        };
      }

      // 2. Render KPI summary cards
      function renderDailyKPIs() {
        const scData = getActiveScenario();
        const s0 = DATA.scenarios.S0.summary;
        const cur = scData.summary;
        const grid = document.getElementById("daily-kpi-grid");

        function diffText(val, base, lowerBetter, suffix) {
          if (state.scenario === "S0") return { text: "Gốc (S0)", cls: "" };
          const pct = ((val - base) / Math.max(1e-6, Math.abs(base))) * 100;
          const good = lowerBetter ? pct < 0 : pct > 0;
          const cls = Math.abs(pct) < 0.05 ? "" : good ? "good" : "warn";
          return { text: `vs S0: ${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%${suffix || ""}`, cls };
        }

        const cards = [
          {
            label: "Tổng quãng đường ngày",
            val: `${cur.total_km_day.toLocaleString("en-US", { minimumFractionDigits: 2 })} km`,
            diff: diffText(cur.total_km_day, s0.total_km_day, true),
          },
          {
            label: "Chi phí / hành khách",
            val: `${fmtVnd(cur.cost_per_pax_vnd)} đ`,
            diff: diffText(cur.cost_per_pax_vnd, s0.cost_per_pax_vnd, true),
          },
          {
            label: "Đi vòng trung bình",
            val: `${cur.avg_excess_ride_min.toFixed(2)} phút`,
            diff: diffText(cur.avg_excess_ride_min, s0.avg_excess_ride_min, true),
          },
          {
            label: "Đi vòng P95 / Tối đa",
            val: `${cur.p95_excess_ride_min.toFixed(2)} / ${cur.max_excess_ride_min.toFixed(2)} p`,
            diff: diffText(cur.p95_excess_ride_min, s0.p95_excess_ride_min, true, " (P95)"),
          },
          {
            label: "Độ trễ dây chuyền TB",
            val: `${cur.avg_cascade_delay_min.toFixed(2)} phút`,
            diff: diffText(cur.avg_cascade_delay_min, s0.avg_cascade_delay_min, true),
          },
          {
            label: "Đúng chu kỳ 3h / Phục vụ",
            val: `${cur.on_time_count}/32 (${cur.served_pax} khách)`,
            diff: { text: `Đáp ứng ${cur.demand_fulfillment_pct.toFixed(2)}%`, cls: "" },
          },
        ];

        grid.innerHTML = cards
          .map(
            (c) => `
          <div class="kpi-card">
            <span class="kpi-label">${escapeHtml(c.label)}</span>
            <span class="kpi-val">${escapeHtml(c.val)}</span>
            <span class="kpi-diff ${c.diff.cls}">${escapeHtml(c.diff.text)}</span>
          </div>`
          )
          .join("");
      }

      // 3. Render Map (either Live 6-vehicle fleet or Selected Trip route)
      function renderMap() {
        const svgNS = "http://www.w3.org/2000/svg";
        const routesLayer = document.getElementById("layer-routes");
        const stopsLayer = document.getElementById("layer-stops");
        const vehLayer = document.getElementById("layer-vehicles");
        routesLayer.innerHTML = "";
        stopsLayer.innerHTML = "";
        vehLayer.innerHTML = "";

        function el(tag, attrs, parent) {
          const node = document.createElementNS(svgNS, tag);
          for (const [k, v] of Object.entries(attrs || {})) {
            node.setAttribute(k, String(v));
          }
          if (parent) parent.appendChild(node);
          return node;
        }

        const scData = getActiveScenario();
        const trips = scData.trips;
        const selectedTrip = trips[state.selectedTripIdx] || trips[0];

        if (state.mapMode === "trip" && selectedTrip) {
          const stops = selectedTrip.stops;
          const color = selectedTrip.direction === "TB_TO_HN" ? "#0284c7" : "#7c3aed";

          // Draw city-internal legs + corridor bridge
          for (let i = 0; i < stops.length - 1; i++) {
            const a = stops[i];
            const b = stops[i + 1];
            const pA = projectPoint(a.lat, a.lon);
            const pB = projectPoint(b.lat, b.lon);
            if (a.city === b.city) {
              el("line", {
                x1: pA.x.toFixed(1),
                y1: pA.y.toFixed(1),
                x2: pB.x.toFixed(1),
                y2: pB.y.toFixed(1),
                stroke: color,
                "stroke-width": 2.4,
                color: color,
                "marker-end": "url(#arrow-head)",
              }, routesLayer);
            } else {
              const laneY = selectedTrip.direction === "TB_TO_HN" ? 195 : 275;
              const edgeA = a.city === "TB" ? 340 : 620;
              const edgeB = b.city === "TB" ? 340 : 620;
              const d = `M ${pA.x.toFixed(1)} ${pA.y.toFixed(1)} L ${edgeA} ${laneY} L ${edgeB} ${laneY} L ${pB.x.toFixed(1)} ${pB.y.toFixed(1)}`;
              el("path", {
                d,
                fill: "none",
                stroke: color,
                "stroke-width": 2.6,
                "stroke-dasharray": "6 4",
                color: color,
                "marker-end": "url(#arrow-head)",
              }, routesLayer);
            }
          }

          // Plot stop nodes
          stops.forEach((st) => {
            const pos = projectPoint(st.lat, st.lon);
            const fill = st.type === "START" ? "#0f172a" : st.type === "PICKUP" ? "#0284c7" : st.type === "DROPOFF" ? "#059669" : "#64748b";
            el("circle", { cx: pos.x, cy: pos.y, r: st.step === 0 ? 7 : 9, fill, stroke: "#ffffff", "stroke-width": 1.6 }, stopsLayer);
            if (st.step > 0) {
              const txt = el("text", { x: pos.x, y: pos.y + 3, "text-anchor": "middle", fill: "#ffffff", "font-size": 9, "font-weight": 700 }, stopsLayer);
              txt.textContent = String(st.step);
            }
          });
        } else {
          // Live 6-vehicle fleet mode: draw faint active route lines for moving vehicles + live vehicle pins
          for (const carId of CAR_ORDER) {
            const snap = getVehicleSnapshotAt(trips, carId, state.currentTimeMin);
            const carColor = CAR_COLORS[carId];
            if (snap.trip && snap.trip.repositioned && state.currentTimeMin >= snap.trip.start_time_min && state.currentTimeMin <= snap.trip.end_time_min) {
              const stops = snap.trip.stops;
              for (let i = 0; i < stops.length - 1; i++) {
                const a = stops[i];
                const b = stops[i + 1];
                if (a.city === b.city) {
                  const pA = projectPoint(a.lat, a.lon);
                  const pB = projectPoint(b.lat, b.lon);
                  el("line", {
                    x1: pA.x.toFixed(1),
                    y1: pA.y.toFixed(1),
                    x2: pB.x.toFixed(1),
                    y2: pB.y.toFixed(1),
                    stroke: carColor,
                    "stroke-width": 1.6,
                    opacity: 0.35,
                  }, routesLayer);
                }
              }
            }

            const pos = snap.x !== undefined ? { x: snap.x, y: snap.y } : projectPoint(snap.lat, snap.lon);
            const g = el("g", { transform: `translate(${pos.x.toFixed(1)}, ${pos.y.toFixed(1)})`, style: "cursor:pointer" }, vehLayer);
            g.addEventListener("click", () => {
              if (snap.trip) {
                state.selectedTripIdx = snap.trip.trip_idx;
                renderAllTripViews();
              }
            });

            el("circle", { r: 12, fill: carColor, stroke: "#ffffff", "stroke-width": 2.2 }, g);
            const seatLbl = el("text", { y: 3.5, "text-anchor": "middle", fill: "#ffffff", "font-size": 10, "font-weight": 800 }, g);
            seatLbl.textContent = String(snap.onboard);

            el("rect", { x: -24, y: -26, width: 48, height: 13, rx: 4, fill: "#0f172a", opacity: 0.88 }, g);
            const nameLbl = el("text", { y: -16.5, "text-anchor": "middle", fill: "#ffffff", "font-size": 8.5, "font-weight": 700 }, g);
            nameLbl.textContent = carId;
          }
        }
      }

      // 4. Render 6-vehicle status cards
      function renderFleetCards() {
        const trips = getActiveScenario().trips;
        const selectedTrip = trips[state.selectedTripIdx];
        const container = document.getElementById("fleet-cards");
        let moving = 0;

        container.innerHTML = CAR_ORDER.map((carId) => {
          const snap = getVehicleSnapshotAt(trips, carId, state.currentTimeMin);
          if (snap.trip && snap.trip.repositioned && state.currentTimeMin >= snap.trip.start_time_min && state.currentTimeMin <= snap.trip.end_time_min) {
            moving++;
          }
          const isSelected = selectedTrip && selectedTrip.car_id === carId;
          const dots = Array.from({ length: 6 }, (_, i) => `<span class="seat-dot ${i < snap.onboard ? "filled" : ""}"></span>`).join("");
          return `
            <button type="button" class="car-card" data-car="${carId}" data-active="${isSelected}" onclick="window.__selectCar('${carId}')">
              <span class="car-head">
                <span style="display:inline-flex;align-items:center;gap:0.35rem">
                  <span class="dot" style="background:${CAR_COLORS[carId]}"></span>
                  ${carId}
                </span>
                <span class="car-badge">${snap.onboard}/6 ghế</span>
              </span>
              <span class="car-meta">${escapeHtml(snap.status)}</span>
              <span class="seat-dots" aria-hidden="true">${dots}</span>
            </button>`;
        }).join("");

        document.getElementById("fleet-clock-label").textContent = minToHHMM(state.currentTimeMin);
        document.getElementById("active-cars-count").textContent = `${moving}/6 đang lăn bánh`;
      }

      window.__selectCar = function (carId) {
        const trips = getActiveScenario().trips;
        const snap = getVehicleSnapshotAt(trips, carId, state.currentTimeMin);
        if (snap.trip) {
          state.selectedTripIdx = snap.trip.trip_idx;
          renderAllTripViews();
        }
      };

      // 5. Render Trip Selector & Inspector
      function populateTripDropdown() {
        const trips = getActiveScenario().trips;
        const sel = document.getElementById("trip-select");
        sel.innerHTML = trips
          .map((tr) => {
            const dirTxt = tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB";
            return `<option value="${tr.trip_idx}">${String(tr.slot_hour).padStart(2, "0")}:00 ${dirTxt} · ${tr.car_id} (${tr.served_seats} khách)</option>`;
          })
          .join("");
        sel.value = String(state.selectedTripIdx);
      }

      function renderTripInspector() {
        const trips = getActiveScenario().trips;
        const tr = trips[state.selectedTripIdx] || trips[0];
        if (!tr) return;

        document.getElementById("trip-select").value = String(tr.trip_idx);

        const summary = document.getElementById("trip-inspector-summary");
        summary.innerHTML = `
          <div>Xe &amp; Giờ thực tế<strong>${tr.car_id} · ${minToHHMM(tr.start_time_min)}→${minToHHMM(tr.end_time_min)}</strong></div>
          <div>Trễ dây chuyền<strong>${tr.cascade_delay_min.toFixed(1)} phút</strong></div>
          <div>Quãng đường (Rỗng)<strong>${tr.total_km.toFixed(2)} km (${tr.deadhead_km.toFixed(2)})</strong></div>
          <div>Chi phí chuyến<strong>${fmtVnd(tr.operating_cost_vnd)} đ</strong></div>
          <div>Đi vòng TB / P95<strong>${tr.trip_avg_excess_min.toFixed(1)} / ${tr.trip_p95_excess_min.toFixed(1)} p</strong></div>
          <div>Khách / Bị từ chối<strong>${tr.served_seats} / ${tr.rejected_seats} ghế</strong></div>
        `;

        const seqEl = document.getElementById("trip-stop-seq");
        seqEl.textContent = tr.stop_sequence
          ? `Lộ trình: START → ${tr.stop_sequence}`
          : tr.repositioned
          ? "Chuyến điều rỗng cân bằng đội xe (0 khách)"
          : "Nghỉ tại bãi (0 khách, đầu kia đủ xe)";

        const listEl = document.getElementById("trip-stop-list");
        listEl.innerHTML = tr.stops
          .map(
            (st) => `
          <li class="stop-item">
            <span class="stop-code ${st.type}">${escapeHtml(st.code)}</span>
            <span style="min-inline-size:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
              <strong>${escapeHtml(st.point_id)}</strong> (${escapeHtml(st.area)})
              ${st.seats > 0 ? `· ${st.seats} ghế` : ""}
            </span>
            <span style="font-family:var(--font-mono);color:var(--text-secondary)">
              ${minToHHMM(st.arrival_min)} · [${st.onboard_after}/6]
            </span>
          </li>`
          )
          .join("");
      }

      // 6. Render 6-Vehicle Gantt Timeline (240..1440 min -> 0%..100%)
      function renderGantt() {
        const container = document.getElementById("gantt-container");
        const trips = getActiveScenario().trips;
        const minT = 240;
        const maxT = 1440;
        const span = maxT - minT;
        const pct = (t) => Math.max(0, Math.min(100, ((t - minT) / span) * 100));

        const ticks = [4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24]
          .map((h) => `<span class="gantt-tick" style="left:${pct(h * 60)}%">${String(h).padStart(2, "0")}:00</span>`)
          .join("");

        const peak1Left = pct(420);
        const peak1Width = pct(540) - peak1Left;
        const peak2Left = pct(990);
        const peak2Width = pct(1140) - peak2Left;

        const rowsHtml = CAR_ORDER.map((carId) => {
          const carTrips = trips.filter((tr) => tr.car_id === carId && tr.repositioned);
          const barsHtml = carTrips
            .map((tr) => {
              const barLeft = pct(tr.start_time_min);
              const barWidth = Math.max(1.2, pct(tr.end_time_min) - barLeft);
              const prepWidth = Math.max(0.4, pct(tr.end_time_min + 20) - pct(tr.end_time_min));
              let delayHtml = "";
              if (tr.cascade_delay_min > 0.5) {
                const dLeft = pct(tr.scheduled_min);
                const dWidth = Math.max(0.4, barLeft - dLeft);
                delayHtml = `<span class="gantt-delay" style="left:${dLeft}%;width:${dWidth}%"></span>`;
              }
              const cls = tr.served_seats === 0 ? "empty-repos" : tr.direction === "TB_TO_HN" ? "dir-tb" : "dir-hn";
              const selCls = tr.trip_idx === state.selectedTripIdx ? "selected" : "";
              const lbl = `${String(tr.slot_hour).padStart(2, "0")}h (${tr.served_seats}g)`;
              return `
                ${delayHtml}
                <button type="button" class="gantt-bar-btn ${cls} ${selCls}" style="left:${barLeft}%;width:${barWidth}%"
                  onclick="window.__selectTrip(${tr.trip_idx})"
                  title="${carId}: ${String(tr.slot_hour).padStart(2, "0")}:00 ${tr.direction} (${minToHHMM(tr.start_time_min)}–${minToHHMM(tr.end_time_min)}, ${tr.served_seats} ghế)">
                  <span>${lbl}</span>
                </button>
                <span class="gantt-prep" style="left:${barLeft + barWidth}%;width:${prepWidth}%"></span>
              `;
            })
            .join("");

          return `
            <div class="gantt-row">
              <div class="gantt-car-label"><span class="dot" style="background:${CAR_COLORS[carId]}"></span>${carId}</div>
              <div class="gantt-track">
                <span class="peak-band" style="left:${peak1Left}%;width:${peak1Width}%"></span>
                <span class="peak-band" style="left:${peak2Left}%;width:${peak2Width}%"></span>
                ${barsHtml}
                <span class="gantt-playhead" style="left:${pct(state.currentTimeMin)}%"></span>
              </div>
            </div>`;
        }).join("");

        container.innerHTML = `
          <div class="gantt-axis">
            <span>Đội xe</span>
            <div class="gantt-axis-track">${ticks}</div>
          </div>
          <div class="gantt-rows">${rowsHtml}</div>
        `;
      }

      window.__selectTrip = function (tripIdx) {
        state.selectedTripIdx = tripIdx;
        const tr = getActiveScenario().trips[tripIdx];
        if (tr) {
          state.currentTimeMin = Math.round(tr.start_time_min);
          document.getElementById("time-slider").value = String(state.currentTimeMin);
          document.getElementById("clock-display").textContent = minToHHMM(state.currentTimeMin);
        }
        renderAllTripViews();
      };

      // 7. Render Tables
      function renderTripsTable() {
        const trips = getActiveScenario().trips.filter((tr) => {
          if (state.filterCar !== "ALL" && tr.car_id !== state.filterCar) return false;
          if (state.filterDir !== "ALL" && tr.direction !== state.filterDir) return false;
          return true;
        });

        const tbody = document.getElementById("tbody-trips");
        tbody.innerHTML = trips
          .map((tr) => {
            const active = tr.trip_idx === state.selectedTripIdx ? "active-row" : "";
            const dirLabel = tr.direction === "TB_TO_HN" ? "TB → HN" : "HN → TB";
            const statusBadge = !tr.repositioned
              ? `<span class="badge-repos">Nghỉ tại bãi</span>`
              : tr.on_time_3h
              ? `<span class="badge-ok">Đạt ≤ 3h</span>`
              : `<span class="badge-late">Vượt (${Math.round(tr.cycle_with_prep_min)}p)</span>`;
            return `
              <tr class="${active}">
                <th scope="row">
                  <button type="button" class="btn btn-chip" onclick="window.__inspectFromTable(${tr.trip_idx})">
                    ${String(tr.slot_hour).padStart(2, "0")}:00
                  </button>
                </th>
                <td data-label="Chiều">${dirLabel}</td>
                <td data-label="Xe">${tr.car_id}</td>
                <td data-label="Thực tế">${minToHHMM(tr.start_time_min)} → ${minToHHMM(tr.end_time_min)}</td>
                <td data-label="Trễ DC (p)" class="num">${tr.cascade_delay_min.toFixed(1)}</td>
                <td data-label="Khách" class="num">${tr.served_seats}g (${tr.served_orders}đ)</td>
                <td data-label="Km (Rỗng)" class="num">${tr.total_km.toFixed(2)} (${tr.deadhead_km.toFixed(2)})</td>
                <td data-label="Chi phí (đ)" class="num">${fmtVnd(tr.operating_cost_vnd)}</td>
                <td data-label="Đi vòng TB / P95" class="num">${tr.trip_avg_excess_min.toFixed(1)} / ${tr.trip_p95_excess_min.toFixed(1)}</td>
                <td data-label="Chu kỳ 3h">${statusBadge}</td>
                <td data-label="Thứ tự dừng" style="font-family:var(--font-mono);font-size:0.75rem">${escapeHtml(tr.stop_sequence || "-")}</td>
              </tr>`;
          })
          .join("");
      }

      window.__inspectFromTable = function (tripIdx) {
        state.mapMode = "trip";
        syncMapModeButtons();
        window.__selectTrip(tripIdx);
        document.getElementById("dispatch-map").scrollIntoView({ behavior: "smooth", block: "nearest" });
      };

      function populatePaxTripFilter() {
        const trips = getActiveScenario().trips;
        const sel = document.getElementById("filter-pax-trip");
        const prev = sel.value;
        sel.innerHTML =
          `<option value="ALL">Tất cả đơn trong ngày</option>` +
          trips
            .filter((tr) => tr.served_orders > 0)
            .map((tr) => `<option value="${tr.trip_id}">${String(tr.slot_hour).padStart(2, "0")}:00 ${tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB"} (${tr.car_id})</option>`)
            .join("");
        sel.value = prev && [...sel.options].some((o) => o.value === prev) ? prev : "ALL";
        state.filterPaxTrip = sel.value;
      }

      function renderPaxTable() {
        const trips = getActiveScenario().trips;
        const q = state.filterPaxSearch.trim().toLowerCase();
        const rows = [];

        for (const tr of trips) {
          if (state.filterPaxTrip !== "ALL" && tr.trip_id !== state.filterPaxTrip) continue;
          for (const px of tr.passengers) {
            if (
              q &&
              !px.request_id.toLowerCase().includes(q) &&
              !px.pickup_area.toLowerCase().includes(q) &&
              !px.dropoff_area.toLowerCase().includes(q) &&
              !px.car_id.toLowerCase().includes(q)
            ) {
              continue;
            }
            rows.push(px);
          }
        }

        document.getElementById("tbody-pax").innerHTML = rows
          .map(
            (px) => `
          <tr>
            <th scope="row">${escapeHtml(px.request_id)}</th>
            <td data-label="Lượt & Xe">${String(px.slot_hour).padStart(2, "0")}:00 ${px.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB"} · ${px.car_id}</td>
            <td data-label="Ghế" class="num">${px.seats}</td>
            <td data-label="Điểm đón">${escapeHtml(px.pickup_id)} (${escapeHtml(px.pickup_area)})</td>
            <td data-label="Điểm trả">${escapeHtml(px.dropoff_id)} (${escapeHtml(px.dropoff_area)})</td>
            <td data-label="Lên → Xuống">${minToHHMM(px.estimated_pickup_min)} → ${minToHHMM(px.estimated_dropoff_min)}</td>
            <td data-label="Direct (p)" class="num">${px.direct_time_min.toFixed(1)}</td>
            <td data-label="Ngồi (p)" class="num">${px.ride_time_min.toFixed(1)}</td>
            <td data-label="Đi vòng (p)" class="num">${px.excess_ride_min.toFixed(1)}</td>
            <td data-label="Hệ số" class="num">${px.detour_factor.toFixed(3)}×</td>
          </tr>`
          )
          .join("");
      }

      function renderBenchTable() {
        const bench = DATA.benchmark[state.benchLoad] || DATA.benchmark.ALL;
        document.getElementById("tbody-bench").innerHTML = bench.kpis
          .map(
            (k) => `
          <tr>
            <th scope="row">${escapeHtml(k.label)}</th>
            <td data-label="Đơn vị">${escapeHtml(k.unit)}</td>
            <td data-label="S0 – AS-IS" class="num">${escapeHtml(k.values.S0.text)}</td>
            <td data-label="S1 – DARP chi phí" class="num">${escapeHtml(k.values.S1.text)}</td>
            <td data-label="S2 – DARP cân bằng" class="num">${escapeHtml(k.values.S2.text)}</td>
            <td data-label="Thay đổi S2 vs S0" class="num"><strong>${escapeHtml(k.delta_s2_s0)}</strong></td>
          </tr>`
          )
          .join("");
      }

      function syncMapModeButtons() {
        document.getElementById("view-fleet-btn").setAttribute("aria-pressed", String(state.mapMode === "fleet"));
        document.getElementById("view-trip-btn").setAttribute("aria-pressed", String(state.mapMode === "trip"));
      }

      function renderAllTripViews() {
        renderMap();
        renderFleetCards();
        renderTripInspector();
        renderGantt();
        renderTripsTable();
      }

      function switchScenario(scenId) {
        if (!DATA.scenarios[scenId]) return;
        state.scenario = scenId;
        document.body.setAttribute("data-scenario", scenId);
        const scMeta = DATA.scenarios[scenId].meta;

        document.querySelectorAll(".scenario-tab").forEach((tab) => {
          const isSel = tab.dataset.scen === scenId;
          tab.setAttribute("aria-selected", String(isSel));
          tab.tabIndex = isSel ? 0 : -1;
          tab.toggleAttribute("focusgroupstart", isSel);
        });

        document.getElementById("active-scenario-pill").textContent = `Kịch bản: ${scMeta.name}`;

        populateTripDropdown();
        populatePaxTripFilter();
        renderDailyKPIs();
        renderAllTripViews();
        renderPaxTable();
        announce(`Đã chuyển sang kịch bản ${scMeta.name}`);
      }

      // Keyboard-accessible tablist helper (focusgroup progressive enhancement + arrow key fallback)
      function bindTablist(tablistSelector, onSelect) {
        const tablist = document.querySelector(tablistSelector);
        const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));

        tablist.addEventListener("click", (e) => {
          const tab = e.target.closest('[role="tab"]');
          if (!tab) return;
          onSelect(tab, tabs);
        });

        tablist.addEventListener("keydown", (e) => {
          const current = e.target.closest('[role="tab"]');
          if (!current) return;
          const idx = tabs.indexOf(current);
          let nextIdx = null;
          if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
          else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
          else if (e.key === "Home") nextIdx = 0;
          else if (e.key === "End") nextIdx = tabs.length - 1;
          if (nextIdx !== null) {
            e.preventDefault();
            const target = tabs[nextIdx];
            target.focus();
            target.scrollIntoView({ block: "nearest", inline: "nearest" });
            onSelect(target, tabs);
          }
        });
      }

      function selectDataTab(tab, allTabs) {
        const panelMap = {
          "tab-trips": "panel-trips",
          "tab-pax": "panel-pax",
          "tab-bench": "panel-bench",
        };
        const targetId = panelMap[tab.id];
        allTabs.forEach((t) => {
          const sel = t === tab;
          t.setAttribute("aria-selected", String(sel));
          t.tabIndex = sel ? 0 : -1;
          t.toggleAttribute("focusgroupstart", sel);
        });
        Object.entries(panelMap).forEach(([tid, pid]) => {
          const panel = document.getElementById(pid);
          const isTarget = pid === targetId;
          if (isTarget) {
            panel.removeAttribute("hidden");
            panel.tabIndex = 0;
          } else {
            panel.setAttribute("hidden", "until-found");
            panel.removeAttribute("tabindex");
          }
        });
      }

      // Playback animation loop
      function tick(ts) {
        if (!state.playing) return;
        if (lastTs === null) lastTs = ts;
        const dtSec = (ts - lastTs) / 1000.0;
        lastTs = ts;

        state.currentTimeMin += dtSec * state.speed;
        if (state.currentTimeMin >= 1440) {
          state.currentTimeMin = 240;
        }
        const rounded = Math.round(state.currentTimeMin);
        document.getElementById("time-slider").value = String(rounded);
        document.getElementById("clock-display").textContent = minToHHMM(rounded);
        renderMap();
        renderFleetCards();
        document.querySelectorAll(".gantt-playhead").forEach((ph) => {
          ph.style.left = `${((state.currentTimeMin - 240) / 1200) * 100}%`;
        });
        animFrameId = requestAnimationFrame(tick);
      }

      function togglePlay(forceState) {
        state.playing = typeof forceState === "boolean" ? forceState : !state.playing;
        const btn = document.getElementById("play-toggle-btn");
        btn.setAttribute("aria-pressed", String(state.playing));
        btn.textContent = state.playing ? "⏸ Tạm dừng" : "▶ Phát mô phỏng";
        if (state.playing) {
          lastTs = null;
          animFrameId = requestAnimationFrame(tick);
        } else if (animFrameId) {
          cancelAnimationFrame(animFrameId);
          animFrameId = null;
        }
      }

      // Wire events
      bindTablist(".scenario-tablist", (tab) => switchScenario(tab.dataset.scen));
      bindTablist(".tablist-row", (tab, allTabs) => selectDataTab(tab, allTabs));

      // Support hidden="until-found" find-in-page auto reveal
      ["panel-trips", "panel-pax", "panel-bench"].forEach((pid) => {
        const panel = document.getElementById(pid);
        panel.addEventListener("beforematch", () => {
          const tabId = panel.getAttribute("aria-labelledby");
          const tab = document.getElementById(tabId);
          const allTabs = Array.from(document.querySelectorAll(".tablist-row [role='tab']"));
          if (tab) selectDataTab(tab, allTabs);
        });
      });

      document.getElementById("play-toggle-btn").addEventListener("click", () => togglePlay());
      document.getElementById("speed-select").addEventListener("change", (e) => {
        state.speed = Number(e.target.value);
      });
      document.getElementById("time-slider").addEventListener("input", (e) => {
        state.currentTimeMin = Number(e.target.value);
        document.getElementById("clock-display").textContent = minToHHMM(state.currentTimeMin);
        renderMap();
        renderFleetCards();
        document.querySelectorAll(".gantt-playhead").forEach((ph) => {
          ph.style.left = `${((state.currentTimeMin - 240) / 1200) * 100}%`;
        });
      });

      document.querySelectorAll(".jump-time-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.currentTimeMin = Number(btn.dataset.min);
          document.getElementById("time-slider").value = String(state.currentTimeMin);
          document.getElementById("clock-display").textContent = minToHHMM(state.currentTimeMin);
          renderMap();
          renderFleetCards();
          document.querySelectorAll(".gantt-playhead").forEach((ph) => {
            ph.style.left = `${((state.currentTimeMin - 240) / 1200) * 100}%`;
          });
        });
      });

      document.getElementById("view-fleet-btn").addEventListener("click", () => {
        state.mapMode = "fleet";
        syncMapModeButtons();
        renderMap();
      });
      document.getElementById("view-trip-btn").addEventListener("click", () => {
        state.mapMode = "trip";
        syncMapModeButtons();
        renderMap();
      });
      document.getElementById("trip-select").addEventListener("change", (e) => {
        state.selectedTripIdx = Number(e.target.value);
        renderAllTripViews();
      });
      document.getElementById("filter-car").addEventListener("change", (e) => {
        state.filterCar = e.target.value;
        renderTripsTable();
      });
      document.getElementById("filter-dir").addEventListener("change", (e) => {
        state.filterDir = e.target.value;
        renderTripsTable();
      });
      document.getElementById("filter-pax-trip").addEventListener("change", (e) => {
        state.filterPaxTrip = e.target.value;
        renderPaxTable();
      });
      document.getElementById("filter-pax-search").addEventListener("input", (e) => {
        state.filterPaxSearch = e.target.value;
        renderPaxTable();
      });
      document.getElementById("filter-bench-load").addEventListener("change", (e) => {
        state.benchLoad = e.target.value;
        renderBenchTable();
      });

      // Init
      initMapBase();
      renderBenchTable();
      switchScenario("S2");
    })();
  </script>
</body>
</html>
"""


def build_static_html(out_path: Path | None = None) -> Path:
    payload = {
        "depots": {"TB": DEPOT_TB, "HN": DEPOT_HN},
        "geo": load_geo_polygons(),
        "scenarios": load_sample_day_scenarios(),
        "benchmark": load_benchmark_stats(),
    }
    json_str = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__DARP_JSON__", json_str)

    target = out_path or (WEB_DIR / "index.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    return target


if __name__ == "__main__":
    out = build_static_html()
    print(f"Built static dispatch viewer at: {out} ({out.stat().st_size / 1024:.1f} KB)")
