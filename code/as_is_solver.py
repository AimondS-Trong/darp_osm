from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import LOCK_BEFORE_MIN, MAX_SEATS
from metrics import evaluate_trip_metrics
from osrm_client import OSRMClient, get_default_client


def select_orders_fcfs(
    trip_orders: list[dict],
    max_seats: int = MAX_SEATS,
    slot_hour: int | None = None,
) -> tuple[list[dict], list[dict]]:
    """Select eligible orders (booking <= T - 60 min) in FCFS order up to max_seats."""
    eligible: list[dict] = []
    for order in trip_orders:
        eff_slot = int(order["slot_hour"]) if slot_hour is None else int(slot_hour)
        cutoff = eff_slot * 60.0 - LOCK_BEFORE_MIN
        if float(order["booking_time_min"]) <= cutoff + 1e-9:
            eligible.append(order)

    eligible_sorted = sorted(
        eligible,
        key=lambda o: (float(o["booking_time_min"]), str(o["request_id"])),
    )

    accepted: list[dict] = []
    rejected: list[dict] = []
    used_seats = 0
    for order in eligible_sorted:
        seats = int(order["seats"])
        if used_seats + seats <= max_seats:
            accepted.append(order)
            used_seats += seats
        else:
            rejected.append(order)
    return accepted, rejected


def _loc_tuple(loc: dict) -> tuple[float, float]:
    return (float(loc["lat"]), float(loc["lon"]))


def get_trip_matrices(
    start_loc: dict,
    accepted_orders: list[dict],
    osrm: OSRMClient | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Fetch (dist_km_mat, time_min_mat) for [start_loc] + pickups + dropoffs."""
    if not accepted_orders:
        return np.zeros((1, 1), dtype=float), np.zeros((1, 1), dtype=float)
    client = osrm or get_default_client()
    coords = (
        [_loc_tuple(start_loc)]
        + [_loc_tuple(o["pickup"]) for o in accepted_orders]
        + [_loc_tuple(o["dropoff"]) for o in accepted_orders]
    )
    return client.get_table(coords)


def build_nearest_neighbor_sequence(
    num_orders: int,
    dist_km_mat: np.ndarray,
) -> list[tuple[str, int]]:
    """Construct 2-phase Nearest Neighbor stop sequence (all pickups, then all dropoffs)."""
    if num_orders == 0:
        return []

    stop_sequence: list[tuple[str, int]] = []
    curr_idx = 0

    unvisited_pickups = set(range(num_orders))
    while unvisited_pickups:
        next_pos = min(
            unvisited_pickups,
            key=lambda pos: (float(dist_km_mat[curr_idx, 1 + pos]), pos),
        )
        stop_sequence.append(("PICKUP", next_pos))
        curr_idx = 1 + next_pos
        unvisited_pickups.remove(next_pos)

    unvisited_dropoffs = set(range(num_orders))
    while unvisited_dropoffs:
        next_pos = min(
            unvisited_dropoffs,
            key=lambda pos: (float(dist_km_mat[curr_idx, 1 + num_orders + pos]), pos),
        )
        stop_sequence.append(("DROPOFF", next_pos))
        curr_idx = 1 + num_orders + next_pos
        unvisited_dropoffs.remove(next_pos)

    return stop_sequence


def solve_trip_asis(
    direction: str,
    slot_hour: int,
    start_loc: dict,
    start_time_min: float,
    cascade_delay_min: float,
    trip_orders: list[dict],
    osrm: OSRMClient | None = None,
    dist_km_mat: np.ndarray | None = None,
    time_min_mat: np.ndarray | None = None,
    reposition_dist_km: float = 0.0,
    reposition_time_min: float = 0.0,
    preselected: tuple[list[dict], list[dict]] | None = None,
) -> dict:
    """Solve one trip under AS-IS (S0): FCFS + 2-phase Nearest Neighbor."""
    if preselected is not None:
        accepted_orders, rejected_orders = preselected
    else:
        accepted_orders, rejected_orders = select_orders_fcfs(
            trip_orders,
            max_seats=MAX_SEATS,
            slot_hour=slot_hour,
        )

    k = len(accepted_orders)
    if k == 0:
        empty_mat = np.zeros((1, 1), dtype=float)
        return evaluate_trip_metrics(
            algorithm="S0",
            direction=direction,
            slot_hour=slot_hour,
            start_loc=start_loc,
            start_time_min=start_time_min,
            cascade_delay_min=cascade_delay_min,
            accepted_orders=accepted_orders,
            rejected_orders=rejected_orders,
            stop_sequence=[],
            dist_km_mat=empty_mat,
            time_min_mat=empty_mat,
            reposition_dist_km=reposition_dist_km,
            reposition_time_min=reposition_time_min,
        )

    if dist_km_mat is None or time_min_mat is None:
        dist_km_mat, time_min_mat = get_trip_matrices(start_loc, accepted_orders, osrm=osrm)

    stop_sequence = build_nearest_neighbor_sequence(k, dist_km_mat)
    return evaluate_trip_metrics(
        algorithm="S0",
        direction=direction,
        slot_hour=slot_hour,
        start_loc=start_loc,
        start_time_min=start_time_min,
        cascade_delay_min=cascade_delay_min,
        accepted_orders=accepted_orders,
        rejected_orders=rejected_orders,
        stop_sequence=stop_sequence,
        dist_km_mat=dist_km_mat,
        time_min_mat=time_min_mat,
    )
