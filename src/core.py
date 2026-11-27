import csv
import hashlib
import json
import math
import os
import random
from collections import Counter
from pathlib import Path

import requests

from rules import DispatchPolicy

DATA = Path("data")
OUT = Path("results")
URL = os.environ.get("OSRM_URL", "http://localhost:5000").rstrip("/")


def write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        if fields is None:
            fields = list(dict.fromkeys(k for r in rows for k in r))
        if fields:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def api(path, **params):
    r = requests.get(URL + path, params=params, timeout=60)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != "Ok":
        raise ValueError(j)
    return j


def nearest(lon, lat, limit):
    w = api(f"/nearest/v1/driving/{lon},{lat}", number=1)["waypoints"][0]
    if w["distance"] > limit:
        return None
    return (*w["location"], w["distance"])


def coords_string(points):
    return ";".join(f"{x:.7f},{y:.7f}" for x, y in points)


def matrix(points, mode="osrm", traffic=1.0):
    if mode == "synthetic":
        # Only for offline tests; never interpreted as road-network measurements.
        def km(a, b):
            x = (a[0] - b[0]) * 111 * math.cos(math.radians((a[1] + b[1]) / 2))
            y = (a[1] - b[1]) * 111
            return math.hypot(x, y) * 1.25

        d = [[round(km(a, b) * 1000) for b in points] for a in points]
        t = [[math.ceil(x / 1000 / 55 * 3600) for x in row] for row in d]
    else:
        manifest = DATA / "osm_manifest.json"
        dataset = json.loads(manifest.read_text())["sha256"] if manifest.exists() else "unversioned"
        key = hashlib.sha256((URL + "|" + dataset + "|" + coords_string(points)).encode()).hexdigest()
        cache = DATA / "matrix_cache" / f"{key}.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        if cache.exists():
            j = json.loads(cache.read_text())
        else:
            j = api("/table/v1/driving/" + coords_string(points), annotations="distance,duration")
            if any(x is None for row in j["durations"] + j["distances"] for x in row):
                raise ValueError("Unreachable pair: inspect pool/OSRM graph; do not substitute straight line.")
            cache.write_text(json.dumps(j))
        d = [[round(x) for x in row] for row in j["distances"]]
        t = j["durations"]
    return d, [[math.ceil(x * traffic) for x in row] for row in t]


def _build_request_row(scenario, seed, direction, h, i, p, d, cfg, rng):
    start = h * 3600
    target = start + rng.randint(0, min(25, cfg["pickup_window_min"])) * 60
    latest = min(start + cfg["pickup_window_min"] * 60, target + cfg["pickup_tolerance_min"] * 60)
    r = {
        "request_id": f"{scenario}-{seed}-{h:02d}-{direction}-{i + 1:02d}",
        "scenario": scenario,
        "seed": seed,
        "direction": direction,
        "slot_sec": start,
        "booked_sec": start - rng.randint(30, 240) * 60,
        "seats": 1,
        "pickup_earliest_sec": target,
        "pickup_latest_sec": latest,
        "dropoff_latest_sec": start + cfg["trip_limit_min"] * 60,
    }
    for prefix, pt in [("p", p), ("d", d)]:
        for k in ["osm_id", "name", "address", "address_source", "zone", "lon", "lat", "route_lon", "route_lat", "snap_m"]:
            r[f"{prefix}_{k}"] = pt.get(k, "")
    return r


def make_requests(pool, cfg, scenario, seed, jitter=0):
    rng = random.Random(seed)
    rows = []
    by = {c: [p for p in pool if p["city"] == c and p.get("kind") != "depot"] for c in ("TB", "HN")}
    hours = list(range(cfg["first_hour"], cfg["last_hour"] + 1))

    demand_models = cfg.get("demand_models", {})
    if scenario in demand_models:
        dm = demand_models[scenario]
        total_day = rng.randint(int(dm["min_total"]), int(dm["max_total"]))
        lo_s, hi_s = dm["tb_hn_share_range"]
        tb_share = rng.uniform(float(lo_s), float(hi_s))
        n_tb = round(total_day * tb_share)
        total_dir = {"TB-HN": n_tb, "HN-TB": total_day - n_tb}
        alpha = float(dm.get("slot_noise_alpha", 0.0))

        for a, b in [("TB", "HN"), ("HN", "TB")]:
            direction = a + "-" + b
            base_weights = dm["hourly_weights"][direction]
            perturbed = [max(0.1, float(w) * rng.uniform(max(0.05, 1.0 - alpha), 1.0 + alpha)) for w in base_weights]
            chosen = rng.choices(range(len(hours)), weights=perturbed, k=total_dir[direction])
            counts = Counter(chosen)
            max_slot = min(len(by[a]), len(by[b]))
            overflow = 0
            for idx in range(len(hours)):
                if counts[idx] > max_slot:
                    overflow += counts[idx] - max_slot
                    counts[idx] = max_slot
            while overflow > 0:
                room = [idx for idx in range(len(hours)) if counts[idx] < max_slot]
                if not room:
                    raise RuntimeError("POI pool too small for hourly demand")
                pick_idx = rng.choice(room)
                counts[pick_idx] += 1
                overflow -= 1

            for idx, h in enumerate(hours):
                n = max(0, counts.get(idx, 0) + (rng.randint(-jitter, jitter) if jitter else 0))
                n = min(n, max_slot)
                pp = rng.sample(by[a], n)
                dd = rng.sample(by[b], n)
                for i, (p, d) in enumerate(zip(pp, dd)):
                    rows.append(_build_request_row(scenario, seed, direction, h, i, p, d, cfg, rng))
        return rows

    for h in hours:
        for a, b in [("TB", "HN"), ("HN", "TB")]:
            direction = a + "-" + b
            n = max(0, cfg["profiles"][scenario][direction][h - cfg["first_hour"]] + rng.randint(-jitter, jitter))
            pp = rng.sample(by[a], n)
            dd = rng.sample(by[b], n)
            for i, (p, d) in enumerate(zip(pp, dd)):
                rows.append(_build_request_row(scenario, seed, direction, h, i, p, d, cfg, rng))
    return rows


def stops_csv(rows):
    result = []
    for r in rows:
        for p, kind in [("p", "pickup"), ("d", "dropoff")]:
            result.append(
                {
                    "request_id": r["request_id"],
                    "direction": r["direction"],
                    "slot_sec": r["slot_sec"],
                    "type": kind,
                    "seats_delta": int(r["seats"]) * (1 if p == "p" else -1),
                    "earliest_sec": r["pickup_earliest_sec"] if p == "p" else r["slot_sec"],
                    "latest_sec": r["pickup_latest_sec"] if p == "p" else r["dropoff_latest_sec"],
                    **{k: r[f"{p}_{k}"] for k in ["osm_id", "name", "address", "address_source", "zone", "lon", "lat", "route_lon", "route_lat", "snap_m"]},
                }
            )
    return result


def build_problem(rows, a, b, depots, cfg, mode, traffic, slot, start_hubs=None, pre_dispatch_sec=0, max_start_delay_sec=0):
    if not start_hubs:
        start_hubs = [(a, depots[a])]
    offset = int(pre_dispatch_sec)
    max_delay = int(max_start_delay_sec)
    H = cfg["trip_limit_min"] * 60
    points = [xy for _, xy in start_hubs]
    nodes = [{"kind": "start", "service": 0, "q": 0, "lo": 0, "hi": offset + max_delay, "hub": h} for h, _ in start_hubs]
    start_nodes = list(range(len(start_hubs)))
    hub_to_node = {h: i for i, (h, _) in enumerate(start_hubs)}
    pairs = []
    for r in rows:
        p = len(nodes)
        for prefix, kind, q, lo, hi, service in [
            ("p", "pickup", int(r["seats"]), int(r["pickup_earliest_sec"]) - slot + offset, int(r["pickup_latest_sec"]) - slot + offset, cfg["pickup_service_sec"]),
            ("d", "dropoff", -int(r["seats"]), offset, min(H, int(r["dropoff_latest_sec"]) - slot) + offset, cfg["dropoff_service_sec"]),
        ]:
            points.append((float(r[f"{prefix}_route_lon"]), float(r[f"{prefix}_route_lat"])))
            nodes.append({"kind": kind, "q": q, "lo": lo, "hi": hi, "service": service, "request_id": r["request_id"]})
        pairs.append((p, p + 1))
    points.append(depots[b])
    nodes.append({"kind": "end", "service": 0, "q": 0, "lo": 0, "hi": H + offset + max_delay})
    distances, travel = matrix(points, mode, traffic)
    return dict(
        points=points,
        nodes=nodes,
        pairs=pairs,
        start_nodes=start_nodes,
        hub_to_node=hub_to_node,
        time_offset=offset,
        max_start_delay=max_delay,
        d=distances,
        t=travel,
        H=H,
        capacity=int(cfg["capacity"]),
        min_pax=int(cfg.get("min_passengers_per_trip", 4)),
        detour=int(cfg["max_detour_min"]) * 60,
    )


def slice_problem(P, keep_pair_indices):
    """Build an in-memory subproblem for a subset of pair indices without extra matrix calls."""
    start_nodes = list(P.get("start_nodes", [0]))
    keep_nodes = list(start_nodes)
    sub_pairs = []
    for idx in keep_pair_indices:
        orig_p, orig_q = P["pairs"][idx]
        sub_p = len(keep_nodes)
        keep_nodes.append(orig_p)
        sub_q = len(keep_nodes)
        keep_nodes.append(orig_q)
        sub_pairs.append((sub_p, sub_q))
    orig_end = len(P["nodes"]) - 1
    keep_nodes.append(orig_end)

    P_sub = {
        "points": [P["points"][u] for u in keep_nodes],
        "nodes": [dict(P["nodes"][u]) for u in keep_nodes],
        "pairs": sub_pairs,
        "start_nodes": start_nodes,
        "hub_to_node": dict(P.get("hub_to_node", {})),
        "time_offset": P.get("time_offset", 0),
        "max_start_delay": P.get("max_start_delay", 0),
        "d": [[P["d"][u][v] for v in keep_nodes] for u in keep_nodes],
        "t": [[P["t"][u][v] for v in keep_nodes] for u in keep_nodes],
        "H": P["H"],
        "capacity": P["capacity"],
        "min_pax": 1,
        "detour": P["detour"],
    }
    sub_to_orig = {sub_i: orig_i for sub_i, orig_i in enumerate(keep_nodes)}
    return P_sub, sub_to_orig


def evaluate(P, route, times=None, allow_empty_overrun=False, min_pax=0, start_lo=0, start_hi=None):
    nodes = P["nodes"]
    d = P["d"]
    t = P["t"]
    end = len(nodes) - 1
    offset = P.get("time_offset", 0)
    start_nodes = set(P.get("start_nodes", [0]))
    if not route or route[0] not in start_nodes or route[-1] != end or len(set(route)) != len(route):
        return None
    s_hi = nodes[route[0]]["hi"] if start_hi is None else start_hi
    if times is None:
        if len(route) > 2:
            t0 = min(max(start_lo, nodes[route[1]]["lo"] - t[route[0]][route[1]]), s_hi)
            times = [t0]
        else:
            t0 = max(start_lo, offset)
            times = [t0]
        for i, j in zip(route, route[1:]):
            times.append(max(nodes[j]["lo"], times[-1] + nodes[i]["service"] + t[i][j]))
    if len(times) != len(route) or times[0] < start_lo or times[0] > s_hi:
        return None
    if (times[-1] - times[0] > P["H"]) and not (allow_empty_overrun and len(route) == 2):
        return None
    seen = dict(zip(route, times))
    load = 0
    dropped = False
    for k, (j, tm) in enumerate(zip(route, times)):
        n = nodes[j]
        load += n["q"]
        if (tm < n["lo"] or tm > n["hi"]) and not (allow_empty_overrun and len(route) == 2 and j == end):
            return None
        if k and tm < times[k - 1] + nodes[route[k - 1]]["service"] + t[route[k - 1]][j]:
            return None
        if not 0 <= load <= P["capacity"]:
            return None
        if n["kind"] == "dropoff":
            dropped = True
        if n["kind"] == "pickup" and dropped:
            return None
    if load != 0:
        return None

    metrics = []
    seats_served = 0
    for p, q in P["pairs"]:
        if (p in seen) != (q in seen):
            return None
        if p not in seen:
            continue
        ride = seen[q] - seen[p] - nodes[p]["service"]
        direct = t[p][q]
        if route.index(p) >= route.index(q) or ride > direct + P["detour"] or ride < 0:
            return None
        seats_served += nodes[p]["q"]
        metrics.append(
            {
                "request_id": nodes[p]["request_id"],
                "pickup_sec": seen[p],
                "dropoff_sec": seen[q],
                "ride_sec": ride,
                "direct_sec": direct,
                "detour_sec": max(0, ride - direct),
                "pickup_delay_sec": seen[p] - nodes[p]["lo"],
            }
        )

    if metrics and seats_served < min_pax:
        return None

    pickup_m = 0
    linehaul_m = 0
    dropoff_m = 0
    for i, j in zip(route, route[1:]):
        if nodes[j]["kind"] == "pickup":
            pickup_m += d[i][j]
        elif nodes[i]["kind"] == "pickup" and nodes[j]["kind"] == "dropoff":
            linehaul_m += d[i][j]
        else:
            dropoff_m += d[i][j]

    return {
        "route": route,
        "times": times,
        "distance_m": pickup_m + linehaul_m + dropoff_m,
        "pickup_distance_m": pickup_m,
        "linehaul_distance_m": linehaul_m,
        "dropoff_distance_m": dropoff_m,
        "duration_sec": times[-1] - times[0],
        "depart_sec_rel": times[0] - offset,
        "arrive_sec_rel": times[-1] - offset,
        "seats_served": seats_served,
        "served": metrics,
    }


def evaluate_batch(P, routes_with_times, min_pax=4, start_bounds=None):
    trips = []
    served = []
    seen_req = set()
    for idx_r, (route, times) in enumerate(routes_with_times):
        if len(route) <= 2:
            continue
        s_lo, s_hi = start_bounds[idx_r] if start_bounds is not None else (0, None)
        res = evaluate(P, route, times, allow_empty_overrun=False, min_pax=min_pax, start_lo=s_lo, start_hi=s_hi)
        if res is None or not res["served"]:
            return None
        for m in res["served"]:
            if m["request_id"] in seen_req:
                return None
            seen_req.add(m["request_id"])
        trips.append(res)
        served.extend(res["served"])

    return {
        "trips": trips,
        "served": served,
        "distance_m": sum(tr["distance_m"] for tr in trips),
        "pickup_distance_m": sum(tr["pickup_distance_m"] for tr in trips),
        "linehaul_distance_m": sum(tr["linehaul_distance_m"] for tr in trips),
        "dropoff_distance_m": sum(tr["dropoff_distance_m"] for tr in trips),
        "duration_sec": sum(tr["duration_sec"] for tr in trips),
    }


def greedy(P, rows, min_pax=0):
    from solvers import solve_greedy_batch

    policy = DispatchPolicy(min_passengers_per_trip=min_pax, capacity=P["capacity"])
    batch, _ = solve_greedy_batch(P, rows, 1, policy)
    if batch["trips"]:
        return batch["trips"][0]
    end = len(P["nodes"]) - 1
    return evaluate(P, [0, end], allow_empty_overrun=True, min_pax=0)


def optimize(P, rows, seconds, min_pax=0):
    from solvers import solve_ortools_batch

    policy = DispatchPolicy(min_passengers_per_trip=min_pax, capacity=P["capacity"])
    batch, status = solve_ortools_batch(P, rows, 1, policy, seconds)
    if batch["trips"]:
        return batch["trips"][0], status
    end = len(P["nodes"]) - 1
    return evaluate(P, [0, end], allow_empty_overrun=True, min_pax=0), status
