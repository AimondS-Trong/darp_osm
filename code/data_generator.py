from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import Point, shape
from shapely.prepared import prep

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    BASE_SEED,
    DEPOT_HN,
    DEPOT_TB,
    GENERATED_DIR,
    GEO_DIR,
    LOAD_PROFILES,
    NUM_SEEDS,
    SLOT_HOURS,
)
from metrics import write_styled_excel
from osrm_client import OSRMClient, get_default_client

# Poisson demand rates per slot hour by direction (Spec 5.3)
TB_TO_HN_LAMBDA = {
    **{h: 4.6 for h in range(4, 9)},
    **{h: 2.4 for h in range(9, 14)},
    **{h: 3.4 for h in range(14, 18)},
    **{h: 1.8 for h in range(18, 20)},
}
HN_TO_TB_LAMBDA = {
    **{h: 1.6 for h in range(4, 8)},
    **{h: 3.0 for h in range(8, 14)},
    **{h: 4.6 for h in range(14, 20)},
}


def _load_geojson_polygon(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    features = data.get("features", [])
    if not features:
        raise ValueError(f"Empty GeoJSON features in {path}")
    return shape(features[0]["geometry"]).buffer(0)


def _load_hanoi_districts(path: Path) -> list[tuple[str, object]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for feat in data.get("features", []):
        name = str(feat.get("properties", {}).get("name", "Noi_Thanh_HN"))
        out.append((name, prep(shape(feat["geometry"]).buffer(0))))
    return out


def sample_snapped_points(
    city: str,
    polygon,
    count: int,
    osrm: OSRMClient,
    rng: np.random.Generator,
    default_area: str,
    sub_polygons: list[tuple[str, object]] | None = None,
    max_snap_m: float = 300.0,
) -> list[dict]:
    """Sample `count` random coordinates inside `polygon` snapped to OSRM roads (< max_snap_m)."""
    minx, miny, maxx, maxy = polygon.bounds
    prepared_poly = prep(polygon)
    prepared_buf = prep(polygon.buffer(0.002))

    points: list[dict] = []
    seen_coords: set[tuple[float, float]] = set()
    attempts = 0
    max_attempts = count * 80

    while len(points) < count and attempts < max_attempts:
        attempts += 1
        lon = float(rng.uniform(minx, maxx))
        lat = float(rng.uniform(miny, maxy))
        if not prepared_poly.contains(Point(lon, lat)):
            continue

        snap = osrm.snap_to_road(lat, lon)
        if float(snap["distance_m"]) >= max_snap_m:
            continue

        snapped_lat = float(snap["lat"])
        snapped_lon = float(snap["lon"])
        snapped_pt = Point(snapped_lon, snapped_lat)
        if not prepared_buf.contains(snapped_pt):
            continue

        coord_key = (round(snapped_lat, 5), round(snapped_lon, 5))
        if coord_key in seen_coords:
            continue
        seen_coords.add(coord_key)

        area = default_area
        if sub_polygons:
            for d_name, d_prep in sub_polygons:
                if d_prep.contains(snapped_pt):
                    area = d_name
                    break

        idx = len(points) + 1
        points.append(
            {
                "point_id": f"{city}_{idx:03d}",
                "city": city,
                "area": area,
                "street": str(snap.get("name", "")),
                "lat": snapped_lat,
                "lon": snapped_lon,
                "snap_distance_m": round(float(snap["distance_m"]), 2),
            }
        )

    if len(points) < count:
        raise RuntimeError(
            f"Only generated {len(points)}/{count} snapped points for {city} after {attempts} attempts"
        )
    return points


def generate_or_load_point_pool(
    osrm: OSRMClient,
    seed: int = BASE_SEED,
    force: bool = False,
) -> dict[str, list[dict]]:
    """Generate (or reuse cached) 100 TB + 150 HN road-snapped points."""
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    pool_json = GENERATED_DIR / "point_pool.json"
    pool_csv = GENERATED_DIR / "point_pool.csv"

    if pool_json.exists() and not force:
        return json.loads(pool_json.read_text(encoding="utf-8"))

    tb_poly = _load_geojson_polygon(GEO_DIR / "tp_thai_binh.geojson")
    hn_poly = _load_geojson_polygon(GEO_DIR / "noi_thanh_ha_noi.geojson")
    hn_districts = _load_hanoi_districts(GEO_DIR / "noi_thanh_ha_noi_12_quan.geojson")

    rng = np.random.default_rng(seed)
    tb_points = sample_snapped_points(
        city="TB",
        polygon=tb_poly,
        count=100,
        osrm=osrm,
        rng=rng,
        default_area="TP Thái Bình",
        max_snap_m=300.0,
    )
    hn_points = sample_snapped_points(
        city="HN",
        polygon=hn_poly,
        count=150,
        osrm=osrm,
        rng=rng,
        default_area="Nội thành Hà Nội",
        sub_polygons=hn_districts,
        max_snap_m=300.0,
    )

    pool = {"TB": tb_points, "HN": hn_points}
    pool_json.write_text(json.dumps(pool, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(tb_points + hn_points).to_csv(pool_csv, index=False, encoding="utf-8-sig")
    return pool


def _flatten_order_for_table(order: dict) -> dict:
    return {
        "request_id": order["request_id"],
        "load_profile": order["load_profile"],
        "seed": order["seed"],
        "direction": order["direction"],
        "slot_hour": order["slot_hour"],
        "booking_time_min": order["booking_time_min"],
        "seats": order["seats"],
        "pickup_id": order["pickup"]["point_id"],
        "pickup_area": order["pickup"]["area"],
        "pickup_lat": order["pickup"]["lat"],
        "pickup_lon": order["pickup"]["lon"],
        "dropoff_id": order["dropoff"]["point_id"],
        "dropoff_area": order["dropoff"]["area"],
        "dropoff_lat": order["dropoff"]["lat"],
        "dropoff_lon": order["dropoff"]["lon"],
        "direct_km": round(order["direct_km"], 3),
        "direct_time_min": round(order["direct_time_min"], 3),
    }


def generate_all_datasets(
    osrm: OSRMClient | None = None,
    force_pool: bool = False,
) -> dict:
    """Generate the 250-point pool and all 60 daily JSON + CSV/XLSX input files."""
    client = osrm or get_default_client()
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)

    pool = generate_or_load_point_pool(client, seed=BASE_SEED, force=force_pool)
    tb_points = pool["TB"]
    hn_points = pool["HN"]

    # Prewarm all 252 points (2 depots + 100 TB + 150 HN) in OSRM cache
    all_points = [DEPOT_TB, DEPOT_HN] + tb_points + hn_points
    client.prewarm_points(all_points)

    # Pre-fetch direct OSRM (km, min) lookup between TB and HN pool points
    tb_to_hn_direct: dict[tuple[str, str], tuple[float, float]] = {}
    hn_to_tb_direct: dict[tuple[str, str], tuple[float, float]] = {}
    dist_mat, time_mat = client.get_table(tb_points + hn_points)
    n_tb = len(tb_points)
    for i, tp in enumerate(tb_points):
        for j, hp in enumerate(hn_points):
            hj = n_tb + j
            tb_to_hn_direct[(tp["point_id"], hp["point_id"])] = (
                float(dist_mat[i, hj]),
                float(time_mat[i, hj]),
            )
            hn_to_tb_direct[(hp["point_id"], tp["point_id"])] = (
                float(dist_mat[hj, i]),
                float(time_mat[hj, i]),
            )

    all_orders_flat: list[dict] = []
    summary_rows: list[dict] = []
    sample_day_orders_flat: list[dict] = []

    for profile, mult in LOAD_PROFILES.items():
        for seed_offset in range(NUM_SEEDS):
            seed = BASE_SEED + seed_offset
            rng = np.random.default_rng(seed)
            day_orders: list[dict] = []
            seq = 0

            for slot_hour in SLOT_HOURS:
                for direction in ("TB_TO_HN", "HN_TO_TB"):
                    base_lam = (
                        TB_TO_HN_LAMBDA[slot_hour]
                        if direction == "TB_TO_HN"
                        else HN_TO_TB_LAMBDA[slot_hour]
                    )
                    n_orders = int(rng.poisson(base_lam * mult))
                    for _ in range(n_orders):
                        seq += 1
                        seats = int(rng.choice([1, 2, 3], p=[0.75, 0.20, 0.05]))
                        if direction == "TB_TO_HN":
                            pickup = tb_points[int(rng.integers(0, len(tb_points)))]
                            dropoff = hn_points[int(rng.integers(0, len(hn_points)))]
                            d_km, d_min = tb_to_hn_direct[(pickup["point_id"], dropoff["point_id"])]
                        else:
                            pickup = hn_points[int(rng.integers(0, len(hn_points)))]
                            dropoff = tb_points[int(rng.integers(0, len(tb_points)))]
                            d_km, d_min = hn_to_tb_direct[(pickup["point_id"], dropoff["point_id"])]

                        lead_min = int(rng.integers(65, 361))
                        booking_time_min = int(max(0, slot_hour * 60 - lead_min))
                        req_id = f"{profile[0]}_{seed}_{direction[:2]}_{slot_hour:02d}_{seq:03d}"

                        order = {
                            "request_id": req_id,
                            "load_profile": profile,
                            "seed": seed,
                            "direction": direction,
                            "slot_hour": int(slot_hour),
                            "booking_time_min": booking_time_min,
                            "seats": seats,
                            "pickup": pickup,
                            "dropoff": dropoff,
                            "direct_km": d_km,
                            "direct_time_min": d_min,
                        }
                        day_orders.append(order)
                        flat = _flatten_order_for_table(order)
                        all_orders_flat.append(flat)
                        if profile == "MEDIUM" and seed == BASE_SEED:
                            sample_day_orders_flat.append(flat)

            day_payload = {
                "load_profile": profile,
                "seed": seed,
                "orders": day_orders,
            }
            day_path = GENERATED_DIR / f"day_{profile}_seed_{seed}.json"
            day_path.write_text(json.dumps(day_payload, ensure_ascii=False), encoding="utf-8")

            total_seats = sum(o["seats"] for o in day_orders)
            tb_hn_seats = sum(o["seats"] for o in day_orders if o["direction"] == "TB_TO_HN")
            hn_tb_seats = sum(o["seats"] for o in day_orders if o["direction"] == "HN_TO_TB")
            summary_rows.append(
                {
                    "load_profile": profile,
                    "seed": seed,
                    "total_orders": len(day_orders),
                    "total_seats": total_seats,
                    "tb_to_hn_seats": tb_hn_seats,
                    "hn_to_tb_seats": hn_tb_seats,
                }
            )

    all_orders_df = pd.DataFrame(all_orders_flat)
    summary_df = pd.DataFrame(summary_rows)
    pool_df = pd.DataFrame(tb_points + hn_points)
    sample_df = pd.DataFrame(sample_day_orders_flat)

    all_orders_df.to_csv(GENERATED_DIR / "all_orders_60_days.csv", index=False, encoding="utf-8-sig")
    summary_df.to_csv(GENERATED_DIR / "summary_60_days_input.csv", index=False, encoding="utf-8-sig")

    write_styled_excel(
        {
            "Tong_Quan_60_Ngay": summary_df,
            "Point_Pool_TB_HN": pool_df,
            "Mau_MEDIUM_Seed_2026": sample_df,
            "Toan_Bo_Don_60_Ngay": all_orders_df,
        },
        GENERATED_DIR / "Du_Lieu_Test_Dau_Vao.xlsx",
    )

    return {
        "pool_tb": len(tb_points),
        "pool_hn": len(hn_points),
        "num_days": len(summary_rows),
        "total_orders": len(all_orders_flat),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate DARP test datasets using GeoJSON & OSRM.")
    parser.add_argument("--force-pool", action="store_true", help="Regenerate 250 road-snapped points.")
    args = parser.parse_args()
    stats = generate_all_datasets(force_pool=args.force_pool)
    print(f"Generated datasets: {stats}")


if __name__ == "__main__":
    main()
