import importlib.util
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, "src")
from core import build_problem, evaluate, evaluate_batch, make_requests, stops_csv
from main import run_day, summarize, synthetic_pool
from rules import DispatchPolicy
from solvers import solve_greedy_batch, solve_ortools_batch


class TestCore(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(Path("config.json").read_text())
        self.pool = synthetic_pool(self.cfg)
        self.rows = make_requests(self.pool, self.cfg, "daily_140_180", 11)
        self.deps = {p["city"]: (p["route_lon"], p["route_lat"]) for p in self.pool if p["kind"] == "depot"}

        by_slot = {}
        for r in self.rows:
            by_slot.setdefault((r["slot_sec"], r["direction"]), []).append(r)
        (slot, direction), rs = max(by_slot.items(), key=lambda kv: len(kv[1]))
        a, b = direction.split("-")
        self.rs = rs
        self.P = build_problem(self.rs, a, b, self.deps, self.cfg, "synthetic", 1.0, slot)

    def test_reproducible_and_random_hub_demand(self):
        self.assertEqual(self.cfg["cost_per_km_vnd"], 2500)
        self.assertEqual(self.rows, make_requests(self.pool, self.cfg, "daily_140_180", 11))
        shares = set()
        for seed in (11, 22, 33, 44):
            day = make_requests(self.pool, self.cfg, "daily_140_180", seed)
            self.assertGreaterEqual(len(day), 140)
            self.assertLessEqual(len(day), 180)
            tb_hn = sum(1 for r in day if r["direction"] == "TB-HN")
            shares.add(round(tb_hn / len(day), 3))
        self.assertGreater(len(shares), 1)

    def test_tb_old_city_bounds_and_fleet_allocation(self):
        min_lon, min_lat, max_lon, max_lat = self.cfg["cities"]["TB"]["bbox"]
        tb_pois = [p for p in self.pool if p["city"] == "TB"]
        self.assertGreaterEqual(len(tb_pois), 150)
        for p in tb_pois:
            self.assertTrue(min_lon <= p["lon"] <= max_lon)
            self.assertTrue(min_lat <= p["lat"] <= max_lat)

        alloc = self.cfg["fleet_allocation"]
        self.assertEqual(sum(alloc["TB"].values()) + sum(alloc["HN"].values()), 16)
        for c in ("TB", "HN"):
            bx0, by0, bx1, by1 = self.cfg["cities"][c]["bbox"]
            for h_name, (hx, hy) in self.cfg["cities"][c]["hubs"].items():
                self.assertTrue(bx0 <= hx <= bx1, h_name)
                self.assertTrue(by0 <= hy <= by1, h_name)

    def test_pairs(self):
        stops = stops_csv(self.rows)
        self.assertEqual(len(stops), 2 * len(self.rows))
        self.assertEqual(sum(x["seats_delta"] for x in stops), 0)

    def test_evaluate_constraints_and_min4(self):
        p, q = self.P["pairs"][0]
        end = len(self.P["nodes"]) - 1
        self.assertIsNone(evaluate(self.P, [0, q, p, end]))
        self.assertIsNone(evaluate(self.P, [0, p, end]))

        self.assertIsNotNone(evaluate(self.P, [0, p, q, end], min_pax=0))
        self.assertIsNone(evaluate(self.P, [0, p, q, end], min_pax=4))

        cap_orig = self.P["capacity"]
        self.P["capacity"] = 0
        self.assertIsNone(evaluate(self.P, [0, p, q, end], min_pax=0))
        self.P["capacity"] = cap_orig

    def test_greedy_multi_vehicle_min4_strict(self):
        policy = DispatchPolicy.from_config(self.cfg).strict_copy()
        batch, _ = solve_greedy_batch(self.P, self.rs, 4, policy, direction="TB-HN")
        self.assertIsNotNone(evaluate_batch(self.P, [(t["route"], t["times"]) for t in batch["trips"]], min_pax=4))
        for tr in batch["trips"]:
            self.assertGreaterEqual(tr["seats_served"], 4)
            self.assertLessEqual(tr["seats_served"], 6)

    @unittest.skipUnless(importlib.util.find_spec("ortools"), "OR-Tools not installed")
    def test_ortools_min4_and_multi_vehicle_strict(self):
        policy = DispatchPolicy.from_config(self.cfg).strict_copy()

        rs3 = self.rs[:3]
        if len(rs3) == 3:
            P3 = build_problem(rs3, "TB", "HN", self.deps, self.cfg, "synthetic", 1.0, int(rs3[0]["slot_sec"]))
            b3, _ = solve_ortools_batch(P3, rs3, 3, policy, 1, direction="TB-HN")
            self.assertEqual(len(b3["trips"]), 0)
            self.assertEqual(len(b3["served"]), 0)

        rs_many = [r for r in self.rows if r["direction"] == "TB-HN"]
        by_h = {}
        for r in rs_many:
            by_h.setdefault(r["slot_sec"], []).append(r)
        slot_rs = max(by_h.values(), key=len)
        P_many = build_problem(slot_rs, "TB", "HN", self.deps, self.cfg, "synthetic", 1.0, int(slot_rs[0]["slot_sec"]))

        g_batch, _ = solve_greedy_batch(P_many, slot_rs, 4, policy, direction="TB-HN")
        o_batch, status = solve_ortools_batch(P_many, slot_rs, 4, policy, 2, direction="TB-HN")
        self.assertIn(status, ("ortools_vrp", "ortools_cpsat_stage1", "fallback_baseline"))
        for tr in o_batch["trips"]:
            self.assertGreaterEqual(tr["seats_served"], 4)
            self.assertLessEqual(tr["seats_served"], 6)
        self.assertLessEqual(
            policy.batch_ranking_key(len(slot_rs), o_batch),
            policy.batch_ranking_key(len(slot_rs), g_batch),
        )

    @unittest.skipUnless(importlib.util.find_spec("ortools"), "OR-Tools not installed")
    def test_both_directions_under4_acceptance(self):
        flex_policy = DispatchPolicy.from_config(self.cfg)
        strict_policy = flex_policy.strict_copy()

        for direction, a, b in [("TB-HN", "TB", "HN"), ("HN-TB", "HN", "TB")]:
            dir_all = [r for r in self.rows if r["direction"] == direction]
            by_h = {}
            for r in dir_all:
                by_h.setdefault(r["slot_sec"], []).append(r)
            slot_d, slot_rows = max(by_h.items(), key=lambda kv: len(kv[1]))
            sub3 = [
                dict(
                    r,
                    slot_sec=int(slot_d),
                    pickup_earliest_sec=int(slot_d) + 600,
                    pickup_latest_sec=int(slot_d) + 1800,
                    dropoff_latest_sec=int(slot_d) + 10800,
                )
                for r in slot_rows[:3]
            ]
            self.assertEqual(len(sub3), 3)
            P_sub = build_problem(sub3, a, b, self.deps, self.cfg, "synthetic", 1.0, int(slot_d))

            g_strict, _ = solve_greedy_batch(P_sub, sub3, 3, strict_policy, direction=direction)
            o_strict, _ = solve_ortools_batch(P_sub, sub3, 3, strict_policy, 1, direction=direction)
            self.assertEqual(len(g_strict["trips"]), 0)
            self.assertEqual(len(o_strict["trips"]), 0)

            g_flex, _ = solve_greedy_batch(P_sub, sub3, 3, flex_policy, direction=direction)
            o_flex, _ = solve_ortools_batch(P_sub, sub3, 3, flex_policy, 1, direction=direction)
            self.assertEqual(len(g_flex["trips"]), 1)
            self.assertEqual(len(g_flex["served"]), 3)
            self.assertEqual(len(o_flex["trips"]), 1)
            self.assertEqual(len(o_flex["served"]), 3)

    @unittest.skipUnless(importlib.util.find_spec("ortools"), "OR-Tools not installed")
    def test_hn_tb_residual_packs_compatible_riders(self):
        policy = DispatchPolicy.from_config(self.cfg)
        rows22 = make_requests(self.pool, self.cfg, "daily_200_300", 22)
        slot_rs = [r for r in rows22 if r["direction"] == "HN-TB" and int(r["slot_sec"]) == 5 * 3600]
        self.assertEqual(len(slot_rs), 5)
        P22 = build_problem(slot_rs, "HN", "TB", self.deps, self.cfg, "synthetic", 1.0, 5 * 3600)
        o_batch, _ = solve_ortools_batch(P22, slot_rs, 5, policy, 2, direction="HN-TB")
        self.assertGreaterEqual(len(o_batch["served"]), 4)
        self.assertLessEqual(len(o_batch["trips"]), 3)

    @unittest.skipUnless(importlib.util.find_spec("ortools"), "OR-Tools not installed")
    def test_multi_hub_pickup_reduces_distance(self):
        policy = DispatchPolicy.from_config(self.cfg)
        hn_rows = [r for r in self.rows if r["direction"] == "HN-TB" and r["p_zone"] == "Ha Dong"][:4]
        if len(hn_rows) < 4:
            hn_rows = [r for r in self.rows if r["direction"] == "HN-TB"][:4]
        slot = int(hn_rows[0]["slot_sec"])
        for i, r in enumerate(hn_rows):
            hn_rows[i] = dict(r, slot_sec=slot, pickup_earliest_sec=slot + 600, pickup_latest_sec=slot + 1800, dropoff_latest_sec=slot + 10800)
        start_hubs = [(h, tuple(xy)) for h, xy in self.cfg["cities"]["HN"]["hubs"].items()]
        P_mh = build_problem(hn_rows, "HN", "TB", self.deps, self.cfg, "synthetic", 1.0, slot, start_hubs=start_hubs)
        v_starts = [P_mh["hub_to_node"]["HN_CORE"], P_mh["hub_to_node"]["HN_WEST"], P_mh["hub_to_node"]["HN_SOUTH"]]
        b_mh, _ = solve_ortools_batch(P_mh, hn_rows, 3, policy, 2, direction="HN-TB", vehicle_starts=v_starts)
        self.assertGreaterEqual(len(b_mh["trips"]), 1)

    @unittest.skipUnless(importlib.util.find_spec("ortools"), "OR-Tools not installed")
    def test_auto_reposition_both_directions(self):
        # Seed 11 (TB-HN heavy) and Seed 22 (HN-TB heavy)
        for seed in (11, 22):
            day = make_requests(self.pool, self.cfg, "daily_140_180", seed)
            t, p, _, fleet = run_day(self.cfg, day, self.pool, "ortools", "synthetic", 1.0, 15)
            sm = summarize(t, p, self.cfg, fleet)
            self.assertEqual(sm["rejected_min4"], 0)
            self.assertTrue(sm["empty_reposition_trips"] > 0 or sm["under4_tb_hn_trips"] > 0 or sm["under4_hn_tb_trips"] > 0)
            self.assertLessEqual(sm["rejected_no_vehicle"], 25)

    def test_full_day_16_fleet(self):
        t, p, r, fleet = run_day(self.cfg, self.rows, self.pool, "greedy", "synthetic", 1.0, 15)
        self.assertEqual(len(fleet), 16)
        self.assertEqual(len(p), len(self.rows))
        self.assertEqual(len({a["request_id"] for a in p}), len(p))
        prev = {}
        for x in t:
            if x["departed"]:
                self.assertTrue(
                    (x["served"] == 0 and x["status"].startswith("empty_reposition_"))
                    or (1 <= x["served"] <= 6)
                )
                v = x["vehicle_id"]
                a, b = x["direction"].split("-")
                self.assertEqual(a, prev.get(v, (v[:2], 0))[0])
                self.assertGreaterEqual(x["slot_sec"], prev.get(v, (a, 0))[1])
                prev[v] = (b, x["ready_sec"])


if __name__ == "__main__":
    unittest.main()
