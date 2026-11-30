from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from as_is_solver import (
    build_nearest_neighbor_sequence,
    get_trip_matrices,
    select_orders_fcfs,
)
from config import (
    COST_PER_KM,
    COST_PER_MIN,
    HN_PEAK_MULTIPLIER,
    HN_PEAK_WINDOWS,
    MAX_SEATS,
    S2_ALPHA,
    S2_DELTA_MIN,
    S2_SOFT_END_PENALTY,
    SAFE_TRIP_MIN,
    STOP_SERVICE_MIN,
)
from metrics import evaluate_trip_metrics
from osrm_client import OSRMClient


def _in_peak_window(t_min: float) -> bool:
    return any(w_start <= t_min <= w_end for w_start, w_end in HN_PEAK_WINDOWS)


def _estimate_peak_adjusted_time_matrix(
    direction: str,
    start_time_min: float,
    num_orders: int,
    time_min_mat: np.ndarray,
) -> np.ndarray:
    """Apply estimated Hanoi peak multiplier to inner-HN legs for solver guidance."""
    eff_mat = np.array(time_min_mat, dtype=float, copy=True)
    if num_orders == 0:
        return eff_mat

    if direction == "HN_TO_TB":
        if _in_peak_window(start_time_min) or _in_peak_window(start_time_min + 15.0):
            eff_mat[: num_orders + 1, : num_orders + 1] *= HN_PEAK_MULTIPLIER
    elif direction == "TB_TO_HN":
        cross_legs = time_min_mat[1 : num_orders + 1, num_orders + 1 : 2 * num_orders + 1]
        est_hn_arrival = start_time_min + float(np.median(cross_legs)) + num_orders * STOP_SERVICE_MIN
        if _in_peak_window(est_hn_arrival) or _in_peak_window(est_hn_arrival + 15.0):
            eff_mat[num_orders + 1 : 2 * num_orders + 1, num_orders + 1 : 2 * num_orders + 1] *= HN_PEAK_MULTIPLIER
    return eff_mat


def _solve_ortools_once(
    accepted_orders: list[dict],
    dist_km_mat: np.ndarray,
    eff_time_min_mat: np.ndarray,
    mode: str,
    ride_bound: tuple[float, float] | None,
    time_limit_ms: int,
    first_solution_strategy: int | None = None,
) -> list[tuple[str, int]] | None:
    """Run a single OR-Tools DARP solve attempt and extract stop_sequence if feasible."""
    k = len(accepted_orders)
    dummy_end = 2 * k + 1
    manager = pywrapcp.RoutingIndexManager(2 * k + 2, 1, [0], [dummy_end])
    routing = pywrapcp.RoutingModel(manager)

    def cost_callback(from_index: int, to_index: int) -> int:
        u = manager.IndexToNode(from_index)
        v = manager.IndexToNode(to_index)
        if u == dummy_end or v == dummy_end:
            return 0
        return int(
            round(COST_PER_KM * float(dist_km_mat[u, v]) + COST_PER_MIN * float(eff_time_min_mat[u, v]))
        )

    cost_idx = routing.RegisterTransitCallback(cost_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(cost_idx)

    service_decimin = int(round(STOP_SERVICE_MIN * 10))

    def time_callback(from_index: int, to_index: int) -> int:
        u = manager.IndexToNode(from_index)
        v = manager.IndexToNode(to_index)
        if u == dummy_end:
            return 0
        service = service_decimin if (1 <= u <= 2 * k) else 0
        if v == dummy_end:
            return service
        travel = int(round(float(eff_time_min_mat[u, v]) * 10))
        return service + travel

    time_idx = routing.RegisterTransitCallback(time_callback)
    horizon_decimin = 24 * 60 * 10
    routing.AddDimension(
        time_idx,
        0,
        horizon_decimin,
        True,
        "Time",
    )
    time_dim = routing.GetDimensionOrDie("Time")

    demands = [0] * (2 * k + 2)
    for i, order in enumerate(accepted_orders):
        s = int(order["seats"])
        demands[1 + i] = s
        demands[1 + k + i] = -s

    def demand_callback(from_index: int) -> int:
        return demands[manager.IndexToNode(from_index)]

    demand_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_idx,
        0,
        [MAX_SEATS],
        True,
        "Capacity",
    )

    solver = routing.solver()
    for i, order in enumerate(accepted_orders):
        p_index = manager.NodeToIndex(1 + i)
        d_index = manager.NodeToIndex(1 + k + i)
        routing.AddPickupAndDelivery(p_index, d_index)
        solver.Add(routing.VehicleVar(p_index) == routing.VehicleVar(d_index))
        solver.Add(time_dim.CumulVar(p_index) <= time_dim.CumulVar(d_index))

        if mode == "S2" and ride_bound is not None:
            alpha, delta = ride_bound
            direct_i = float(order["direct_time_min"])
            max_ride_decimin = int(round((alpha * direct_i + delta) * 10))
            solver.Add(time_dim.CumulVar(d_index) - time_dim.CumulVar(p_index) <= max_ride_decimin)

    # Physical 1-way inter-city invariant: complete all origin pickups before destination dropoffs
    for i in range(k):
        p_index = manager.NodeToIndex(1 + i)
        for j in range(k):
            d_index = manager.NodeToIndex(1 + k + j)
            solver.Add(routing.NextVar(d_index) != p_index)
            solver.Add(time_dim.CumulVar(p_index) <= time_dim.CumulVar(d_index))

    if mode == "S2":
        time_dim.SetCumulVarSoftUpperBound(
            routing.End(0),
            int(round(SAFE_TRIP_MIN * 10)),
            S2_SOFT_END_PENALTY,
        )

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = (
        first_solution_strategy
        if first_solution_strategy is not None
        else routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    search_params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search_params.time_limit.FromMilliseconds(time_limit_ms)

    solution = routing.SolveWithParameters(search_params)
    if solution is None:
        return None

    stop_sequence: list[tuple[str, int]] = []
    idx = routing.Start(0)
    while not routing.IsEnd(idx):
        node = manager.IndexToNode(idx)
        if 1 <= node <= k:
            stop_sequence.append(("PICKUP", node - 1))
        elif k + 1 <= node <= 2 * k:
            stop_sequence.append(("DROPOFF", node - 1 - k))
        idx = solution.Value(routing.NextVar(idx))

    return stop_sequence if len(stop_sequence) == 2 * k else None


def solve_trip_ortools(
    direction: str,
    slot_hour: int,
    start_loc: dict,
    start_time_min: float,
    cascade_delay_min: float,
    trip_orders: list[dict],
    mode: str = "S2",
    osrm: OSRMClient | None = None,
    dist_km_mat: np.ndarray | None = None,
    time_min_mat: np.ndarray | None = None,
    reposition_dist_km: float = 0.0,
    reposition_time_min: float = 0.0,
    preselected: tuple[list[dict], list[dict]] | None = None,
    time_limit_ms: int = 400,
) -> dict:
    """Solve one trip under TO-BE OR-Tools DARP (mode='S1' cost-only or 'S2' balanced)."""
    if mode not in ("S1", "S2"):
        raise ValueError(f"Unsupported OR-Tools mode: {mode}")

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
            algorithm=mode,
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

    if k == 1:
        return evaluate_trip_metrics(
            algorithm=mode,
            direction=direction,
            slot_hour=slot_hour,
            start_loc=start_loc,
            start_time_min=start_time_min,
            cascade_delay_min=cascade_delay_min,
            accepted_orders=accepted_orders,
            rejected_orders=rejected_orders,
            stop_sequence=[("PICKUP", 0), ("DROPOFF", 0)],
            dist_km_mat=dist_km_mat,
            time_min_mat=time_min_mat,
        )

    eff_time_min_mat = _estimate_peak_adjusted_time_matrix(
        direction=direction,
        start_time_min=start_time_min,
        num_orders=k,
        time_min_mat=time_min_mat,
    )

    if mode == "S1":
        bounds_ladder: list[tuple[float, float] | None] = [None]
    else:
        bounds_ladder = [
            (S2_ALPHA, S2_DELTA_MIN),
            (1.50, 25.0),
            (1.75, 35.0),
            (2.00, 45.0),
            None,
        ]

    strategies = [
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION,
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC,
    ]
    stop_sequence: list[tuple[str, int]] | None = None
    for bound in bounds_ladder:
        for fs in strategies:
            stop_sequence = _solve_ortools_once(
                accepted_orders=accepted_orders,
                dist_km_mat=dist_km_mat,
                eff_time_min_mat=eff_time_min_mat,
                mode=mode,
                ride_bound=bound,
                time_limit_ms=time_limit_ms,
                first_solution_strategy=fs,
            )
            if stop_sequence is not None:
                break
        if stop_sequence is not None:
            break

    if stop_sequence is None:
        stop_sequence = build_nearest_neighbor_sequence(k, dist_km_mat)

    return evaluate_trip_metrics(
        algorithm=mode,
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
