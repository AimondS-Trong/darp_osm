from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import requests

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import OSRM_URL


CoordinateLike = tuple[float, float] | dict[str, float]


def _extract_lat_lon(coord: CoordinateLike) -> tuple[float, float]:
    """Normalize a (lat, lon) tuple or {'lat': ..., 'lon': ...} dict."""
    if isinstance(coord, dict):
        return float(coord["lat"]), float(coord["lon"])
    return float(coord[0]), float(coord[1])


class OSRMClient:
    """Client for local OSRM HTTP API (/nearest, /table) with coordinate & pair caching."""

    def __init__(self, base_url: str | None = None, timeout: float = 30.0):
        self.base_url = (base_url or os.getenv("OSRM_URL", OSRM_URL)).rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self._nearest_cache: dict[tuple[float, float], dict] = {}
        self._pair_cache: dict[tuple[tuple[float, float], tuple[float, float]], tuple[float, float]] = {}

    @staticmethod
    def _key(lat: float, lon: float) -> tuple[float, float]:
        return (round(float(lat), 6), round(float(lon), 6))

    def is_healthy(self) -> bool:
        """Check whether OSRM endpoint responds to a nearest query."""
        try:
            self.snap_to_road(20.980500, 105.841500)
            return True
        except Exception:
            return False

    def snap_to_road(self, lat: float, lon: float) -> dict[str, float | str]:
        """Snap (lat, lon) to the nearest road segment via OSRM /nearest."""
        key = self._key(lat, lon)
        if key in self._nearest_cache:
            return dict(self._nearest_cache[key])

        url = f"{self.base_url}/nearest/v1/driving/{lon:.6f},{lat:.6f}"
        resp = self.session.get(url, params={"number": 1}, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != "Ok" or not payload.get("waypoints"):
            raise RuntimeError(f"OSRM /nearest failed for ({lat}, {lon}): {payload}")

        wp = payload["waypoints"][0]
        snapped_lon, snapped_lat = wp["location"]
        result = {
            "lat": float(snapped_lat),
            "lon": float(snapped_lon),
            "distance_m": float(wp.get("distance", 0.0)),
            "name": str(wp.get("name", "")),
        }
        self._nearest_cache[key] = result
        return dict(result)

    def _query_table_raw(
        self,
        coords: Sequence[tuple[float, float]],
    ) -> tuple[np.ndarray, np.ndarray]:
        """Execute OSRM /table call for a list of (lat, lon) coordinates."""
        n = len(coords)
        if n == 0:
            return np.zeros((0, 0), dtype=float), np.zeros((0, 0), dtype=float)
        if n == 1:
            return np.zeros((1, 1), dtype=float), np.zeros((1, 1), dtype=float)

        coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in coords)
        url = f"{self.base_url}/table/v1/driving/{coord_str}"
        resp = self.session.get(
            url,
            params={"annotations": "distance,duration"},
            timeout=max(self.timeout, 60.0),
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != "Ok":
            raise RuntimeError(f"OSRM /table failed: {payload}")

        distances = payload.get("distances")
        durations = payload.get("durations")
        if distances is None or durations is None:
            raise RuntimeError(f"OSRM /table missing distances/durations: {payload}")

        dist_km_mat = np.empty((n, n), dtype=float)
        time_min_mat = np.empty((n, n), dtype=float)
        for i in range(n):
            for j in range(n):
                d_val = distances[i][j]
                t_val = durations[i][j]
                if d_val is None or t_val is None:
                    raise RuntimeError(
                        f"Unroutable OSRM pair between {coords[i]} and {coords[j]}"
                    )
                dist_km = float(d_val) / 1000.0
                time_min = float(t_val) / 60.0
                dist_km_mat[i, j] = dist_km
                time_min_mat[i, j] = time_min
                self._pair_cache[(self._key(*coords[i]), self._key(*coords[j]))] = (
                    dist_km,
                    time_min,
                )

        return dist_km_mat, time_min_mat

    def prewarm_points(self, coords: Iterable[CoordinateLike], chunk_size: int = 300) -> None:
        """Preload OSRM distance/duration pairs into cache in large blocks."""
        unique_coords: list[tuple[float, float]] = []
        seen: set[tuple[float, float]] = set()
        for c in coords:
            lat, lon = _extract_lat_lon(c)
            k = self._key(lat, lon)
            if k not in seen:
                seen.add(k)
                unique_coords.append((lat, lon))

        if len(unique_coords) <= chunk_size:
            self._query_table_raw(unique_coords)
            return

        # Query block combinations using sources/destinations when > chunk_size
        for i in range(0, len(unique_coords), chunk_size):
            src_block = unique_coords[i : i + chunk_size]
            for j in range(0, len(unique_coords), chunk_size):
                dst_block = unique_coords[j : j + chunk_size]
                combined = list(dict.fromkeys(src_block + dst_block))
                idx_map = {pt: idx for idx, pt in enumerate(combined)}
                src_idx = ";".join(str(idx_map[pt]) for pt in src_block)
                dst_idx = ";".join(str(idx_map[pt]) for pt in dst_block)
                coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in combined)
                url = f"{self.base_url}/table/v1/driving/{coord_str}"
                resp = self.session.get(
                    url,
                    params={
                        "sources": src_idx,
                        "destinations": dst_idx,
                        "annotations": "distance,duration",
                    },
                    timeout=max(self.timeout, 120.0),
                )
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("code") != "Ok":
                    raise RuntimeError(f"OSRM /table block failed: {payload}")
                distances = payload["distances"]
                durations = payload["durations"]
                for si, s_pt in enumerate(src_block):
                    for di, d_pt in enumerate(dst_block):
                        d_val = distances[si][di]
                        t_val = durations[si][di]
                        if d_val is None or t_val is None:
                            raise RuntimeError(f"Unroutable OSRM pair {s_pt} -> {d_pt}")
                        self._pair_cache[(self._key(*s_pt), self._key(*d_pt))] = (
                            float(d_val) / 1000.0,
                            float(t_val) / 60.0,
                        )

    def get_table(
        self,
        coords: Sequence[CoordinateLike],
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return (dist_km_mat, time_min_mat) for coords [(lat, lon), ...]."""
        norm_coords = [_extract_lat_lon(c) for c in coords]
        n = len(norm_coords)
        if n == 0:
            return np.zeros((0, 0), dtype=float), np.zeros((0, 0), dtype=float)
        if n == 1:
            return np.zeros((1, 1), dtype=float), np.zeros((1, 1), dtype=float)

        keys = [self._key(lat, lon) for lat, lon in norm_coords]
        all_cached = True
        for ki in keys:
            for kj in keys:
                if (ki, kj) not in self._pair_cache:
                    all_cached = False
                    break
            if not all_cached:
                break

        if all_cached:
            dist_km_mat = np.empty((n, n), dtype=float)
            time_min_mat = np.empty((n, n), dtype=float)
            for i, ki in enumerate(keys):
                for j, kj in enumerate(keys):
                    d_km, t_min = self._pair_cache[(ki, kj)]
                    dist_km_mat[i, j] = d_km
                    time_min_mat[i, j] = t_min
            return dist_km_mat, time_min_mat

        return self._query_table_raw(norm_coords)


_DEFAULT_CLIENT: OSRMClient | None = None


def get_default_client(base_url: str | None = None) -> OSRMClient:
    """Return a shared singleton OSRMClient instance."""
    global _DEFAULT_CLIENT
    target = (base_url or os.getenv("OSRM_URL", OSRM_URL)).rstrip("/")
    if _DEFAULT_CLIENT is None or _DEFAULT_CLIENT.base_url != target:
        _DEFAULT_CLIENT = OSRMClient(base_url=target)
    return _DEFAULT_CLIENT


def snap_to_road(lat: float, lon: float, base_url: str | None = None) -> dict[str, float | str]:
    """Module-level wrapper around OSRMClient.snap_to_road."""
    return get_default_client(base_url).snap_to_road(lat, lon)


def get_table(
    coords: Sequence[CoordinateLike],
    base_url: str | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Module-level wrapper around OSRMClient.get_table."""
    return get_default_client(base_url).get_table(coords)
