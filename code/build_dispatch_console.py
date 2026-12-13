from __future__ import annotations

import json
import math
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
DEPOT_HN = {
    "point_id": "DEPOT_HN",
    "city": "HN",
    "area": "Bãi xe Nội thành Hà Nội",
    "street": "Nội thành Hà Nội",
    "lat": 20.980500,
    "lon": 105.841500,
}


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


def build_seed_orders(pool: dict[str, list[dict]]) -> list[dict]:
    tb = pool["TB"]
    hn = pool["HN"]
    specs = [
        ("ORD-01", "Nguyễn Văn An", "TB_TO_HN", 2, tb[2], hn[5]),
        ("ORD-02", "Trần Thị Bình", "TB_TO_HN", 1, tb[14], hn[24]),
        ("ORD-03", "Lê Minh Châu", "TB_TO_HN", 2, tb[31], hn[67]),
        ("ORD-04", "Phạm Quốc Dũng", "TB_TO_HN", 2, tb[52], hn[98]),
        ("ORD-05", "Hoàng Lan Anh", "TB_TO_HN", 1, tb[74], hn[120]),
        ("ORD-06", "Vũ Đức Hải", "HN_TO_TB", 2, hn[10], tb[8]),
        ("ORD-07", "Đặng Thu Hà", "HN_TO_TB", 1, hn[44], tb[39]),
        ("ORD-08", "Bùi Quang Minh", "HN_TO_TB", 2, hn[112], tb[66]),
    ]
    orders = []
    for oid, cname, direction, seats, pk, dp in specs:
        orders.append(
            {
                "id": oid,
                "customerName": cname,
                "direction": direction,
                "seats": seats,
                "pickup": pk,
                "dropoff": dp,
                "assignedCar": None,
                "status": "Chờ routing",
            }
        )
    return orders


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

    /* 2-Column Workspace: Map (Left) + Side Menu (Right) */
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

    @media (width < 1024px) {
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
      gap: 1rem;
      min-inline-size: 0;
      position: sticky;
      inset-block-start: 0.9rem;
      max-block-size: calc(100dvh - 1.8rem);
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
    }

    @media (width < 1024px) {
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

    .map-header h1 {
      margin: 0;
      font-size: clamp(1.08rem, 1.7vw, 1.32rem);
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
      block-size: clamp(460px, 64dvh, 660px);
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
      gap: 0.6rem 1.1rem;
      margin-block-start: 0.6rem;
      font-size: 0.78rem;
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

    /* Route Details Panel below Map */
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
      font-size: 0.88rem;
    }

    .route-stats {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem 0.9rem;
      font-size: 0.78rem;
      color: var(--text-secondary);
    }

    .seq-code {
      font-family: var(--font-mono);
      font-size: 0.75rem;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      padding: 0.35rem 0.5rem;
      border-radius: var(--radius-sm);
      overflow-x: auto;
      white-space: nowrap;
    }

    .stop-mini-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.28rem;
      max-block-size: 200px;
      overflow-y: auto;
      scrollbar-gutter: stable;
    }

    .stop-mini-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.5rem;
      font-size: 0.77rem;
      padding: 0.25rem 0.45rem;
      border-radius: 4px;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
    }

    /* Side Menu Sections */
    .side-section {
      display: grid;
      gap: 0.6rem;
      padding-block-end: 0.9rem;
      border-block-end: 1px solid var(--border-subtle);
    }

    .side-section:last-child {
      padding-block-end: 0;
      border-block-end: 0;
    }

    .section-title {
      margin: 0;
      font-size: 0.95rem;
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
      padding: 0.45rem 0.55rem;
      display: grid;
      gap: 0.1rem;
    }

    .stat-label {
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--text-secondary);
    }

    .stat-val {
      font-size: 0.94rem;
      font-weight: 800;
      font-variant-numeric: tabular-nums;
    }

    .booking-form {
      display: grid;
      gap: 0.7rem;
    }

    fieldset {
      border: 1px solid var(--border-light);
      border-radius: var(--radius-sm);
      padding: 0.45rem 0.6rem 0.55rem;
      margin: 0;
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem 0.9rem;
      align-items: center;
    }

    legend {
      font-size: 0.78rem;
      font-weight: 700;
      color: var(--text-secondary);
      padding-inline: 0.25rem;
    }

    .radio-opt {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      min-block-size: 28px;
      font-size: 0.84rem;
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
      font-size: 0.8rem;
      font-weight: 700;
      color: var(--text-secondary);
    }

    .field input[type="text"],
    .field input[list] {
      inline-size: 100%;
      min-block-size: 40px;
      padding-block: 0.4rem;
      padding-inline: 0.65rem;
      border: 1px solid #64748b;
      border-radius: var(--radius-sm);
      background: var(--bg-surface);
      font-size: max(1rem, 0.9rem);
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
      min-block-size: 36px;
      min-inline-size: 36px;
      padding-block: 0.35rem;
      padding-inline: 0.75rem;
      border-radius: var(--radius-sm);
      border: 1px solid var(--border-light);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-size: 0.82rem;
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
      min-block-size: 44px;
      background: #0f172a;
      border-color: #0f172a;
      color: #ffffff;
      font-size: 0.92rem;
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
      gap: 0.35rem;
      max-block-size: 190px;
      overflow-y: auto;
      scrollbar-gutter: stable;
      overscroll-behavior: contain;
    }

    .order-item {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 0.35rem;
      align-items: center;
      padding: 0.42rem 0.55rem;
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      background: var(--bg-subtle);
      font-size: 0.77rem;
    }

    .order-title {
      font-weight: 700;
      display: flex;
      flex-wrap: wrap;
      gap: 0.35rem;
      align-items: center;
    }

    .order-sub {
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .status-chip {
      font-size: 0.7rem;
      font-weight: 700;
      padding: 0.08rem 0.4rem;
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
      padding: 0.5rem 0.6rem;
      background: var(--bg-subtle);
      display: grid;
      gap: 0.25rem;
      text-align: start;
      cursor: pointer;
      min-block-size: 64px;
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
      font-size: 0.82rem;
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
      font-size: 0.73rem;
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
            <button type="button" class="btn btn-sm" id="show-all-cars-btn" hidden>Hiện tất cả xe</button>
          </div>
        </div>

        <div class="map-frame">
          <div id="dispatch-map" role="region" aria-label="Bản đồ đường phố tương tác OpenStreetMap / Google Maps và lộ trình xe"></div>
        </div>

        <div class="map-legend">
          <span class="legend-item"><span class="dot" style="background:#0f172a"></span> Bãi xe (Depot TB / HN)</span>
          <span class="legend-item"><span class="dot" style="background:#0284c7"></span> Điểm đón (P)</span>
          <span class="legend-item"><span class="dot" style="background:#059669"></span> Điểm trả (D)</span>
          <span class="legend-item"><span class="dot" style="background:#64748b"></span> Đơn chờ routing</span>
        </div>
      </section>

      <section class="card" aria-labelledby="route-detail-heading">
        <div class="map-header" style="margin-block-end:0.6rem">
          <h2 id="route-detail-heading" style="margin:0;font-size:1rem">Chi tiết Lộ trình Các xe</h2>
          <span class="pill" id="algo-status-pill">Kịch bản: S2</span>
        </div>
        <div class="route-details-grid" id="route-details-grid"></div>
      </section>
    </main>

    <aside class="side-menu" aria-label="Bảng điều khiển nhận đơn và routing">
      <section class="side-section" aria-labelledby="stats-heading">
        <h2 id="stats-heading" class="section-title">Thông số khách hàng hiện tại</h2>
        <div class="stats-strip" id="customer-stats">
          <div class="stat-box">
            <span class="stat-label">Đơn / Ghế</span>
            <span class="stat-val" id="stat-orders">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Đã xếp / Chờ</span>
            <span class="stat-val" id="stat-assigned">0 / 0</span>
          </div>
          <div class="stat-box">
            <span class="stat-label">Tổng km / Chi phí</span>
            <span class="stat-val" id="stat-cost">0 km</span>
          </div>
        </div>
      </section>

      <section class="side-section" aria-labelledby="booking-heading">
        <h2 id="booking-heading" class="section-title">Nhập địa chỉ khách</h2>
        <form id="booking-form" class="booking-form" aria-labelledby="booking-heading" novalidate>
          <fieldset>
            <legend>Chiều đi</legend>
            <span class="radio-opt">
              <input type="radio" id="dir-tb-hn" name="direction" value="TB_TO_HN" checked>
              <label for="dir-tb-hn">Thái Bình → Hà Nội</label>
            </span>
            <span class="radio-opt">
              <input type="radio" id="dir-hn-tb" name="direction" value="HN_TO_TB">
              <label for="dir-hn-tb">Hà Nội → Thái Bình</label>
            </span>
          </fieldset>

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

        <ul class="order-list" id="order-list" aria-label="Danh sách đơn khách hiện tại"></ul>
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

      const CAR_CONFIG = [
        { id: "XE_TB_1", city: "TB", dir: "TB_TO_HN", color: "#0284c7", depot: DATA.depots.TB },
        { id: "XE_TB_2", city: "TB", dir: "TB_TO_HN", color: "#0d9488", depot: DATA.depots.TB },
        { id: "XE_TB_3", city: "TB", dir: "TB_TO_HN", color: "#2563eb", depot: DATA.depots.TB },
        { id: "XE_HN_1", city: "HN", dir: "HN_TO_TB", color: "#7c3aed", depot: DATA.depots.HN },
        { id: "XE_HN_2", city: "HN", dir: "HN_TO_TB", color: "#db2777", depot: DATA.depots.HN },
        { id: "XE_HN_3", city: "HN", dir: "HN_TO_TB", color: "#ea580c", depot: DATA.depots.HN },
      ];

      const COST_PER_KM = 2500;
      const COST_PER_MIN = 500;
      const TOLL_PER_TRIP = 100000;
      const STOP_SERVICE_MIN = 3.0;
      const SAFE_TRIP_MIN = 160.0;
      const SOFT_END_PENALTY_PER_MIN = 5000;

      const OSRM_ROUTE_CACHE = new Map();

      const state = {
        orders: DATA.seedOrders.map((o) => ({ ...o })),
        routesByCar: {},
        selectedCar: null,
        algo: "S2",
        nextOrderSeq: DATA.seedOrders.length + 1,
        roadSource: "osrm",
      };

      const POINT_BY_LABEL = new Map();
      const POINT_BY_ID = new Map();

      function formatPointOption(pt) {
        const streetPart = pt.street ? `${pt.street}, ` : "";
        return `${pt.point_id} — ${streetPart}${pt.area}`;
      }

      function indexPoints() {
        for (const city of ["TB", "HN"]) {
          for (const pt of DATA.pool[city]) {
            const label = formatPointOption(pt);
            POINT_BY_LABEL.set(label.toLowerCase(), pt);
            POINT_BY_ID.set(pt.point_id.toLowerCase(), pt);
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
        const idPart = q.split("—")[0].trim();
        if (POINT_BY_ID.has(idPart)) {
          const p = POINT_BY_ID.get(idPart);
          return p.city === city ? p : null;
        }
        return DATA.pool[city].find((pt) => formatPointOption(pt).toLowerCase().includes(q)) || null;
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

      // Initialize Leaflet Map with real street tiles (Google Maps / Carto / Esri, compatible with file://)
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
            const latLngs = ring.map(([lon, lat]) => [lat, lon]);
            L.polygon(latLngs, {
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
            const latLngs = ring.map(([lon, lat]) => [lat, lon]);
            L.polygon(latLngs, {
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

      // Fast distance/time heuristic for client-side DARP sequencing, followed by real OSRM road geometry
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

      function evaluateStopSequence(startLoc, orders, stopSeq, distMat, timeMat) {
        const k = orders.length;
        let currIdx = 0;
        let currMin = 0.0;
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
            arrivalMin: 0,
            onboardAfter: 0,
          },
        ];

        for (let sIdx = 0; sIdx < stopSeq.length; sIdx++) {
          const [stype, pos] = stopSeq[sIdx];
          const nextIdx = stype === "PICKUP" ? 1 + pos : 1 + k + pos;
          const legKm = distMat[currIdx][nextIdx];
          const legMin = timeMat[currIdx][nextIdx];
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
            point: stype === "PICKUP" ? orders[pos].pickup : orders[pos].dropoff,
            arrivalMin: arr,
            onboardAfter: onboard,
          });
          currMin += STOP_SERVICE_MIN;
          currIdx = nextIdx;
        }

        const durationMin = currMin;
        const costVnd = COST_PER_KM * totalKm + COST_PER_MIN * durationMin + (totalKm > 0 ? TOLL_PER_TRIP : 0);
        const excessWeighted = [];
        for (let i = 0; i < k; i++) {
          const ride = dropArr[i] - pickArr[i];
          const direct = timeMat[1 + i][1 + k + i];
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
          costVnd,
          avgExcess,
          p95Excess,
          roadLatLngs: stops.map((s) => [s.point.lat, s.point.lon]),
          isRealRoad: false,
        };
      }

      function solveVehicleRoute(car, orders, algo) {
        const k = orders.length;
        if (k === 0) return null;

        const nodes = [car.depot, ...orders.map((o) => o.pickup), ...orders.map((o) => o.dropoff)];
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
          return evaluateStopSequence(car.depot, orders, [["PICKUP", 0], ["DROPOFF", 0]], distMat, timeMat);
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
          return evaluateStopSequence(car.depot, orders, seq, distMat, timeMat);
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
                      const maxRide = alpha * timeMat[1 + i][1 + k + i] + delta;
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

        return evaluateStopSequence(car.depot, orders, bestSeq, distMat, timeMat);
      }

      // Fetch real road-following route geometry & leg distances/durations via OSRM /route/v1/driving/
      async function fetchOsrmRoadForRoute(routeObj) {
        const stops = routeObj.stops;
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

        // Convert GeoJSON [lon, lat] -> Leaflet [lat, lon]
        routeObj.roadLatLngs = osrmRoute.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
        routeObj.isRealRoad = true;

        // Recompute real arrival minutes & km using OSRM legs
        if (osrmRoute.legs && osrmRoute.legs.length === stops.length - 1) {
          let currMin = 0;
          let totalKm = 0;
          let deadheadKm = 0;
          const pickArr = {};
          const dropArr = {};

          for (let i = 0; i < osrmRoute.legs.length; i++) {
            const leg = osrmRoute.legs[i];
            const legKm = leg.distance / 1000.0;
            const legMin = leg.duration / 60.0;
            const prevStop = stops[i];
            const nxtStop = stops[i + 1];

            totalKm += legKm;
            if (prevStop.onboardAfter === 0) deadheadKm += legKm;
            currMin += legMin;
            nxtStop.arrivalMin = currMin;

            if (nxtStop.type === "PICKUP") pickArr[nxtStop.requestId] = currMin;
            if (nxtStop.type === "DROPOFF") dropArr[nxtStop.requestId] = currMin;
            currMin += STOP_SERVICE_MIN;
          }

          routeObj.totalKm = totalKm;
          routeObj.deadheadKm = deadheadKm;
          routeObj.durationMin = currMin;
          routeObj.costVnd = COST_PER_KM * totalKm + COST_PER_MIN * currMin + (totalKm > 0 ? TOLL_PER_TRIP : 0);

          const excessWeighted = [];
          for (const ord of routeObj.orders) {
            const ride = (dropArr[ord.id] || 0) - (pickArr[ord.id] || 0);
            const direct = estimateLeg(ord.pickup, ord.dropoff).min;
            const ex = Math.max(0, ride - direct);
            for (let s = 0; s < ord.seats; s++) excessWeighted.push(ex);
          }
          excessWeighted.sort((a, b) => a - b);
          routeObj.avgExcess = excessWeighted.reduce((a, b) => a + b, 0) / Math.max(1, excessWeighted.length);
          const p95Idx = Math.min(excessWeighted.length - 1, Math.floor(0.95 * (excessWeighted.length - 1)));
          routeObj.p95Excess = excessWeighted[p95Idx] || 0;
        }
      }

      async function runRouting(fitView = false) {
        const routeBtn = document.getElementById("run-routing-btn");
        routeBtn.setAttribute("aria-busy", "true");
        routeBtn.textContent = "Đang tìm lộ trình đường bộ...";

        const algoRadio = document.querySelector('input[name="algo"]:checked');
        state.algo = algoRadio ? algoRadio.value : "S2";

        const carBuckets = {};
        const carSeats = {};
        for (const c of CAR_CONFIG) {
          carBuckets[c.id] = [];
          carSeats[c.id] = 0;
        }

        for (const ord of state.orders) {
          const candidates = CAR_CONFIG.filter((c) => c.dir === ord.direction);
          let chosen = null;
          for (const c of candidates) {
            if (carSeats[c.id] + ord.seats <= 6) {
              if (chosen === null || carSeats[c.id] < carSeats[chosen.id]) chosen = c;
            }
          }
          if (chosen) {
            carBuckets[chosen.id].push(ord);
            carSeats[chosen.id] += ord.seats;
            ord.assignedCar = chosen.id;
            ord.status = chosen.id;
          } else {
            ord.assignedCar = null;
            ord.status = "Hết chỗ";
          }
        }

        state.routesByCar = {};
        const activeRoutes = [];
        for (const c of CAR_CONFIG) {
          const solved = solveVehicleRoute(c, carBuckets[c.id], state.algo);
          if (solved) {
            const routeObj = {
              car: c,
              orders: carBuckets[c.id],
              usedSeats: carSeats[c.id],
              ...solved,
            };
            state.routesByCar[c.id] = routeObj;
            activeRoutes.push(routeObj);
          }
        }

        // Fetch real OSRM road geometry in parallel
        let realRoadSuccess = 0;
        await Promise.all(
          activeRoutes.map(async (r) => {
            try {
              await fetchOsrmRoadForRoute(r);
              realRoadSuccess++;
            } catch (_) {
              r.isRealRoad = false;
            }
          })
        );
        state.roadSource = activeRoutes.length === 0 || realRoadSuccess > 0 ? "osrm" : "offline";

        routeBtn.removeAttribute("aria-busy");
        routeBtn.textContent = "Thực hiện Routing";

        renderAll(fitView);
        const assignedCount = state.orders.filter((o) => o.assignedCar).length;
        announce(`Đã hoàn tất routing (${state.algo}) cho ${assignedCount}/${state.orders.length} đơn khách.`);
      }

      function renderMap(fitView = false) {
        routeLayer.clearLayers();
        stopLayer.clearLayers();

        const visibleCars = state.selectedCar
          ? CAR_CONFIG.filter((c) => c.id === state.selectedCar)
          : CAR_CONFIG;

        const isolated = state.selectedCar !== null;
        const boundsPts = [];

        if (!isolated) {
          for (const ord of state.orders) {
            if (ord.assignedCar) continue;
            for (const [pt, lbl] of [[ord.pickup, "Đón"], [ord.dropoff, "Trả"]]) {
              L.circleMarker([pt.lat, pt.lon], {
                radius: 5.5,
                color: "#ffffff",
                weight: 1.5,
                fillColor: "#64748b",
                fillOpacity: 0.9,
              })
                .bindPopup(`<strong>${ord.id} (${lbl} - Chờ routing)</strong><br>${escapeHtml(pt.point_id)} · ${escapeHtml(pt.area)}`)
                .addTo(stopLayer);
              boundsPts.push([pt.lat, pt.lon]);
            }
          }
        }

        visibleCars.forEach((car) => {
          const route = state.routesByCar[car.id];
          if (!route) return;

          // White casing underline for crisp road visibility
          L.polyline(route.roadLatLngs, {
            color: "#ffffff",
            weight: isolated ? 8 : 6,
            opacity: 0.9,
          }).addTo(routeLayer);

          // Colored vehicle route following real streets
          const line = L.polyline(route.roadLatLngs, {
            color: car.color,
            weight: isolated ? 5 : 3.6,
            opacity: isolated ? 0.98 : 0.88,
            dashArray: route.isRealRoad ? null : "7 6",
          })
            .bindPopup(
              `<strong>${car.id}</strong> (${car.dir === "TB_TO_HN" ? "TB → HN" : "HN → TB"})<br>` +
              `${route.usedSeats}/6 ghế · ${route.totalKm.toFixed(1)} km · ${Math.round(route.durationMin)} phút`
            )
            .addTo(routeLayer);

          line.on("click", () => {
            state.selectedCar = state.selectedCar === car.id ? null : car.id;
            renderStatsAndFleet();
            renderMap(true);
            renderRouteDetails();
          });

          boundsPts.push(...route.roadLatLngs);

          route.stops.forEach((st) => {
            if (st.step === 0) return;
            const bg = isolated
              ? st.type === "PICKUP"
                ? "#0284c7"
                : "#059669"
              : car.color;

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
                `<strong>${car.id} · Bước ${st.step} (${st.code})</strong><br>` +
                `Đơn: ${escapeHtml(st.requestId)}${cnameTxt} · ${st.seats} ghế<br>` +
                `${escapeHtml(st.point.point_id)} — ${escapeHtml(st.point.area)}${streetTxt}<br>` +
                `Dự kiến: +${Math.round(st.arrivalMin)} phút · Trên xe: ${st.onboardAfter}/6`
              )
              .addTo(stopLayer);
          });
        });

        if (fitView && boundsPts.length > 0) {
          map.fitBounds(boundsPts, { padding: [36, 36], maxZoom: 14 });
        }

        const badge = document.getElementById("map-filter-badge");
        const resetBtn = document.getElementById("show-all-cars-btn");
        if (state.selectedCar) {
          badge.textContent = `Chỉ xem: ${state.selectedCar}`;
          resetBtn.hidden = false;
        } else {
          badge.textContent = "Hiển thị: Tất cả 6 xe";
          resetBtn.hidden = true;
        }
      }

      function renderRouteDetails() {
        const grid = document.getElementById("route-details-grid");
        const roadTxt = state.roadSource === "osrm" ? "Đường bộ OSRM" : "Ước lượng offline";
        document.getElementById("algo-status-pill").textContent = `Kịch bản: ${state.algo} · ${roadTxt}`;

        const visibleCars = state.selectedCar
          ? CAR_CONFIG.filter((c) => c.id === state.selectedCar)
          : CAR_CONFIG;

        grid.innerHTML = visibleCars
          .map((car) => {
            const route = state.routesByCar[car.id];
            if (!route) {
              return `
                <article class="route-card">
                  <div class="route-card-head">
                    <span style="display:inline-flex;align-items:center;gap:0.35rem">
                      <span class="dot" style="background:${car.color}"></span>${car.id}
                    </span>
                    <span class="status-chip">Chưa có khách</span>
                  </div>
                  <div class="route-stats"><span>Chiều: ${car.dir === "TB_TO_HN" ? "TB → HN" : "HN → TB"}</span><span>0/6 ghế</span></div>
                </article>`;
            }

            const seqTxt = route.stopSeq.map(([t, p]) => (t === "PICKUP" ? "P" : "D") + p).join(" → ");
            const stopItems = route.stops
              .map(
                (st) => `
              <li class="stop-mini-item">
                <span><strong>${st.step === 0 ? "START" : `${st.step}:${st.code}`}</strong> · ${escapeHtml(st.point.point_id)} (${escapeHtml(st.point.area)})</span>
                <span style="font-family:var(--font-mono);color:var(--text-secondary)">+${Math.round(st.arrivalMin)}p · [${st.onboardAfter}/6]</span>
              </li>`
              )
              .join("");

            return `
              <article class="route-card">
                <div class="route-card-head">
                  <span style="display:inline-flex;align-items:center;gap:0.35rem">
                    <span class="dot" style="background:${car.color}"></span>${car.id} (${car.dir === "TB_TO_HN" ? "TB→HN" : "HN→TB"})
                  </span>
                  <span class="status-chip routed">${route.usedSeats}/6 ghế (${route.orders.length} đơn)</span>
                </div>
                <div class="route-stats">
                  <span><strong>${route.totalKm.toFixed(1)} km</strong></span>
                  <span><strong>${Math.round(route.durationMin)} phút</strong></span>
                  <span><strong>${Math.round(route.costVnd).toLocaleString("en-US")} đ</strong></span>
                  <span>Đi vòng TB/P95: ${route.avgExcess.toFixed(1)} / ${route.p95Excess.toFixed(1)}p</span>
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
        const pendingOrders = totalOrders - assignedOrders;

        let totalKm = 0;
        let totalCost = 0;
        for (const r of Object.values(state.routesByCar)) {
          totalKm += r.totalKm;
          totalCost += r.costVnd;
        }

        document.getElementById("stat-orders").textContent = `${totalOrders} / ${totalSeats}g`;
        document.getElementById("stat-assigned").textContent = `${assignedOrders} / ${pendingOrders}`;
        document.getElementById("stat-cost").textContent = `${totalKm.toFixed(1)} km · ${Math.round(totalCost / 1000)}k đ`;

        const fleetEl = document.getElementById("fleet-cards");
        fleetEl.innerHTML = CAR_CONFIG.map((car) => {
          const route = state.routesByCar[car.id];
          const used = route ? route.usedSeats : 0;
          const isPressed = state.selectedCar === car.id;
          const slots = Array.from({ length: 6 }, (_, i) => `<span class="seat-slot ${i < used ? "used" : ""}"></span>`).join("");
          const dirTxt = car.dir === "TB_TO_HN" ? "TB→HN" : "HN→TB";
          const routeTxt = route ? `${route.totalKm.toFixed(1)} km · ${Math.round(route.durationMin)}p` : "Trống";

          return `
            <button type="button" class="car-card" data-car="${car.id}" aria-pressed="${isPressed}" style="--car-color:${car.color}">
              <span class="car-head">
                <span style="display:inline-flex;align-items:center;gap:0.35rem">
                  <span class="dot" style="background:${car.color}"></span>${car.id}
                </span>
                <span>${used}/6 ghế</span>
              </span>
              <span class="seat-bar" aria-hidden="true">${slots}</span>
              <span class="car-meta">
                <span>${dirTxt}</span>
                <span>${routeTxt}</span>
              </span>
            </button>`;
        }).join("");
      }

      function renderOrderList() {
        const listEl = document.getElementById("order-list");
        if (state.orders.length === 0) {
          listEl.innerHTML = `<li class="order-item"><span>Chưa có đơn khách nào.</span></li>`;
          return;
        }

        listEl.innerHTML = state.orders
          .map((ord) => {
            const chipCls = ord.assignedCar ? "routed" : ord.status === "Hết chỗ" ? "rejected" : "";
            const namePart = ord.customerName ? `${escapeHtml(ord.customerName)} · ` : "";
            return `
              <li class="order-item">
                <div style="min-inline-size:0">
                  <div class="order-title">
                    <span>${ord.id}</span>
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

      function renderAll(fitView = false) {
        renderStatsAndFleet();
        renderOrderList();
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

      // Wire Form & Controls
      const form = document.getElementById("booking-form");
      const pickupInput = document.getElementById("pickup-input");
      const dropoffInput = document.getElementById("dropoff-input");
      const formError = document.getElementById("form-error");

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

        const seats = Number(document.querySelector('input[name="seats"]:checked').value);
        const cname = document.getElementById("customer-name").value.trim();
        const oid = `ORD-${String(state.nextOrderSeq++).padStart(2, "0")}`;

        state.orders.push({
          id: oid,
          customerName: cname,
          direction: dir,
          seats,
          pickup: pk,
          dropoff: dp,
          assignedCar: null,
          status: "Chờ routing",
        });

        form.reset();
        document.getElementById("dir-tb-hn").checked = dir === "TB_TO_HN";
        document.getElementById("dir-hn-tb").checked = dir === "HN_TO_TB";
        document.getElementById("seats-1").checked = true;
        formError.textContent = "";
        renderAll(false);
        announce(`Đã thêm đơn ${oid} (${seats} ghế). Nhấn Thực hiện Routing để xếp tuyến.`);
      });

      document.getElementById("add-sample-btn").addEventListener("click", () => {
        const dir = document.querySelector('input[name="direction"]:checked').value;
        const oCity = dir === "TB_TO_HN" ? "TB" : "HN";
        const dCity = dir === "TB_TO_HN" ? "HN" : "TB";
        const pk = DATA.pool[oCity][Math.floor(Math.random() * DATA.pool[oCity].length)];
        const dp = DATA.pool[dCity][Math.floor(Math.random() * DATA.pool[dCity].length)];
        const seats = [1, 1, 1, 2, 2, 3][Math.floor(Math.random() * 6)];
        const oid = `ORD-${String(state.nextOrderSeq++).padStart(2, "0")}`;
        state.orders.push({
          id: oid,
          customerName: `Khách ${oid}`,
          direction: dir,
          seats,
          pickup: pk,
          dropoff: dp,
          assignedCar: null,
          status: "Chờ routing",
        });
        renderAll(false);
        announce(`Đã thêm đơn mẫu ${oid}.`);
      });

      document.getElementById("clear-orders-btn").addEventListener("click", () => {
        state.orders = [];
        state.routesByCar = {};
        state.selectedCar = null;
        renderAll(false);
        announce("Đã xóa toàn bộ đơn khách.");
      });

      document.getElementById("order-list").addEventListener("click", (e) => {
        const btn = e.target.closest(".remove-order-btn");
        if (!btn) return;
        const oid = btn.dataset.id;
        state.orders = state.orders.filter((o) => o.id !== oid);
        renderAll(false);
        announce(`Đã xóa đơn ${oid}.`);
      });

      // Toggle individual vehicle route on click (click again to restore all)
      document.getElementById("fleet-cards").addEventListener("click", (e) => {
        const card = e.target.closest(".car-card");
        if (!card) return;
        const carId = card.dataset.car;
        state.selectedCar = state.selectedCar === carId ? null : carId;
        renderStatsAndFleet();
        renderMap(true);
        renderRouteDetails();
        announce(state.selectedCar ? `Chỉ hiển thị lộ trình của ${state.selectedCar}.` : "Hiển thị lộ trình tất cả 6 xe.");
      });

      document.getElementById("show-all-cars-btn").addEventListener("click", () => {
        state.selectedCar = null;
        renderStatsAndFleet();
        renderMap(true);
        renderRouteDetails();
        announce("Hiển thị lộ trình tất cả 6 xe.");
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
      syncDirectionDatalists();
      runRouting(true);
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
        "seedOrders": build_seed_orders(pool),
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
