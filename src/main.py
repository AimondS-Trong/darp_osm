import argparse
import collections
import copy
import hashlib
import json
import math
import random
import statistics
import time
from pathlib import Path

from core import DATA, OUT, api, build_problem, evaluate, make_requests, matrix, nearest, read_csv, stops_csv, write_csv
from rules import DispatchPolicy
from solvers import solve_greedy_batch, solve_ortools_batch


def extract(cfg, pbf, seed):
    import osmium
    from shapely.geometry import Point, shape

    areas = DATA / "areas.geojson"
    zones = []
    if areas.exists():
        for f in json.loads(areas.read_text())["features"]:
            zones.append((f["properties"]["city"], f["properties"]["name"], shape(f["geometry"])))

    def locate(x, y):
        if zones:
            for city, name, g in zones:
                if g.covers(Point(x, y)):
                    return city, name
            return None
        for city, c in cfg["cities"].items():
            a, b, d, e = c["bbox"]
            if a <= x <= d and b <= y <= e:
                if c.get("approx_zones"):
                    distances = [
                        (math.hypot((x - lon) * 111 * math.cos(math.radians(lat)), (y - lat) * 111), name, radius)
                        for name, (lon, lat, radius) in c["approx_zones"].items()
                    ]
                    eligible = [(dist, name) for dist, name, radius in distances if dist <= radius]
                    if eligible:
                        return city, "approx_" + min(eligible)[1]
                    continue
                return city, "bbox_" + city
        return None

    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.rows = []

        def node(self, n):
            tags = n.tags
            name = tags.get("name")
            category = next((tags.get(k) for k in ("amenity", "shop", "tourism", "leisure", "office") if tags.get(k)), None)
            if not name or not category or not n.location.valid():
                return
            x, y = n.location.lon, n.location.lat
            z = locate(x, y)
            if not z:
                return
            city, zone = z
            address = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street"), tags.get("addr:place"), tags.get("addr:city")]))
            self.rows.append(
                dict(
                    osm_id=f"node/{n.id}",
                    city=city,
                    zone=zone,
                    name=name,
                    address=address or name,
                    address_source="OSM tags" if address else "POI name only",
                    category=category,
                    lon=x,
                    lat=y,
                    kind="poi",
                )
            )

    h = Handler()
    h.apply_file(str(pbf))
    rng = random.Random(seed)
    pool = []
    for city, c in cfg["cities"].items():
        candidates = sorted([p for p in h.rows if p["city"] == city], key=lambda p: p["osm_id"])
        rng.shuffle(candidates)
        buckets = collections.defaultdict(collections.deque)
        for p in candidates:
            buckets[p["zone"]].append(p)
        candidates = []
        while any(buckets.values()):
            for zone in sorted(buckets):
                if buckets[zone]:
                    candidates.append(buckets[zone].popleft())
        count = 0
        used = set()
        for p in candidates:
            s = nearest(p["lon"], p["lat"], cfg["max_snap_m"])
            if not s:
                continue
            xy = (round(s[0], 6), round(s[1], 6))
            if xy in used:
                continue
            used.add(xy)
            p.update(route_lon=s[0], route_lat=s[1], snap_m=round(s[2], 2))
            pool.append(p)
            count += 1
            if count >= cfg["pool_size_per_city"]:
                break
        if count < 20:
            raise RuntimeError(f"{city}: only {count} usable POIs; expand area or inspect road access")
        x, y = c["depot"]
        s = nearest(x, y, cfg["max_snap_m"])
        if not s:
            raise RuntimeError(f"{city}: depot is too far from road; edit config")
        pool.append(
            dict(
                osm_id="depot/" + city,
                city=city,
                zone="depot",
                name="Depot " + city,
                address="Assumed depot",
                address_source="config",
                category="depot",
                lon=x,
                lat=y,
                kind="depot",
                route_lon=s[0],
                route_lat=s[1],
                snap_m=round(s[2], 2),
            )
        )
        print(city, count, "POIs")
    write_csv(DATA / "poi_pool.csv", pool)
    digest = hashlib.sha256()
    with open(pbf, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    (DATA / "osm_manifest.json").write_text(
        json.dumps({"pbf": str(pbf), "sha256": digest.hexdigest(), "zones": "geojson" if zones else "approximate", "seed": seed}, indent=2)
    )


def synthetic_pool(cfg):
    rng = random.Random(2026)
    rows = []
    pool_n = int(cfg.get("pool_size_per_city", 150))
    for city, c in cfg["cities"].items():
        min_lon, min_lat, max_lon, max_lat = c["bbox"]
        zones = list(c.get("approx_zones", {}).items())
        for i in range(pool_n):
            if zones:
                zname, (zx, zy, rad_km) = zones[i % len(zones)]
                angle = rng.uniform(0.0, 2 * math.pi)
                r_km = rad_km * math.sqrt(rng.random())
                dx = (r_km * math.cos(angle)) / (111.0 * math.cos(math.radians(zy)))
                dy = (r_km * math.sin(angle)) / 111.0
                a = min(max(zx + dx, min_lon), max_lon)
                b = min(max(zy + dy, min_lat), max_lat)
            else:
                zname = "synthetic"
                a = rng.uniform(min_lon, max_lon)
                b = rng.uniform(min_lat, max_lat)
            rows.append(
                dict(
                    osm_id=f"fake/{city}/{i}",
                    city=city,
                    zone=zname,
                    name=f"Fake {city} {i}",
                    address="Synthetic test only",
                    lon=a,
                    lat=b,
                    route_lon=a,
                    route_lat=b,
                    kind="poi",
                )
            )
        dx, dy = c["depot"]
        rows.append(
            dict(
                osm_id="depot/" + city,
                city=city,
                zone="depot",
                name="Depot " + city,
                address="Synthetic",
                lon=dx,
                lat=dy,
                route_lon=dx,
                route_lat=dy,
                kind="depot",
            )
        )
    return rows


def _init_fleet_and_hubs(cfg, depots):
    alloc = cfg.get("fleet_allocation")
    hubs = {}
    for c in ("TB", "HN"):
        raw_hubs = cfg["cities"][c].get("hubs")
        alloc_keys = list((alloc or {}).get(c, {}).keys())
        if raw_hubs and not (alloc_keys and all(k == c for k in alloc_keys)):
            hubs[c] = {h: (float(xy[0]), float(xy[1])) for h, xy in raw_hubs.items()}
        else:
            hubs[c] = {c: depots[c]}

    fleet = []
    if alloc:
        for c in ("TB", "HN"):
            idx = 1
            for h_name, count in alloc.get(c, {}).items():
                hub_key = h_name if h_name in hubs[c] else next(iter(hubs[c]))
                for _ in range(int(count)):
                    fleet.append(
                        dict(
                            id=f"{c}{idx:02d}",
                            home_city=c,
                            home_hub=hub_key,
                            city=c,
                            hub=hub_key,
                            ready=0,
                            trips=0,
                            empty_trips=0,
                            distance_km=0.0,
                        )
                    )
                    idx += 1
    else:
        fleet_by_city = cfg.get("fleet_by_city", {"TB": cfg["fleet_per_city"], "HN": cfg["fleet_per_city"]})
        for c in ("TB", "HN"):
            hub_keys = list(hubs[c].keys())
            for i in range(int(fleet_by_city[c])):
                h_key = hub_keys[i % len(hub_keys)]
                fleet.append(
                    dict(
                        id=f"{c}{i + 1:02d}",
                        home_city=c,
                        home_hub=h_key,
                        city=c,
                        hub=h_key,
                        ready=0,
                        trips=0,
                        empty_trips=0,
                        distance_km=0.0,
                    )
                )
    return fleet, hubs


def run_day(cfg, rows, pool, method, mode, traffic, turnaround):
    depots = {p["city"]: (float(p["route_lon"]), float(p["route_lat"])) for p in pool if p["kind"] == "depot"}
    fleet, hubs = _init_fleet_and_hubs(cfg, depots)
    policy = DispatchPolicy.from_config(cfg)
    pre_dispatch_sec = int(cfg.get("pre_dispatch_min", 0)) * 60
    max_start_delay_sec = int(cfg.get("max_start_delay_min", 0)) * 60

    _, empty_t_mat = matrix([depots["TB"], depots["HN"]], mode, traffic)
    empty_dur_default = {"TB-HN": empty_t_mat[0][1], "HN-TB": empty_t_mat[1][0]}

    by = collections.defaultdict(list)
    for r in rows:
        nr = dict(r)
        nr.setdefault("original_slot_sec", int(r["slot_sec"]))
        nr.setdefault("deferred_count", 0)
        by[(int(r["slot_sec"]), r["direction"])].append(nr)

    trips = []
    passengers = []
    routes = []
    scenario = rows[0]["scenario"]
    seed = rows[0]["seed"]

    for h in range(cfg["first_hour"], cfg["last_hour"] + policy.max_slot_deferrals + 1):
        slot = h * 3600
        for a, b in [("TB", "HN"), ("HN", "TB")]:
            direction = a + "-" + b
            rs = by[(slot, direction)]
            if h > cfg["last_hour"] and not rs:
                continue
            available = policy.select_available_vehicles(fleet, a, slot, max_start_delay_sec)
            unused_avail = list(available)
            eff_min = policy.effective_min_pax(direction)

            base_rec = dict(
                scenario=scenario,
                seed=seed,
                method=method,
                mode=mode,
                traffic=traffic,
                turnaround_min=turnaround,
                slot_sec=slot,
                direction=direction,
                demand=len(rs),
                vehicle_id="",
                start_hub="",
                served=0,
                pickup_km=0.0,
                linehaul_km=0.0,
                dropoff_km=0.0,
                distance_km=0.0,
                duration_min=0.0,
                solver_ms=0.0,
                matrix_ms=0.0,
                cost_vnd=0,
                departed=0,
                status="no_demand",
                depart_sec="",
                arrive_sec="",
                ready_sec="",
            )

            served_map = {}
            reason = "not_selected_or_infeasible"
            emitted_slot_trip = False
            P = None

            if rs:
                if len(rs) < eff_min:
                    base_rec["status"] = "skipped_min4"
                    trips.append(base_rec)
                    emitted_slot_trip = True
                    reason = "insufficient_demand_min4"
                elif not available:
                    base_rec["status"] = "no_vehicle"
                    trips.append(base_rec)
                    emitted_slot_trip = True
                    reason = "no_vehicle"
                else:
                    start_hubs = [(hub_name, hubs[a][hub_name]) for hub_name in dict.fromkeys(v.get("hub", a) for v in available)]
                    tick = time.perf_counter()
                    P = build_problem(
                        rs,
                        a,
                        b,
                        depots,
                        cfg,
                        mode,
                        traffic,
                        slot,
                        start_hubs=start_hubs,
                        pre_dispatch_sec=pre_dispatch_sec,
                        max_start_delay_sec=max_start_delay_sec,
                    )
                    matrix_ms = round((time.perf_counter() - tick) * 1000, 3)

                    v_starts = [P["hub_to_node"][v.get("hub", a)] for v in available]
                    v_los = [max(0, (v["ready"] - slot) + pre_dispatch_sec) for v in available]
                    tick = time.perf_counter()
                    if method == "greedy":
                        batch_eval, status = solve_greedy_batch(
                            P, rs, len(available), policy, direction=direction, vehicle_starts=v_starts, vehicle_start_los=v_los
                        )
                    else:
                        batch_eval, status = solve_ortools_batch(
                            P,
                            rs,
                            len(available),
                            policy,
                            cfg["solver_seconds"],
                            direction=direction,
                            vehicle_starts=v_starts,
                            vehicle_start_los=v_los,
                        )
                    solver_ms = round((time.perf_counter() - tick) * 1000, 3)

                    active_trips = batch_eval["trips"]
                    if not active_trips:
                        rec = dict(base_rec)
                        rec.update(matrix_ms=matrix_ms, solver_ms=solver_ms, status=status)
                        trips.append(rec)
                        emitted_slot_trip = True
                    else:
                        sorted_trips = sorted(
                            active_trips,
                            key=lambda x: (x.get("depart_sec_rel", x["times"][0] - pre_dispatch_sec), x["times"][0]),
                        )
                        for t_idx, tr in enumerate(sorted_trips):
                            start_hub = P["nodes"][tr["route"][0]].get("hub", a)
                            t0_rel = tr.get("depart_sec_rel", tr["times"][0] - pre_dispatch_sec)
                            depart_sec = slot + t0_rel
                            eligible = [cand for cand in unused_avail if cand["ready"] <= depart_sec]
                            v = (
                                min(eligible, key=lambda cand: (cand.get("hub", a) != start_hub, cand["trips"], cand["ready"], cand["id"]))
                                if eligible
                                else unused_avail[0]
                            )
                            unused_avail.remove(v)

                            arrival = slot + tr.get("arrive_sec_rel", tr["times"][-1] - pre_dispatch_sec)
                            ready = arrival + turnaround * 60
                            km = tr["distance_m"] / 1000.0
                            last_drop_xy = P["points"][tr["route"][-2]]
                            next_hub = policy.choose_next_hub(fleet, b, last_drop_xy, hubs[b])
                            v.update(city=b, hub=next_hub, ready=ready, trips=v["trips"] + 1, distance_km=v["distance_km"] + km)

                            rec = dict(base_rec)
                            rec.update(
                                vehicle_id=v["id"],
                                start_hub=start_hub,
                                served=tr["seats_served"],
                                pickup_km=round(tr["pickup_distance_m"] / 1000.0, 3),
                                linehaul_km=round(tr["linehaul_distance_m"] / 1000.0, 3),
                                dropoff_km=round(tr["dropoff_distance_m"] / 1000.0, 3),
                                distance_km=round(km, 3),
                                duration_min=round(tr["duration_sec"] / 60.0, 3),
                                solver_ms=solver_ms if t_idx == 0 else 0.0,
                                matrix_ms=matrix_ms if t_idx == 0 else 0.0,
                                cost_vnd=round(km * cfg["cost_per_km_vnd"] + cfg["cost_per_trip_vnd"]),
                                departed=1,
                                status=tr.get("trip_status", status),
                                depart_sec=depart_sec,
                                arrive_sec=arrival,
                                ready_sec=ready,
                            )
                            trips.append(rec)
                            emitted_slot_trip = True
                            routes.append(
                                dict(
                                    **rec,
                                    points=[
                                        dict(
                                            lon=P["points"][j][0],
                                            lat=P["points"][j][1],
                                            kind=P["nodes"][j]["kind"],
                                            request_id=P["nodes"][j].get("request_id", ""),
                                            time_sec=slot + tm - pre_dispatch_sec,
                                        )
                                        for j, tm in zip(tr["route"], tr["times"])
                                    ],
                                )
                            )
                            for m in tr["served"]:
                                served_map[m["request_id"]] = (v["id"], m)

            # Auto empty reposition origin -> destination once feasible passengers in this slot are picked up
            if h <= cfg["last_hour"]:
                repo_n = policy.empty_reposition_count(fleet, slot, direction, empty_dur_default[direction], turnaround, cfg["last_hour"])
                if repo_n > 0:
                    repo_vehs = policy.select_available_vehicles(fleet, a, slot)[:repo_n]
                    repo_status = f"empty_reposition_{a.lower()}_{b.lower()}"
                    for v in repo_vehs:
                        src_hub = v.get("hub", a)
                        dst_hub = policy.choose_next_hub(fleet, b, depots[b], hubs[b])
                        src_xy = hubs[a][src_hub]
                        dst_xy = hubs[b][dst_hub]
                        hd, ht = matrix([src_xy, dst_xy], mode, traffic)
                        repo_dist_m = hd[0][1]
                        repo_dur_sec = ht[0][1]
                        repo_km = repo_dist_m / 1000.0
                        arrival = slot + repo_dur_sec
                        ready = arrival + turnaround * 60
                        v.update(city=b, hub=dst_hub, ready=ready, trips=v["trips"] + 1, empty_trips=v["empty_trips"] + 1, distance_km=v["distance_km"] + repo_km)
                        if v in unused_avail:
                            unused_avail.remove(v)
                        rec = dict(base_rec)
                        rec.update(
                            vehicle_id=v["id"],
                            start_hub=src_hub,
                            served=0,
                            pickup_km=0.0,
                            linehaul_km=round(repo_km, 3),
                            dropoff_km=0.0,
                            distance_km=round(repo_km, 3),
                            duration_min=round(repo_dur_sec / 60.0, 3),
                            cost_vnd=round(repo_km * cfg["cost_per_km_vnd"] + cfg["cost_per_trip_vnd"]),
                            departed=1,
                            status=repo_status,
                            depart_sec=slot,
                            arrive_sec=arrival,
                            ready_sec=ready,
                        )
                        trips.append(rec)
                        emitted_slot_trip = True
                        routes.append(
                            dict(
                                **rec,
                                points=[
                                    dict(lon=src_xy[0], lat=src_xy[1], kind="start", request_id="", time_sec=slot),
                                    dict(lon=dst_xy[0], lat=dst_xy[1], kind="end", request_id="", time_sec=arrival),
                                ],
                            )
                        )

            if not emitted_slot_trip:
                trips.append(base_rec)

            unused_avail = [v for v in unused_avail if v["city"] == a]
            unserved_rows = [r for r in rs if r["request_id"] not in served_map]
            if not unserved_rows or reason == "insufficient_demand_min4":
                defer_candidates = []
            elif not available or not unused_avail or P is None:
                defer_candidates = unserved_rows
            else:
                end_node = len(P["nodes"]) - 1
                pair_by_req = {P["nodes"][p]["request_id"]: (p, q) for p, q in P["pairs"]}
                v_cand_starts = [
                    (P["hub_to_node"][v.get("hub", a)], max(0, (v["ready"] - slot) + pre_dispatch_sec))
                    for v in unused_avail
                ]
                defer_candidates = []
                for r in unserved_rows:
                    p_node, q_node = pair_by_req[r["request_id"]]
                    if all(
                        evaluate(P, [sn, p_node, q_node, end_node], min_pax=1, start_lo=slo) is None
                        for sn, slo in v_cand_starts
                    ):
                        defer_candidates.append(r)

            deferred_rows = policy.on_unassigned_requests(defer_candidates, slot, direction, cfg["last_hour"])
            deferred_ids = {r["request_id"] for r in deferred_rows}
            for dr in deferred_rows:
                by[(int(dr["slot_sec"]), dr["direction"])].append(dr)

            for r in rs:
                hit = served_map.get(r["request_id"])
                if not hit and r["request_id"] in deferred_ids:
                    continue
                row = dict(
                    scenario=scenario,
                    seed=seed,
                    method=method,
                    mode=mode,
                    traffic=traffic,
                    turnaround_min=turnaround,
                    request_id=r["request_id"],
                    direction=direction,
                    slot_sec=r["original_slot_sec"],
                    shifted_hours=int(r.get("deferred_count", 0)),
                    vehicle_id=hit[0] if hit else "",
                    served=int(bool(hit)),
                    on_time=int(bool(hit)),
                    reason="" if hit else reason,
                    pickup_sec="",
                    dropoff_sec="",
                    ride_min="",
                    direct_min="",
                    detour_min="",
                    pickup_delay_min="",
                )
                if hit:
                    m = hit[1]
                    row.update(
                        pickup_sec=slot + m["pickup_sec"] - pre_dispatch_sec,
                        dropoff_sec=slot + m["dropoff_sec"] - pre_dispatch_sec,
                        ride_min=m["ride_sec"] / 60.0,
                        direct_min=m["direct_sec"] / 60.0,
                        detour_min=m["detour_sec"] / 60.0,
                        pickup_delay_min=m["pickup_delay_sec"] / 60.0,
                    )
                passengers.append(row)

    return trips, passengers, routes, fleet


def p90(xs):
    return sorted(xs)[math.ceil(0.9 * len(xs)) - 1] if xs else None


def summarize(trips, passengers, cfg, fleet=None):
    def avg(xs):
        return statistics.mean(xs) if xs else None

    served = [r for r in passengers if r["served"]]
    n = len(passengers)
    dep = [r for r in trips if r["departed"]]
    pax_trips = [r for r in dep if r["served"] > 0]
    empty_repo = [r for r in dep if r["status"].startswith("empty_reposition_")]
    empty_repo_tb_hn = [r for r in dep if r["status"] == "empty_reposition_tb_hn"]
    empty_repo_hn_tb = [r for r in dep if r["status"] == "empty_reposition_hn_tb"]
    min_cfg = int(cfg.get("min_passengers_per_trip", 4))
    under4_tb_hn = [r for r in pax_trips if r["direction"] == "TB-HN" and r["served"] < min_cfg]
    under4_hn_tb = [r for r in pax_trips if r["direction"] == "HN-TB" and r["served"] < min_cfg]

    tb_hn = sum(1 for r in passengers if r["direction"] == "TB-HN")
    hn_tb = n - tb_hn

    total_pickup_km = sum(r["pickup_km"] for r in pax_trips)
    total_linehaul_km = sum(r["linehaul_km"] for r in pax_trips)
    total_dropoff_km = sum(r["dropoff_km"] for r in pax_trips)
    total_dist_km = sum(r["distance_km"] for r in dep)
    total_cost = sum(r["cost_vnd"] for r in dep)

    if fleet is not None:
        driver_counts = [v["trips"] for v in fleet]
    else:
        cnt = collections.Counter(r["vehicle_id"] for r in dep)
        fleet_by_city = cfg.get("fleet_by_city", {"TB": cfg["fleet_per_city"], "HN": cfg["fleet_per_city"]})
        total_fleet = int(fleet_by_city["TB"]) + int(fleet_by_city["HN"])
        driver_counts = list(cnt.values()) + [0] * max(0, total_fleet - len(cnt))

    return {
        **{k: trips[0][k] for k in ("scenario", "seed", "method", "mode", "traffic", "turnaround_min")},
        "demand": n,
        "tb_hn_demand": tb_hn,
        "hn_tb_demand": hn_tb,
        "served": len(served),
        "deferred_served": sum(1 for r in served if r.get("shifted_hours", 0) > 0),
        "deferred_1h_served": sum(1 for r in served if r.get("shifted_hours", 0) == 1),
        "deferred_2h_served": sum(1 for r in served if r.get("shifted_hours", 0) == 2),
        "rejected": n - len(served),
        "rejected_min4": sum(1 for r in passengers if not r["served"] and r["reason"] == "insufficient_demand_min4"),
        "rejected_no_vehicle": sum(1 for r in passengers if not r["served"] and r["reason"] == "no_vehicle"),
        "rejected_infeasible": sum(1 for r in passengers if not r["served"] and r["reason"] == "not_selected_or_infeasible"),
        "served_pct": 100 * len(served) / n if n else None,
        "ontime_original_slot_pct": 100 * sum(1 for r in served if r.get("shifted_hours", 0) == 0) / n if n else None,
        "ontime_all_pct": 100 * sum(r["on_time"] for r in passengers) / n if n else None,
        "ontime_served_pct": 100 * sum(r["on_time"] for r in served) / len(served) if served else None,
        "departed_trips": len(dep),
        "passenger_trips": len(pax_trips),
        "under4_tb_hn_trips": len(under4_tb_hn),
        "under4_hn_tb_trips": len(under4_hn_tb),
        "empty_reposition_trips": len(empty_repo),
        "empty_reposition_tb_hn_trips": len(empty_repo_tb_hn),
        "empty_reposition_hn_tb_trips": len(empty_repo_hn_tb),
        "no_vehicle_slots": sum(1 for r in trips if r["status"] == "no_vehicle"),
        "skipped_min4_slots": sum(1 for r in trips if r["status"] == "skipped_min4"),
        "vehicles_used": len({r["vehicle_id"] for r in dep}),
        "avg_pax_per_trip": len(served) / len(pax_trips) if pax_trips else None,
        "min_pax_on_trip": min((r["served"] for r in pax_trips), default=None),
        "min_pax_tb_hn": min((r["served"] for r in pax_trips if r["direction"] == "TB-HN"), default=None),
        "min_pax_hn_tb": min((r["served"] for r in pax_trips if r["direction"] == "HN-TB"), default=None),
        "seat_fill_pct": 100 * len(served) / (len(pax_trips) * cfg["capacity"]) if pax_trips else None,
        "total_pickup_km": round(total_pickup_km, 3),
        "avg_pickup_km": total_pickup_km / len(pax_trips) if pax_trips else None,
        "pickup_km_per_pax": total_pickup_km / len(served) if served else None,
        "avg_linehaul_km": total_linehaul_km / len(pax_trips) if pax_trips else None,
        "avg_dropoff_km": total_dropoff_km / len(pax_trips) if pax_trips else None,
        "distance_km": round(total_dist_km, 3),
        "cost_vnd": total_cost,
        "cost_per_passenger_vnd": total_cost / len(served) if served else None,
        "avg_ride_min": avg([r["ride_min"] for r in served]),
        "avg_detour_min": avg([r["detour_min"] for r in served]),
        "p90_detour_min": p90([r["detour_min"] for r in served]),
        "avg_pickup_delay_min": avg([r["pickup_delay_min"] for r in served]),
        "p90_pickup_delay_min": p90([r["pickup_delay_min"] for r in served]),
        "avg_trip_duration_min": avg([r["duration_min"] for r in pax_trips]),
        "driver_trips_min": min(driver_counts) if driver_counts else None,
        "driver_trips_max": max(driver_counts) if driver_counts else None,
        "driver_trips_std": statistics.pstdev(driver_counts) if driver_counts else None,
        "solver_total_ms": round(sum(r["solver_ms"] for r in trips), 3),
        "matrix_total_ms": round(sum(r["matrix_ms"] for r in trips), 3),
        "fallback_slots": len({(r["slot_sec"], r["direction"]) for r in trips if r["status"].startswith("fallback")}),
    }


def sweep_fleet(cfg, args):
    pool = synthetic_pool(cfg) if args.synthetic else read_csv(DATA / "poi_pool.csv")
    mode = "synthetic" if args.synthetic else "osrm"
    days = [make_requests(pool, cfg, s, seed, 0) for s in args.scenarios for seed in args.seeds]

    candidates = [
        {
            "name": "A_8TB_8HN_1depot_t8",
            "tb_hubs": None,
            "hn_hubs": None,
            "fleet_by_city": {"TB": 8, "HN": 8},
            "fleet_allocation": {"TB": {"TB": 8}, "HN": {"HN": 8}},
            "target_tb": 8,
        },
        {
            "name": "B_8TB_8HN_multi_t7",
            "tb_hubs": cfg["cities"]["TB"]["hubs"],
            "hn_hubs": cfg["cities"]["HN"]["hubs"],
            "fleet_by_city": {"TB": 8, "HN": 8},
            "fleet_allocation": {"TB": {"TB_NORTH": 4, "TB_SOUTH": 4}, "HN": {"HN_CORE": 3, "HN_WEST": 3, "HN_SOUTH": 2}},
            "target_tb": 7,
        },
        {
            "name": "C_7TB_9HN_multi_t7",
            "tb_hubs": cfg["cities"]["TB"]["hubs"],
            "hn_hubs": cfg["cities"]["HN"]["hubs"],
            "fleet_by_city": {"TB": 7, "HN": 9},
            "fleet_allocation": {"TB": {"TB_NORTH": 4, "TB_SOUTH": 3}, "HN": {"HN_CORE": 3, "HN_WEST": 3, "HN_SOUTH": 3}},
            "target_tb": 7,
        },
        {
            "name": "D_6TB_10HN_multi_t6",
            "tb_hubs": cfg["cities"]["TB"]["hubs"],
            "hn_hubs": cfg["cities"]["HN"]["hubs"],
            "fleet_by_city": {"TB": 6, "HN": 10},
            "fleet_allocation": {"TB": {"TB_NORTH": 3, "TB_SOUTH": 3}, "HN": {"HN_CORE": 3, "HN_WEST": 4, "HN_SOUTH": 3}},
            "target_tb": 6,
        },
        {
            "name": "E_9TB_7HN_multi_t8",
            "tb_hubs": cfg["cities"]["TB"]["hubs"],
            "hn_hubs": cfg["cities"]["HN"]["hubs"],
            "fleet_by_city": {"TB": 9, "HN": 7},
            "fleet_allocation": {"TB": {"TB_NORTH": 5, "TB_SOUTH": 4}, "HN": {"HN_CORE": 2, "HN_WEST": 3, "HN_SOUTH": 2}},
            "target_tb": 8,
        },
    ]

    all_rows = []
    agg_rows = []
    for cand in candidates:
        c_cfg = copy.deepcopy(cfg)
        c_cfg["solver_seconds"] = args.solver_seconds
        c_cfg["fleet_by_city"] = cand["fleet_by_city"]
        c_cfg["fleet_allocation"] = cand["fleet_allocation"]
        c_cfg.setdefault("flex_rules", {}).setdefault("HN-TB", {})["reposition_target_dest_fleet"] = cand["target_tb"]
        if cand["tb_hubs"] is None:
            c_cfg["cities"]["TB"].pop("hubs", None)
        if cand["hn_hubs"] is None:
            c_cfg["cities"]["HN"].pop("hubs", None)

        per_seed = []
        for day in days:
            t, p, _, fl = run_day(c_cfg, day, pool, "ortools", mode, args.traffic, args.turnaround)
            sm = summarize(t, p, c_cfg, fl)
            sm["config_name"] = cand["name"]
            all_rows.append(sm)
            per_seed.append(sm)
            print(
                f"{cand['name']} seed={sm['seed']} served={sm['served']}/{sm['demand']} ({sm['served_pct']:.1f}%) no_veh={sm['rejected_no_vehicle']} pick_km/pax={sm['pickup_km_per_pax']:.2f}",
                flush=True,
            )

        agg_rows.append(
            {
                "config_name": cand["name"],
                "tb_fleet": cand["fleet_by_city"]["TB"],
                "hn_fleet": cand["fleet_by_city"]["HN"],
                "target_tb": cand["target_tb"],
                "seeds": len(per_seed),
                "mean_demand": round(statistics.mean(r["demand"] for r in per_seed), 2),
                "mean_served": round(statistics.mean(r["served"] for r in per_seed), 2),
                "mean_served_pct": round(statistics.mean(r["served_pct"] for r in per_seed), 2),
                "min_served_pct": round(min(r["served_pct"] for r in per_seed), 2),
                "mean_rejected_no_vehicle": round(statistics.mean(r["rejected_no_vehicle"] for r in per_seed), 2),
                "mean_pickup_km_per_pax": round(statistics.mean(r["pickup_km_per_pax"] for r in per_seed), 3),
                "mean_avg_detour_min": round(statistics.mean(r["avg_detour_min"] for r in per_seed), 2),
                "mean_cost_per_pax_vnd": round(statistics.mean(r["cost_per_passenger_vnd"] for r in per_seed), 0),
                "min_pax_tb_hn_all": min(r["min_pax_tb_hn"] for r in per_seed if r["min_pax_tb_hn"] is not None),
                "mean_under4_hn_tb": round(statistics.mean(r["under4_hn_tb_trips"] for r in per_seed), 2),
                "mean_empty_repo": round(statistics.mean(r["empty_reposition_trips"] for r in per_seed), 2),
            }
        )

    agg_rows.sort(key=lambda r: (-r["mean_served_pct"], r["mean_pickup_km_per_pax"], r["mean_cost_per_pax_vnd"]))
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "per_seed.csv", all_rows)
    write_csv(out / "comparison.csv", agg_rows)
    print(out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--pbf", default="data/vietnam-latest.osm.pbf")
    p.add_argument("--seed", type=int, default=2026)

    for name in ("generate", "benchmark"):
        p = sub.add_parser(name)
        p.add_argument("--scenarios", nargs="+", default=["daily_140_180"])
        p.add_argument("--seeds", nargs="+", type=int, default=[11])
        p.add_argument("--jitter", type=int, default=0)
        p.add_argument("--synthetic", action="store_true")
        if name == "benchmark":
            p.add_argument("--traffic", nargs="+", type=float, default=[1.0])
            p.add_argument("--turnaround", nargs="+", type=int)
            p.add_argument("--methods", nargs="+", choices=["greedy", "ortools"], default=["greedy", "ortools"])
            p.add_argument("--fleet-per-city", type=int)
            p.add_argument("--fleet-tb", type=int)
            p.add_argument("--fleet-hn", type=int)
            p.add_argument("--min-pax", type=int)
            p.add_argument("--trip-limit", type=int)
            p.add_argument("--solver-seconds", type=int)
            p.add_argument("--no-flex", "--no-hn-tb-flex", dest="no_flex", action="store_true")
            p.add_argument("--output", default="results/run")

    p = sub.add_parser("sweep-fleet")
    p.add_argument("--scenarios", nargs="+", default=["daily_140_180"])
    p.add_argument("--seeds", nargs="+", type=int, default=[11, 22, 33, 44, 55])
    p.add_argument("--traffic", type=float, default=1.0)
    p.add_argument("--turnaround", type=int, default=15)
    p.add_argument("--solver-seconds", type=int, default=1)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--output", default="results/fleet_sweep")

    p = sub.add_parser("map")
    p.add_argument("--routes", default="results/run/routes.json")
    p.add_argument("--output", default="results/map.html")
    p.add_argument("--method", default="ortools")
    p.add_argument("--hour", type=int, default=7)
    p.add_argument("--direction", default="TB-HN")
    p.add_argument("--scenario")
    p.add_argument("--seed", type=int)
    p.add_argument("--traffic", type=float)
    p.add_argument("--turnaround", type=int)

    args = ap.parse_args()
    cfg = json.loads(Path("config.json").read_text())
    DATA.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)

    if args.cmd == "extract":
        extract(cfg, args.pbf, args.seed)
        return

    if args.cmd == "sweep-fleet":
        sweep_fleet(cfg, args)
        return

    if args.cmd == "map":
        import folium

        allr = json.loads(Path(args.routes).read_text())
        rr = [
            r
            for r in allr
            if r["method"] == args.method
            and r["slot_sec"] == args.hour * 3600
            and r["direction"] == args.direction
            and (args.scenario is None or r["scenario"] == args.scenario)
            and (args.seed is None or int(r["seed"]) == args.seed)
            and (args.traffic is None or r["traffic"] == args.traffic)
            and (args.turnaround is None or r["turnaround_min"] == args.turnaround)
        ]
        if not rr:
            raise SystemExit("No matching departed route")
        colors = ["blue", "purple", "orange", "darkred", "cadetblue", "darkgreen", "pink", "darkblue"]
        first_pts = rr[0]["points"]
        mp = folium.Map(location=[first_pts[0]["lat"], first_pts[0]["lon"]], zoom_start=9, tiles="OpenStreetMap")
        all_latlons = []
        for idx_r, r in enumerate(rr):
            pts = r["points"]
            xy = [(p["lon"], p["lat"]) for p in pts]
            color = colors[idx_r % len(colors)]
            geom = (
                api("/route/v1/driving/" + coords_string(xy), overview="full", geometries="geojson")["routes"][0]["geometry"]["coordinates"]
                if r["mode"] == "osrm"
                else xy
            )
            folium.PolyLine([(y, x) for x, y in geom], color=color, weight=5, tooltip=f"{r['vehicle_id']} ({r['served']} pax)").add_to(mp)
            for i, p in enumerate(pts):
                all_latlons.append((p["lat"], p["lon"]))
                folium.Marker(
                    [p["lat"], p["lon"]],
                    tooltip=f"{r['vehicle_id']} #{i}: {p['kind']} {p['request_id']} {p['time_sec'] // 3600:02d}:{p['time_sec'] // 60 % 60:02d}",
                    icon=folium.Icon(color={"pickup": "blue", "dropoff": "green", "start": "black", "end": "red"}[p["kind"]]),
                ).add_to(mp)
        mp.fit_bounds(all_latlons)
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        mp.save(args.output)
        print(args.output)
        return

    pool = synthetic_pool(cfg) if args.synthetic else read_csv(DATA / "poi_pool.csv")
    mode = "synthetic" if args.synthetic else "osrm"

    if args.cmd == "benchmark":
        if args.fleet_per_city is not None:
            cfg["fleet_per_city"] = args.fleet_per_city
            cfg["fleet_by_city"] = {"TB": args.fleet_per_city, "HN": args.fleet_per_city}
            cfg.pop("fleet_allocation", None)
        if args.fleet_tb is not None or args.fleet_hn is not None:
            fbc = dict(cfg.get("fleet_by_city", {"TB": cfg["fleet_per_city"], "HN": cfg["fleet_per_city"]}))
            if args.fleet_tb is not None:
                fbc["TB"] = args.fleet_tb
            if args.fleet_hn is not None:
                fbc["HN"] = args.fleet_hn
            cfg["fleet_by_city"] = fbc
            cfg.pop("fleet_allocation", None)
        if args.min_pax is not None:
            cfg["min_passengers_per_trip"] = args.min_pax
        if args.trip_limit is not None:
            cfg["trip_limit_min"] = args.trip_limit
        if args.solver_seconds is not None:
            cfg["solver_seconds"] = args.solver_seconds
        if args.no_flex:
            cfg["flex_rules"] = {}
            cfg["hn_tb_rules"] = {
                "allow_under_min_pax": False,
                "auto_reposition_empty_to_tb": False,
            }

    if args.jitter < 0:
        raise ValueError("jitter must be >=0")
    if cfg["headway_min"] != 60:
        raise ValueError("This version supports hourly slots only")
    fbc = cfg.get("fleet_by_city", {"TB": cfg["fleet_per_city"], "HN": cfg["fleet_per_city"]})
    if fbc["TB"] < 1 or fbc["HN"] < 1 or cfg["trip_limit_min"] < 1:
        raise ValueError("Invalid fleet/trip duration")
    if args.cmd == "benchmark" and (any(t <= 0 for t in args.traffic) or any(x < 0 for x in (args.turnaround or []))):
        raise ValueError("Traffic must be positive and turnaround nonnegative")

    days = [make_requests(pool, cfg, s, seed, args.jitter) for s in args.scenarios for seed in args.seeds]
    allreq = [r for day in days for r in day]
    if args.cmd == "generate":
        write_csv(DATA / f"requests_{mode}.csv", allreq)
        write_csv(DATA / f"stops_{mode}.csv", stops_csv(allreq))
        print(len(allreq), "requests")
        return

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "requests.csv", allreq)
    write_csv(out / "stops.csv", stops_csv(allreq))
    write_csv(out / "pool.csv", pool)
    (out / "config_used.json").write_text(json.dumps(cfg, indent=2))

    summaries = []
    trips = []
    passengers = []
    routes = []
    for day in days:
        for traffic in args.traffic:
            for turn in args.turnaround if args.turnaround is not None else [cfg["turnaround_min"]]:
                for method in args.methods:
                    t, p, r, fl = run_day(cfg, day, pool, method, mode, traffic, turn)
                    sm = summarize(t, p, cfg, fl)
                    summaries.append(sm)
                    trips += t
                    passengers += p
                    routes += r
                    print(
                        {
                            k: sm[k]
                            for k in (
                                "scenario",
                                "seed",
                                "method",
                                "traffic",
                                "turnaround_min",
                                "demand",
                                "served",
                                "passenger_trips",
                                "under4_hn_tb_trips",
                                "empty_reposition_trips",
                                "rejected_no_vehicle",
                                "distance_km",
                            )
                        },
                        flush=True,
                    )

    write_csv(out / "summary.csv", summaries)
    grouped = collections.defaultdict(dict)
    for sm in summaries:
        grouped[tuple(sm[k] for k in ("scenario", "seed", "traffic", "turnaround_min"))][sm["method"]] = sm

    paired = []
    for key, methods in grouped.items():
        if "greedy" not in methods or "ortools" not in methods:
            continue
        a, b = methods["greedy"], methods["ortools"]
        pair = dict(zip(("scenario", "seed", "traffic", "turnaround_min"), key))
        for k in (
            "served",
            "served_pct",
            "departed_trips",
            "passenger_trips",
            "under4_hn_tb_trips",
            "empty_reposition_trips",
            "rejected_no_vehicle",
            "avg_pax_per_trip",
            "total_pickup_km",
            "avg_pickup_km",
            "pickup_km_per_pax",
            "avg_dropoff_km",
            "distance_km",
            "cost_per_passenger_vnd",
            "avg_detour_min",
            "p90_detour_min",
            "avg_trip_duration_min",
            "solver_total_ms",
        ):
            pair[k + "_as_is"] = a[k]
            pair[k + "_to_be"] = b[k]
            pair[k + "_delta"] = b[k] - a[k] if a[k] is not None and b[k] is not None else None
        paired.append(pair)
    if paired:
        write_csv(out / "paired_comparison.csv", paired)
    write_csv(out / "trips.csv", trips)
    write_csv(out / "passengers.csv", passengers)
    (out / "routes.json").write_text(json.dumps(routes, ensure_ascii=False))
    print(out)


if __name__ == "__main__":
    main()
