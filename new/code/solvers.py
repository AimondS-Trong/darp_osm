from __future__ import annotations

import itertools
import sys
from pathlib import Path

import numpy as np

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    COST_PER_KM,
    COST_PER_MIN,
    HN_PEAK_MULTIPLIER,
    HN_PEAK_WINDOWS,
    LOCK_BEFORE_MIN,
    MAX_SEATS,
    S2_ALPHA,
    S2_DELTA_MIN,
    S2_SOFT_END_PENALTY_PER_MIN,
    SAFE_TRIP_MIN,
    STOP_SERVICE_MIN,
)
from metrics import evaluate_trip_metrics
from osrm_matrix import OSRMMatrixClient

PERMS: dict[int, list[tuple[int, ...]]] = {
    k: list(itertools.permutations(range(k))) for k in range(1, MAX_SEATS + 1)
}
S2_LADDER: tuple[tuple[float, float] | None, ...] = (
    (S2_ALPHA, S2_DELTA_MIN),
    (1.50, 25.0),
    (1.75, 35.0),
    (2.00, 45.0),
    None,
)


def _in_peak_window(t_min: float) -> bool:
    return any(w_start <= t_min <= w_end for w_start, w_end in HN_PEAK_WINDOWS)


def _estimate_peak_adjusted_time_matrix(
    direction: str,
    start_time_min: float,
    num_orders: int,
    time_min_mat: np.ndarray,
) -> np.ndarray:
    """Apply estimated Hanoi peak multiplier to inner-HN legs for solver guidance."""
    eff = np.array(time_min_mat, dtype=np.float64, copy=True)
    if num_orders == 0:
        return eff
    if direction == "HN_TO_TB":
        if _in_peak_window(start_time_min) or _in_peak_window(start_time_min + 15.0):
            eff[: num_orders + 1, : num_orders + 1] *= HN_PEAK_MULTIPLIER
    elif direction == "TB_TO_HN":
        cross = time_min_mat[1 : num_orders + 1, num_orders + 1 : 2 * num_orders + 1]
        est_hn_arr = start_time_min + float(np.median(cross)) + num_orders * STOP_SERVICE_MIN
        if _in_peak_window(est_hn_arr) or _in_peak_window(est_hn_arr + 15.0):
            eff[num_orders + 1 : 2 * num_orders + 1, num_orders + 1 : 2 * num_orders + 1] *= HN_PEAK_MULTIPLIER
    return eff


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
    used = 0
    for order in eligible_sorted:
        seats = int(order["seats"])
        if used + seats <= max_seats:
            accepted.append(order)
            used += seats
        else:
            rejected.append(order)
    return accepted, rejected


def solve_sequence_s0(num_orders: int, dist_km_mat: np.ndarray) -> list[tuple[str, int]]:
    """2-phase Nearest Neighbor heuristic (AS-IS S0)."""
    if num_orders == 0:
        return []
    seq: list[tuple[str, int]] = []
    curr = 0
    up = set(range(num_orders))
    while up:
        nxt = min(up, key=lambda pos: (float(dist_km_mat[curr, 1 + pos]), pos))
        seq.append(("PICKUP", nxt))
        curr = 1 + nxt
        up.remove(nxt)

    ud = set(range(num_orders))
    while ud:
        nxt = min(ud, key=lambda pos: (float(dist_km_mat[curr, 1 + num_orders + pos]), pos))
        seq.append(("DROPOFF", nxt))
        curr = 1 + num_orders + nxt
        ud.remove(nxt)
    return seq


def _build_phase_candidates(
    k: int,
    dist_km_mat: np.ndarray,
    eff_time_min_mat: np.ndarray,
) -> tuple[list[list[tuple]], list[list[tuple]]]:
    perms = PERMS[k]
    arc_cost = COST_PER_KM * dist_km_mat + COST_PER_MIN * eff_time_min_mat

    pick_by_last: list[list[tuple]] = [[] for _ in range(k)]
    for p_ord in perms:
        cost = 0.0
        t = 0.0
        curr = 0
        pick_arr = [0.0] * k
        for pos in p_ord:
            nxt = 1 + pos
            cost += float(arc_cost[curr, nxt])
            t += float(eff_time_min_mat[curr, nxt])
            pick_arr[pos] = t
            t += STOP_SERVICE_MIN
            curr = nxt
        pick_by_last[p_ord[-1]].append((cost, t, p_ord, pick_arr))

    for lp in range(k):
        pick_by_last[lp].sort(key=lambda item: item[0])

    drop_by_last_p: list[list[tuple]] = [[] for _ in range(k)]
    for lp in range(k):
        d_list: list[tuple] = []
        for d_ord in perms:
            cost = 0.0
            t = 0.0
            curr = 1 + lp
            drop_rel = [0.0] * k
            for pos in d_ord:
                nxt = 1 + k + pos
                cost += float(arc_cost[curr, nxt])
                t += float(eff_time_min_mat[curr, nxt])
                drop_rel[pos] = t
                t += STOP_SERVICE_MIN
                curr = nxt
            d_list.append((cost, t, d_ord, drop_rel))
        d_list.sort(key=lambda item: item[0])
        drop_by_last_p[lp] = d_list

    return pick_by_last, drop_by_last_p


def solve_sequence_ortools_like(
    scenario: str,
    accepted_orders: list[dict],
    dist_km_mat: np.ndarray,
    eff_time_min_mat: np.ndarray,
) -> list[tuple[str, int]]:
    """Exact 2-phase solver for S1 (min cost) and S2 (min cost + ride ceiling ladder + soft 160m cap)."""
    k = len(accepted_orders)
    if k == 0:
        return []
    if k == 1:
        return [("PICKUP", 0), ("DROPOFF", 0)]

    pick_by_last, drop_by_last_p = _build_phase_candidates(k, dist_km_mat, eff_time_min_mat)

    if scenario == "S1":
        best_lp = min(
            range(k),
            key=lambda lp: pick_by_last[lp][0][0] + drop_by_last_p[lp][0][0],
        )
        p_ord = pick_by_last[best_lp][0][2]
        d_ord = drop_by_last_p[best_lp][0][2]
        return [("PICKUP", pos) for pos in p_ord] + [("DROPOFF", pos) for pos in d_ord]

    # S2 with fallback ladder
    direct_times = [float(o["direct_time_min"]) for o in accepted_orders]
    p_cap = 120 if k <= 5 else 80
    d_cap = 180 if k <= 5 else 150

    for bound in S2_LADDER:
        best_obj = float("inf")
        best_pair: tuple[tuple[int, ...], tuple[int, ...]] | None = None
        if bound is not None:
            alpha, delta = bound
            max_rides = [alpha * dt + delta for dt in direct_times]
        else:
            max_rides = None

        for lp in range(k):
            p_cands = pick_by_last[lp][:p_cap]
            d_cands = drop_by_last_p[lp][:d_cap]
            min_d_cost = d_cands[0][0]
            for p_cost, pick_end, p_ord, pick_arr in p_cands:
                if p_cost + min_d_cost >= best_obj:
                    break
                for d_cost, drop_dur, d_ord, drop_rel in d_cands:
                    base_cost = p_cost + d_cost
                    if base_cost >= best_obj:
                        break
                    if max_rides is not None:
                        feasible = True
                        for i in range(k):
                            if (pick_end + drop_rel[i] - pick_arr[i]) > max_rides[i]:
                                feasible = False
                                break
                        if not feasible:
                            continue
                    soft_pen = max(0.0, (pick_end + drop_dur) - SAFE_TRIP_MIN) * S2_SOFT_END_PENALTY_PER_MIN
                    obj = base_cost + soft_pen
                    if obj < best_obj:
                        best_obj = obj
                        best_pair = (p_ord, d_ord)

        if best_pair is not None:
            p_ord, d_ord = best_pair
            return [("PICKUP", pos) for pos in p_ord] + [("DROPOFF", pos) for pos in d_ord]

    # Should never reach here because None bound always succeeds
    return solve_sequence_s0(k, dist_km_mat)


def solve_trip(
    scenario: str,
    direction: str,
    slot_hour: int,
    zone: str,
    start_loc: dict,
    start_time_min: float,
    cascade_delay_min: float,
    accepted_orders: list[dict],
    rejected_orders: list[dict],
    osrm: OSRMMatrixClient,
    reposition_dist_km: float = 0.0,
    reposition_time_min: float = 0.0,
    dest_hub: dict | None = None,
) -> dict:
    """Solve one zone-level trip under S0, S1, or S2 using cached real OSRM road table."""
    k = len(accepted_orders)
    if k == 0:
        empty_mat = np.zeros((1, 1), dtype=np.float64)
        return evaluate_trip_metrics(
            algorithm=scenario,
            direction=direction,
            slot_hour=slot_hour,
            zone=zone,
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
            dest_hub=dest_hub,
        )

    pids = (
        [str(start_loc["point_id"])]
        + [str(o["pickup"]["point_id"]) for o in accepted_orders]
        + [str(o["dropoff"]["point_id"]) for o in accepted_orders]
    )
    dist_km_mat, time_min_mat = osrm.get_table_by_ids(pids)

    if scenario == "S0":
        stop_sequence = solve_sequence_s0(k, dist_km_mat)
    else:
        eff_time_mat = _estimate_peak_adjusted_time_matrix(
            direction=direction,
            start_time_min=start_time_min,
            num_orders=k,
            time_min_mat=time_min_mat,
        )
        stop_sequence = solve_sequence_ortools_like(
            scenario=scenario,
            accepted_orders=accepted_orders,
            dist_km_mat=dist_km_mat,
            eff_time_min_mat=eff_time_mat,
        )

    return evaluate_trip_metrics(
        algorithm=scenario,
        direction=direction,
        slot_hour=slot_hour,
        zone=zone,
        start_loc=start_loc,
        start_time_min=start_time_min,
        cascade_delay_min=cascade_delay_min,
        accepted_orders=accepted_orders,
        rejected_orders=rejected_orders,
        stop_sequence=stop_sequence,
        dist_km_mat=dist_km_mat,
        time_min_mat=time_min_mat,
    )
