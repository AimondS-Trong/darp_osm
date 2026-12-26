from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import requests

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    DEPOT_HN,
    DEPOT_TB,
    HN_AREA_TO_ZONE,
    NEW_DATA_DIR,
    ORIG_POINT_POOL,
    OSRM_MATRIX_PATH,
    OSRM_URL,
    ZONE_IDS,
    ZONES_META,
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def _fallback_leg(pt_a: dict, pt_b: dict) -> tuple[float, float]:
    air = _haversine_km(float(pt_a["lat"]), float(pt_a["lon"]), float(pt_b["lat"]), float(pt_b["lon"]))
    if air < 1e-6:
        return 0.0, 0.0
    km = air * 1.24
    c_a = str(pt_a.get("city", "TB"))
    c_b = str(pt_b.get("city", "TB"))
    speed = 78.0 if c_a != c_b else (36.5 if c_a == "HN" else 39.3)
    return km, (km / speed) * 60.0


def load_points_and_hubs() -> tuple[list[dict], dict[str, dict], dict[str, list[dict]]]:
    """Load 100 TB + 150 HN points from point_pool.json and compute 3 HN zone hubs."""
    raw = json.loads(ORIG_POINT_POOL.read_text(encoding="utf-8"))
    pool: dict[str, list[dict]] = {"TB": [], "HN": []}
    zone_coords: dict[str, list[tuple[float, float]]] = {z: [] for z in ZONE_IDS}

    for city in ("TB", "HN"):
        for pt in raw[city]:
            item = dict(pt)
            item["city"] = city
            if city == "HN":
                z = HN_AREA_TO_ZONE.get(item.get("area", ""), "Z2")
                item["zone"] = z
                zone_coords[z].append((float(item["lat"]), float(item["lon"])))
            pool[city].append(item)

    hubs: dict[str, dict] = {}
    for z in ZONE_IDS:
        coords = zone_coords[z]
        hubs[z] = {
            "point_id": f"{z}_HUB",
            "lat": round(statistics.mean(c[0] for c in coords), 6),
            "lon": round(statistics.mean(c[1] for c in coords), 6),
            "area": f"Hub_{ZONES_META[z]['id']}",
            "city": "HN",
            "zone": z,
        }

    ordered_points = [DEPOT_TB, DEPOT_HN, hubs["Z1"], hubs["Z2"], hubs["Z3"]] + pool["TB"] + pool["HN"]
    return ordered_points, hubs, pool


def build_osrm_matrix(
    osrm_url: str = OSRM_URL,
    out_path: Path = OSRM_MATRIX_PATH,
    force: bool = False,
) -> Path:
    """Query OSRM /table/v1/driving in 50x50 blocks and cache 255x255 (dist_km, time_min) matrix."""
    if out_path.exists() and not force:
        return out_path

    ordered_points, hubs, _ = load_points_and_hubs()
    n = len(ordered_points)
    dist_km = np.zeros((n, n), dtype=np.float32)
    time_min = np.zeros((n, n), dtype=np.float32)

    base = osrm_url.rstrip("/")
    block_size = 50
    ranges = [(i, min(n, i + block_size)) for i in range(0, n, block_size)]

    session = requests.Session()
    total_blocks = len(ranges) * len(ranges)
    done = 0

    for rs, re_ in ranges:
        for cs, ce in ranges:
            # Combine row & col subsets cleanly into one coordinate list
            row_indices = list(range(rs, re_))
            col_indices = list(range(cs, ce))
            if rs == cs and re_ == ce:
                combined = row_indices
                src_pos = list(range(len(combined)))
                dst_pos = list(range(len(combined)))
            else:
                combined = row_indices + col_indices
                src_pos = list(range(len(row_indices)))
                dst_pos = list(range(len(row_indices), len(combined)))

            coord_str = ";".join(f"{ordered_points[idx]['lon']},{ordered_points[idx]['lat']}" for idx in combined)
            url = (
                f"{base}/table/v1/driving/{coord_str}"
                f"?sources={';'.join(map(str, src_pos))}"
                f"&destinations={';'.join(map(str, dst_pos))}"
                f"&annotations=distance,duration"
            )

            payload = None
            for attempt in range(4):
                try:
                    resp = session.get(url, timeout=30)
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("code") == "Ok":
                            payload = data
                            break
                except requests.RequestException:
                    pass
                time.sleep(1.5 * (2 ** attempt))

            if payload is None:
                raise RuntimeError(f"Failed OSRM /table block ({rs}:{re_}, {cs}:{ce}) from {base}")

            dists = payload["distances"]
            durs = payload["durations"]
            for li, gi in enumerate(row_indices):
                for lj, gj in enumerate(col_indices):
                    d_m = dists[li][lj]
                    t_s = durs[li][lj]
                    if d_m is None or t_s is None:
                        fk, ft = _fallback_leg(ordered_points[gi], ordered_points[gj])
                        dist_km[gi, gj] = fk
                        time_min[gi, gj] = ft
                    else:
                        dist_km[gi, gj] = float(d_m) / 1000.0
                        time_min[gi, gj] = float(t_s) / 60.0

            done += 1
            if done % 6 == 0 or done == total_blocks:
                print(f"OSRM matrix blocks: {done}/{total_blocks}")
            time.sleep(0.15)

    np.fill_diagonal(dist_km, 0.0)
    np.fill_diagonal(time_min, 0.0)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out_path,
        point_ids=np.array([p["point_id"] for p in ordered_points]),
        dist_km=dist_km,
        time_min=time_min,
        hubs_json=json.dumps(hubs, ensure_ascii=False),
    )
    print(f"Saved OSRM matrix {dist_km.shape} to {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    return out_path


class OSRMMatrixClient:
    """Fast O(1) lookup table backed by cached real OSRM road distances & durations."""

    def __init__(self, matrix_path: Path = OSRM_MATRIX_PATH) -> None:
        if not matrix_path.exists():
            build_osrm_matrix(out_path=matrix_path)
        npz = np.load(matrix_path, allow_pickle=False)
        self.point_ids = [str(x) for x in npz["point_ids"].tolist()]
        self.pid_to_idx = {pid: i for i, pid in enumerate(self.point_ids)}
        self.dist_km = npz["dist_km"].astype(np.float64)
        self.time_min = npz["time_min"].astype(np.float64)
        self.hubs = json.loads(str(npz["hubs_json"]))

    def get_pair(self, pid_a: str, pid_b: str) -> tuple[float, float]:
        i = self.pid_to_idx[pid_a]
        j = self.pid_to_idx[pid_b]
        return float(self.dist_km[i, j]), float(self.time_min[i, j])

    def get_table_by_ids(self, pids: list[str]) -> tuple[np.ndarray, np.ndarray]:
        idxs = [self.pid_to_idx[p] for p in pids]
        return self.dist_km[np.ix_(idxs, idxs)], self.time_min[np.ix_(idxs, idxs)]


if __name__ == "__main__":
    p = build_osrm_matrix()
    cli = OSRMMatrixClient(p)
    assert cli.dist_km.shape == (255, 255)
    assert not np.isnan(cli.dist_km).any()
    assert not np.isnan(cli.time_min).any()
    d_tb_hn, t_tb_hn = cli.get_pair("DEPOT_TB", "DEPOT_HN")
    print(f"Verified 255x255 matrix. DEPOT_TB -> DEPOT_HN: {d_tb_hn:.2f} km, {t_tb_hn:.2f} min")
