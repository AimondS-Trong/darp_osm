from __future__ import annotations

import csv
import json
import math
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
GEO_DIR = DATA_DIR / "geo"
GENERATED_DIR = DATA_DIR / "generated"
RESULTS_DIR = DATA_DIR / "results"
WEB_DIR = PROJECT_ROOT / "web"

DEPOT_TB = {
    "point_id": "DEPOT_TB",
    "city": "TB",
    "area": "Bãi xe TP Thái Bình",
    "street": "TP Thái Bình",
    "lat": 20.446300,
    "lon": 106.336600,
}
DEPOT_HN = {
    "point_id": "DEPOT_HN",
    "city": "HN",
    "area": "Bãi xe Nội thành Hà Nội",
    "street": "Nội thành Hà Nội",
    "lat": 20.980500,
    "lon": 105.841500,
}

PRESET_FILES = [
    ("MEDIUM_2026", "day_MEDIUM_seed_2026.json"),
    ("LOW_2026", "day_LOW_seed_2026.json"),
    ("HIGH_2026", "day_HIGH_seed_2026.json"),
    ("HIGH_2034", "day_HIGH_seed_2034.json"),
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
    return {
        "TB": [
            {
                "name": feat.get("properties", {}).get("name", "TP Thái Bình"),
                "rings": _extract_polygon_rings(feat["geometry"], max_pts=70),
            }
            for feat in tb_raw.get("features", [])
        ],
        "HN": [
            {
                "name": feat.get("properties", {}).get("name", "Quận Hà Nội"),
                "rings": _extract_polygon_rings(feat["geometry"], max_pts=45),
            }
            for feat in hn_raw.get("features", [])
        ],
    }


def load_point_pool() -> dict[str, list[dict]]:
    raw = json.loads((GENERATED_DIR / "point_pool.json").read_text(encoding="utf-8"))
    out: dict[str, list[dict]] = {"TB": [], "HN": []}
    for city in ("TB", "HN"):
        for pt in raw[city]:
            out[city].append(
                {
                    "point_id": pt["point_id"],
                    "city": city,
                    "area": pt.get("area", ""),
                    "street": pt.get("street", ""),
                    "lat": round(float(pt["lat"]), 6),
                    "lon": round(float(pt["lon"]), 6),
                }
            )
    return out


def load_preset_days() -> dict[str, list]:
    """Load real generated day datasets in compact tuple format for fast static HTML embedding."""
    presets: dict[str, list] = {}
    for key, fname in PRESET_FILES:
        raw = json.loads((GENERATED_DIR / fname).read_text(encoding="utf-8"))
        compact = []
        for o in raw["orders"]:
            compact.append(
                [
                    o["request_id"],
                    o["direction"],
                    int(o["slot_hour"]),
                    int(o["booking_time_min"]),
                    int(o["seats"]),
                    o["pickup"]["point_id"],
                    o["dropoff"]["point_id"],
                    round(float(o["direct_time_min"]), 2),
                ]
            )
        presets[key] = compact
    return presets


def load_presolved_medium_2026() -> dict[str, list[dict]]:
    """Reconstruct exact official 32-trip schedules for MEDIUM_2026 across S0, S1, S2."""
    day_data = json.loads((GENERATED_DIR / "day_MEDIUM_seed_2026.json").read_text(encoding="utf-8"))
    order_map = {o["request_id"]: o for o in day_data["orders"]}

    trip_rows = list(csv.DictReader(open(RESULTS_DIR / "nhat_ky_32_luot_mau.csv", encoding="utf-8-sig")))
    pax_rows = list(csv.DictReader(open(RESULTS_DIR / "kpi_hanh_khach_mau.csv", encoding="utf-8-sig")))

    pax_by_trip: dict[tuple[str, int, str], list[dict]] = {}
    for p in pax_rows:
        pax_by_trip.setdefault((p["scenario"], int(p["slot_hour"]), p["direction"]), []).append(p)

    trips_by_scen: dict[str, list[dict]] = {"S0": [], "S1": [], "S2": []}
    for t in trip_rows:
        trips_by_scen[t["scenario"]].append(t)

    out: dict[str, list[dict]] = {}
    for sc in ("S0", "S1", "S2"):
        car_pid = {
            "XE_TB_1": "DEPOT_TB",
            "XE_TB_2": "DEPOT_TB",
            "XE_TB_3": "DEPOT_TB",
            "XE_HN_1": "DEPOT_HN",
            "XE_HN_2": "DEPOT_HN",
            "XE_HN_3": "DEPOT_HN",
        }
        sorted_trips = sorted(
            trips_by_scen[sc],
            key=lambda r: (int(r["slot_hour"]), 0 if r["direction"] == "TB_TO_HN" else 1),
        )
        reconstructed: list[dict] = []
        for t in sorted_trips:
            slot_hour = int(t["slot_hour"])
            direction = t["direction"]
            car_id = t["car_id"]
            repositioned = t["repositioned"].strip().lower() == "true"
            start_pid = car_pid[car_id]

            plist = pax_by_trip.get((sc, slot_hour, direction), [])
            seq_tokens = [tok.strip() for tok in t["stop_sequence"].split("->") if tok.strip()]

            stops: list[dict] = [
                {
                    "step": 0,
                    "code": "START",
                    "type": "START",
                    "requestId": "-",
                    "seats": 0,
                    "pid": start_pid,
                    "arrivalMin": round(float(t["start_time_min"]), 2),
                    "onboardAfter": 0,
                }
            ]

            onboard = 0
            stop_seq_pairs: list[list] = []
            for step_num, tok in enumerate(seq_tokens, start=1):
                is_pickup = tok.startswith("P")
                pos = int(tok[1:])
                p_row = plist[pos]
                src = order_map[p_row["request_id"]]
                seats = int(p_row["seats"])
                if is_pickup:
                    onboard += seats
                    pid = src["pickup"]["point_id"]
                    arr = round(float(p_row["estimated_pickup_min"]), 2)
                    stop_seq_pairs.append(["PICKUP", pos])
                else:
                    onboard -= seats
                    pid = src["dropoff"]["point_id"]
                    arr = round(float(p_row["estimated_dropoff_min"]), 2)
                    stop_seq_pairs.append(["DROPOFF", pos])

                stops.append(
                    {
                        "step": step_num,
                        "code": tok,
                        "type": "PICKUP" if is_pickup else "DROPOFF",
                        "requestId": p_row["request_id"],
                        "seats": seats,
                        "pid": pid,
                        "arrivalMin": arr,
                        "onboardAfter": onboard,
                    }
                )

            if len(plist) == 0 and repositioned:
                dest_pid = "DEPOT_HN" if direction == "TB_TO_HN" else "DEPOT_TB"
                stops.append(
                    {
                        "step": 1,
                        "code": "REPOS",
                        "type": "REPOSITION",
                        "requestId": "-",
                        "seats": 0,
                        "pid": dest_pid,
                        "arrivalMin": round(float(t["end_time_min"]), 2),
                        "onboardAfter": 0,
                    }
                )
                end_pid = dest_pid
            elif len(stops) > 1:
                end_pid = stops[-1]["pid"]
            else:
                end_pid = start_pid

            if repositioned:
                car_pid[car_id] = end_pid

            reconstructed.append(
                {
                    "tripKey": f"{slot_hour}_{direction}",
                    "slotHour": slot_hour,
                    "direction": direction,
                    "carId": car_id,
                    "scheduledMin": float(t["scheduled_min"]),
                    "prevReadyMin": float(t["prev_ready_min"]),
                    "startTimeMin": float(t["start_time_min"]),
                    "endTimeMin": float(t["end_time_min"]),
                    "cascadeDelayMin": float(t["cascade_delay_min"]),
                    "durationMin": float(t["duration_min"]),
                    "cycleWithPrepMin": float(t["cycle_with_prep_min"]),
                    "onTime3h": int(t["on_time_3h"]),
                    "repositioned": repositioned,
                    "usedSeats": int(t["served_seats"]),
                    "rejectedSeats": int(t["rejected_seats"]),
                    "totalKm": float(t["total_km"]),
                    "deadheadKm": float(t["deadhead_km"]),
                    "costVnd": float(t["operating_cost_vnd"]),
                    "avgExcess": float(t["trip_avg_excess_min"]),
                    "p95Excess": float(t["trip_p95_excess_min"]),
                    "orderIds": [p["request_id"] for p in plist],
                    "stopSeq": stop_seq_pairs,
                    "stops": stops,
                }
            )
        out[sc] = reconstructed
    return out


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Bảng Điều phối &amp; Routing Xe ghép DARP</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" crossorigin="">
  <style>
    :root {
      color-scheme: light;
      --bg-page: #f1f5f9;
      --bg-surface: #ffffff;
      --bg-subtle: #f8fafc;
      --text-primary: #0f172a;
      --text-secondary: #475569;
      --text-muted: #64748b;
      --border-light: #cbd5e1;
      --border-subtle: #e2e8f0;
      --accent: #059669;
      --accent-soft: #ecfdf5;
      --focus-ring: #1d4ed8;
      --danger: #dc2626;
      --peak-bg: rgba(245, 158, 11, 0.14);
      --peak-border: rgba(217, 119, 6, 0.45);
      --radius-sm: 6px;
      --radius-md: 10px;
      --radius-lg: 14px;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.06);
      --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    *, *::before, *::after {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      font-family: var(--font-sans);
      background: var(--bg-page);
      color: var(--text-primary);
      line-height: 1.45;
      min-block-size: 100dvh;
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
      z-index: 2000;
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

    button, input, select {
      font: inherit;
      color: inherit;
    }

    /* 2-Column Workspace: Map + Timeline (Left) | Side Menu (Right) */
    .console-shell {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 420px;
      gap: 1rem;
      max-inline-size: 1680px;
      margin-inline: auto;
      padding: 0.9rem;
      min-block-size: 100dvh;
      align-items: start;
    }

    @media (width < 1040px) {
      .console-shell {
        grid-template-columns: minmax(0, 1fr);
      }
    }

    .map-column {
      display: grid;
      gap: 0.85rem;
      min-inline-size: 0;
    }

    .side-menu {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 1rem;
      box-shadow: var(--shadow-sm);
      display: grid;
      gap: 0.85rem;
      min-inline-size: 0;
      position: sticky;
      inset-block-start: 0.9rem;
      max-block-size: calc(100dvh - 1.8rem);
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
    }

    @media (width < 1040px) {
      .side-menu {
        position: static;
        max-block-size: none;
      }
    }

    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 0.95rem;
      box-shadow: var(--shadow-sm);
      min-inline-size: 0;
    }

    .map-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 0.6rem;
      margin-block-end: 0.65rem;
    }

    .map-header h1,
    .map-header h2 {
      margin: 0;
      font-size: clamp(1.05rem, 1.6vw, 1.28rem);
      line-height: 1.25;
    }

    .filter-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.4rem;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      padding-block: 0.25rem;
      padding-inline: 0.65rem;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      background: var(--bg-subtle);
      border: 1px solid var(--border-light);
      color: var(--text-secondary);
    }

    .pill-active {
      background: var(--accent-soft);
      border-color: var(--accent);
      color: var(--accent);
    }

    .map-frame {
      border: 1px solid var(--border-light);
      border-radius: var(--radius-md);
      overflow: hidden;
      background: #e2e8f0;
    }

    #dispatch-map {
      inline-size: 100%;
      block-size: clamp(410px, 56dvh, 580px);
      z-index: 1;
    }

    .stop-pin {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      inline-size: 24px;
      block-size: 24px;
      border-radius: 50%;
      color: #ffffff;
      font-size: 11px;
      font-weight: 800;
      border: 2px solid #ffffff;
      box-shadow: 0 2px 6px rgba(15, 23, 42, 0.38);
    }

    .depot-pin {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 2px 7px;
      border-radius: 6px;
      background: #0f172a;
      color: #ffffff;
      font-size: 10px;
      font-weight: 800;
      border: 2px solid #ffffff;
      box-shadow: 0 2px 6px rgba(15, 23, 42, 0.35);
      white-space: nowrap;
    }

    .map-legend {
      display: flex;
      flex-wrap: wrap;
      gap: 0.55rem 1rem;
      margin-block-start: 0.55rem;
      font-size: 0.76rem;
      color: var(--text-secondary);
    }

    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
    }

    .dot {
      inline-size: 9px;
      block-size: 9px;
      border-radius: 50%;
      display: inline-block;
      flex: none;
    }

    /* Timeline (Gantt 6 xe, mỗi giờ 1 tuyến) */
    .gantt-card {
      display: grid;
      gap: 0.6rem;
    }

    .gantt-scroller {
      overflow-x: auto;
      scrollbar-gutter: stable;
      padding-block-end: 0.2rem;
    }

    .gantt-inner {
      min-inline-size: 820px;
      display: grid;
      gap: 0.32rem;
    }

    .gantt-axis {
      display: grid;
      grid-template-columns: 88px 1fr;
      align-items: end;
      font-size: 0.72rem;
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
      display: grid;
      gap: 0.32rem;
    }

    .gantt-row {
      display: grid;
      grid-template-columns: 88px 1fr;
      align-items: center;
      gap: 0.4rem;
    }

    .gantt-row.dimmed {
      opacity: 0.35;
    }

    .gantt-car-label {
      font-size: 0.79rem;
      font-weight: 800;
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

    .gantt-gridline {
      position: absolute;
      inset-block: 0;
      inline-size: 1px;
      background: rgba(203, 213, 225, 0.55);
      pointer-events: none;
    }

    .peak-band {
      position: absolute;
      inset-block: 0;
      background: var(--peak-bg);
      border-inline: 1px dashed var(--peak-border);
      pointer-events: none;
    }

    .gantt-bar {
      position: absolute;
      inset-block: 3px;
      border: 1px solid rgba(15, 23, 42, 0.25);
      border-radius: 4px;
      padding-inline: 4px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.69rem;
      font-weight: 700;
      color: #ffffff;
      cursor: pointer;
      overflow: hidden;
      white-space: nowrap;
      min-inline-size: 20px;
    }

    .gantt-bar.dir-tb { background: #0284c7; }
    .gantt-bar.dir-hn { background: #7c3aed; }
    .gantt-bar.empty-repos { background: #64748b; }
    .gantt-bar[aria-pressed="true"] {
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

    /* Route Details Panel below Timeline */
    .route-details-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 0.75rem;
    }

    .route-card {
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.75rem;
      background: var(--bg-subtle);
      display: grid;
      gap: 0.45rem;
    }

    .route-card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.5rem;
      font-weight: 700;
      font-size: 0.86rem;
    }

    .route-stats {
      display: flex;
      flex-wrap: wrap;
      gap: 0.35rem 0.8rem;
      font-size: 0.77rem;
      color: var(--text-secondary);
    }

    .seq-code {
      font-family: var(--font-mono);
      font-size: 0.74rem;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      padding: 0.32rem 0.5rem;
      border-radius: var(--radius-sm);
      overflow-x: auto;
      white-space: nowrap;
    }

    .stop-mini-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.25rem;
      max-block-size: 185px;
      overflow-y: auto;
      scrollbar-gutter: stable;
    }

    .stop-mini-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.5rem;
      font-size: 0.76rem;
      padding: 0.24rem 0.45rem;
      border-radius: 4px;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
    }

    /* Side Menu Sections */
    .side-section {
      display: grid;
      gap: 0.55rem;
      padding-block-end: 0.8rem;
      border-block-end: 1px solid var(--border-subtle);
    }

    .side-section:last-child {
      padding-block-end: 0;
      border-block-end: 0;
    }

    .section-title {
      margin: 0;
      font-size: 0.93rem;
      font-weight: 700;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.5rem;
    }

    .stats-strip {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.45rem;
    }

    .stat-box {
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 0.42rem 0.52rem;
      display: grid;
      gap: 0.1rem;
    }

    .stat-label {
      font-size: 0.71rem;
      font-weight: 600;
      color: var(--text-secondary);
    }

    .stat-val {
      font-size: 0.89rem;
      font-weight: 800;
      font-variant-numeric: tabular-nums;
    }

    .booking-form {
      display: grid;
      gap: 0.6rem;
    }

    fieldset {
      border: 1px solid var(--border-light);
      border-radius: var(--radius-sm);
      padding: 0.4rem 0.58rem 0.5rem;
      margin: 0;
      display: flex;
      flex-wrap: wrap;
      gap: 0.45rem 0.85rem;
      align-items: center;
    }

    legend {
      font-size: 0.76rem;
      font-weight: 700;
      color: var(--text-secondary);
      padding-inline: 0.25rem;
    }

    .radio-opt {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      min-block-size: 28px;
      font-size: 0.83rem;
      font-weight: 600;
      cursor: pointer;
    }

    .radio-opt input[type="radio"] {
      accent-color: var(--accent);
      inline-size: 16px;
      block-size: 16px;
      margin: 0;
    }

    .scenario-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.45rem;
      inline-size: 100%;
    }

    .scenario-box {
      display: flex;
      align-items: center;
      justify-content: center;
      min-block-size: 38px;
      padding-inline: 0.5rem;
      gap: 0.35rem;
      border: 1.5px solid var(--border-light);
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      font-size: 0.88rem;
      font-weight: 800;
    }

    .scenario-box:hover {
      background: #f1f5f9;
    }

    .scenario-box:has(input:checked) {
      border-color: var(--text-primary);
      background: var(--accent-soft);
      color: var(--accent);
      box-shadow: inset 0 0 0 1px var(--text-primary);
    }

    .scenario-box input[type="radio"] {
      accent-color: var(--accent);
      inline-size: 15px;
      block-size: 15px;
      margin: 0;
      cursor: pointer;
    }

    .scenario-box label {
      cursor: pointer;
      padding-block: 0.4rem;
      flex: 1 1 auto;
    }

    .field {
      display: flex;
      flex-direction: column;
      gap: 0.2rem;
    }

    .field label {
      font-size: 0.79rem;
      font-weight: 700;
      color: var(--text-secondary);
    }

    .field input[type="text"],
    .field input[list],
    .field select,
    .inline-select {
      inline-size: 100%;
      min-block-size: 36px;
      padding-block: 0.3rem;
      padding-inline: 0.55rem;
      border: 1px solid #64748b;
      border-radius: var(--radius-sm);
      background: var(--bg-surface);
      font-size: 0.86rem;
    }

    .inline-select {
      inline-size: auto;
      min-block-size: 30px;
      padding-block: 0.15rem;
      padding-inline: 0.45rem;
      font-size: 0.8rem;
    }

    .field input:user-invalid {
      border-color: var(--danger);
      background: #fef2f2;
    }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.35rem;
      min-block-size: 35px;
      min-inline-size: 35px;
      padding-block: 0.32rem;
      padding-inline: 0.72rem;
      border-radius: var(--radius-sm);
      border: 1px solid var(--border-light);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-size: 0.81rem;
      font-weight: 700;
      cursor: pointer;
    }

    .btn:hover {
      background: #e2e8f0;
    }

    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }

    .btn-primary:hover {
      filter: brightness(0.92);
      background: var(--accent);
    }

    .btn-route {
      inline-size: 100%;
      min-block-size: 42px;
      background: #0f172a;
      border-color: #0f172a;
      color: #ffffff;
      font-size: 0.9rem;
    }

    .btn-route:hover {
      background: #1e293b;
    }

    .btn-route[aria-busy="true"] {
      opacity: 0.75;
      cursor: progress;
    }

    .btn-sm {
      min-block-size: 28px;
      min-inline-size: 28px;
      padding-block: 0.15rem;
      padding-inline: 0.5rem;
      font-size: 0.74rem;
    }

    .form-actions {
      display: flex;
      gap: 0.45rem;
      flex-wrap: wrap;
    }

    .form-actions .btn-primary {
      flex: 1 1 auto;
    }

    .form-error {
      margin: 0;
      font-size: 0.78rem;
      font-weight: 600;
      color: var(--danger);
      min-block-size: 1.1em;
    }

    .order-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.32rem;
      max-block-size: 170px;
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
    }

    .order-item {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 0.35rem;
      align-items: center;
      padding: 0.36rem 0.5rem;
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      font-size: 0.75rem;
    }

    .order-title {
      font-weight: 700;
      display: flex;
      flex-wrap: wrap;
      gap: 0.3rem;
      align-items: center;
    }

    .order-sub {
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .status-chip {
      font-size: 0.69rem;
      font-weight: 700;
      padding: 0.08rem 0.38rem;
      border-radius: 999px;
      background: #e2e8f0;
      color: #334155;
    }

    .status-chip.routed {
      background: #dcfce7;
      color: #166534;
    }

    .status-chip.rejected {
      background: #fee2e2;
      color: #991b1b;
    }

    .fleet-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.45rem;
    }

    .car-card {
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.46rem 0.56rem;
      background: var(--bg-subtle);
      display: grid;
      gap: 0.24rem;
      text-align: start;
      cursor: pointer;
      min-block-size: 62px;
    }

    .car-card:hover {
      border-color: var(--border-light);
      background: #f1f5f9;
    }

    .car-card[aria-pressed="true"] {
      border-color: var(--text-primary);
      background: var(--accent-soft);
      box-shadow: inset 0 0 0 1px var(--text-primary);
    }

    .car-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.25rem;
      font-size: 0.81rem;
      font-weight: 800;
    }

    .seat-bar {
      display: inline-flex;
      gap: 3px;
      align-items: center;
    }

    .seat-slot {
      inline-size: 11px;
      block-size: 7px;
      border-radius: 2px;
      background: #cbd5e1;
    }

    .seat-slot.used {
      background: var(--car-color, var(--accent));
    }

    .car-meta {
      font-size: 0.72rem;
      color: var(--text-secondary);
      display: flex;
      justify-content: space-between;
      gap: 0.3rem;
    }

    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
      }
    }
  </style>
</head>
<body>
  <a href="#main-content" class="skip-link visually-hidden">Chuyển đến bản đồ điều phối</a>
  <div id="live-announcer" class="visually-hidden" aria-live="polite" aria-atomic="true"></div>

  <div class="console-shell">
    <main id="main-content" class="map-column" tabindex="-1">
      <section class="card" aria-labelledby="map-heading">
        <div class="map-header">
          <h1 id="map-heading">Bản đồ Đường bộ &amp; Lộ trình Xe ghép</h1>
          <div class="filter-bar">
            <button type="button" class="btn btn-sm" id="zoom-all-btn">Toàn tuyến</button>
            <button type="button" class="btn btn-sm" id="zoom-tb-btn">Thái Bình</button>
            <button type="button" class="btn btn-sm" id="zoom-hn-btn">Hà Nội</button>
            <span class="pill pill-active" id="map-filter-badge">Hiển thị: Tất cả 6 xe</span>
            <button type="button" class="btn btn-sm" id="show-all-cars-btn" hidden>Hiện tất cả</button>
          </div>
        </div>

        <div class="map-frame">
          <div id="dispatch-map" role="region" aria-label="Bản đồ đường phố tương tác và lộ trình xe"></div>
        </div>

        <div class="map-legend">
          <span class="legend-item"><span class="dot" style="background:#0f172a"></span> Bãi xe (Depot TB / HN)</span>
          <span class="legend-item"><span class="dot" style="background:#0284c7"></span> Điểm đón (P)</span>
          <span class="legend-item"><span class="dot" style="background:#059669"></span> Điểm trả (D)</span>
          <span class="legend-item"><span class="dot" style="background:#64748b"></span> Đơn chờ / Ngoài chuyến</span>
        </div>
      </section>

      <section class="card gantt-card" aria-labelledby="timeline-heading">
        <div class="map-header" style="margin-block-end:0">
          <h2 id="timeline-heading">Timeline Điều phối (Mỗi giờ 1 tuyến · 04:00 – 24:00)</h2>
          <div class="filter-bar">
            <label for="filter-hour-select" style="font-size:0.8rem;font-weight:700;color:var(--text-secondary)">Khung giờ</label>
            <select id="filter-hour-select" class="inline-select">
              <option value="ALL">Tất cả khung giờ</option>
            </select>
          </div>
        </div>
        <div class="gantt-scroller">
          <div class="gantt-inner" id="gantt-container"></div>
        </div>
        <div class="map-legend" style="margin-block-start:0">
          <span class="legend-item"><span class="dot" style="background:#0284c7"></span> Chiều TB → HN</span>
          <span class="legend-item"><span class="dot" style="background:#7c3aed"></span> Chiều HN → TB</span>
          <span class="legend-item"><span class="dot" style="background:#64748b"></span> Điều rỗng 0 khách</span>
          <span class="legend-item"><span class="dot" style="background:#f59e0b"></span> Trễ dây chuyền</span>
          <span class="legend-item"><span class="dot" style="background:#cbd5e1"></span> Nghỉ chuẩn bị 20p</span>
          <span class="legend-item"><span class="dot" style="background:rgba(245,158,11,0.55)"></span> Cao điểm HN</span>
        </div>
      </section>

      <section class="card" aria-labelledby="route-detail-heading">
        <div class="map-header" style="margin-block-end:0.6rem">
          <h2 id="route-detail-heading">Chi tiết Lộ trình Các lượt</h2>
          <span class="pill" id="algo-status-pill">Kịch bản: S2</span>
        </div>
        <div class="route-details-grid" id="route-details-grid"></div>
      </section>
    </main>

    <aside class="side-menu" aria-label="Bảng điều khiển nhận đơn và routing">
      <section class="side-section" aria-labelledby="preset-heading">
        <h2 id="preset-heading" class="section-title">Kịch bản dữ liệu có sẵn</h2>
        <div class="field">
          <label for="preset-day-select">Tập dữ liệu ngày</label>
          <select id="preset-day-select">
            <option value="MEDIUM_2026" selected>MEDIUM · seed 2026 (32 lượt chuẩn · 158 đơn)</option>
            <option value="LOW_2026">LOW · seed 2026 (103 đơn / 139 ghế)</option>
            <option value="HIGH_2026">HIGH · seed 2026 (198 đơn / 263 ghế)</option>
            <option value="HIGH_2034">HIGH · seed 2034 (Case Study · 183 đơn)</option>
            <option value="EMPTY">Trống (Tự nhập đơn)</option>
          </select>
        </div>
      </section>

      <section class="side-section" aria-labelledby="stats-heading">
        <h2 id="stats-heading" class="section-title">Thông số khách hàng hiện tại</h2>
        <div class="stats-strip" id="customer-stats">
          <div class="stat-box">
            <span class="stat-label">Đơn / Ghế</span>
            <span class="stat-val" id="stat-orders">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Đã xếp / Từ chối</span>
            <span class="stat-val" id="stat-assigned">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Tổng km / Chi phí</span>
            <span class="stat-val" id="stat-cost">0 km</span>
          </div>
        </div>
      </section>

      <section class="side-section" aria-labelledby="booking-heading">
        <h2 id="booking-heading" class="section-title">
          <span>Nhập địa chỉ khách</span>
          <span id="orders-count-badge" style="font-size:0.74rem;font-weight:600;color:var(--text-secondary)">0 đơn</span>
        </h2>
        <form id="booking-form" class="booking-form" aria-labelledby="booking-heading" novalidate>
          <div style="display:grid;grid-template-columns:1fr auto;gap:0.55rem;align-items:end">
            <fieldset>
              <legend>Chiều đi</legend>
              <span class="radio-opt">
                <input type="radio" id="dir-tb-hn" name="direction" value="TB_TO_HN" checked>
                <label for="dir-tb-hn">TB → HN</label>
              </span>
              <span class="radio-opt">
                <input type="radio" id="dir-hn-tb" name="direction" value="HN_TO_TB">
                <label for="dir-hn-tb">HN → TB</label>
              </span>
            </fieldset>
            <div class="field" style="min-inline-size:105px">
              <label for="slot-hour-select">Giờ chuyến</label>
              <select id="slot-hour-select" name="slot_hour"></select>
            </div>
          </div>

          <div class="field">
            <label for="pickup-input">Điểm đón</label>
            <input id="pickup-input" name="pickup" list="pickup-list" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false" placeholder="Chọn hoặc gõ mã điểm / tên đường..." required>
            <datalist id="pickup-list"></datalist>
          </div>

          <div class="field">
            <label for="dropoff-input">Điểm trả</label>
            <input id="dropoff-input" name="dropoff" list="dropoff-list" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false" placeholder="Chọn hoặc gõ mã điểm / quận..." required>
            <datalist id="dropoff-list"></datalist>
          </div>

          <div style="display:grid;grid-template-columns:auto 1fr;gap:0.6rem;align-items:end">
            <fieldset>
              <legend>Số ghế</legend>
              <span class="radio-opt"><input type="radio" id="seats-1" name="seats" value="1" checked><label for="seats-1">1</label></span>
              <span class="radio-opt"><input type="radio" id="seats-2" name="seats" value="2"><label for="seats-2">2</label></span>
              <span class="radio-opt"><input type="radio" id="seats-3" name="seats" value="3"><label for="seats-3">3</label></span>
            </fieldset>
            <div class="field">
              <label for="customer-name">Tên khách</label>
              <input id="customer-name" name="customer_name" type="text" autocomplete="name" placeholder="VD: Nguyễn Văn A">
            </div>
          </div>

          <p class="form-error" id="form-error" role="alert"></p>

          <div class="form-actions">
            <button type="submit" class="btn btn-primary">Thêm đơn khách</button>
            <button type="button" class="btn" id="add-sample-btn">+ Đơn mẫu</button>
            <button type="button" class="btn" id="clear-orders-btn">Xóa hết</button>
          </div>
        </form>

        <ul class="order-list" id="order-list" aria-label="Danh sách đơn khách theo bộ lọc"></ul>
      </section>

      <section class="side-section" aria-labelledby="fleet-heading">
        <h2 id="fleet-heading" class="section-title">
          <span>Tình trạng ghế mỗi xe</span>
          <span style="font-size:0.74rem;font-weight:600;color:var(--text-secondary)">Bấm xe để lọc</span>
        </h2>
        <div class="fleet-grid" id="fleet-cards"></div>
      </section>

      <section class="side-section" aria-labelledby="routing-heading">
        <h2 id="routing-heading" class="section-title">Hệ thống Routing</h2>
        <fieldset>
          <legend>Kịch bản</legend>
          <div class="scenario-grid">
            <span class="scenario-box"><input type="radio" id="algo-s0" name="algo" value="S0"><label for="algo-s0">S0</label></span>
            <span class="scenario-box"><input type="radio" id="algo-s1" name="algo" value="S1"><label for="algo-s1">S1</label></span>
            <span class="scenario-box"><input type="radio" id="algo-s2" name="algo" value="S2" checked><label for="algo-s2">S2</label></span>
          </div>
        </fieldset>
        <button type="button" class="btn btn-route" id="run-routing-btn">Thực hiện Routing</button>
      </section>
    </aside>
  </div>

  <script id="dispatch-data" type="application/json">__DISPATCH_JSON__</script>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" crossorigin=""></script>
  <script>
    (function () {
      "use strict";

      const DATA = JSON.parse(document.getElementById("dispatch-data").textContent);

      const SLOT_HOURS = Array.from({ length: 16 }, (_, i) => i + 4);
      const CAR_CONFIG = [
        { id: "XE_TB_1", initCity: "TB", color: "#0284c7", depot: DATA.depots.TB },
        { id: "XE_TB_2", initCity: "TB", color: "#0d9488", depot: DATA.depots.TB },
        { id: "XE_TB_3", initCity: "TB", color: "#2563eb", depot: DATA.depots.TB },
        { id: "XE_HN_1", initCity: "HN", color: "#7c3aed", depot: DATA.depots.HN },
        { id: "XE_HN_2", initCity: "HN", color: "#db2777", depot: DATA.depots.HN },
        { id: "XE_HN_3", initCity: "HN", color: "#ea580c", depot: DATA.depots.HN },
      ];
      const CAR_BY_ID = Object.fromEntries(CAR_CONFIG.map((c) => [c.id, c]));

      const MAX_SEATS = 6;
      const COST_PER_KM = 2500;
      const COST_PER_MIN = 500;
      const TOLL_PER_TRIP = 100000;
      const STOP_SERVICE_MIN = 3.0;
      const TURNAROUND_PREP_MIN = 20.0;
      const TARGET_CYCLE_MIN = 180.0;
      const SAFE_TRIP_MIN = 160.0;
      const SOFT_END_PENALTY_PER_MIN = 5000;
      const HN_PEAK_WINDOWS = [[420, 540], [990, 1140]];
      const HN_PEAK_MULT = 1.20;

      const OSRM_ROUTE_CACHE = new Map();

      const state = {
        preset: "MEDIUM_2026",
        isDirty: false,
        orders: [],
        trips: [],
        selectedCar: null,
        selectedTripKey: null,
        filterHour: "7",
        algo: "S2",
        nextOrderSeq: 1,
        roadSource: "osrm",
        isPresolvedMode: true,
      };

      const POINT_BY_LABEL = new Map();
      const POINT_BY_ID = new Map();

      function formatPointOption(pt) {
        const streetPart = pt.street ? `${pt.street}, ` : "";
        return `${pt.point_id} — ${streetPart}${pt.area}`;
      }

      function indexPoints() {
        POINT_BY_ID.set("DEPOT_TB", DATA.depots.TB);
        POINT_BY_ID.set("DEPOT_HN", DATA.depots.HN);
        for (const city of ["TB", "HN"]) {
          for (const pt of DATA.pool[city]) {
            const label = formatPointOption(pt);
            POINT_BY_LABEL.set(label.toLowerCase(), pt);
            POINT_BY_ID.set(pt.point_id.toUpperCase(), pt);
          }
        }
      }

      function resolvePointInput(rawVal, city) {
        const q = String(rawVal || "").trim().toLowerCase();
        if (!q) return null;
        if (POINT_BY_LABEL.has(q)) {
          const p = POINT_BY_LABEL.get(q);
          return p.city === city ? p : null;
        }
        const idPart = q.split("—")[0].trim().toUpperCase();
        if (POINT_BY_ID.has(idPart)) {
          const p = POINT_BY_ID.get(idPart);
          return p.city === city ? p : null;
        }
        return DATA.pool[city].find((pt) => formatPointOption(pt).toLowerCase().includes(q)) || null;
      }

      function minToHHMM(m) {
        const total = Math.max(0, Math.round(m));
        const hh = Math.floor(total / 60);
        const mm = total % 60;
        return String(hh).padStart(2, "0") + ":" + String(mm).padStart(2, "0");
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

      // Initialize Leaflet Map (Google Maps default + Carto + Esri)
      const googleLayer = L.tileLayer("https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}", {
        maxZoom: 20,
        attribution: "&copy; Google Maps",
      });
      const cartoLayer = L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap &copy; CARTO",
      });
      const esriLayer = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
        maxZoom: 19,
        attribution: "&copy; Esri",
      });

      const map = L.map("dispatch-map", {
        center: [20.73, 106.08],
        zoom: 10,
        layers: [googleLayer],
      });

      L.control.layers(
        {
          "Google Maps (Đường bộ)": googleLayer,
          "Carto Voyager (Sáng rõ)": cartoLayer,
          "Esri Street Map": esriLayer,
        },
        null,
        { position: "topright" }
      ).addTo(map);

      const zoneLayer = L.layerGroup().addTo(map);
      const depotLayer = L.layerGroup().addTo(map);
      const routeLayer = L.layerGroup().addTo(map);
      const stopLayer = L.layerGroup().addTo(map);

      function initGeoAndDepots() {
        for (const poly of DATA.geo.TB) {
          for (const ring of poly.rings) {
            L.polygon(ring.map(([lon, lat]) => [lat, lon]), {
              color: "#2563eb",
              weight: 1.5,
              fillColor: "#3b82f6",
              fillOpacity: 0.06,
              interactive: false,
            }).addTo(zoneLayer);
          }
        }
        for (const poly of DATA.geo.HN) {
          for (const ring of poly.rings) {
            L.polygon(ring.map(([lon, lat]) => [lat, lon]), {
              color: "#64748b",
              weight: 1.1,
              fillColor: "#0f172a",
              fillOpacity: 0.04,
              interactive: false,
            }).addTo(zoneLayer);
          }
        }
        for (const [dp, lbl] of [[DATA.depots.TB, "Bãi xe TB"], [DATA.depots.HN, "Bãi xe HN"]]) {
          const icon = L.divIcon({
            className: "",
            html: `<span class="depot-pin">${lbl}</span>`,
            iconSize: [74, 22],
            iconAnchor: [37, 11],
          });
          L.marker([dp.lat, dp.lon], { icon })
            .bindPopup(`<strong>${escapeHtml(dp.area)}</strong><br>${dp.lat.toFixed(5)}, ${dp.lon.toFixed(5)}`)
            .addTo(depotLayer);
        }
      }

      function inHnPeak(tMin) {
        return HN_PEAK_WINDOWS.some(([s, e]) => tMin >= s && tMin <= e);
      }

      function haversineKm(a, b) {
        const R = 6371.0;
        const dLat = ((b.lat - a.lat) * Math.PI) / 180;
        const dLon = ((b.lon - a.lon) * Math.PI) / 180;
        const la1 = (a.lat * Math.PI) / 180;
        const la2 = (b.lat * Math.PI) / 180;
        const s =
          Math.sin(dLat / 2) * Math.sin(dLat / 2) +
          Math.cos(la1) * Math.cos(la2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
        return 2 * R * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s));
      }

      function estimateLeg(a, b) {
        if (Math.abs(a.lat - b.lat) < 1e-6 && Math.abs(a.lon - b.lon) < 1e-6) {
          return { km: 0, min: 0 };
        }
        const air = haversineKm(a, b);
        const cityA = a.lat < 20.7 ? "TB" : "HN";
        const cityB = b.lat < 20.7 ? "TB" : "HN";
        const km = air * 1.24;
        const speedKmh = cityA !== cityB ? 78.0 : cityA === "HN" ? 35.0 : 42.0;
        return { km, min: (km / speedKmh) * 60.0 };
      }

      function buildPermutations(n) {
        const res = [];
        const used = new Array(n).fill(false);
        const cur = [];
        function bt() {
          if (cur.length === n) {
            res.push(cur.slice());
            return;
          }
          for (let i = 0; i < n; i++) {
            if (!used[i]) {
              used[i] = true;
              cur.push(i);
              bt();
              cur.pop();
              used[i] = false;
            }
          }
        }
        bt();
        return res;
      }

      function evaluateStopSequence(startLoc, startTimeMin, orders, stopSeq, distMat, timeMat) {
        const k = orders.length;
        let currIdx = 0;
        let currMin = startTimeMin;
        let totalKm = 0.0;
        let deadheadKm = 0.0;
        let onboard = 0;
        const pickArr = new Array(k).fill(0);
        const dropArr = new Array(k).fill(0);
        const stops = [
          {
            step: 0,
            code: "START",
            type: "START",
            requestId: "-",
            customerName: "",
            seats: 0,
            point: startLoc,
            arrivalMin: startTimeMin,
            onboardAfter: 0,
            legKm: 0,
            legMin: 0,
          },
        ];

        for (let sIdx = 0; sIdx < stopSeq.length; sIdx++) {
          const [stype, pos] = stopSeq[sIdx];
          const nextIdx = stype === "PICKUP" ? 1 + pos : 1 + k + pos;
          const legKm = distMat[currIdx][nextIdx];
          let legMin = timeMat[currIdx][nextIdx];
          const prevPt = stops[stops.length - 1].point;
          const nextPt = stype === "PICKUP" ? orders[pos].pickup : orders[pos].dropoff;
          const cA = prevPt.lat < 20.7 ? "TB" : "HN";
          const cB = nextPt.lat < 20.7 ? "TB" : "HN";
          if (cA === "HN" && cB === "HN" && inHnPeak(currMin)) {
            legMin *= HN_PEAK_MULT;
          }

          totalKm += legKm;
          if (onboard === 0) deadheadKm += legKm;
          currMin += legMin;
          const arr = currMin;
          if (stype === "PICKUP") {
            pickArr[pos] = arr;
            onboard += orders[pos].seats;
          } else {
            dropArr[pos] = arr;
            onboard -= orders[pos].seats;
          }
          stops.push({
            step: sIdx + 1,
            code: (stype === "PICKUP" ? "P" : "D") + pos,
            type: stype,
            requestId: orders[pos].id,
            customerName: orders[pos].customerName || "",
            seats: orders[pos].seats,
            point: nextPt,
            arrivalMin: arr,
            onboardAfter: onboard,
            legKm,
            legMin,
          });
          currMin += STOP_SERVICE_MIN;
          currIdx = nextIdx;
        }

        const durationMin = currMin - startTimeMin;
        const endTimeMin = currMin;
        const costVnd = COST_PER_KM * totalKm + COST_PER_MIN * durationMin + (totalKm > 0 ? TOLL_PER_TRIP : 0);
        const excessWeighted = [];
        for (let i = 0; i < k; i++) {
          const ride = dropArr[i] - pickArr[i];
          const direct = orders[i].directTimeMin || timeMat[1 + i][1 + k + i];
          const ex = Math.max(0, ride - direct);
          for (let s = 0; s < orders[i].seats; s++) excessWeighted.push(ex);
        }
        excessWeighted.sort((a, b) => a - b);
        const avgExcess = excessWeighted.reduce((a, b) => a + b, 0) / Math.max(1, excessWeighted.length);
        const p95Idx = Math.min(excessWeighted.length - 1, Math.floor(0.95 * (excessWeighted.length - 1)));
        const p95Excess = excessWeighted[p95Idx] || 0;

        return {
          stopSeq,
          stops,
          totalKm,
          deadheadKm,
          durationMin,
          endTimeMin,
          costVnd,
          avgExcess,
          p95Excess,
          endLoc: stops[stops.length - 1].point,
          roadLatLngs: stops.map((s) => [s.point.lat, s.point.lon]),
          isRealRoad: false,
        };
      }

      function solveTripStopSequence(startLoc, startTimeMin, orders, algo, emptyDestDepot, moveEmpty) {
        const k = orders.length;
        if (k === 0) {
          if (!moveEmpty) {
            return {
              stopSeq: [],
              stops: [
                {
                  step: 0,
                  code: "START",
                  type: "START",
                  requestId: "-",
                  customerName: "",
                  seats: 0,
                  point: startLoc,
                  arrivalMin: startTimeMin,
                  onboardAfter: 0,
                  legKm: 0,
                  legMin: 0,
                },
              ],
              totalKm: 0,
              deadheadKm: 0,
              durationMin: 0,
              endTimeMin: startTimeMin,
              costVnd: 0,
              avgExcess: 0,
              p95Excess: 0,
              endLoc: startLoc,
              roadLatLngs: [],
              isRealRoad: true,
              repositioned: false,
            };
          }
          const leg = estimateLeg(startLoc, emptyDestDepot);
          return {
            stopSeq: [],
            stops: [
              {
                step: 0,
                code: "START",
                type: "START",
                requestId: "-",
                customerName: "",
                seats: 0,
                point: startLoc,
                arrivalMin: startTimeMin,
                onboardAfter: 0,
                legKm: 0,
                legMin: 0,
              },
              {
                step: 1,
                code: "REPOS",
                type: "REPOSITION",
                requestId: "-",
                customerName: "",
                seats: 0,
                point: emptyDestDepot,
                arrivalMin: startTimeMin + leg.min,
                onboardAfter: 0,
                legKm: leg.km,
                legMin: leg.min,
              },
            ],
            totalKm: leg.km,
            deadheadKm: leg.km,
            durationMin: leg.min,
            endTimeMin: startTimeMin + leg.min,
            costVnd: COST_PER_KM * leg.km + COST_PER_MIN * leg.min + (leg.km > 0 ? TOLL_PER_TRIP : 0),
            avgExcess: 0,
            p95Excess: 0,
            endLoc: emptyDestDepot,
            roadLatLngs: [[startLoc.lat, startLoc.lon], [emptyDestDepot.lat, emptyDestDepot.lon]],
            isRealRoad: false,
            repositioned: true,
          };
        }

        const nodes = [startLoc, ...orders.map((o) => o.pickup), ...orders.map((o) => o.dropoff)];
        const n = nodes.length;
        const distMat = Array.from({ length: n }, () => new Array(n).fill(0));
        const timeMat = Array.from({ length: n }, () => new Array(n).fill(0));
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            if (i === j) continue;
            const leg = estimateLeg(nodes[i], nodes[j]);
            distMat[i][j] = leg.km;
            timeMat[i][j] = leg.min;
          }
        }

        if (k === 1) {
          const res = evaluateStopSequence(startLoc, startTimeMin, orders, [["PICKUP", 0], ["DROPOFF", 0]], distMat, timeMat);
          res.repositioned = true;
          return res;
        }

        if (algo === "S0") {
          const seq = [];
          let curr = 0;
          const up = new Set(Array.from({ length: k }, (_, i) => i));
          while (up.size > 0) {
            let best = null;
            for (const p of up) {
              if (best === null || distMat[curr][1 + p] < distMat[curr][1 + best]) best = p;
            }
            seq.push(["PICKUP", best]);
            curr = 1 + best;
            up.delete(best);
          }
          const ud = new Set(Array.from({ length: k }, (_, i) => i));
          while (ud.size > 0) {
            let best = null;
            for (const d of ud) {
              if (best === null || distMat[curr][1 + k + d] < distMat[curr][1 + k + best]) best = d;
            }
            seq.push(["DROPOFF", best]);
            curr = 1 + k + best;
            ud.delete(best);
          }
          const res = evaluateStopSequence(startLoc, startTimeMin, orders, seq, distMat, timeMat);
          res.repositioned = true;
          return res;
        }

        const perms = buildPermutations(k);
        const pickByLast = Array.from({ length: k }, () => []);
        for (const pOrder of perms) {
          let cost = 0;
          let t = 0;
          let curr = 0;
          const pickArr = new Array(k);
          for (let i = 0; i < k; i++) {
            const nxt = 1 + pOrder[i];
            cost += COST_PER_KM * distMat[curr][nxt] + COST_PER_MIN * timeMat[curr][nxt];
            t += timeMat[curr][nxt];
            pickArr[pOrder[i]] = t;
            t += STOP_SERVICE_MIN;
            curr = nxt;
          }
          pickByLast[pOrder[k - 1]].push({ order: pOrder, cost, pickEnd: t, pickArr });
        }

        const dropByLastP = Array.from({ length: k }, () => []);
        for (let lastP = 0; lastP < k; lastP++) {
          const list = [];
          for (const dOrder of perms) {
            let cost = 0;
            let t = 0;
            let curr = 1 + lastP;
            const dropRel = new Array(k);
            for (let i = 0; i < k; i++) {
              const nxt = 1 + k + dOrder[i];
              cost += COST_PER_KM * distMat[curr][nxt] + COST_PER_MIN * timeMat[curr][nxt];
              t += timeMat[curr][nxt];
              dropRel[dOrder[i]] = t;
              t += STOP_SERVICE_MIN;
              curr = nxt;
            }
            list.push({ order: dOrder, cost, dropDur: t, dropRel });
          }
          list.sort((a, b) => a.cost - b.cost);
          dropByLastP[lastP] = list;
        }

        let bestSeq = null;
        if (algo === "S1") {
          let bestObj = Infinity;
          for (let lastP = 0; lastP < k; lastP++) {
            pickByLast[lastP].sort((a, b) => a.cost - b.cost);
            const pBest = pickByLast[lastP][0];
            const dBest = dropByLastP[lastP][0];
            const totalObj = pBest.cost + dBest.cost;
            if (totalObj < bestObj) {
              bestObj = totalObj;
              bestSeq = [
                ...pBest.order.map((pos) => ["PICKUP", pos]),
                ...dBest.order.map((pos) => ["DROPOFF", pos]),
              ];
            }
          }
        } else {
          const ladder = [[1.35, 15], [1.50, 25], [1.75, 35], [2.00, 45], null];
          const pCap = k <= 5 ? 120 : 60;
          const dCap = k <= 5 ? 120 : 180;
          for (let lastP = 0; lastP < k; lastP++) pickByLast[lastP].sort((a, b) => a.cost - b.cost);

          for (const bound of ladder) {
            let bestObj = Infinity;
            let found = null;
            for (let lastP = 0; lastP < k; lastP++) {
              const pList = pickByLast[lastP].slice(0, pCap);
              const dList = dropByLastP[lastP].slice(0, dCap);
              for (const pCand of pList) {
                for (const dCand of dList) {
                  let ok = true;
                  if (bound !== null) {
                    const [alpha, delta] = bound;
                    for (let i = 0; i < k; i++) {
                      const ride = pCand.pickEnd + dCand.dropRel[i] - pCand.pickArr[i];
                      const direct = orders[i].directTimeMin || timeMat[1 + i][1 + k + i];
                      const maxRide = alpha * direct + delta;
                      if (ride > maxRide) {
                        ok = false;
                        break;
                      }
                    }
                  }
                  if (!ok) continue;
                  const totalDur = pCand.pickEnd + dCand.dropDur;
                  const softPen = Math.max(0, totalDur - SAFE_TRIP_MIN) * SOFT_END_PENALTY_PER_MIN;
                  const obj = pCand.cost + dCand.cost + softPen;
                  if (obj < bestObj) {
                    bestObj = obj;
                    found = [
                      ...pCand.order.map((pos) => ["PICKUP", pos]),
                      ...dCand.order.map((pos) => ["DROPOFF", pos]),
                    ];
                  }
                }
              }
            }
            if (found !== null) {
              bestSeq = found;
              break;
            }
          }
        }

        const res = evaluateStopSequence(startLoc, startTimeMin, orders, bestSeq, distMat, timeMat);
        res.repositioned = true;
        return res;
      }

      // Hydrate exact pre-solved official 32-trip schedule for MEDIUM_2026
      function hydratePresolvedSchedule(algo) {
        const rawTrips = DATA.presolvedMedium2026[algo] || [];
        const ordById = new Map(state.orders.map((o) => [o.id, o]));
        state.orders.forEach((o) => {
          o.assignedCar = null;
          o.status = "Đầy 6/6";
        });

        state.trips = rawTrips.map((rt) => {
          const stops = rt.stops.map((s) => {
            const pt = POINT_BY_ID.get(s.pid) || DATA.depots.TB;
            const srcOrd = ordById.get(s.requestId);
            return {
              step: s.step,
              code: s.code,
              type: s.type,
              requestId: s.requestId,
              customerName: srcOrd ? srcOrd.customerName : "",
              seats: s.seats,
              point: pt,
              arrivalMin: s.arrivalMin,
              onboardAfter: s.onboardAfter,
              legKm: 0,
              legMin: 0,
            };
          });

          const orders = rt.orderIds.map((id) => ordById.get(id)).filter(Boolean);
          orders.forEach((o) => {
            o.assignedCar = rt.carId;
            o.status = `${rt.carId} (${String(rt.slotHour).padStart(2, "0")}h)`;
          });

          const coordKey = stops.map((s) => `${s.point.lon.toFixed(5)},${s.point.lat.toFixed(5)}`).join(";");
          const cachedOsrm = OSRM_ROUTE_CACHE.get(coordKey);
          const roadLatLngs = !rt.repositioned
            ? []
            : cachedOsrm
            ? cachedOsrm.geometry.coordinates.map(([lon, lat]) => [lat, lon])
            : stops.map((s) => [s.point.lat, s.point.lon]);

          return {
            tripKey: rt.tripKey,
            slotHour: rt.slotHour,
            direction: rt.direction,
            carId: rt.carId,
            color: CAR_BY_ID[rt.carId].color,
            scheduledMin: rt.scheduledMin,
            prevReadyMin: rt.prevReadyMin,
            startTimeMin: rt.startTimeMin,
            endTimeMin: rt.endTimeMin,
            cascadeDelayMin: rt.cascadeDelayMin,
            durationMin: rt.durationMin,
            cycleWithPrepMin: rt.cycleWithPrepMin,
            onTime3h: rt.onTime3h,
            repositioned: rt.repositioned,
            usedSeats: rt.usedSeats,
            rejectedSeats: rt.rejectedSeats,
            totalKm: rt.totalKm,
            deadheadKm: rt.deadheadKm,
            costVnd: rt.costVnd,
            avgExcess: rt.avgExcess,
            p95Excess: rt.p95Excess,
            orders,
            stopSeq: rt.stopSeq,
            stops,
            roadLatLngs,
            isRealRoad: !rt.repositioned || Boolean(cachedOsrm),
            isPresolved: true,
          };
        });
      }

      function runLiveSimulation() {
        const ordersBySlot = new Map();
        for (const ord of state.orders) {
          const key = `${ord.slotHour}_${ord.direction}`;
          if (!ordersBySlot.has(key)) ordersBySlot.set(key, []);
          ordersBySlot.get(key).push(ord);
        }

        const fleet = CAR_CONFIG.map((c) => ({
          id: c.id,
          city: c.initCity,
          loc: { ...c.depot },
          readyTimeMin: 240.0,
        }));

        const scheduleSlots = [];
        for (const h of SLOT_HOURS) {
          scheduleSlots.push([h, "TB_TO_HN"]);
          scheduleSlots.push([h, "HN_TO_TB"]);
        }

        const solvedTrips = [];
        for (let stepIdx = 0; stepIdx < scheduleSlots.length; stepIdx++) {
          const [hour, direction] = scheduleSlots[stepIdx];
          const tripKey = `${hour}_${direction}`;
          const originCity = direction === "TB_TO_HN" ? "TB" : "HN";
          const destCity = direction === "TB_TO_HN" ? "HN" : "TB";
          const slotOrders = (ordersBySlot.get(tripKey) || []).slice();

          // FCFS order by bookingTimeMin <= hour*60 - 60, then id
          const cutoff = hour * 60.0 - 60.0;
          const eligible = slotOrders.filter((o) => o.bookingTimeMin <= cutoff + 1e-9);
          eligible.sort((a, b) => a.bookingTimeMin - b.bookingTimeMin || a.id.localeCompare(b.id));

          slotOrders.forEach((o) => {
            o.assignedCar = null;
            o.status = "Đầy 6/6";
          });

          const accepted = [];
          let usedSeats = 0;
          for (const ord of eligible) {
            if (usedSeats + ord.seats <= MAX_SEATS) {
              accepted.push(ord);
              usedSeats += ord.seats;
            }
          }

          let moveEmpty = false;
          if (accepted.length === 0) {
            const remainingDestSlots = scheduleSlots
              .slice(stepIdx + 1)
              .filter(([, fd]) => (fd === "TB_TO_HN" ? "TB" : "HN") === destCity).length;
            const carsAtDest = fleet.filter((c) => c.city === destCity).length;
            moveEmpty = carsAtDest < remainingDestSlots;
          }

          const candidates = fleet.filter((c) => c.city === originCity);
          if (candidates.length === 0) continue;
          candidates.sort((a, b) => a.readyTimeMin - b.readyTimeMin || a.id.localeCompare(b.id));
          const car = candidates[0];

          const scheduledMin = hour * 60.0;
          const prevReadyMin = car.readyTimeMin;
          const cascadeDelayMin = accepted.length > 0 || moveEmpty ? Math.max(0, prevReadyMin - scheduledMin) : 0.0;
          const startTimeMin = Math.max(scheduledMin, prevReadyMin);
          const emptyDepot = destCity === "HN" ? DATA.depots.HN : DATA.depots.TB;

          const res = solveTripStopSequence(car.loc, startTimeMin, accepted, state.algo, emptyDepot, moveEmpty);

          accepted.forEach((o) => {
            o.assignedCar = car.id;
            o.status = `${car.id} (${String(hour).padStart(2, "0")}h)`;
          });

          if (res.repositioned) {
            car.city = destCity;
            car.loc = { ...res.endLoc };
            car.readyTimeMin = res.endTimeMin + TURNAROUND_PREP_MIN;
          }

          solvedTrips.push({
            tripKey,
            slotHour: hour,
            direction,
            carId: car.id,
            color: CAR_BY_ID[car.id].color,
            scheduledMin,
            prevReadyMin,
            startTimeMin,
            cascadeDelayMin,
            usedSeats,
            rejectedSeats: slotOrders.reduce((s, o) => s + o.seats, 0) - usedSeats,
            orders: accepted,
            cycleWithPrepMin: res.repositioned ? res.durationMin + TURNAROUND_PREP_MIN : 0,
            onTime3h: cascadeDelayMin === 0 && (res.repositioned ? res.durationMin + TURNAROUND_PREP_MIN : 0) <= TARGET_CYCLE_MIN ? 1 : 0,
            isPresolved: false,
            ...res,
          });
        }

        state.trips = solvedTrips;
      }

      async function fetchOsrmRoadForTrip(tripObj) {
        if (!tripObj.repositioned || tripObj.stops.length < 2) {
          tripObj.isRealRoad = true;
          return;
        }
        const stops = tripObj.stops;
        const coordKey = stops.map((s) => `${s.point.lon.toFixed(5)},${s.point.lat.toFixed(5)}`).join(";");

        let osrmRoute = OSRM_ROUTE_CACHE.get(coordKey);
        if (!osrmRoute) {
          const url = `https://router.project-osrm.org/route/v1/driving/${coordKey}?overview=full&geometries=geojson`;
          const ctrl = new AbortController();
          const timer = setTimeout(() => ctrl.abort(), 9000);
          try {
            const resp = await fetch(url, { signal: ctrl.signal });
            if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
            const payload = await resp.json();
            if (payload.code !== "Ok" || !payload.routes || !payload.routes.length) {
              throw new Error("OSRM no route");
            }
            osrmRoute = payload.routes[0];
            OSRM_ROUTE_CACHE.set(coordKey, osrmRoute);
          } finally {
            clearTimeout(timer);
          }
        }

        tripObj.roadLatLngs = osrmRoute.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
        tripObj.isRealRoad = true;

        // Only update durations/distances on live client-simulated trips; preserve exact official metrics for MEDIUM_2026
        if (!tripObj.isPresolved && osrmRoute.legs && osrmRoute.legs.length === stops.length - 1) {
          for (let i = 0; i < osrmRoute.legs.length; i++) {
            const leg = osrmRoute.legs[i];
            stops[i + 1].legKm = leg.distance / 1000.0;
            stops[i + 1].legMin = leg.duration / 60.0;
          }
        }
      }

      function rechainLiveTripTimes() {
        const carReady = Object.fromEntries(CAR_CONFIG.map((c) => [c.id, 240.0]));

        for (const tr of state.trips) {
          if (tr.isPresolved || !tr.repositioned) continue;
          const prevReady = carReady[tr.carId];
          tr.prevReadyMin = prevReady;
          tr.cascadeDelayMin = Math.max(0, prevReady - tr.scheduledMin);
          tr.startTimeMin = Math.max(tr.scheduledMin, prevReady);

          const stops = tr.stops;
          let currMin = tr.startTimeMin;
          let totalKm = 0;
          let deadheadKm = 0;
          const pickArr = {};
          const dropArr = {};

          stops[0].arrivalMin = tr.startTimeMin;
          for (let i = 1; i < stops.length; i++) {
            const prevStop = stops[i - 1];
            const st = stops[i];
            let legMin = st.legMin;
            const cA = prevStop.point.lat < 20.7 ? "TB" : "HN";
            const cB = st.point.lat < 20.7 ? "TB" : "HN";
            if (cA === "HN" && cB === "HN" && inHnPeak(currMin)) {
              legMin *= HN_PEAK_MULT;
            }
            totalKm += st.legKm;
            if (prevStop.onboardAfter === 0) deadheadKm += st.legKm;
            currMin += legMin;
            st.arrivalMin = currMin;
            if (st.type === "PICKUP") pickArr[st.requestId] = currMin;
            if (st.type === "DROPOFF") dropArr[st.requestId] = currMin;
            if (st.type !== "REPOSITION") currMin += STOP_SERVICE_MIN;
          }

          tr.durationMin = currMin - tr.startTimeMin;
          tr.endTimeMin = currMin;
          tr.cycleWithPrepMin = tr.durationMin + TURNAROUND_PREP_MIN;
          tr.onTime3h = tr.cascadeDelayMin === 0 && tr.cycleWithPrepMin <= TARGET_CYCLE_MIN ? 1 : 0;
          tr.totalKm = totalKm;
          tr.deadheadKm = deadheadKm;
          tr.costVnd = COST_PER_KM * totalKm + COST_PER_MIN * tr.durationMin + (totalKm > 0 ? TOLL_PER_TRIP : 0);

          if (tr.orders.length > 0) {
            const excessWeighted = [];
            for (const ord of tr.orders) {
              const ride = (dropArr[ord.id] || 0) - (pickArr[ord.id] || 0);
              const direct = ord.directTimeMin || estimateLeg(ord.pickup, ord.dropoff).min;
              const ex = Math.max(0, ride - direct);
              for (let s = 0; s < ord.seats; s++) excessWeighted.push(ex);
            }
            excessWeighted.sort((a, b) => a - b);
            tr.avgExcess = excessWeighted.reduce((a, b) => a + b, 0) / Math.max(1, excessWeighted.length);
            const p95Idx = Math.min(excessWeighted.length - 1, Math.floor(0.95 * (excessWeighted.length - 1)));
            tr.p95Excess = excessWeighted[p95Idx] || 0;
          }

          carReady[tr.carId] = tr.endTimeMin + TURNAROUND_PREP_MIN;
        }
      }

      let activeOsrmSeq = 0;
      async function ensureVisibleOsrmRoads(fitView = false) {
        const seqId = ++activeOsrmSeq;
        const visible = getVisibleTrips().filter((t) => t.repositioned && !t.isRealRoad);
        if (visible.length === 0) return;

        let cursor = 0;
        let updated = 0;
        async function worker() {
          while (cursor < visible.length) {
            const tr = visible[cursor++];
            try {
              await fetchOsrmRoadForTrip(tr);
              updated++;
            } catch (_) {
              tr.isRealRoad = false;
            }
          }
        }
        await Promise.all([worker(), worker()]);
        if (seqId !== activeOsrmSeq) return;
        if (updated > 0) {
          if (!state.isPresolvedMode) rechainLiveTripTimes();
          state.roadSource = "osrm";
          renderAll(fitView);
        }
      }

      async function runRouting(fitView = false) {
        const routeBtn = document.getElementById("run-routing-btn");
        routeBtn.setAttribute("aria-busy", "true");
        routeBtn.textContent = "Đang tìm lộ trình đường bộ...";

        const algoRadio = document.querySelector('input[name="algo"]:checked');
        state.algo = algoRadio ? algoRadio.value : "S2";

        if (state.preset === "MEDIUM_2026" && !state.isDirty) {
          state.isPresolvedMode = true;
          hydratePresolvedSchedule(state.algo);
        } else {
          state.isPresolvedMode = false;
          runLiveSimulation();
        }

        if (state.selectedTripKey && !state.trips.some((t) => t.tripKey === state.selectedTripKey)) {
          state.selectedTripKey = null;
        }

        populateHourFilter();
        renderAll(fitView);
        await ensureVisibleOsrmRoads(fitView);

        routeBtn.removeAttribute("aria-busy");
        routeBtn.textContent = "Thực hiện Routing";

        const assignedCount = state.orders.filter((o) => o.assignedCar).length;
        announce(`Đã tải ${state.trips.length} lượt (${state.algo}) phục vụ ${assignedCount}/${state.orders.length} đơn.`);
      }

      function getVisibleTrips() {
        return state.trips.filter((tr) => {
          if (state.selectedTripKey) return tr.tripKey === state.selectedTripKey;
          if (state.selectedCar && tr.carId !== state.selectedCar) return false;
          if (state.filterHour !== "ALL" && tr.slotHour !== Number(state.filterHour)) return false;
          return true;
        });
      }

      function renderMap(fitView = false) {
        routeLayer.clearLayers();
        stopLayer.clearLayers();

        const visibleTrips = getVisibleTrips();
        const isolated = state.selectedCar !== null || state.selectedTripKey !== null;
        const boundsPts = [];

        if (!isolated && state.orders.length <= 40) {
          for (const ord of state.orders) {
            if (ord.assignedCar) continue;
            if (state.filterHour !== "ALL" && ord.slotHour !== Number(state.filterHour)) continue;
            for (const [pt, lbl] of [[ord.pickup, "Đón"], [ord.dropoff, "Trả"]]) {
              L.circleMarker([pt.lat, pt.lon], {
                radius: 5.5,
                color: "#ffffff",
                weight: 1.5,
                fillColor: "#64748b",
                fillOpacity: 0.9,
              })
                .bindPopup(`<strong>${ord.id} (${lbl} · ${String(ord.slotHour).padStart(2, "0")}:00)</strong><br>${escapeHtml(pt.point_id)} · ${escapeHtml(pt.area)}`)
                .addTo(stopLayer);
              boundsPts.push([pt.lat, pt.lon]);
            }
          }
        }

        visibleTrips.forEach((tr) => {
          if (!tr.repositioned || tr.roadLatLngs.length < 2) return;

          L.polyline(tr.roadLatLngs, {
            color: "#ffffff",
            weight: isolated ? 8 : 5.5,
            opacity: 0.9,
          }).addTo(routeLayer);

          const line = L.polyline(tr.roadLatLngs, {
            color: tr.color,
            weight: isolated ? 5 : 3.4,
            opacity: isolated ? 0.98 : 0.85,
            dashArray: tr.isRealRoad ? null : "7 6",
          })
            .bindPopup(
              `<strong>${tr.carId} · ${String(tr.slotHour).padStart(2, "0")}:00 ${tr.direction === "TB_TO_HN" ? "TB → HN" : "HN → TB"}</strong><br>` +
              `${tr.usedSeats}/6 ghế · ${tr.totalKm.toFixed(1)} km · ${Math.round(tr.durationMin)} phút`
            )
            .addTo(routeLayer);

          line.on("click", () => {
            state.selectedTripKey = state.selectedTripKey === tr.tripKey ? null : tr.tripKey;
            state.selectedCar = null;
            renderAll(false);
            ensureVisibleOsrmRoads(false);
          });

          boundsPts.push(...tr.roadLatLngs);

          tr.stops.forEach((st) => {
            if (st.step === 0) return;
            const bg = isolated
              ? st.type === "PICKUP"
                ? "#0284c7"
                : st.type === "DROPOFF"
                ? "#059669"
                : "#64748b"
              : tr.color;

            const icon = L.divIcon({
              className: "",
              html: `<span class="stop-pin" style="background:${bg}">${st.step}</span>`,
              iconSize: [24, 24],
              iconAnchor: [12, 12],
            });

            const streetTxt = st.point.street ? `<br>${escapeHtml(st.point.street)}` : "";
            const cnameTxt = st.customerName ? ` (${escapeHtml(st.customerName)})` : "";
            L.marker([st.point.lat, st.point.lon], { icon })
              .bindPopup(
                `<strong>${tr.carId} (${String(tr.slotHour).padStart(2, "0")}:00) · Bước ${st.step} (${st.code})</strong><br>` +
                `Đơn: ${escapeHtml(st.requestId)}${cnameTxt} · ${st.seats} ghế<br>` +
                `${escapeHtml(st.point.point_id)} — ${escapeHtml(st.point.area)}${streetTxt}<br>` +
                `Dự kiến: ${minToHHMM(st.arrivalMin)} · Trên xe: ${st.onboardAfter}/6`
              )
              .addTo(stopLayer);
          });
        });

        if (fitView && boundsPts.length > 0) {
          map.fitBounds(boundsPts, { padding: [36, 36], maxZoom: 14 });
        }

        const badge = document.getElementById("map-filter-badge");
        const resetBtn = document.getElementById("show-all-cars-btn");
        if (state.selectedTripKey) {
          const tr = state.trips.find((t) => t.tripKey === state.selectedTripKey);
          badge.textContent = tr
            ? `Lượt: ${String(tr.slotHour).padStart(2, "0")}:00 ${tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB"} (${tr.carId})`
            : "Lượt đang chọn";
          resetBtn.hidden = false;
        } else if (state.selectedCar) {
          badge.textContent = `Chỉ xem: ${state.selectedCar}`;
          resetBtn.hidden = false;
        } else if (state.filterHour !== "ALL") {
          badge.textContent = `Khung ${String(state.filterHour).padStart(2, "0")}:00 (2 chiều)`;
          resetBtn.hidden = false;
        } else {
          badge.textContent = "Hiển thị: Tất cả 6 xe";
          resetBtn.hidden = true;
        }
      }

      function renderTimeline() {
        const container = document.getElementById("gantt-container");
        const minT = 240;
        const maxT = 1440;
        const span = maxT - minT;
        const pct = (t) => Math.max(0, Math.min(100, ((t - minT) / span) * 100));

        const ticks = [4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24]
          .map((h) => `<span class="gantt-tick" style="left:${pct(h * 60)}%">${String(h).padStart(2, "0")}:00</span>`)
          .join("");

        const gridlines = Array.from({ length: 19 }, (_, i) => i + 5)
          .map((h) => `<span class="gantt-gridline" style="left:${pct(h * 60)}%"></span>`)
          .join("");

        const peak1Left = pct(420);
        const peak1Width = pct(540) - peak1Left;
        const peak2Left = pct(990);
        const peak2Width = pct(1140) - peak2Left;

        const rowsHtml = CAR_CONFIG.map((car) => {
          const carTrips = state.trips.filter((tr) => tr.carId === car.id && tr.repositioned);
          const rowDimmed = state.selectedCar && state.selectedCar !== car.id ? "dimmed" : "";
          const barsHtml = carTrips
            .map((tr) => {
              const barLeft = pct(tr.startTimeMin);
              const barWidth = Math.max(1.5, pct(tr.endTimeMin) - barLeft);
              const prepWidth = Math.max(0.5, pct(tr.endTimeMin + TURNAROUND_PREP_MIN) - pct(tr.endTimeMin));
              let delayHtml = "";
              if (tr.cascadeDelayMin > 0.5) {
                const dLeft = pct(tr.scheduledMin);
                const dWidth = Math.max(0.4, barLeft - dLeft);
                delayHtml = `<span class="gantt-delay" style="left:${dLeft}%;width:${dWidth}%"></span>`;
              }
              const cls = tr.usedSeats === 0 ? "empty-repos" : tr.direction === "TB_TO_HN" ? "dir-tb" : "dir-hn";
              const isPressed = state.selectedTripKey === tr.tripKey;
              const lbl = `${String(tr.slotHour).padStart(2, "0")}h·${tr.usedSeats}g`;
              const dirTxt = tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB";
              return `
                ${delayHtml}
                <button type="button" class="gantt-bar ${cls}" data-trip-key="${tr.tripKey}" aria-pressed="${isPressed}"
                  style="left:${barLeft}%;width:${barWidth}%"
                  title="${car.id}: ${String(tr.slotHour).padStart(2, "0")}:00 ${dirTxt} (${minToHHMM(tr.startTimeMin)}–${minToHHMM(tr.endTimeMin)}, ${tr.usedSeats}/6 ghế)">
                  <span>${lbl}</span>
                </button>
                <span class="gantt-prep" style="left:${barLeft + barWidth}%;width:${prepWidth}%"></span>
              `;
            })
            .join("");

          return `
            <div class="gantt-row ${rowDimmed}">
              <div class="gantt-car-label"><span class="dot" style="background:${car.color}"></span>${car.id}</div>
              <div class="gantt-track">
                ${gridlines}
                <span class="peak-band" style="left:${peak1Left}%;width:${peak1Width}%"></span>
                <span class="peak-band" style="left:${peak2Left}%;width:${peak2Width}%"></span>
                ${barsHtml}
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

      function renderRouteDetails() {
        const grid = document.getElementById("route-details-grid");
        const modeTxt = state.isPresolvedMode ? "Dữ liệu chuẩn OSRM" : "Live Routing";
        document.getElementById("algo-status-pill").textContent = `Kịch bản: ${state.algo} · ${modeTxt}`;

        const visibleTrips = getVisibleTrips().filter((t) => t.repositioned);
        if (visibleTrips.length === 0) {
          grid.innerHTML = `<article class="route-card"><div class="route-stats">Không có lượt nào lăn bánh trong bộ lọc hiện tại.</div></article>`;
          return;
        }

        grid.innerHTML = visibleTrips
          .map((tr) => {
            const seqTxt = tr.stopSeq.length > 0
              ? tr.stopSeq.map(([t, p]) => (t === "PICKUP" ? "P" : "D") + p).join(" → ")
              : "Điều rỗng cân bằng đội xe";
            const stopItems = tr.stops
              .map(
                (st) => `
              <li class="stop-mini-item">
                <span><strong>${st.step === 0 ? "START" : `${st.step}:${st.code}`}</strong> · ${escapeHtml(st.point.point_id)} (${escapeHtml(st.point.area)})</span>
                <span style="font-family:var(--font-mono);color:var(--text-secondary)">${minToHHMM(st.arrivalMin)} · [${st.onboardAfter}/6]</span>
              </li>`
              )
              .join("");

            const dirTxt = tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB";
            const delayBadge = tr.cascadeDelayMin > 0.5 ? ` · Trễ +${Math.round(tr.cascadeDelayMin)}p` : "";
            return `
              <article class="route-card">
                <div class="route-card-head">
                  <span style="display:inline-flex;align-items:center;gap:0.35rem">
                    <span class="dot" style="background:${tr.color}"></span>${String(tr.slotHour).padStart(2, "0")}:00 ${dirTxt} · ${tr.carId}
                  </span>
                  <span class="status-chip routed">${tr.usedSeats}/6 ghế (${tr.orders.length} đơn)</span>
                </div>
                <div class="route-stats">
                  <span><strong>${minToHHMM(tr.startTimeMin)}→${minToHHMM(tr.endTimeMin)}</strong>${delayBadge}</span>
                  <span><strong>${tr.totalKm.toFixed(1)} km</strong></span>
                  <span><strong>${Math.round(tr.durationMin)}p</strong></span>
                  <span><strong>${Math.round(tr.costVnd).toLocaleString("en-US")} đ</strong></span>
                  <span>Đi vòng TB/P95: ${tr.avgExcess.toFixed(1)}/${tr.p95Excess.toFixed(1)}p</span>
                </div>
                <div class="seq-code">START → ${escapeHtml(seqTxt)}</div>
                <ul class="stop-mini-list">${stopItems}</ul>
              </article>`;
          })
          .join("");
      }

      function renderStatsAndFleet() {
        const totalOrders = state.orders.length;
        const totalSeats = state.orders.reduce((s, o) => s + o.seats, 0);
        const assignedOrders = state.orders.filter((o) => o.assignedCar).length;
        const rejectedOrders = totalOrders - assignedOrders;

        let totalKm = 0;
        let totalCost = 0;
        for (const tr of state.trips) {
          totalKm += tr.totalKm;
          totalCost += tr.costVnd;
        }

        document.getElementById("stat-orders").textContent = `${totalOrders} / ${totalSeats}g`;
        document.getElementById("stat-assigned").textContent = `${assignedOrders} / ${rejectedOrders}`;
        document.getElementById("stat-cost").textContent = `${totalKm.toFixed(1)} km · ${(totalCost / 1e6).toFixed(2)}M`;

        const focusedTrip = state.selectedTripKey ? state.trips.find((t) => t.tripKey === state.selectedTripKey) : null;

        const fleetEl = document.getElementById("fleet-cards");
        fleetEl.innerHTML = CAR_CONFIG.map((car) => {
          const carTrips = state.trips.filter((t) => t.carId === car.id && t.repositioned);
          let displaySeats = 0;
          let rightMeta = "Nghỉ";

          if (focusedTrip && focusedTrip.carId === car.id) {
            displaySeats = focusedTrip.usedSeats;
            rightMeta = `${String(focusedTrip.slotHour).padStart(2, "0")}:00`;
          } else if (state.filterHour !== "ALL") {
            const hTrip = carTrips.find((t) => t.slotHour === Number(state.filterHour));
            displaySeats = hTrip ? hTrip.usedSeats : 0;
            rightMeta = hTrip ? `${hTrip.totalKm.toFixed(0)} km` : "Nghỉ";
          } else if (carTrips.length > 0) {
            displaySeats = Math.max(...carTrips.map((t) => t.usedSeats));
            const sumKm = carTrips.reduce((s, t) => s + t.totalKm, 0);
            rightMeta = `${sumKm.toFixed(0)} km`;
          }

          const totalCarSeats = carTrips.reduce((s, t) => s + t.usedSeats, 0);
          const isPressed = state.selectedCar === car.id;
          const slots = Array.from({ length: 6 }, (_, i) => `<span class="seat-slot ${i < displaySeats ? "used" : ""}"></span>`).join("");

          return `
            <button type="button" class="car-card" data-car="${car.id}" aria-pressed="${isPressed}" style="--car-color:${car.color}">
              <span class="car-head">
                <span style="display:inline-flex;align-items:center;gap:0.35rem">
                  <span class="dot" style="background:${car.color}"></span>${car.id}
                </span>
                <span>${displaySeats}/6 ghế</span>
              </span>
              <span class="seat-bar" aria-hidden="true">${slots}</span>
              <span class="car-meta">
                <span>${carTrips.length} lượt (${totalCarSeats}g)</span>
                <span>${rightMeta}</span>
              </span>
            </button>`;
        }).join("");
      }

      function renderOrderList() {
        const listEl = document.getElementById("order-list");
        const focusedTrip = state.selectedTripKey ? state.trips.find((t) => t.tripKey === state.selectedTripKey) : null;

        const filtered = state.orders.filter((ord) => {
          if (focusedTrip) return ord.slotHour === focusedTrip.slotHour && ord.direction === focusedTrip.direction;
          if (state.selectedCar) return ord.assignedCar === state.selectedCar;
          if (state.filterHour !== "ALL") return ord.slotHour === Number(state.filterHour);
          return true;
        });

        document.getElementById("orders-count-badge").textContent = `${filtered.length}/${state.orders.length} đơn`;

        if (filtered.length === 0) {
          listEl.innerHTML = `<li class="order-item"><span>Không có đơn khách nào trong khung lọc này.</span></li>`;
          return;
        }

        listEl.innerHTML = filtered
          .map((ord) => {
            const chipCls = ord.assignedCar ? "routed" : ord.status === "Đầy 6/6" || ord.status === "Thiếu xe" ? "rejected" : "";
            const namePart = ord.customerName ? `${escapeHtml(ord.customerName)} · ` : "";
            const hh = `${String(ord.slotHour).padStart(2, "0")}:00`;
            return `
              <li class="order-item">
                <div style="min-inline-size:0">
                  <div class="order-title">
                    <span>${ord.id}</span>
                    <span>[${hh}]</span>
                    <span>${ord.seats}g</span>
                    <span class="status-chip ${chipCls}">${escapeHtml(ord.status)}</span>
                  </div>
                  <div class="order-sub">${namePart}${escapeHtml(ord.pickup.point_id)} (${escapeHtml(ord.pickup.area)}) → ${escapeHtml(ord.dropoff.point_id)} (${escapeHtml(ord.dropoff.area)})</div>
                </div>
                <button type="button" class="btn btn-sm remove-order-btn" data-id="${ord.id}" aria-label="Xóa đơn ${ord.id}">✕</button>
              </li>`;
          })
          .join("");
      }

      function populateHourSelects() {
        const slotSel = document.getElementById("slot-hour-select");
        slotSel.innerHTML = SLOT_HOURS
          .map((h) => `<option value="${h}" ${h === 7 ? "selected" : ""}>${String(h).padStart(2, "0")}:00</option>`)
          .join("");
      }

      function populateHourFilter() {
        const sel = document.getElementById("filter-hour-select");
        const activeHours = [...new Set(state.trips.map((t) => t.slotHour))].sort((a, b) => a - b);
        sel.innerHTML =
          `<option value="ALL">Tất cả khung giờ (${state.trips.filter((t) => t.repositioned).length} lượt)</option>` +
          activeHours.map((h) => `<option value="${h}">${String(h).padStart(2, "0")}:00</option>`).join("");
        if (state.filterHour !== "ALL" && !activeHours.includes(Number(state.filterHour))) {
          state.filterHour = "ALL";
        }
        sel.value = state.filterHour;
      }

      function renderAll(fitView = false) {
        renderStatsAndFleet();
        renderOrderList();
        renderTimeline();
        renderMap(fitView);
        renderRouteDetails();
      }

      function syncDirectionDatalists() {
        const dir = document.querySelector('input[name="direction"]:checked').value;
        const originCity = dir === "TB_TO_HN" ? "TB" : "HN";
        const destCity = dir === "TB_TO_HN" ? "HN" : "TB";

        const pList = document.getElementById("pickup-list");
        const dList = document.getElementById("dropoff-list");
        pList.innerHTML = DATA.pool[originCity].map((pt) => `<option value="${escapeHtml(formatPointOption(pt))}"></option>`).join("");
        dList.innerHTML = DATA.pool[destCity].map((pt) => `<option value="${escapeHtml(formatPointOption(pt))}"></option>`).join("");

        document.getElementById("pickup-input").value = "";
        document.getElementById("dropoff-input").value = "";
        document.getElementById("pickup-input").setCustomValidity("");
        document.getElementById("dropoff-input").setCustomValidity("");
        document.getElementById("form-error").textContent = "";
      }

      function loadPresetDay(presetKey, fitView = false) {
        state.preset = presetKey;
        state.isDirty = false;
        state.selectedCar = null;
        state.selectedTripKey = null;

        if (presetKey === "EMPTY") {
          state.orders = [];
          state.trips = [];
          state.filterHour = "ALL";
          state.nextOrderSeq = 1;
          populateHourFilter();
          renderAll(false);
          announce("Đã chuyển sang chế độ trống để tự nhập đơn.");
          return;
        }

        const rawList = DATA.presets[presetKey] || [];
        state.orders = rawList.map(([id, dir, hour, bMin, seats, pid, did, dTime]) => ({
          id,
          customerName: "",
          direction: dir,
          slotHour: hour,
          bookingTimeMin: bMin,
          seats,
          pickup: POINT_BY_ID.get(pid),
          dropoff: POINT_BY_ID.get(did),
          directTimeMin: dTime,
          assignedCar: null,
          status: "Chờ routing",
        }));
        state.nextOrderSeq = state.orders.length + 1;
        state.filterHour = "7";
        runRouting(fitView);
      }

      // Wire Form & Controls
      const form = document.getElementById("booking-form");
      const pickupInput = document.getElementById("pickup-input");
      const dropoffInput = document.getElementById("dropoff-input");
      const formError = document.getElementById("form-error");

      document.getElementById("preset-day-select").addEventListener("change", (e) => {
        loadPresetDay(e.target.value, false);
      });

      document.querySelectorAll('input[name="direction"]').forEach((r) => {
        r.addEventListener("change", syncDirectionDatalists);
      });

      [pickupInput, dropoffInput].forEach((inp) => {
        inp.addEventListener("input", () => {
          inp.setCustomValidity("");
          formError.textContent = "";
        });
      });

      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const dir = document.querySelector('input[name="direction"]:checked').value;
        const originCity = dir === "TB_TO_HN" ? "TB" : "HN";
        const destCity = dir === "TB_TO_HN" ? "HN" : "TB";

        const pk = resolvePointInput(pickupInput.value, originCity);
        const dp = resolvePointInput(dropoffInput.value, destCity);

        if (!pk) {
          const msg = `Vui lòng chọn điểm đón hợp lệ tại ${originCity === "TB" ? "Thái Bình" : "Hà Nội"}.`;
          pickupInput.setCustomValidity(msg);
          formError.textContent = msg;
          pickupInput.focus();
          return;
        }
        if (!dp) {
          const msg = `Vui lòng chọn điểm trả hợp lệ tại ${destCity === "TB" ? "Thái Bình" : "Hà Nội"}.`;
          dropoffInput.setCustomValidity(msg);
          formError.textContent = msg;
          dropoffInput.focus();
          return;
        }

        const slotHour = Number(document.getElementById("slot-hour-select").value);
        const seats = Number(document.querySelector('input[name="seats"]:checked').value);
        const cname = document.getElementById("customer-name").value.trim();
        const oid = `NEW_${String(state.nextOrderSeq++).padStart(3, "0")}`;

        state.isDirty = true;
        state.orders.push({
          id: oid,
          customerName: cname,
          direction: dir,
          slotHour,
          bookingTimeMin: Math.max(0, slotHour * 60 - 120),
          seats,
          pickup: pk,
          dropoff: dp,
          directTimeMin: estimateLeg(pk, dp).min,
          assignedCar: null,
          status: "Chờ routing",
        });

        form.reset();
        document.getElementById("dir-tb-hn").checked = dir === "TB_TO_HN";
        document.getElementById("dir-hn-tb").checked = dir === "HN_TO_TB";
        document.getElementById("slot-hour-select").value = String(slotHour);
        document.getElementById("seats-1").checked = true;
        formError.textContent = "";
        state.filterHour = String(slotHour);
        populateHourFilter();
        renderAll(false);
        announce(`Đã thêm đơn ${oid} (${String(slotHour).padStart(2, "0")}:00, ${seats} ghế). Nhấn Thực hiện Routing để xếp tuyến.`);
      });

      document.getElementById("add-sample-btn").addEventListener("click", () => {
        const dir = document.querySelector('input[name="direction"]:checked').value;
        const slotHour = Number(document.getElementById("slot-hour-select").value);
        const oCity = dir === "TB_TO_HN" ? "TB" : "HN";
        const dCity = dir === "TB_TO_HN" ? "HN" : "TB";
        const pk = DATA.pool[oCity][Math.floor(Math.random() * DATA.pool[oCity].length)];
        const dp = DATA.pool[dCity][Math.floor(Math.random() * DATA.pool[dCity].length)];
        const seats = [1, 1, 1, 2, 2, 3][Math.floor(Math.random() * 6)];
        const oid = `NEW_${String(state.nextOrderSeq++).padStart(3, "0")}`;
        state.isDirty = true;
        state.orders.push({
          id: oid,
          customerName: `Khách ${oid}`,
          direction: dir,
          slotHour,
          bookingTimeMin: Math.max(0, slotHour * 60 - 120),
          seats,
          pickup: pk,
          dropoff: dp,
          directTimeMin: estimateLeg(pk, dp).min,
          assignedCar: null,
          status: "Chờ routing",
        });
        state.filterHour = String(slotHour);
        populateHourFilter();
        renderAll(false);
        announce(`Đã thêm đơn mẫu ${oid} lúc ${String(slotHour).padStart(2, "0")}:00.`);
      });

      document.getElementById("clear-orders-btn").addEventListener("click", () => {
        document.getElementById("preset-day-select").value = "EMPTY";
        loadPresetDay("EMPTY", false);
      });

      document.getElementById("order-list").addEventListener("click", (e) => {
        const btn = e.target.closest(".remove-order-btn");
        if (!btn) return;
        const oid = btn.dataset.id;
        state.isDirty = true;
        state.orders = state.orders.filter((o) => o.id !== oid);
        renderAll(false);
        announce(`Đã xóa đơn ${oid}.`);
      });

      // Toggle individual vehicle route on click (click again to restore all)
      document.getElementById("fleet-cards").addEventListener("click", (e) => {
        const card = e.target.closest(".car-card");
        if (!card) return;
        const carId = card.dataset.car;
        state.selectedTripKey = null;
        state.selectedCar = state.selectedCar === carId ? null : carId;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
        announce(state.selectedCar ? `Chỉ hiển thị các lượt của ${state.selectedCar}.` : "Hiển thị tất cả 6 xe.");
      });

      // Toggle specific hourly trip on Timeline click
      document.getElementById("gantt-container").addEventListener("click", (e) => {
        const bar = e.target.closest(".gantt-bar");
        if (!bar) return;
        const tKey = bar.dataset.tripKey;
        state.selectedCar = null;
        state.selectedTripKey = state.selectedTripKey === tKey ? null : tKey;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
        announce(state.selectedTripKey ? `Đang xem lượt ${tKey}.` : "Hiển thị tất cả các lượt.");
      });

      document.getElementById("filter-hour-select").addEventListener("change", (e) => {
        state.filterHour = e.target.value;
        state.selectedTripKey = null;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
      });

      document.getElementById("show-all-cars-btn").addEventListener("click", () => {
        state.selectedCar = null;
        state.selectedTripKey = null;
        state.filterHour = "ALL";
        document.getElementById("filter-hour-select").value = "ALL";
        renderAll(false);
        ensureVisibleOsrmRoads(false);
        announce("Hiển thị tất cả 6 xe.");
      });

      document.getElementById("zoom-all-btn").addEventListener("click", () => {
        map.fitBounds([[20.40, 105.70], [21.11, 106.40]], { padding: [24, 24] });
      });
      document.getElementById("zoom-tb-btn").addEventListener("click", () => {
        map.setView([20.4463, 106.3366], 13);
      });
      document.getElementById("zoom-hn-btn").addEventListener("click", () => {
        map.setView([21.022, 105.84], 12);
      });

      document.querySelectorAll('input[name="algo"]').forEach((r) => {
        r.addEventListener("change", () => {
          state.algo = r.value;
          if (state.orders.length > 0) {
            runRouting(false);
          } else {
            renderRouteDetails();
          }
        });
      });

      document.getElementById("run-routing-btn").addEventListener("click", () => runRouting(false));

      // Init
      indexPoints();
      initGeoAndDepots();
      populateHourSelects();
      syncDirectionDatalists();
      loadPresetDay("MEDIUM_2026", true);
    })();
  </script>
</body>
</html>
"""


def build_dispatch_console(out_path: Path | None = None) -> Path:
    pool = load_point_pool()
    payload = {
        "depots": {"TB": DEPOT_TB, "HN": DEPOT_HN},
        "geo": load_geo_polygons(),
        "pool": pool,
        "presets": load_preset_days(),
        "presolvedMedium2026": load_presolved_medium_2026(),
    }
    json_str = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__DISPATCH_JSON__", json_str)

    target = out_path or (WEB_DIR / "dispatch.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    return target


if __name__ == "__main__":
    out = build_dispatch_console()
    print(f"Built static dispatch console at: {out} ({out.stat().st_size / 1024:.1f} KB)")
