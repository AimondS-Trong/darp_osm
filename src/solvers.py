from itertools import combinations

from core import evaluate, evaluate_batch, slice_problem


def solve_exact_single_route(P, pair_indices, policy, start_node=0, start_lo=0, start_hi=None):
    """Exact permutation search for 1 vehicle starting at start_node with flexible departure."""
    if not pair_indices:
        return None
    nodes = P["nodes"]
    d = P["d"]
    t = P["t"]
    H = P["H"]
    detour = P["detour"]
    end = len(nodes) - 1
    k = len(pair_indices)
    pairs = [P["pairs"][idx] for idx in pair_indices]
    total_seats = sum(nodes[p]["q"] for p, _ in pairs)
    if not policy.is_valid_trip_load(total_seats) or total_seats > P["capacity"]:
        return None

    s_hi = nodes[start_node]["hi"] if start_hi is None else start_hi
    max_end = nodes[end]["hi"]
    pickup_candidates = []

    def dfs_pick(used_mask, prev, t_cur, pick_dist, seq, times, pick_times):
        if len(seq) == k + 1:
            pickup_candidates.append((pick_dist, t_cur - times[0], list(seq), list(times), dict(pick_times)))
            return
        for pos, (p, _) in enumerate(pairs):
            if used_mask & (1 << pos):
                continue
            if len(seq) == 1:
                t0 = min(max(start_lo, nodes[p]["lo"] - t[start_node][p]), s_hi)
                arr = max(nodes[p]["lo"], t0 + t[start_node][p])
                if arr > nodes[p]["hi"] or arr > max_end:
                    continue
                seq.append(p)
                times[0] = t0
                times.append(arr)
                pick_times[p] = arr
                dfs_pick(used_mask | (1 << pos), p, arr, pick_dist + d[start_node][p], seq, times, pick_times)
                del pick_times[p]
                times.pop()
                times[0] = start_lo
                seq.pop()
            else:
                arr = max(nodes[p]["lo"], t_cur + nodes[prev]["service"] + t[prev][p])
                if arr > nodes[p]["hi"] or arr > max_end or arr - times[0] > H:
                    continue
                seq.append(p)
                times.append(arr)
                pick_times[p] = arr
                dfs_pick(used_mask | (1 << pos), p, arr, pick_dist + d[prev][p], seq, times, pick_times)
                del pick_times[p]
                times.pop()
                seq.pop()

    dfs_pick(0, start_node, start_lo, 0, [start_node], [start_lo], {})
    if not pickup_candidates:
        return None

    pickup_candidates.sort(key=lambda x: (x[0], x[1]))
    pickup_candidates = pickup_candidates[:30]

    best_eval = None
    best_key = None

    for _, _, p_seq, p_times, pick_times in pickup_candidates:
        last_p = p_seq[-1]
        t_pick_end = p_times[-1]

        def dfs_drop(used_mask, prev, t_cur, seq, times):
            nonlocal best_eval, best_key
            if len(seq) == 2 * k + 1:
                arr_end = max(nodes[end]["lo"], t_cur + nodes[prev]["service"] + t[prev][end])
                if arr_end > max_end:
                    return
                full_route = seq + [end]
                full_times = times + [arr_end]
                if full_times[-1] - full_times[0] > H:
                    # Try shifting departure later up to s_hi if waiting happened before later pickups/dropoffs
                    res_shift = evaluate(P, full_route, None, min_pax=policy.min_passengers_per_trip, start_lo=start_lo, start_hi=s_hi)
                    if res_shift is None:
                        return
                    res = res_shift
                else:
                    res = evaluate(P, full_route, full_times, min_pax=policy.min_passengers_per_trip, start_lo=start_lo, start_hi=s_hi)
                if res is not None:
                    key = (policy.trip_objective(res), res["distance_m"], res["duration_sec"])
                    if best_key is None or key < best_key:
                        best_key = key
                        best_eval = res
                return

            for pos, (p, q) in enumerate(pairs):
                if used_mask & (1 << pos):
                    continue
                arr = max(nodes[q]["lo"], t_cur + nodes[prev]["service"] + t[prev][q])
                if arr > nodes[q]["hi"] or arr > max_end:
                    continue
                ride = arr - pick_times[p] - nodes[p]["service"]
                if ride < 0 or ride > t[p][q] + detour:
                    continue
                seq.append(q)
                times.append(arr)
                dfs_drop(used_mask | (1 << pos), q, arr, seq, times)
                times.pop()
                seq.pop()

        dfs_drop(0, last_p, t_pick_end, list(p_seq), list(p_times))

    return best_eval


def solve_greedy_batch(P, rows, num_vehicles, policy, direction="TB-HN", vehicle_starts=None, vehicle_start_los=None):
    """AS-IS baseline: FCFS booking order across available vehicles."""
    eff_min = policy.effective_min_pax(direction)
    if num_vehicles <= 0 or not rows:
        return evaluate_batch(P, [], min_pax=eff_min), "greedy_empty"

    v_starts = list(vehicle_starts[:num_vehicles]) if vehicle_starts is not None else [0] * num_vehicles
    v_los = list(vehicle_start_los[:num_vehicles]) if vehicle_start_los is not None else [0] * num_vehicles
    end = len(P["nodes"]) - 1
    nodes = P["nodes"]
    order = sorted(range(len(rows)), key=lambda k: (int(rows[k]["booked_sec"]), rows[k]["request_id"]))
    clusters = []
    unused_v = list(range(len(v_starts)))

    for k in order:
        placed = False
        for v_idx, cl in clusters:
            trial = cl + [k]
            sn = v_starts[v_idx]
            route = [sn] + [P["pairs"][i][0] for i in trial] + [P["pairs"][i][1] for i in trial] + [end]
            if evaluate(P, route, min_pax=0, start_lo=v_los[v_idx]) is not None:
                cl.append(k)
                placed = True
                break
        if not placed and unused_v:
            p, q = P["pairs"][k]
            feasible_v = [v_idx for v_idx in unused_v if evaluate(P, [v_starts[v_idx], p, q, end], min_pax=0, start_lo=v_los[v_idx]) is not None]
            if feasible_v:
                best_v = min(feasible_v, key=lambda v_idx: P["d"][v_starts[v_idx]][p])
                unused_v.remove(best_v)
                clusters.append((best_v, [k]))

    routes_with_times = []
    start_bounds = []
    trip_statuses = []
    for v_idx, cl in clusters:
        seats = sum(nodes[P["pairs"][i][0]]["q"] for i in cl)
        if seats >= eff_min:
            sn = v_starts[v_idx]
            route = [sn] + [P["pairs"][i][0] for i in cl] + [P["pairs"][i][1] for i in cl] + [end]
            res = evaluate(P, route, min_pax=eff_min, start_lo=v_los[v_idx])
            if res is not None:
                routes_with_times.append((res["route"], res["times"]))
                start_bounds.append((v_los[v_idx], None))
                if policy.allows_under_min_pax(direction) and seats < policy.min_passengers_per_trip:
                    trip_statuses.append(f"greedy_{direction.lower().replace('-', '_')}_under4")
                else:
                    trip_statuses.append(f"greedy_min{policy.min_passengers_per_trip}")

    batch = evaluate_batch(P, routes_with_times, min_pax=eff_min, start_bounds=start_bounds)
    for tr, st in zip(batch["trips"], trip_statuses):
        tr["trip_status"] = st
    batch_status = trip_statuses[0] if trip_statuses else f"greedy_min{eff_min}"
    return batch, batch_status


def _pairwise_compatible(P, start_nodes=None, start_los=None):
    n_req = len(P["pairs"])
    end = len(P["nodes"]) - 1
    if start_nodes is None:
        start_nodes = P.get("start_nodes", [0])
    if start_los is None:
        start_los = [0] * len(start_nodes)
    s_pairs = list(dict.fromkeys(zip(start_nodes, start_los)))
    compat = [[False] * n_req for _ in range(n_req)]
    for i in range(n_req):
        pi, qi = P["pairs"][i]
        compat[i][i] = any(evaluate(P, [s, pi, qi, end], min_pax=0, start_lo=slo) is not None for s, slo in s_pairs)
        for j in range(i + 1, n_req):
            pj, qj = P["pairs"][j]
            ok = any(
                evaluate(P, r, min_pax=0, start_lo=slo) is not None
                for s, slo in s_pairs
                for r in (
                    [s, pi, pj, qi, qj, end],
                    [s, pi, pj, qj, qi, end],
                    [s, pj, pi, qi, qj, end],
                    [s, pj, pi, qj, qi, end],
                )
            )
            compat[i][j] = compat[j][i] = ok
    return compat


def _best_feasible_subset(P, cluster, policy, start_node=0, start_lo=0):
    res = solve_exact_single_route(P, cluster, policy, start_node=start_node, start_lo=start_lo)
    if res is not None:
        return res
    min_pax = max(1, policy.min_passengers_per_trip)
    for size in range(len(cluster) - 1, min_pax - 1, -1):
        best_sub = None
        best_key = None
        for sub in combinations(cluster, size):
            cand = solve_exact_single_route(P, list(sub), policy, start_node=start_node, start_lo=start_lo)
            if cand is not None:
                key = (policy.trip_objective(cand), cand["distance_m"])
                if best_key is None or key < best_key:
                    best_key = key
                    best_sub = cand
        if best_sub is not None:
            return best_sub
    return None


def solve_cpsat_stage1(P, num_vehicles, policy, time_limit_sec=1.0, vehicle_starts=None, vehicle_start_los=None):
    """Stage 1: OR-Tools CP-SAT multi-hub spatial clustering + exact single-route sequencing."""
    from ortools.sat.python import cp_model

    n_req = len(P["pairs"])
    min_pax = policy.min_passengers_per_trip
    cap = P["capacity"]
    k_eff = min(num_vehicles, n_req // max(1, min_pax)) if min_pax > 0 else min(num_vehicles, n_req)
    if k_eff <= 0 or n_req < min_pax:
        return evaluate_batch(P, [], min_pax=min_pax)

    v_starts_full = list(vehicle_starts[:num_vehicles]) if vehicle_starts is not None else [0] * num_vehicles
    v_los_full = list(vehicle_start_los[:num_vehicles]) if vehicle_start_los is not None else [0] * num_vehicles
    v_starts = v_starts_full[:k_eff]
    v_los = v_los_full[:k_eff]

    nodes = P["nodes"]
    d = P["d"]
    seats = [nodes[p]["q"] for p, _ in P["pairs"]]
    compat = _pairwise_compatible(P, v_starts_full, v_los_full)

    model = cp_model.CpModel()
    y = {}
    x = {}
    assign = {}
    used = [model.NewBoolVar(f"used_{v}") for v in range(k_eff)]

    for v in range(k_eff):
        for j in range(n_req):
            if compat[j][j]:
                y[v, j] = model.NewBoolVar(f"y_{v}_{j}")
        model.Add(sum(y[v, j] for j in range(n_req) if (v, j) in y) == used[v])
        if v + 1 < k_eff and v_starts[v] == v_starts[v + 1] and v_los[v] == v_los[v + 1]:
            model.Add(used[v] >= used[v + 1])

        for i in range(n_req):
            x[v, i] = model.NewBoolVar(f"x_{v}_{i}")
            cand_j = []
            for j in range(n_req):
                if (v, j) in y and compat[i][j]:
                    a = model.NewBoolVar(f"a_{v}_{i}_{j}")
                    assign[v, i, j] = a
                    model.Add(a <= y[v, j])
                    if i == j:
                        model.Add(a == y[v, j])
                    cand_j.append(a)
            if cand_j:
                model.Add(sum(cand_j) == x[v, i])
            else:
                model.Add(x[v, i] == 0)

        model.Add(sum(seats[i] * x[v, i] for i in range(n_req)) >= min_pax * used[v])
        model.Add(sum(seats[i] * x[v, i] for i in range(n_req)) <= cap * used[v])

    for i in range(n_req):
        model.Add(sum(x[v, i] for v in range(k_eff)) <= 1)

    w = policy.weights
    m_serve = 10_000_000
    obj_terms = []
    for v in range(k_eff):
        sn = v_starts[v]
        if w.vehicle_fixed_cost > 0:
            obj_terms.append(w.vehicle_fixed_cost * used[v])
        for i in range(n_req):
            obj_terms.append(-m_serve * seats[i] * x[v, i])
        for j in range(n_req):
            if (v, j) in y:
                pj = P["pairs"][j][0]
                obj_terms.append(w.pickup_distance_weight * d[sn][pj] * y[v, j])
        for (vv, i, j), a in assign.items():
            if vv == v and i != j:
                pi, di = P["pairs"][i]
                pj, dj = P["pairs"][j]
                obj_terms.append((w.pickup_distance_weight * d[pj][pi] + w.dropoff_distance_weight * d[dj][di]) * a)

    model.Minimize(sum(obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.2, float(time_limit_sec))
    solver.parameters.num_search_workers = 4
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return evaluate_batch(P, [], min_pax=min_pax)

    routes_with_times = []
    start_bounds = []
    used_reqs = set()
    used_v_idxs = set()
    for v in range(k_eff):
        cl = [i for i in range(n_req) if solver.Value(x[v, i]) == 1]
        if not cl:
            continue
        trip = _best_feasible_subset(P, cl, policy, start_node=v_starts[v], start_lo=v_los[v])
        if trip is not None:
            routes_with_times.append((trip["route"], trip["times"]))
            start_bounds.append((v_los[v], None))
            used_v_idxs.add(v)
            for m in trip["served"]:
                used_reqs.add(m["request_id"])

    rem_v = [v for v in range(len(v_starts_full)) if v not in used_v_idxs]
    leftover = [i for i in range(n_req) if nodes[P["pairs"][i][0]]["request_id"] not in used_reqs]
    while rem_v and len(leftover) >= max(1, min_pax):
        best_pair = min(
            ((v, i) for v in rem_v for i in leftover),
            key=lambda vi: d[v_starts_full[vi[0]]][P["pairs"][vi[1]][0]],
        )
        v_pick, seed_i = best_pair
        sn = v_starts_full[v_pick]
        slo = v_los_full[v_pick]
        cand = [seed_i]
        pool_rem = [i for i in leftover if i != seed_i]
        while len(cand) < cap and pool_rem:
            last_p = P["pairs"][cand[-1]][0]
            pool_rem.sort(key=lambda j: d[last_p][P["pairs"][j][0]])
            added = False
            for j in pool_rem:
                if all(compat[c][j] for c in cand):
                    trial = cand + [j]
                    if len(trial) < min_pax or solve_exact_single_route(P, trial, policy, start_node=sn, start_lo=slo) is not None:
                        cand = trial
                        pool_rem.remove(j)
                        added = True
                        break
            if not added:
                break
        if len(cand) >= min_pax:
            trip = _best_feasible_subset(P, cand, policy, start_node=sn, start_lo=slo)
            if trip is not None:
                routes_with_times.append((trip["route"], trip["times"]))
                start_bounds.append((slo, None))
                rem_v.remove(v_pick)
                served_ids = {m["request_id"] for m in trip["served"]}
                leftover = [i for i in leftover if nodes[P["pairs"][i][0]]["request_id"] not in served_ids]
                continue
        break

    batch = evaluate_batch(P, routes_with_times, min_pax=min_pax, start_bounds=start_bounds)
    return batch if batch is not None else evaluate_batch(P, [], min_pax=min_pax)


def _solve_ortools_core(P, rows, num_vehicles, policy, seconds, vehicle_starts=None, vehicle_start_los=None, warm_start_batch=None):
    """Single-pass 2-stage OR-Tools solver with flexible start window and 180-min trip duration cap."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2

    strict_pol = policy.strict_copy()
    baseline, _ = solve_greedy_batch(
        P, rows, num_vehicles, strict_pol, direction="TB-HN", vehicle_starts=vehicle_starts, vehicle_start_los=vehicle_start_los
    )
    n_req = len(P["pairs"])
    min_pax = policy.min_passengers_per_trip
    if num_vehicles <= 0:
        return evaluate_batch(P, [], min_pax=min_pax), "no_vehicle"
    if n_req < min_pax:
        return evaluate_batch(P, [], min_pax=min_pax), f"insufficient_demand_min{min_pax}"

    total_sec = max(1.0, float(seconds))
    stage1_sec = min(1.0, max(0.35, total_sec * 0.35))
    stage1 = solve_cpsat_stage1(
        P, num_vehicles, policy, time_limit_sec=stage1_sec, vehicle_starts=vehicle_starts, vehicle_start_los=vehicle_start_los
    )

    candidates = [("ortools_cpsat_stage1", stage1), ("fallback_baseline", baseline)]
    if warm_start_batch is not None and warm_start_batch.get("trips"):
        candidates.append(("ortools_warm_seed", warm_start_batch))
    _, best_batch = min(candidates, key=lambda item: policy.batch_ranking_key(n_req, item[1]))

    k_eff = min(num_vehicles, n_req // max(1, min_pax)) if min_pax > 0 else min(num_vehicles, n_req)
    v_starts = list(vehicle_starts[:k_eff]) if vehicle_starts is not None else [0] * k_eff
    v_los = list(vehicle_start_los[:k_eff]) if vehicle_start_los is not None else [0] * k_eff
    offset = P.get("time_offset", 0)
    s_hi_cap = offset + P.get("max_start_delay", 0)

    n = len(P["nodes"])
    end = n - 1
    H = P["H"]
    nodes = P["nodes"]
    w = policy.weights

    m = pywrapcp.RoutingIndexManager(n, k_eff, v_starts, [end] * k_eff)
    r = pywrapcp.RoutingModel(m)
    idx = m.NodeToIndex
    node = m.IndexToNode

    def arc_cost_cb(i, j):
        fn, tn = node(i), node(j)
        if nodes[fn]["kind"] == "start" and tn == end:
            return 0
        dist = P["d"][fn][tn]
        if nodes[tn]["kind"] == "pickup":
            return w.pickup_distance_weight * dist
        return w.dropoff_distance_weight * dist

    def time_cb(i, j):
        fn, tn = node(i), node(j)
        if nodes[fn]["kind"] == "start" and tn == end:
            return 0
        return nodes[fn]["service"] + P["t"][fn][tn]

    cost_cb = r.RegisterTransitCallback(arc_cost_cb)
    t_cb = r.RegisterTransitCallback(time_cb)
    q_cb = r.RegisterUnaryTransitCallback(lambda i: nodes[node(i)]["q"])
    pick_cb = r.RegisterUnaryTransitCallback(lambda i: nodes[node(i)]["q"] if nodes[node(i)]["kind"] == "pickup" else 0)

    r.SetArcCostEvaluatorOfAllVehicles(cost_cb)
    if w.vehicle_fixed_cost > 0:
        r.SetFixedCostOfAllVehicles(w.vehicle_fixed_cost)

    max_horizon = H + s_hi_cap
    r.AddDimension(t_cb, max_horizon, max_horizon, False, "Time")
    r.AddDimensionWithVehicleCapacity(q_cb, 0, [policy.capacity] * k_eff, True, "Load")
    r.AddDimensionWithVehicleCapacity(pick_cb, 0, [policy.capacity] * k_eff, True, "PickedSeats")

    td = r.GetDimensionOrDie("Time")
    td.SetSpanCostCoefficientForAllVehicles(w.time_span_weight)
    for v in range(k_eff):
        lo_v = min(v_los[v], s_hi_cap)
        td.CumulVar(r.Start(v)).SetRange(lo_v, s_hi_cap)
        td.SetSpanUpperBoundForVehicle(H, v)

    picked_dim = r.GetDimensionOrDie("PickedSeats")
    if min_pax > 1:
        for v in range(k_eff):
            picked_dim.CumulVar(r.End(v)).RemoveValues(list(range(1, min_pax)))

    s = r.solver()
    used_start_set = set(v_starts)
    for sn in P.get("start_nodes", [0]):
        if sn not in used_start_set:
            s_idx = idx(sn)
            if s_idx >= 0:
                r.AddDisjunction([s_idx], 0)
                s.Add(r.ActiveVar(s_idx) == 0)

    for p, q in P["pairs"]:
        pi, qi = idx(p), idx(q)
        for k, i in [(p, pi), (q, qi)]:
            td.CumulVar(i).SetRange(nodes[k]["lo"], nodes[k]["hi"])
            r.AddVariableMinimizedByFinalizer(td.CumulVar(i))
        r.AddDisjunction([pi], w.unserved_penalty)
        r.AddDisjunction([qi], 0)
        r.AddPickupAndDelivery(pi, qi)
        s.Add(r.ActiveVar(pi) == r.ActiveVar(qi))
        s.Add(r.VehicleVar(pi) == r.VehicleVar(qi))
        delta = td.CumulVar(qi) - td.CumulVar(pi)
        s.Add(delta >= nodes[p]["service"] - 2 * H * (1 - r.ActiveVar(pi)))
        s.Add(delta <= nodes[p]["service"] + P["t"][p][q] + P["detour"] + 2 * H * (1 - r.ActiveVar(pi)))

    for _, q in P["pairs"]:
        for pp, _ in P["pairs"]:
            r.NextVar(idx(q)).RemoveValue(idx(pp))
    for v in range(k_eff):
        r.AddVariableMinimizedByFinalizer(td.CumulVar(r.Start(v)))
        r.AddVariableMinimizedByFinalizer(td.CumulVar(r.End(v)))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    vrp_ms = max(500, int((total_sec - stage1_sec) * 1000))
    params.time_limit.FromMilliseconds(vrp_ms)

    init_routes = [[] for _ in range(k_eff)]
    used_warm_v = set()
    for tr in sorted(best_batch["trips"], key=lambda x: x["times"][0]):
        sn = tr["route"][0]
        cands = [v for v in range(k_eff) if v not in used_warm_v and v_starts[v] == sn and tr["times"][0] >= v_los[v]]
        v_match = max(cands, key=lambda v: v_los[v]) if cands else None
        if v_match is not None:
            init_routes[v_match] = tr["route"][1:-1]
            used_warm_v.add(v_match)

    init_assignment = r.ReadAssignmentFromRoutes(init_routes, True)
    if init_assignment is not None:
        sol = r.SolveFromAssignmentWithParameters(init_assignment, params)
    else:
        sol = r.SolveWithParameters(params)

    if sol:
        extracted = []
        ext_bounds = []
        for v in range(k_eff):
            route = []
            times = []
            i = r.Start(v)
            while not r.IsEnd(i):
                route.append(node(i))
                times.append(sol.Value(td.CumulVar(i)))
                i = sol.Value(r.NextVar(i))
            route.append(node(i))
            times.append(sol.Value(td.CumulVar(i)))
            if len(route) > 2:
                extracted.append((route, times))
                ext_bounds.append((min(v_los[v], s_hi_cap), s_hi_cap))
        vrp_batch = evaluate_batch(P, extracted, min_pax=min_pax, start_bounds=ext_bounds)
        if vrp_batch is not None:
            candidates.append(("ortools_vrp", vrp_batch))

    winner_name, winner_batch = min(candidates, key=lambda item: policy.batch_ranking_key(n_req, item[1]))
    return winner_batch, winner_name


def solve_ortools_batch(P, rows, num_vehicles, policy, seconds, direction="TB-HN", vehicle_starts=None, vehicle_start_los=None):
    """TO-BE 2-Stage OR-Tools Solver + Residual Under-4 Pass + Joint Refinement Pass."""
    n_req = len(P["pairs"])
    min_pax = policy.min_passengers_per_trip
    if num_vehicles <= 0:
        return evaluate_batch(P, [], min_pax=min_pax), "no_vehicle"

    v_starts = list(vehicle_starts[:num_vehicles]) if vehicle_starts is not None else [0] * num_vehicles
    v_los = list(vehicle_start_los[:num_vehicles]) if vehicle_start_los is not None else [0] * num_vehicles

    if n_req >= min_pax:
        main_batch, main_status = _solve_ortools_core(
            P, rows, num_vehicles, policy, seconds, vehicle_starts=v_starts, vehicle_start_los=v_los
        )
    else:
        main_batch = evaluate_batch(P, [], min_pax=min_pax)
        main_status = f"insufficient_demand_min{min_pax}"

    for tr in main_batch["trips"]:
        tr["trip_status"] = main_status

    if not policy.allows_under_min_pax(direction):
        return main_batch, main_status

    served_ids = {m["request_id"] for m in main_batch["served"]}
    rem_pair_idxs = [i for i, (p, _) in enumerate(P["pairs"]) if P["nodes"][p]["request_id"] not in served_ids]
    rem_pairs = list(zip(v_starts, v_los))
    main_bounds = {}
    for orig_i, tr in sorted(enumerate(main_batch["trips"]), key=lambda item: item[1]["times"][0]):
        sn = tr["route"][0]
        t0 = tr["times"][0]
        cands = [idx_m for idx_m, (vs, vlo) in enumerate(rem_pairs) if vs == sn and t0 >= vlo]
        if cands:
            idx_match = max(cands, key=lambda idx_m: rem_pairs[idx_m][1])
            _, matched_lo = rem_pairs.pop(idx_match)
            main_bounds[orig_i] = (matched_lo, None)
        else:
            main_bounds[orig_i] = (0, None)

    rem_v_starts = [vs for vs, _ in rem_pairs]
    rem_v_los = [vlo for _, vlo in rem_pairs]
    res_policy = policy.residual_policy(direction)
    under4_tag = f"ortools_{direction.lower().replace('-', '_')}_under4"

    combined = main_batch
    batch_status = main_status

    if rem_pair_idxs and rem_v_starts:
        rem_rows = [rows[i] for i in rem_pair_idxs]
        P_sub, sub_to_orig = slice_problem(P, rem_pair_idxs)

        res_trips = []
        res_core_status = main_status
        if len(rem_pair_idxs) <= policy.capacity:
            best_exact = None
            best_key = None
            for sn, slo in dict.fromkeys(zip(rem_v_starts, rem_v_los)):
                cand = solve_exact_single_route(P_sub, list(range(len(rem_pair_idxs))), res_policy, start_node=sn, start_lo=slo)
                if cand is not None:
                    k_val = (res_policy.trip_objective(cand), cand["distance_m"])
                    if best_key is None or k_val < best_key:
                        best_key = k_val
                        best_exact = cand
            if best_exact is not None:
                res_trips = [best_exact]
                res_core_status = under4_tag

        if not res_trips:
            res_batch, res_core_status = _solve_ortools_core(
                P_sub,
                rem_rows,
                len(rem_v_starts),
                res_policy,
                max(1.0, float(seconds) * 0.5),
                vehicle_starts=rem_v_starts,
                vehicle_start_los=rem_v_los,
            )
            res_trips = res_batch["trips"]

        if res_trips:
            res_pool = list(rem_pairs)
            res_bounds = {}
            for orig_i, tr in sorted(enumerate(res_trips), key=lambda item: item[1]["times"][0]):
                sn = sub_to_orig[tr["route"][0]]
                t0 = tr["times"][0]
                cands = [idx_m for idx_m, (vs, vlo) in enumerate(res_pool) if vs == sn and t0 >= vlo]
                if cands:
                    idx_match = max(cands, key=lambda idx_m: res_pool[idx_m][1])
                    _, matched_lo = res_pool.pop(idx_match)
                    res_bounds[orig_i] = (matched_lo, None)
                else:
                    res_bounds[orig_i] = (0, None)

            combined_routes = [(tr["route"], tr["times"]) for tr in main_batch["trips"]]
            combined_bounds = [main_bounds[i] for i in range(len(main_batch["trips"]))]
            combined_statuses = [tr["trip_status"] for tr in main_batch["trips"]]
            for i_res, tr in enumerate(res_trips):
                mapped_route = [sub_to_orig[u] for u in tr["route"]]
                combined_routes.append((mapped_route, tr["times"]))
                combined_bounds.append(res_bounds[i_res])
                combined_statuses.append(under4_tag if tr["seats_served"] < min_pax else res_core_status)

            cand_combined = evaluate_batch(P, combined_routes, min_pax=1, start_bounds=combined_bounds)
            if cand_combined is not None:
                for tr, st in zip(cand_combined["trips"], combined_statuses):
                    tr["trip_status"] = st
                combined = cand_combined
                batch_status = main_status if main_batch["trips"] else combined_statuses[0]

    # Joint refinement pass if any request still remains unserved and vehicles are available
    if len(combined["served"]) < n_req and len(combined["trips"]) <= num_vehicles:
        joint_batch, joint_status = _solve_ortools_core(
            P,
            rows,
            num_vehicles,
            res_policy,
            max(1.0, float(seconds) * 0.6),
            vehicle_starts=v_starts,
            vehicle_start_los=v_los,
            warm_start_batch=combined if combined["trips"] else None,
        )
        if res_policy.batch_ranking_key(n_req, joint_batch) < res_policy.batch_ranking_key(n_req, combined):
            for tr in joint_batch["trips"]:
                tr["trip_status"] = under4_tag if tr["seats_served"] < min_pax else joint_status
            combined = joint_batch
            batch_status = joint_status if any(tr["seats_served"] >= min_pax for tr in joint_batch["trips"]) else under4_tag

    return combined, batch_status
