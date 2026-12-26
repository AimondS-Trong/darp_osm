from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
GEO_DIR = DATA_DIR / "geo"
GENERATED_DIR = DATA_DIR / "generated"
WEB_DIR = PROJECT_ROOT / "web"

DEPOT_TB = {
    "point_id": "DEPOT_TB",
    "city": "TB",
    "area": "Bãi xe TP Thái Bình",
    "street": "TP Thái Bình",
    "lat": 20.446300,
    "lon": 106.336600,
}

ZONES_META = {
    "Z1": {
        "id": "Z1",
        "short": "Vùng 1",
        "name": "Vùng 1 · Đông & Cửa ngõ",
        "desc": "Long Biên, Hoàng Mai, Hai Bà Trưng, Hoàn Kiếm",
        "color": "#0284c7",
    },
    "Z2": {
        "id": "Z2",
        "short": "Vùng 2",
        "name": "Vùng 2 · Bắc & Tây Bắc",
        "desc": "Bắc Từ Liêm, Tây Hồ, Cầu Giấy, Ba Đình",
        "color": "#7c3aed",
    },
    "Z3": {
        "id": "Z3",
        "short": "Vùng 3",
        "name": "Vùng 3 · Tây & Tây Nam",
        "desc": "Hà Đông, Nam Từ Liêm, Thanh Xuân, Đống Đa",
        "color": "#ea580c",
    },
}

HN_AREA_TO_ZONE = {
    "Quận Long Biên": "Z1",
    "Quận Hoàng Mai": "Z1",
    "Quận Hai Bà Trưng": "Z1",
    "Quận Hoàn Kiếm": "Z1",
    "Quận Bắc Từ Liêm": "Z2",
    "Quận Tây Hồ": "Z2",
    "Quận Cầu Giấy": "Z2",
    "Quận Ba Đình": "Z2",
    "Nội thành Hà Nội": "Z2",
    "Quận Hà Đông": "Z3",
    "Quận Nam Từ Liêm": "Z3",
    "Quận Thanh Xuân": "Z3",
    "Quận Đống Đa": "Z3",
}

SCALE_PRESETS = [
    ("MEDIUM_X25", "M25", ["day_MEDIUM_seed_2026.json", "day_MEDIUM_seed_2027.json"], "day_MEDIUM_seed_2028.json"),
    ("LOW_X25", "L25", ["day_LOW_seed_2026.json", "day_LOW_seed_2027.json"], "day_LOW_seed_2028.json"),
    ("HIGH_X25", "H25", ["day_HIGH_seed_2026.json", "day_HIGH_seed_2027.json"], "day_HIGH_seed_2028.json"),
    ("MEDIUM_1X", "M1X", ["day_MEDIUM_seed_2026.json"], None),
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
                "zone": HN_AREA_TO_ZONE.get(feat.get("properties", {}).get("name", ""), "Z2"),
                "rings": _extract_polygon_rings(feat["geometry"], max_pts=45),
            }
            for feat in hn_raw.get("features", [])
        ],
    }


def load_point_pool_and_hubs() -> tuple[dict[str, list[dict]], dict[str, dict]]:
    raw = json.loads((GENERATED_DIR / "point_pool.json").read_text(encoding="utf-8"))
    out: dict[str, list[dict]] = {"TB": [], "HN": []}
    zone_coords: dict[str, list[tuple[float, float]]] = {"Z1": [], "Z2": [], "Z3": []}

    for city in ("TB", "HN"):
        for pt in raw[city]:
            lat = round(float(pt["lat"]), 6)
            lon = round(float(pt["lon"]), 6)
            area = pt.get("area", "")
            item = {
                "point_id": pt["point_id"],
                "city": city,
                "area": area,
                "street": pt.get("street", ""),
                "lat": lat,
                "lon": lon,
            }
            if city == "HN":
                z = HN_AREA_TO_ZONE.get(area, "Z2")
                item["zone"] = z
                zone_coords[z].append((lat, lon))
            out[city].append(item)

    hubs: dict[str, dict] = {}
    for z, coords in zone_coords.items():
        hubs[z] = {
            "point_id": f"{z}_HUB",
            "city": "HN",
            "zone": z,
            "area": f"Điểm tập kết {ZONES_META[z]['short']} HN",
            "street": ZONES_META[z]["desc"],
            "lat": round(statistics.mean(c[0] for c in coords), 6),
            "lon": round(statistics.mean(c[1] for c in coords), 6),
        }
    return out, hubs


def _get_order_hn_zone(order: dict, hn_zone_by_pid: dict[str, str]) -> str:
    if order["direction"] == "HN_TO_TB":
        pt = order["pickup"]
    else:
        pt = order["dropoff"]
    pid = pt["point_id"].upper()
    if pid in hn_zone_by_pid:
        return hn_zone_by_pid[pid]
    return HN_AREA_TO_ZONE.get(pt.get("area", ""), "Z2")


def load_scale_presets(hn_zone_by_pid: dict[str, str]) -> dict[str, list]:
    presets: dict[str, list] = {}
    for key, prefix, full_files, half_file in SCALE_PRESETS:
        combined: list[dict] = []
        for fname in full_files:
            raw = json.loads((GENERATED_DIR / fname).read_text(encoding="utf-8"))
            combined.extend(raw["orders"])
        if half_file:
            raw_half = json.loads((GENERATED_DIR / half_file).read_text(encoding="utf-8"))
            combined.extend(o for idx, o in enumerate(raw_half["orders"]) if idx % 2 == 0)

        combined.sort(key=lambda o: (int(o["slot_hour"]), int(o["booking_time_min"]), o["request_id"]))
        compact = []
        for idx, o in enumerate(combined, start=1):
            compact.append(
                [
                    f"{prefix}_{idx:03d}",
                    o["direction"],
                    int(o["slot_hour"]),
                    int(o["booking_time_min"]),
                    int(o["seats"]),
                    o["pickup"]["point_id"],
                    o["dropoff"]["point_id"],
                    round(float(o["direct_time_min"]), 2),
                    _get_order_hn_zone(o, hn_zone_by_pid),
                ]
            )
        presets[key] = compact
    return presets


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Demo Điều phối 18 Xe · 3 Khu vực Hà Nội (×3 Xe / ×2.5 Khách)</title>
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
      --z1: #0284c7;
      --z2: #7c3aed;
      --z3: #ea580c;
      --peak-bg: rgba(245, 158, 11, 0.14);
      --peak-border: rgba(217, 119, 6, 0.45);
      --radius-sm: 6px;
      --radius-md: 10px;
      --radius-lg: 14px;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.06);
      --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    *, *::before, *::after { box-sizing: border-box; }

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

    button, input, select { font: inherit; color: inherit; }

    /* 2-Column Workspace: Map + Timeline + KPIs (Left) | Side Menu (Right) */
    .console-shell {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 430px;
      gap: 1rem;
      max-inline-size: 1720px;
      margin-inline: auto;
      padding: 0.9rem;
      min-block-size: 100dvh;
      align-items: start;
    }

    @media (width < 1080px) {
      .console-shell { grid-template-columns: minmax(0, 1fr); }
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

    @media (width < 1080px) {
      .side-menu { position: static; max-block-size: none; }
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
      gap: 0.55rem;
      margin-block-end: 0.6rem;
    }

    .map-header h1,
    .map-header h2 {
      margin: 0;
      font-size: clamp(1.02rem, 1.5vw, 1.24rem);
      line-height: 1.25;
    }

    .filter-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.35rem;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 0.32rem;
      padding-block: 0.22rem;
      padding-inline: 0.6rem;
      border-radius: 999px;
      font-size: 0.76rem;
      font-weight: 700;
      background: var(--bg-subtle);
      border: 1px solid var(--border-light);
      color: var(--text-secondary);
      text-decoration: none;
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
      block-size: clamp(410px, 55dvh, 570px);
      z-index: 1;
    }

    .stop-pin {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      inline-size: 23px;
      block-size: 23px;
      border-radius: 50%;
      color: #ffffff;
      font-size: 10px;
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
      gap: 0.5rem 0.95rem;
      margin-block-start: 0.5rem;
      font-size: 0.75rem;
      color: var(--text-secondary);
    }

    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 0.32rem;
    }

    .dot {
      inline-size: 9px;
      block-size: 9px;
      border-radius: 50%;
      display: inline-block;
      flex: none;
    }

    .zone-swatch {
      inline-size: 13px;
      block-size: 13px;
      border-radius: 3px;
      border: 2px solid transparent;
      display: inline-block;
      flex: none;
    }

    /* Timeline (Gantt 18 xe chia 3 vùng) */
    .gantt-card { display: grid; gap: 0.55rem; }

    .gantt-scroller {
      overflow-x: auto;
      scrollbar-gutter: stable;
      padding-block-end: 0.2rem;
    }

    .gantt-inner {
      min-inline-size: 860px;
      display: grid;
      gap: 0.3rem;
    }

    .gantt-axis {
      display: grid;
      grid-template-columns: 96px 1fr;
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

    .gantt-zone-head {
      font-size: 0.75rem;
      font-weight: 800;
      padding: 0.24rem 0.5rem;
      border-radius: 5px;
      background: var(--bg-subtle);
      border-inline-start: 4px solid var(--zone-color, #64748b);
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-block-start: 0.22rem;
    }

    .gantt-rows { display: grid; gap: 0.24rem; }

    .gantt-row {
      display: grid;
      grid-template-columns: 96px 1fr;
      align-items: center;
      gap: 0.4rem;
    }

    .gantt-row.dimmed { opacity: 0.32; }

    .gantt-car-label {
      font-size: 0.76rem;
      font-weight: 800;
      display: inline-flex;
      align-items: center;
      gap: 0.32rem;
      font-family: var(--font-mono);
    }

    .gantt-track {
      position: relative;
      block-size: 26px;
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
      inset-block: 2px;
      border: 1px solid rgba(15, 23, 42, 0.25);
      border-radius: 4px;
      padding-inline: 3px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 0.66rem;
      font-weight: 700;
      color: #ffffff;
      cursor: pointer;
      overflow: hidden;
      white-space: nowrap;
      min-inline-size: 18px;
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
      inset-block: 5px;
      background: repeating-linear-gradient(-45deg, #f59e0b, #f59e0b 4px, #fef3c7 4px, #fef3c7 8px);
      border: 1px solid #d97706;
      border-radius: 3px 0 0 3px;
      pointer-events: none;
    }

    .gantt-prep {
      position: absolute;
      inset-block: 6px;
      background: #cbd5e1;
      border-radius: 0 3px 3px 0;
      pointer-events: none;
    }

    /* Daily KPI Strip */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 0.55rem;
      margin-block-end: 0.75rem;
    }

    .kpi-tile {
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.55rem 0.68rem;
      display: grid;
      gap: 0.14rem;
    }

    .kpi-label {
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--text-secondary);
    }

    .kpi-val {
      font-size: 1.04rem;
      font-weight: 800;
      font-variant-numeric: tabular-nums;
      color: var(--text-primary);
    }

    .kpi-sub {
      font-size: 0.7rem;
      color: var(--text-muted);
    }

    /* Route Details Panel */
    .route-details-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(270px, 1fr));
      gap: 0.72rem;
    }

    .route-card {
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.72rem;
      background: var(--bg-subtle);
      display: grid;
      gap: 0.42rem;
    }

    .route-card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.45rem;
      font-weight: 700;
      font-size: 0.84rem;
    }

    .route-stats {
      display: flex;
      flex-wrap: wrap;
      gap: 0.3rem 0.72rem;
      font-size: 0.75rem;
      color: var(--text-secondary);
    }

    .seq-code {
      font-family: var(--font-mono);
      font-size: 0.72rem;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      padding: 0.28rem 0.46rem;
      border-radius: var(--radius-sm);
      overflow-x: auto;
      white-space: nowrap;
    }

    .stop-mini-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.22rem;
      max-block-size: 170px;
      overflow-y: auto;
      scrollbar-gutter: stable;
    }

    .stop-mini-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.45rem;
      font-size: 0.74rem;
      padding: 0.22rem 0.42rem;
      border-radius: 4px;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
    }

    /* Side Menu */
    .side-section {
      display: grid;
      gap: 0.5rem;
      padding-block-end: 0.75rem;
      border-block-end: 1px solid var(--border-subtle);
    }

    .side-section:last-child {
      padding-block-end: 0;
      border-block-end: 0;
    }

    .section-title {
      margin: 0;
      font-size: 0.91rem;
      font-weight: 700;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.5rem;
    }

    .stats-strip {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.42rem;
    }

    .stat-box {
      background: var(--bg-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 0.4rem 0.48rem;
      display: grid;
      gap: 0.08rem;
    }

    .stat-label { font-size: 0.7rem; font-weight: 600; color: var(--text-secondary); }
    .stat-val { font-size: 0.85rem; font-weight: 800; font-variant-numeric: tabular-nums; }

    fieldset {
      border: 1px solid var(--border-light);
      border-radius: var(--radius-sm);
      padding: 0.38rem 0.52rem 0.46rem;
      margin: 0;
      display: flex;
      flex-wrap: wrap;
      gap: 0.42rem;
      align-items: center;
    }

    legend {
      font-size: 0.74rem;
      font-weight: 700;
      color: var(--text-secondary);
      padding-inline: 0.25rem;
    }

    .scenario-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.42rem;
      inline-size: 100%;
    }

    .policy-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.42rem;
      inline-size: 100%;
    }

    .scenario-box {
      display: flex;
      align-items: center;
      justify-content: center;
      min-block-size: 36px;
      padding-inline: 0.45rem;
      gap: 0.32rem;
      border: 1.5px solid var(--border-light);
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      font-size: 0.82rem;
      font-weight: 700;
    }

    .scenario-box:hover { background: #f1f5f9; }

    .scenario-box:has(input:checked) {
      border-color: var(--text-primary);
      background: var(--accent-soft);
      color: var(--accent);
      box-shadow: inset 0 0 0 1px var(--text-primary);
    }

    .scenario-box input[type="radio"] {
      accent-color: var(--accent);
      inline-size: 14px;
      block-size: 14px;
      margin: 0;
      cursor: pointer;
    }

    .scenario-box label {
      cursor: pointer;
      padding-block: 0.35rem;
      flex: 1 1 auto;
    }

    .field { display: flex; flex-direction: column; gap: 0.2rem; }
    .field label { font-size: 0.78rem; font-weight: 700; color: var(--text-secondary); }

    .field select,
    .inline-select {
      inline-size: 100%;
      min-block-size: 35px;
      padding-block: 0.28rem;
      padding-inline: 0.5rem;
      border: 1px solid #64748b;
      border-radius: var(--radius-sm);
      background: var(--bg-surface);
      font-size: 0.83rem;
    }

    .inline-select {
      inline-size: auto;
      min-block-size: 29px;
      padding-block: 0.12rem;
      padding-inline: 0.42rem;
      font-size: 0.79rem;
    }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.32rem;
      min-block-size: 34px;
      min-inline-size: 34px;
      padding-block: 0.28rem;
      padding-inline: 0.65rem;
      border-radius: var(--radius-sm);
      border: 1px solid var(--border-light);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-size: 0.79rem;
      font-weight: 700;
      cursor: pointer;
    }

    .btn:hover { background: #e2e8f0; }

    .btn[aria-pressed="true"] {
      background: var(--text-primary);
      border-color: var(--text-primary);
      color: #ffffff;
    }

    .btn-sm {
      min-block-size: 27px;
      min-inline-size: 27px;
      padding-block: 0.12rem;
      padding-inline: 0.48rem;
      font-size: 0.73rem;
    }

    .btn-route {
      inline-size: 100%;
      min-block-size: 40px;
      background: #0f172a;
      border-color: #0f172a;
      color: #ffffff;
      font-size: 0.88rem;
    }

    .btn-route:hover { background: #1e293b; }
    .btn-route[aria-busy="true"] { opacity: 0.75; cursor: progress; }

    .fleet-zones { display: grid; gap: 0.55rem; }

    .fleet-zone-group {
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 0.48rem;
      background: #f8fafc;
      display: grid;
      gap: 0.4rem;
    }

    .fleet-zone-title {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.76rem;
      font-weight: 800;
      color: var(--text-primary);
    }

    .fleet-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.36rem;
    }

    .car-card {
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 0.38rem 0.46rem;
      background: var(--bg-surface);
      display: grid;
      gap: 0.18rem;
      text-align: start;
      cursor: pointer;
    }

    .car-card:hover { border-color: var(--border-light); background: #f1f5f9; }

    .car-card[aria-pressed="true"] {
      border-color: var(--text-primary);
      background: var(--accent-soft);
      box-shadow: inset 0 0 0 1px var(--text-primary);
    }

    .car-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.2rem;
      font-size: 0.76rem;
      font-weight: 800;
      font-family: var(--font-mono);
    }

    .seat-bar { display: inline-flex; gap: 2px; align-items: center; }

    .seat-slot {
      inline-size: 10px;
      block-size: 6px;
      border-radius: 2px;
      background: #cbd5e1;
    }

    .seat-slot.used { background: var(--car-color, var(--accent)); }

    .car-meta {
      font-size: 0.69rem;
      color: var(--text-secondary);
      display: flex;
      justify-content: space-between;
      gap: 0.25rem;
    }

    .order-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.3rem;
      max-block-size: 230px;
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
    }

    .order-item {
      display: grid;
      gap: 0.2rem;
      padding: 0.34rem 0.48rem;
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      font-size: 0.73rem;
    }

    .order-title {
      font-weight: 700;
      display: flex;
      flex-wrap: wrap;
      gap: 0.28rem;
      align-items: center;
    }

    .order-sub {
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .status-chip {
      font-size: 0.67rem;
      font-weight: 700;
      padding: 0.06rem 0.36rem;
      border-radius: 999px;
      background: #e2e8f0;
      color: #334155;
    }

    .status-chip.routed { background: #dcfce7; color: #166534; }
    .status-chip.spill { background: #fef3c7; color: #92400e; }
    .status-chip.rejected { background: #fee2e2; color: #991b1b; }

    .zone-chip {
      font-size: 0.66rem;
      font-weight: 800;
      padding: 0.05rem 0.32rem;
      border-radius: 4px;
      color: #ffffff;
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
  <a href="#main-content" class="skip-link visually-hidden">Chuyển đến bản đồ điều phối 18 xe</a>
  <div id="live-announcer" class="visually-hidden" aria-live="polite" aria-atomic="true"></div>

  <div class="console-shell">
    <main id="main-content" class="map-column" tabindex="-1">
      <section class="card" aria-labelledby="map-heading">
        <div class="map-header">
          <h1 id="map-heading">Demo ×3 Xe (18 xe) · ×2.5 Khách · 3 Khu vực Hà Nội</h1>
          <div class="filter-bar">
            <a href="./dispatch.html" class="pill" title="Quay lại bản mô hình 6 xe gốc">← Bản 6 xe (1×)</a>
            <button type="button" class="btn btn-sm" id="zoom-all-btn">Toàn tuyến</button>
            <button type="button" class="btn btn-sm" id="zoom-tb-btn">Thái Bình</button>
            <button type="button" class="btn btn-sm" id="zoom-hn-btn">Hà Nội</button>
          </div>
        </div>

        <div class="filter-bar" style="margin-block-end:0.6rem">
          <span style="font-size:0.76rem;font-weight:700;color:var(--text-secondary)">Lọc vùng HN:</span>
          <button type="button" class="btn btn-sm zone-filter-btn" data-zone="ALL" aria-pressed="true">Tất cả 3 vùng</button>
          <button type="button" class="btn btn-sm zone-filter-btn" data-zone="Z1" aria-pressed="false">Vùng 1 · Đông</button>
          <button type="button" class="btn btn-sm zone-filter-btn" data-zone="Z2" aria-pressed="false">Vùng 2 · Tây Bắc</button>
          <button type="button" class="btn btn-sm zone-filter-btn" data-zone="Z3" aria-pressed="false">Vùng 3 · Tây Nam</button>
          <span class="pill pill-active" id="map-filter-badge">Khung 07:00</span>
          <button type="button" class="btn btn-sm" id="show-all-cars-btn" hidden>Hiện tất cả</button>
        </div>

        <div class="map-frame">
          <div id="dispatch-map" role="region" aria-label="Bản đồ 18 xe chia 3 vùng Hà Nội"></div>
        </div>

        <div class="map-legend">
          <span class="legend-item"><span class="zone-swatch" style="background:rgba(14,165,233,0.42);border-color:#0369a1"></span> Vùng 1 · Đông: Long Biên, Hoàng Mai, HBT, Hoàn Kiếm</span>
          <span class="legend-item"><span class="zone-swatch" style="background:rgba(168,85,247,0.42);border-color:#6d28d9"></span> Vùng 2 · Tây Bắc: Bắc Từ Liêm, Tây Hồ, Cầu Giấy, Ba Đình</span>
          <span class="legend-item"><span class="zone-swatch" style="background:rgba(249,115,22,0.42);border-color:#c2410c"></span> Vùng 3 · Tây Nam: Hà Đông, Nam Từ Liêm, Thanh Xuân, Đống Đa</span>
        </div>
      </section>

      <section class="card gantt-card" aria-labelledby="timeline-heading">
        <div class="map-header" style="margin-block-end:0">
          <h2 id="timeline-heading">Timeline 18 Xe (3 vùng × 6 xe · 16 giờ tròn 04:00 – 19:00)</h2>
          <div class="filter-bar">
            <label for="filter-hour-select" style="font-size:0.79rem;font-weight:700;color:var(--text-secondary)">Khung giờ</label>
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
          <span class="legend-item"><span class="dot" style="background:#cbd5e1"></span> Nghỉ 20p</span>
          <span class="legend-item"><span class="dot" style="background:rgba(245,158,11,0.55)"></span> Cao điểm HN</span>
        </div>
      </section>

      <section class="card" aria-labelledby="route-detail-heading">
        <div class="map-header" style="margin-block-end:0.6rem">
          <h2 id="route-detail-heading">KPI Cả ngày &amp; Chi tiết Lộ trình</h2>
          <span class="pill" id="algo-status-pill">Kịch bản: S2</span>
        </div>
        <div class="kpi-grid" id="daily-kpi-strip"></div>
        <div class="route-details-grid" id="route-details-grid"></div>
      </section>
    </main>

    <aside class="side-menu" aria-label="Bảng điều khiển 18 xe và 3 khu vực">
      <section class="side-section" aria-labelledby="preset-heading">
        <h2 id="preset-heading" class="section-title">Kịch bản dữ liệu giả định</h2>
        <div class="field">
          <label for="preset-day-select">Tập dữ liệu ngày</label>
          <select id="preset-day-select">
            <option value="MEDIUM_X25" selected>MEDIUM ×2.5 khách (359 đơn / 447 ghế · 18 xe)</option>
            <option value="LOW_X25">LOW ×2.5 khách (251 đơn / 328 ghế · 18 xe)</option>
            <option value="HIGH_X25">HIGH ×2.5 khách (442 đơn / 567 ghế · 18 xe)</option>
            <option value="MEDIUM_1X">MEDIUM 1× gốc (158 đơn / 196 ghế · so sánh)</option>
          </select>
        </div>
      </section>

      <section class="side-section" aria-labelledby="routing-heading">
        <h2 id="routing-heading" class="section-title">Phân vùng &amp; Routing</h2>
        <fieldset>
          <legend>Quy tắc nhận khách</legend>
          <div class="policy-grid">
            <span class="scenario-box"><input type="radio" id="zone-overflow" name="zonePolicy" value="overflow" checked autocomplete="off"><label for="zone-overflow">Tràn vùng (≤160p)</label></span>
            <span class="scenario-box"><input type="radio" id="zone-strict" name="zonePolicy" value="strict" autocomplete="off"><label for="zone-strict">Vùng cứng</label></span>
          </div>
        </fieldset>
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

      <section class="side-section" aria-labelledby="stats-heading">
        <h2 id="stats-heading" class="section-title">Thông số khách hàng</h2>
        <div class="stats-strip">
          <div class="stat-box">
            <span class="stat-label">Đơn / Ghế</span>
            <span class="stat-val" id="stat-orders">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Đã xếp / Từ chối</span>
            <span class="stat-val" id="stat-assigned">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Lượt / Chi phí</span>
            <span class="stat-val" id="stat-cost">0 / 0M</span>
          </div>
        </div>
      </section>

      <section class="side-section" aria-labelledby="fleet-heading">
        <h2 id="fleet-heading" class="section-title">
          <span>Tình trạng ghế 18 xe</span>
          <span style="font-size:0.72rem;font-weight:600;color:var(--text-secondary)">Bấm xe để lọc</span>
        </h2>
        <div class="fleet-zones" id="fleet-cards"></div>
      </section>

      <section class="side-section" aria-labelledby="orders-heading">
        <h2 id="orders-heading" class="section-title">
          <span>Danh sách đơn khách</span>
          <span id="orders-count-badge" style="font-size:0.72rem;font-weight:600;color:var(--text-secondary)">0 đơn</span>
        </h2>
        <ul class="order-list" id="order-list" aria-label="Danh sách đơn khách theo bộ lọc"></ul>
      </section>
    </aside>
  </div>

  <script id="scale-data" type="application/json">__SCALE_JSON__</script>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" crossorigin=""></script>
  <script>
    (function () {
      "use strict";

      const DATA = JSON.parse(document.getElementById("scale-data").textContent);
      const SLOT_HOURS = Array.from({ length: 16 }, (_, i) => i + 4);
      const ZONE_IDS = ["Z1", "Z2", "Z3"];

      const CAR_CONFIG = [
        // Z1: Đông & Cửa ngõ
        { id: "Z1_TB_1", zone: "Z1", initCity: "TB", color: "#0284c7", depot: DATA.depots.TB },
        { id: "Z1_TB_2", zone: "Z1", initCity: "TB", color: "#0369a1", depot: DATA.depots.TB },
        { id: "Z1_TB_3", zone: "Z1", initCity: "TB", color: "#0ea5e9", depot: DATA.depots.TB },
        { id: "Z1_HN_1", zone: "Z1", initCity: "HN", color: "#2563eb", depot: DATA.hubs.Z1 },
        { id: "Z1_HN_2", zone: "Z1", initCity: "HN", color: "#1d4ed8", depot: DATA.hubs.Z1 },
        { id: "Z1_HN_3", zone: "Z1", initCity: "HN", color: "#38bdf8", depot: DATA.hubs.Z1 },
        // Z2: Bắc & Tây Bắc
        { id: "Z2_TB_1", zone: "Z2", initCity: "TB", color: "#7c3aed", depot: DATA.depots.TB },
        { id: "Z2_TB_2", zone: "Z2", initCity: "TB", color: "#6d28d9", depot: DATA.depots.TB },
        { id: "Z2_TB_3", zone: "Z2", initCity: "TB", color: "#9333ea", depot: DATA.depots.TB },
        { id: "Z2_HN_1", zone: "Z2", initCity: "HN", color: "#0d9488", depot: DATA.hubs.Z2 },
        { id: "Z2_HN_2", zone: "Z2", initCity: "HN", color: "#0f766e", depot: DATA.hubs.Z2 },
        { id: "Z2_HN_3", zone: "Z2", initCity: "HN", color: "#a855f7", depot: DATA.hubs.Z2 },
        // Z3: Tây & Tây Nam
        { id: "Z3_TB_1", zone: "Z3", initCity: "TB", color: "#ea580c", depot: DATA.depots.TB },
        { id: "Z3_TB_2", zone: "Z3", initCity: "TB", color: "#c2410c", depot: DATA.depots.TB },
        { id: "Z3_TB_3", zone: "Z3", initCity: "TB", color: "#f97316", depot: DATA.depots.TB },
        { id: "Z3_HN_1", zone: "Z3", initCity: "HN", color: "#db2777", depot: DATA.hubs.Z3 },
        { id: "Z3_HN_2", zone: "Z3", initCity: "HN", color: "#be185d", depot: DATA.hubs.Z3 },
        { id: "Z3_HN_3", zone: "Z3", initCity: "HN", color: "#d97706", depot: DATA.hubs.Z3 },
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
      const POINT_BY_ID = new Map();

      const state = {
        preset: "MEDIUM_X25",
        zonePolicy: "overflow",
        algo: "S2",
        orders: [],
        trips: [],
        selectedZone: "ALL",
        selectedCar: null,
        selectedTripKey: null,
        filterHour: "7",
      };

      function indexPoints() {
        POINT_BY_ID.set("DEPOT_TB", DATA.depots.TB);
        for (const z of ZONE_IDS) POINT_BY_ID.set(z + "_HUB", DATA.hubs[z]);
        for (const city of ["TB", "HN"]) {
          for (const pt of DATA.pool[city]) {
            POINT_BY_ID.set(pt.point_id.toUpperCase(), pt);
          }
        }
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

      // Leaflet Map (Google Maps default + Carto + Esri)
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

      map.createPane("zonePane");
      map.getPane("zonePane").style.zIndex = 350;

      const ZONE_STYLES = {
        Z1: { color: "#0369a1", fillColor: "#0ea5e9", hubLabel: "Vùng 1 · Đông" },
        Z2: { color: "#6d28d9", fillColor: "#a855f7", hubLabel: "Vùng 2 · Tây Bắc" },
        Z3: { color: "#c2410c", fillColor: "#f97316", hubLabel: "Vùng 3 · Tây Nam" },
      };

      function renderGeoAndHubs() {
        zoneLayer.clearLayers();
        depotLayer.clearLayers();

        for (const poly of DATA.geo.TB) {
          for (const ring of poly.rings) {
            L.polygon(ring.map(([lon, lat]) => [lat, lon]), {
              pane: "zonePane",
              color: "#0f172a",
              weight: 1.6,
              fillColor: "#3b82f6",
              fillOpacity: 0.08,
              interactive: false,
            }).addTo(zoneLayer);
          }
        }

        for (const poly of DATA.geo.HN) {
          const z = poly.zone || "Z2";
          const st = ZONE_STYLES[z] || ZONE_STYLES.Z2;
          const zMeta = DATA.zones[z];
          const active = state.selectedZone === "ALL" || state.selectedZone === z;
          for (const ring of poly.rings) {
            L.polygon(ring.map(([lon, lat]) => [lat, lon]), {
              pane: "zonePane",
              color: st.color,
              weight: active ? 2.6 : 1.0,
              opacity: active ? 0.92 : 0.35,
              fillColor: st.fillColor,
              fillOpacity: active ? 0.32 : 0.06,
              interactive: true,
            })
              .bindTooltip(`${poly.name} · ${zMeta.short}`, { sticky: true })
              .addTo(zoneLayer);
          }
        }

        // TB Depot
        const tbIcon = L.divIcon({
          className: "",
          html: `<span class="depot-pin">Bãi xe TB</span>`,
          iconSize: [72, 22],
          iconAnchor: [36, 11],
        });
        L.marker([DATA.depots.TB.lat, DATA.depots.TB.lon], { icon: tbIcon })
          .bindPopup(`<strong>${escapeHtml(DATA.depots.TB.area)}</strong>`)
          .addTo(depotLayer);

        // 3 HN Zone Hubs
        for (const z of ZONE_IDS) {
          const hub = DATA.hubs[z];
          const zMeta = DATA.zones[z];
          const st = ZONE_STYLES[z];
          const hIcon = L.divIcon({
            className: "",
            html: `<span class="depot-pin" style="background:${st.color}">${st.hubLabel}</span>`,
            iconSize: [106, 22],
            iconAnchor: [53, 11],
          });
          L.marker([hub.lat, hub.lon], { icon: hIcon })
            .bindPopup(`<strong>${escapeHtml(zMeta.name)}</strong><br>${escapeHtml(zMeta.desc)}`)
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
        // Calibrated against real OSRM S2 routes: HN ~36.5 km/h, TB ~39.3 km/h, highway ~78 km/h
        const speedKmh = cityA !== cityB ? 78.0 : cityA === "HN" ? 36.5 : 39.3;
        return { km, min: (km / speedKmh) * 60.0 };
      }

      const PERM_CACHE = new Map();
      function buildPermutations(n) {
        if (PERM_CACHE.has(n)) return PERM_CACHE.get(n);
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
        PERM_CACHE.set(n, res);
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
        let lastPickEnd = startTimeMin;

        const stops = [
          {
            step: 0,
            code: "START",
            type: "START",
            requestId: "-",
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
            lastPickEnd = arr + STOP_SERVICE_MIN;
          } else {
            dropArr[pos] = arr;
            onboard -= orders[pos].seats;
          }
          stops.push({
            step: sIdx + 1,
            code: (stype === "PICKUP" ? "P" : "D") + pos,
            type: stype,
            requestId: orders[pos].id,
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
        const pickupPhaseMin = lastPickEnd - startTimeMin;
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
          pickupPhaseMin,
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
                  step: 0, code: "START", type: "START", requestId: "-", seats: 0,
                  point: startLoc, arrivalMin: startTimeMin, onboardAfter: 0, legKm: 0, legMin: 0,
                },
              ],
              totalKm: 0, deadheadKm: 0, durationMin: 0, pickupPhaseMin: 0, endTimeMin: startTimeMin,
              costVnd: 0, avgExcess: 0, p95Excess: 0, endLoc: startLoc,
              roadLatLngs: [], isRealRoad: true, repositioned: false,
            };
          }
          const leg = estimateLeg(startLoc, emptyDestDepot);
          return {
            stopSeq: [],
            stops: [
              {
                step: 0, code: "START", type: "START", requestId: "-", seats: 0,
                point: startLoc, arrivalMin: startTimeMin, onboardAfter: 0, legKm: 0, legMin: 0,
              },
              {
                step: 1, code: "REPOS", type: "REPOSITION", requestId: "-", seats: 0,
                point: emptyDestDepot, arrivalMin: startTimeMin + leg.min, onboardAfter: 0,
                legKm: leg.km, legMin: leg.min,
              },
            ],
            totalKm: leg.km,
            deadheadKm: leg.km,
            durationMin: leg.min,
            pickupPhaseMin: 0,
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
                      if (ride > alpha * direct + delta) {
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

      function runScaleSimulation() {
        const ordersByBucket = new Map();
        for (const ord of state.orders) {
          ord.assignedCar = null;
          ord.isSpill = false;
          ord.status = "Đầy 6/6";
          const key = `${ord.slotHour}_${ord.direction}_${ord.zone}`;
          if (!ordersByBucket.has(key)) ordersByBucket.set(key, []);
          ordersByBucket.get(key).push(ord);
        }

        const fleet = CAR_CONFIG.map((c) => ({
          id: c.id,
          zone: c.zone,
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
          const originCity = direction === "TB_TO_HN" ? "TB" : "HN";
          const destCity = direction === "TB_TO_HN" ? "HN" : "TB";
          const cutoff = hour * 60.0 - 60.0;
          const scheduledMin = hour * 60.0;

          // 1) Pick 1 earliest-ready car per zone on originCity & assign same-zone FCFS orders
          const zoneState = {};
          const overflowPool = [];

          for (const z of ZONE_IDS) {
            const cands = fleet.filter((c) => c.zone === z && c.city === originCity);
            cands.sort((a, b) => a.readyTimeMin - b.readyTimeMin || a.id.localeCompare(b.id));
            const car = cands[0];
            const bucket = (ordersByBucket.get(`${hour}_${direction}_${z}`) || []).slice();
            const eligible = bucket.filter((o) => o.bookingTimeMin <= cutoff + 1e-9);
            eligible.sort((a, b) => a.bookingTimeMin - b.bookingTimeMin || a.id.localeCompare(b.id));

            const accepted = [];
            let usedSeats = 0;
            for (const ord of eligible) {
              if (usedSeats + ord.seats <= MAX_SEATS) {
                accepted.push(ord);
                usedSeats += ord.seats;
              } else {
                overflowPool.push(ord);
              }
            }
            zoneState[z] = {
              car,
              accepted,
              usedSeats,
              rejectedSeats: bucket.reduce((s, o) => s + o.seats, 0) - usedSeats,
            };
          }

          // 2) Conditional overflow across adjacent zones if recipient stays <= SAFE_TRIP_MIN (160p)
          if (state.zonePolicy === "overflow" && overflowPool.length > 0) {
            overflowPool.sort((a, b) => a.bookingTimeMin - b.bookingTimeMin || a.id.localeCompare(b.id));
            for (const ord of overflowPool) {
              let bestChoice = null;
              for (const z of ZONE_IDS) {
                const zs = zoneState[z];
                if (!zs.car || zs.usedSeats + ord.seats > MAX_SEATS) continue;
                const candOrders = [...zs.accepted, ord];
                const startT = Math.max(scheduledMin, zs.car.readyTimeMin);
                const emptyDepot = destCity === "HN" ? DATA.hubs[z] : DATA.depots.TB;
                const testRes = solveTripStopSequence(zs.car.loc, startT, candOrders, state.algo, emptyDepot, true);
                if (testRes.durationMin <= SAFE_TRIP_MIN) {
                  if (!bestChoice || testRes.durationMin < bestChoice.dur) {
                    bestChoice = { z, dur: testRes.durationMin };
                  }
                }
              }
              if (bestChoice) {
                const target = zoneState[bestChoice.z];
                target.accepted.push(ord);
                target.usedSeats += ord.seats;
                ord.isSpill = true;
                zoneState[ord.zone].rejectedSeats = Math.max(0, zoneState[ord.zone].rejectedSeats - ord.seats);
              }
            }
          }

          // 3) Solve final routes and advance the 3 cars
          for (const z of ZONE_IDS) {
            const zs = zoneState[z];
            const car = zs.car;
            if (!car) continue;
            const accepted = zs.accepted;
            const usedSeats = zs.usedSeats;

            let moveEmpty = false;
            if (accepted.length === 0) {
              const remainingDestSlots = scheduleSlots
                .slice(stepIdx + 1)
                .filter(([, fd]) => (fd === "TB_TO_HN" ? "TB" : "HN") === destCity).length;
              const zoneCarsAtDest = fleet.filter((c) => c.zone === z && c.city === destCity).length;
              moveEmpty = zoneCarsAtDest < remainingDestSlots;
            }

            const prevReadyMin = car.readyTimeMin;
            const cascadeDelayMin = accepted.length > 0 || moveEmpty ? Math.max(0, prevReadyMin - scheduledMin) : 0.0;
            const startTimeMin = Math.max(scheduledMin, prevReadyMin);
            const emptyDepot = destCity === "HN" ? DATA.hubs[z] : DATA.depots.TB;
            const res = solveTripStopSequence(car.loc, startTimeMin, accepted, state.algo, emptyDepot, moveEmpty);

            accepted.forEach((o) => {
              o.assignedCar = car.id;
              o.status = o.isSpill
                ? `${car.id} (${String(hour).padStart(2, "0")}h · tràn)`
                : `${car.id} (${String(hour).padStart(2, "0")}h)`;
            });

            if (res.repositioned) {
              car.city = destCity;
              car.loc = { ...res.endLoc };
              car.readyTimeMin = res.endTimeMin + TURNAROUND_PREP_MIN;
            }

            solvedTrips.push({
              tripKey: `${hour}_${direction}_${z}`,
              slotHour: hour,
              direction,
              zone: z,
              carId: car.id,
              color: CAR_BY_ID[car.id].color,
              scheduledMin,
              prevReadyMin,
              startTimeMin,
              cascadeDelayMin,
              usedSeats,
              rejectedSeats: zs.rejectedSeats,
              orders: accepted,
              cycleWithPrepMin: res.repositioned ? res.durationMin + TURNAROUND_PREP_MIN : 0,
              onTime3h: cascadeDelayMin === 0 && (res.repositioned ? res.durationMin + TURNAROUND_PREP_MIN : 0) <= TARGET_CYCLE_MIN ? 1 : 0,
              ...res,
            });
          }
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
          renderMap(fitView);
        }
      }

      async function runRouting(fitView = false) {
        const routeBtn = document.getElementById("run-routing-btn");
        routeBtn.setAttribute("aria-busy", "true");
        routeBtn.textContent = "Đang chạy routing 18 xe...";

        const algoRadio = document.querySelector('input[name="algo"]:checked');
        state.algo = algoRadio ? algoRadio.value : "S2";
        const zoneRadio = document.querySelector('input[name="zonePolicy"]:checked');
        state.zonePolicy = zoneRadio ? zoneRadio.value : "overflow";

        runScaleSimulation();

        if (state.selectedTripKey && !state.trips.some((t) => t.tripKey === state.selectedTripKey)) {
          state.selectedTripKey = null;
        }

        populateHourFilter();
        renderAll(fitView);
        await ensureVisibleOsrmRoads(fitView);

        routeBtn.removeAttribute("aria-busy");
        routeBtn.textContent = "Thực hiện Routing";

        const assignedCount = state.orders.filter((o) => o.assignedCar).length;
        announce(`Đã lập lịch 18 xe (${state.algo}): phục vụ ${assignedCount}/${state.orders.length} đơn.`);
      }

      function getVisibleTrips() {
        return state.trips.filter((tr) => {
          if (state.selectedTripKey) return tr.tripKey === state.selectedTripKey;
          if (state.selectedCar && tr.carId !== state.selectedCar) return false;
          if (state.selectedZone !== "ALL" && tr.zone !== state.selectedZone) return false;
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

        visibleTrips.forEach((tr) => {
          if (!tr.repositioned || tr.roadLatLngs.length < 2) return;

          L.polyline(tr.roadLatLngs, {
            color: "#ffffff",
            weight: isolated ? 8 : 5.2,
            opacity: 0.9,
          }).addTo(routeLayer);

          const line = L.polyline(tr.roadLatLngs, {
            color: tr.color,
            weight: isolated ? 5 : 3.2,
            opacity: isolated ? 0.98 : 0.85,
            dashArray: tr.isRealRoad ? null : "7 6",
          })
            .bindPopup(
              `<strong>${tr.carId} (${DATA.zones[tr.zone].short}) · ${String(tr.slotHour).padStart(2, "0")}:00 ${tr.direction === "TB_TO_HN" ? "TB → HN" : "HN → TB"}</strong><br>` +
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
              ? st.type === "PICKUP" ? "#0284c7" : st.type === "DROPOFF" ? "#059669" : "#64748b"
              : tr.color;

            const icon = L.divIcon({
              className: "",
              html: `<span class="stop-pin" style="background:${bg}">${st.step}</span>`,
              iconSize: [23, 23],
              iconAnchor: [11.5, 11.5],
            });

            const streetTxt = st.point.street ? `<br>${escapeHtml(st.point.street)}` : "";
            L.marker([st.point.lat, st.point.lon], { icon })
              .bindPopup(
                `<strong>${tr.carId} (${String(tr.slotHour).padStart(2, "0")}:00) · Bước ${st.step} (${st.code})</strong><br>` +
                `Đơn: ${escapeHtml(st.requestId)} · ${st.seats} ghế<br>` +
                `${escapeHtml(st.point.point_id)} — ${escapeHtml(st.point.area)}${streetTxt}<br>` +
                `Dự kiến: ${minToHHMM(st.arrivalMin)} · Trên xe: ${st.onboardAfter}/6`
              )
              .addTo(stopLayer);
          });
        });

        if (fitView && boundsPts.length > 0) {
          map.fitBounds(boundsPts, { padding: [32, 32], maxZoom: 13 });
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
        } else {
          const zTxt = state.selectedZone === "ALL" ? "3 vùng" : DATA.zones[state.selectedZone].short;
          const hTxt = state.filterHour === "ALL" ? "16 giờ" : `Khung ${String(state.filterHour).padStart(2, "0")}:00`;
          badge.textContent = `${hTxt} · ${zTxt}`;
          resetBtn.hidden = !(state.selectedZone !== "ALL" || state.filterHour === "ALL");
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

        const peak1Left = pct(420), peak1Width = pct(540) - peak1Left;
        const peak2Left = pct(990), peak2Width = pct(1140) - peak2Left;

        const visibleZones = state.selectedZone === "ALL" ? ZONE_IDS : [state.selectedZone];
        const blocksHtml = visibleZones.map((z) => {
          const zMeta = DATA.zones[z];
          const zoneCars = CAR_CONFIG.filter((c) => c.zone === z);
          const zTrips = state.trips.filter((t) => t.zone === z && t.repositioned);
          const zSeats = zTrips.reduce((s, t) => s + t.usedSeats, 0);

          const rowsHtml = zoneCars.map((car) => {
            const carTrips = zTrips.filter((tr) => tr.carId === car.id);
            const rowDimmed = state.selectedCar && state.selectedCar !== car.id ? "dimmed" : "";
            const barsHtml = carTrips.map((tr) => {
              const barLeft = pct(tr.startTimeMin);
              const barWidth = Math.max(1.4, pct(tr.endTimeMin) - barLeft);
              const prepWidth = Math.max(0.4, pct(tr.endTimeMin + TURNAROUND_PREP_MIN) - pct(tr.endTimeMin));
              let delayHtml = "";
              if (tr.cascadeDelayMin > 0.5) {
                const dLeft = pct(tr.scheduledMin);
                const dWidth = Math.max(0.3, barLeft - dLeft);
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
            }).join("");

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

          return `
            <div class="gantt-zone-head" style="--zone-color:${zMeta.color}">
              <span>${escapeHtml(zMeta.name)} (${escapeHtml(zMeta.desc)})</span>
              <span style="color:var(--text-secondary)">${zTrips.length} lượt · ${zSeats} ghế</span>
            </div>
            <div class="gantt-rows">${rowsHtml}</div>
          `;
        }).join("");

        container.innerHTML = `
          <div class="gantt-axis">
            <span>Đội xe (18)</span>
            <div class="gantt-axis-track">${ticks}</div>
          </div>
          ${blocksHtml}
        `;
      }

      function renderDailyKpis() {
        const strip = document.getElementById("daily-kpi-strip");
        const activeZoneTrips = state.trips.filter((t) => state.selectedZone === "ALL" || t.zone === state.selectedZone);
        const relOrders = state.orders.filter((o) => state.selectedZone === "ALL" || o.zone === state.selectedZone);

        const totalSeats = relOrders.reduce((s, o) => s + o.seats, 0);
        const servedSeats = relOrders.filter((o) => o.assignedCar).reduce((s, o) => s + o.seats, 0);
        const fulfillPct = totalSeats > 0 ? (100 * servedSeats) / totalSeats : 0;

        const hnTrips = activeZoneTrips.filter((t) => t.direction === "HN_TO_TB" && t.orders.length > 0);
        const avgHnPickup = hnTrips.length > 0
          ? hnTrips.reduce((s, t) => s + t.pickupPhaseMin, 0) / hnTrips.length
          : 0;

        const activeTrips = activeZoneTrips.filter((t) => t.repositioned && t.orders.length > 0);
        const onTimePct = activeZoneTrips.length > 0
          ? (100 * activeZoneTrips.reduce((s, t) => s + t.onTime3h, 0)) / activeZoneTrips.length
          : 0;
        const avgCascade = activeZoneTrips.length > 0
          ? activeZoneTrips.reduce((s, t) => s + t.cascadeDelayMin, 0) / activeZoneTrips.length
          : 0;

        const occActivePct = activeTrips.length > 0
          ? (100 * activeTrips.reduce((s, t) => s + t.usedSeats, 0)) / (6 * activeTrips.length)
          : 0;
        const totalCost = activeZoneTrips.reduce((s, t) => s + t.costVnd, 0);
        const costPerPax = servedSeats > 0 ? totalCost / servedSeats : 0;

        strip.innerHTML = `
          <div class="kpi-tile">
            <span class="kpi-label">Đáp ứng nhu cầu</span>
            <span class="kpi-val">${fulfillPct.toFixed(1)}%</span>
            <span class="kpi-sub">${servedSeats} / ${totalSeats} ghế</span>
          </div>
          <div class="kpi-tile">
            <span class="kpi-label">Pha đón HN (HN→TB)</span>
            <span class="kpi-val">${avgHnPickup.toFixed(1)} phút</span>
            <span class="kpi-sub">Gốc 6 xe S2: ~69.8p</span>
          </div>
          <div class="kpi-tile">
            <span class="kpi-label">Đúng chu kỳ 3 giờ</span>
            <span class="kpi-val">${onTimePct.toFixed(1)}%</span>
            <span class="kpi-sub">Gốc 6 xe S2: ~20.8%</span>
          </div>
          <div class="kpi-tile">
            <span class="kpi-label">Trễ dây chuyền TB</span>
            <span class="kpi-val">${avgCascade.toFixed(1)} phút</span>
            <span class="kpi-sub">Gốc 6 xe S2: ~25.6p</span>
          </div>
          <div class="kpi-tile">
            <span class="kpi-label">Lấp đầy ghế (chuyến có khách)</span>
            <span class="kpi-val">${occActivePct.toFixed(1)}%</span>
            <span class="kpi-sub">${activeTrips.length}/${activeZoneTrips.length} lượt có khách</span>
          </div>
          <div class="kpi-tile">
            <span class="kpi-label">Chi phí / hành khách</span>
            <span class="kpi-val">${Math.round(costPerPax).toLocaleString("en-US")} đ</span>
            <span class="kpi-sub">Tổng ${(totalCost / 1e6).toFixed(1)}M đ/ngày</span>
          </div>
        `;
      }

      function renderRouteDetails() {
        const grid = document.getElementById("route-details-grid");
        const polTxt = state.zonePolicy === "overflow" ? "Tràn vùng ≤160p" : "Vùng cứng";
        document.getElementById("algo-status-pill").textContent = `Kịch bản: ${state.algo} · ${polTxt}`;

        const visibleTrips = getVisibleTrips().filter((t) => t.repositioned);
        if (visibleTrips.length === 0) {
          grid.innerHTML = `<article class="route-card"><div class="route-stats">Không có lượt nào lăn bánh trong bộ lọc hiện tại.</div></article>`;
          return;
        }

        grid.innerHTML = visibleTrips.map((tr) => {
          const seqTxt = tr.stopSeq.length > 0
            ? tr.stopSeq.map(([t, p]) => (t === "PICKUP" ? "P" : "D") + p).join(" → ")
            : "Điều rỗng cân bằng vùng";
          const stopItems = tr.stops.map((st) => `
            <li class="stop-mini-item">
              <span><strong>${st.step === 0 ? "START" : `${st.step}:${st.code}`}</strong> · ${escapeHtml(st.point.point_id)} (${escapeHtml(st.point.area)})</span>
              <span style="font-family:var(--font-mono);color:var(--text-secondary)">${minToHHMM(st.arrivalMin)} · [${st.onboardAfter}/6]</span>
            </li>`
          ).join("");

          const dirTxt = tr.direction === "TB_TO_HN" ? "TB→HN" : "HN→TB";
          const delayBadge = tr.cascadeDelayMin > 0.5 ? ` · Trễ +${Math.round(tr.cascadeDelayMin)}p` : "";
          const pickInfo = tr.orders.length > 0 ? `<span>Đón: ${tr.pickupPhaseMin.toFixed(1)}p</span>` : "";

          return `
            <article class="route-card">
              <div class="route-card-head">
                <span style="display:inline-flex;align-items:center;gap:0.35rem">
                  <span class="dot" style="background:${tr.color}"></span>${String(tr.slotHour).padStart(2, "0")}:00 ${dirTxt} · ${tr.carId}
                </span>
                <span class="status-chip routed">${tr.usedSeats}/6g (${tr.orders.length}đ)</span>
              </div>
              <div class="route-stats">
                <span><strong>${minToHHMM(tr.startTimeMin)}→${minToHHMM(tr.endTimeMin)}</strong>${delayBadge}</span>
                <span><strong>${tr.totalKm.toFixed(1)} km</strong></span>
                <span><strong>${Math.round(tr.durationMin)}p</strong></span>
                ${pickInfo}
                <span>${Math.round(tr.costVnd).toLocaleString("en-US")} đ</span>
              </div>
              <div class="seq-code">START → ${escapeHtml(seqTxt)}</div>
              <ul class="stop-mini-list">${stopItems}</ul>
            </article>`;
        }).join("");
      }

      function renderStatsAndFleet() {
        const relOrders = state.orders.filter((o) => state.selectedZone === "ALL" || o.zone === state.selectedZone);
        const totalOrders = relOrders.length;
        const totalSeats = relOrders.reduce((s, o) => s + o.seats, 0);
        const assignedOrders = relOrders.filter((o) => o.assignedCar).length;
        const rejectedOrders = totalOrders - assignedOrders;

        const relTrips = state.trips.filter((t) => state.selectedZone === "ALL" || t.zone === state.selectedZone);
        const activeCount = relTrips.filter((t) => t.repositioned && t.orders.length > 0).length;
        const totalCost = relTrips.reduce((s, t) => s + t.costVnd, 0);

        document.getElementById("stat-orders").textContent = `${totalOrders} / ${totalSeats}g`;
        document.getElementById("stat-assigned").textContent = `${assignedOrders} / ${rejectedOrders}`;
        document.getElementById("stat-cost").textContent = `${activeCount} lượt · ${(totalCost / 1e6).toFixed(1)}M`;

        const focusedTrip = state.selectedTripKey ? state.trips.find((t) => t.tripKey === state.selectedTripKey) : null;
        const visibleZones = state.selectedZone === "ALL" ? ZONE_IDS : [state.selectedZone];
        const fleetEl = document.getElementById("fleet-cards");

        fleetEl.innerHTML = visibleZones.map((z) => {
          const zMeta = DATA.zones[z];
          const zCars = CAR_CONFIG.filter((c) => c.zone === z);
          const cardsHtml = zCars.map((car) => {
            const carTrips = state.trips.filter((t) => t.carId === car.id && t.repositioned);
            let displaySeats = 0;
            let rightMeta = "Nghỉ";

            if (focusedTrip && focusedTrip.carId === car.id) {
              displaySeats = focusedTrip.usedSeats;
              rightMeta = `${String(focusedTrip.slotHour).padStart(2, "0")}h`;
            } else if (state.filterHour !== "ALL") {
              const hTrip = carTrips.find((t) => t.slotHour === Number(state.filterHour));
              displaySeats = hTrip ? hTrip.usedSeats : 0;
              rightMeta = hTrip ? `${hTrip.totalKm.toFixed(0)}km` : "Nghỉ";
            } else if (carTrips.length > 0) {
              displaySeats = Math.max(...carTrips.map((t) => t.usedSeats));
              rightMeta = `${carTrips.reduce((s, t) => s + t.totalKm, 0).toFixed(0)}km`;
            }

            const totalCarSeats = carTrips.reduce((s, t) => s + t.usedSeats, 0);
            const isPressed = state.selectedCar === car.id;
            const slots = Array.from({ length: 6 }, (_, i) => `<span class="seat-slot ${i < displaySeats ? "used" : ""}"></span>`).join("");

            return `
              <button type="button" class="car-card" data-car="${car.id}" aria-pressed="${isPressed}" style="--car-color:${car.color}">
                <span class="car-head">
                  <span style="display:inline-flex;align-items:center;gap:0.25rem">
                    <span class="dot" style="background:${car.color}"></span>${car.id}
                  </span>
                  <span>${displaySeats}/6g</span>
                </span>
                <span class="seat-bar" aria-hidden="true">${slots}</span>
                <span class="car-meta">
                  <span>${carTrips.length}L (${totalCarSeats}g)</span>
                  <span>${rightMeta}</span>
                </span>
              </button>`;
          }).join("");

          return `
            <div class="fleet-zone-group">
              <div class="fleet-zone-title">
                <span style="display:inline-flex;align-items:center;gap:0.35rem"><span class="dot" style="background:${zMeta.color}"></span>${escapeHtml(zMeta.name)}</span>
              </div>
              <div class="fleet-grid">${cardsHtml}</div>
            </div>`;
        }).join("");
      }

      function renderOrderList() {
        const listEl = document.getElementById("order-list");
        const focusedTrip = state.selectedTripKey ? state.trips.find((t) => t.tripKey === state.selectedTripKey) : null;

        const filtered = state.orders.filter((ord) => {
          if (focusedTrip) return focusedTrip.orders.some((o) => o.id === ord.id);
          if (state.selectedCar) return ord.assignedCar === state.selectedCar;
          if (state.selectedZone !== "ALL" && ord.zone !== state.selectedZone) return false;
          if (state.filterHour !== "ALL" && ord.slotHour !== Number(state.filterHour)) return false;
          return true;
        });

        document.getElementById("orders-count-badge").textContent = `${filtered.length}/${state.orders.length} đơn`;

        if (filtered.length === 0) {
          listEl.innerHTML = `<li class="order-item"><span>Không có đơn khách nào trong bộ lọc này.</span></li>`;
          return;
        }

        const capList = filtered.slice(0, 120);
        listEl.innerHTML = capList.map((ord) => {
          const zMeta = DATA.zones[ord.zone];
          const chipCls = ord.assignedCar ? (ord.isSpill ? "spill" : "routed") : "rejected";
          const hh = `${String(ord.slotHour).padStart(2, "0")}:00`;
          return `
            <li class="order-item">
              <div class="order-title">
                <span class="zone-chip" style="background:${zMeta.color}">${zMeta.short}</span>
                <span>${ord.id}</span>
                <span>[${hh}]</span>
                <span>${ord.seats}g</span>
                <span class="status-chip ${chipCls}">${escapeHtml(ord.status)}</span>
              </div>
              <div class="order-sub">${escapeHtml(ord.pickup.point_id)} (${escapeHtml(ord.pickup.area)}) → ${escapeHtml(ord.dropoff.point_id)} (${escapeHtml(ord.dropoff.area)})</div>
            </li>`;
        }).join("");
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

      function syncZoneButtons() {
        document.querySelectorAll(".zone-filter-btn").forEach((btn) => {
          btn.setAttribute("aria-pressed", btn.dataset.zone === state.selectedZone ? "true" : "false");
        });
      }

      function renderAll(fitView = false) {
        syncZoneButtons();
        renderGeoAndHubs();
        renderStatsAndFleet();
        renderOrderList();
        renderTimeline();
        renderDailyKpis();
        renderMap(fitView);
        renderRouteDetails();
      }

      function loadPresetDay(presetKey, fitView = false) {
        state.preset = presetKey;
        state.selectedCar = null;
        state.selectedTripKey = null;

        const rawList = DATA.presets[presetKey] || [];
        state.orders = rawList.map(([id, dir, hour, bMin, seats, pid, did, dTime, zone]) => ({
          id,
          direction: dir,
          slotHour: hour,
          bookingTimeMin: bMin,
          seats,
          pickup: POINT_BY_ID.get(String(pid).toUpperCase()),
          dropoff: POINT_BY_ID.get(String(did).toUpperCase()),
          directTimeMin: dTime,
          zone,
          assignedCar: null,
          isSpill: false,
          status: "Chờ routing",
        }));
        state.filterHour = "7";
        runRouting(fitView);
      }

      // Wire Controls
      document.getElementById("preset-day-select").addEventListener("change", (e) => {
        loadPresetDay(e.target.value, false);
      });

      document.querySelectorAll('input[name="zonePolicy"]').forEach((r) => {
        r.addEventListener("change", () => runRouting(false));
      });

      document.querySelectorAll('input[name="algo"]').forEach((r) => {
        r.addEventListener("change", () => runRouting(false));
      });

      document.getElementById("run-routing-btn").addEventListener("click", () => runRouting(false));

      document.querySelectorAll(".zone-filter-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedZone = btn.dataset.zone;
          state.selectedCar = null;
          state.selectedTripKey = null;
          renderAll(false);
          ensureVisibleOsrmRoads(false);
        });
      });

      document.getElementById("fleet-cards").addEventListener("click", (e) => {
        const card = e.target.closest(".car-card");
        if (!card) return;
        const carId = card.dataset.car;
        state.selectedTripKey = null;
        state.selectedCar = state.selectedCar === carId ? null : carId;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
      });

      document.getElementById("gantt-container").addEventListener("click", (e) => {
        const bar = e.target.closest(".gantt-bar");
        if (!bar) return;
        const tKey = bar.dataset.tripKey;
        state.selectedCar = null;
        state.selectedTripKey = state.selectedTripKey === tKey ? null : tKey;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
      });

      document.getElementById("filter-hour-select").addEventListener("change", (e) => {
        state.filterHour = e.target.value;
        state.selectedTripKey = null;
        renderAll(false);
        ensureVisibleOsrmRoads(false);
      });

      document.getElementById("show-all-cars-btn").addEventListener("click", () => {
        state.selectedZone = "ALL";
        state.selectedCar = null;
        state.selectedTripKey = null;
        state.filterHour = "7";
        document.getElementById("filter-hour-select").value = "7";
        renderAll(false);
        ensureVisibleOsrmRoads(false);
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

      // Init
      indexPoints();
      document.getElementById("zone-overflow").checked = true;
      state.zonePolicy = "overflow";
      loadPresetDay("MEDIUM_X25", true);
    })();
  </script>
</body>
</html>
"""


def build_scale_demo(out_path: Path | None = None) -> Path:
    pool, hubs = load_point_pool_and_hubs()
    hn_zone_by_pid = {pt["point_id"].upper(): pt["zone"] for pt in pool["HN"]}
    payload = {
        "depots": {"TB": DEPOT_TB},
        "hubs": hubs,
        "zones": ZONES_META,
        "geo": load_geo_polygons(),
        "pool": pool,
        "presets": load_scale_presets(hn_zone_by_pid),
    }
    json_str = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__SCALE_JSON__", json_str)

    target = out_path or (WEB_DIR / "dispatch_scale.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    return target


if __name__ == "__main__":
    out = build_scale_demo()
    print(f"Built 18-car 3-zone x2.5 demo at: {out} ({out.stat().st_size / 1024:.1f} KB)")
