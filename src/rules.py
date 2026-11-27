import collections
import math
from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class ObjectiveWeights:
    """Hierarchical objective weights encoding pickup-first and route convenience."""

    unserved_penalty: int = 50_000_000
    pickup_distance_weight: int = 50
    dropoff_distance_weight: int = 1
    time_span_weight: int = 5
    vehicle_fixed_cost: int = 0

    @classmethod
    def from_config(cls, cfg: dict) -> "ObjectiveWeights":
        raw = cfg.get("objective_weights", {})
        return cls(
            unserved_penalty=int(raw.get("unserved_penalty", 50_000_000)),
            pickup_distance_weight=int(raw.get("pickup_distance_weight", 50)),
            dropoff_distance_weight=int(raw.get("dropoff_distance_weight", 1)),
            time_span_weight=int(raw.get("time_span_weight", 5)),
            vehicle_fixed_cost=int(raw.get("vehicle_fixed_cost", 0)),
        )


def _default_flex_rules() -> dict[str, dict]:
    return {
        "TB-HN": {
            "allow_under_min_pax": True,
            "under_min_pax_vehicle_fixed_cost": 2_000_000,
            "auto_reposition_empty": True,
            "reposition_target_dest_fleet": 8,
            "min_origin_reserve": 1,
        },
        "HN-TB": {
            "allow_under_min_pax": True,
            "under_min_pax_vehicle_fixed_cost": 2_000_000,
            "auto_reposition_empty": True,
            "reposition_target_dest_fleet": 8,
            "min_origin_reserve": 1,
        },
    }


@dataclass
class DispatchPolicy:
    """Extensible dispatch rules and edge-case hooks for TB-HN carpooling."""

    min_passengers_per_trip: int = 4
    capacity: int = 6
    weights: ObjectiveWeights = field(default_factory=ObjectiveWeights)
    flex_rules: dict = field(default_factory=_default_flex_rules)
    max_slot_deferrals: int = 2

    @classmethod
    def from_config(cls, cfg: dict) -> "DispatchPolicy":
        if "flex_rules" in cfg:
            flex = {d: dict(v) for d, v in cfg["flex_rules"].items()}
        elif "hn_tb_rules" in cfg:
            hn_tb = cfg["hn_tb_rules"]
            default_tb = int(cfg.get("fleet_by_city", {}).get("TB", cfg.get("fleet_per_city", 8)))
            flex = {
                "HN-TB": {
                    "allow_under_min_pax": bool(hn_tb.get("allow_under_min_pax", True)),
                    "under_min_pax_vehicle_fixed_cost": int(hn_tb.get("under_min_pax_vehicle_fixed_cost", 2_000_000)),
                    "auto_reposition_empty": bool(hn_tb.get("auto_reposition_empty_to_tb", True)),
                    "reposition_target_dest_fleet": int(hn_tb.get("reposition_target_tb_fleet", default_tb)),
                    "min_origin_reserve": 1,
                }
            }
        else:
            flex = _default_flex_rules()

        return cls(
            min_passengers_per_trip=int(cfg.get("min_passengers_per_trip", 4)),
            capacity=int(cfg.get("capacity", 6)),
            weights=ObjectiveWeights.from_config(cfg),
            flex_rules=flex,
            max_slot_deferrals=int(cfg.get("max_slot_deferrals", 2)),
        )

    def strict_copy(self) -> "DispatchPolicy":
        """Return a strict policy copy with directional flex rules disabled."""
        return DispatchPolicy(
            min_passengers_per_trip=self.min_passengers_per_trip,
            capacity=self.capacity,
            weights=self.weights,
            flex_rules={},
            max_slot_deferrals=0,
        )

    def effective_min_pax(self, direction: str) -> int:
        if self.allows_under_min_pax(direction):
            return 1
        return self.min_passengers_per_trip

    def allows_under_min_pax(self, direction: str) -> bool:
        return bool(self.flex_rules.get(direction, {}).get("allow_under_min_pax", False))

    def residual_policy(self, direction: str = "HN-TB") -> "DispatchPolicy":
        """Policy for leftover (<4 pax) pass, penalizing extra vehicles so riders share one car."""
        fixed_cost = int(self.flex_rules.get(direction, {}).get("under_min_pax_vehicle_fixed_cost", 2_000_000))
        return DispatchPolicy(
            min_passengers_per_trip=1,
            capacity=self.capacity,
            weights=replace(self.weights, vehicle_fixed_cost=fixed_cost),
            flex_rules={},
            max_slot_deferrals=self.max_slot_deferrals,
        )

    def select_available_vehicles(self, fleet: list[dict], origin_city: str, slot_sec: int, max_start_delay_sec: int = 0) -> list[dict]:
        """Select vehicles idle at origin_city ready within slot_sec + max_start_delay_sec."""
        avail = [v for v in fleet if v["city"] == origin_city and v["ready"] <= slot_sec + max_start_delay_sec]
        if not avail:
            return []
        buckets = collections.defaultdict(collections.deque)
        for v in sorted(avail, key=lambda x: (x.get("trips", 0), x["ready"], x["id"])):
            buckets[v.get("hub", origin_city)].append(v)
        hub_order = sorted(buckets, key=lambda h: (buckets[h][0].get("trips", 0), buckets[h][0]["ready"], h))
        ordered = []
        while any(buckets.values()):
            for h in hub_order:
                if buckets[h]:
                    ordered.append(buckets[h].popleft())
        return ordered

    def choose_next_hub(self, fleet: list[dict], dest_city: str, last_dropoff_xy: tuple, hubs_dict: dict) -> str:
        """Re-anchor arriving vehicle to the hub in dest_city with fewest active cars (ties by proximity)."""
        if not hubs_dict:
            return dest_city
        counts = {h: sum(1 for v in fleet if v["city"] == dest_city and v.get("hub") == h) for h in hubs_dict}
        lx, ly = last_dropoff_xy

        def dist_km(hxy):
            hx, hy = hxy
            return math.hypot((lx - hx) * 111.0 * math.cos(math.radians((ly + hy) / 2.0)), (ly - hy) * 111.0)

        return min(hubs_dict, key=lambda h: (counts[h], dist_km(hubs_dict[h]), h))

    def is_valid_trip_load(self, seat_count: int) -> bool:
        """Enforce empty (parked) or [min_passengers_per_trip, capacity]."""
        return seat_count == 0 or (self.min_passengers_per_trip <= seat_count <= self.capacity)

    def trip_objective(self, trip_eval: dict) -> int:
        """Compute scalar pickup + convenience cost for a single evaluated trip."""
        if not trip_eval or not trip_eval.get("served"):
            return 0
        w = self.weights
        tail_m = trip_eval["linehaul_distance_m"] + trip_eval["dropoff_distance_m"]
        return (
            w.pickup_distance_weight * trip_eval["pickup_distance_m"]
            + w.dropoff_distance_weight * tail_m
            + w.time_span_weight * trip_eval["duration_sec"]
            + w.vehicle_fixed_cost
        )

    def batch_ranking_key(self, total_requests: int, batch_eval: dict) -> tuple:
        """Lexicographic ranking: max served -> (min vehicles when fixed cost > 0) -> min pickup -> convenience."""
        served = len(batch_eval.get("served", []))
        trips = batch_eval.get("trips", [])
        pickup_m = batch_eval.get("pickup_distance_m", 0)
        convenience = sum(self.trip_objective(tr) for tr in trips)
        if self.weights.vehicle_fixed_cost > 0:
            return (-served, len(trips), pickup_m, convenience, total_requests - served)
        return (-served, pickup_m, convenience, len(trips), total_requests - served)

    def empty_reposition_count(
        self,
        fleet: list[dict],
        slot_sec: int,
        direction: str,
        empty_duration_sec: int,
        turnaround_min: int,
        last_hour: int,
    ) -> int:
        """Reposition surplus idle origin cars to dest city while keeping min_origin_reserve at origin."""
        rule = self.flex_rules.get(direction, {})
        if not rule.get("auto_reposition_empty", False):
            return 0
        if slot_sec + empty_duration_sec + turnaround_min * 60 > last_hour * 3600:
            return 0
        origin_city, dest_city = direction.split("-")
        rem_origin = self.select_available_vehicles(fleet, origin_city, slot_sec)
        min_reserve = int(rule.get("min_origin_reserve", 1))
        movable = max(0, len(rem_origin) - min_reserve)
        dest_total = sum(1 for v in fleet if v["city"] == dest_city)
        target_dest = int(rule.get("reposition_target_dest_fleet", 8))
        return min(movable, max(0, target_dest - dest_total))

    def on_unassigned_requests(
        self,
        unassigned_rows: list[dict],
        slot_sec: int,
        direction: str,
        last_hour: int | None = None,
    ) -> list[dict]:
        """Defer overflow/infeasible requests up to max_slot_deferrals slots ahead if within operating hours."""
        if self.max_slot_deferrals <= 0:
            return []
        if last_hour is not None and slot_sec + 3600 > (last_hour + self.max_slot_deferrals) * 3600:
            return []
        deferred = []
        for r in unassigned_rows:
            cnt = int(r.get("deferred_count", 0))
            if cnt >= self.max_slot_deferrals:
                continue
            nr = dict(r)
            nr["original_slot_sec"] = int(r.get("original_slot_sec", r["slot_sec"]))
            nr["slot_sec"] = int(r["slot_sec"]) + 3600
            nr["pickup_earliest_sec"] = int(r["pickup_earliest_sec"]) + 3600
            nr["pickup_latest_sec"] = int(r["pickup_latest_sec"]) + 3600
            nr["dropoff_latest_sec"] = int(r["dropoff_latest_sec"]) + 3600
            nr["deferred_count"] = cnt + 1
            deferred.append(nr)
        return deferred

    def allow_empty_reposition(self, fleet: list[dict], slot_sec: int, direction: str) -> bool:
        """Extension hook for conditional empty vehicle repositioning."""
        return bool(self.flex_rules.get(direction, {}).get("auto_reposition_empty", False))
