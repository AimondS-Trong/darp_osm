from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CODE_DIR = PROJECT_ROOT / "code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from as_is_solver import select_orders_fcfs, solve_trip_asis
from config import COST_PER_KM, COST_PER_MIN, DEPOT_HN, DEPOT_TB, MAX_SEATS, SLOT_HOURS, TOLL_PER_TRIP
from metrics import aggregate_day_metrics, build_table_7_1, evaluate_trip_metrics
from osrm_client import OSRMClient
from simulate_day import simulate_single_day
from to_be_ortools_solver import solve_trip_ortools
from validator import ValidationError, assert_valid_trip, validate_trip


def _make_order(
    req_id: str,
    seats: int,
    direct_time_min: float,
    slot_hour: int = 6,
    booking_time_min: int = 200,
    direction: str = "TB_TO_HN",
    p_lat: float = 20.45,
    p_lon: float = 106.34,
    d_lat: float = 21.02,
    d_lon: float = 105.84,
) -> dict:
    p_city = "TB" if direction == "TB_TO_HN" else "HN"
    d_city = "HN" if direction == "TB_TO_HN" else "TB"
    return {
        "request_id": req_id,
        "direction": direction,
        "slot_hour": slot_hour,
        "booking_time_min": booking_time_min,
        "seats": seats,
        "direct_km": 100.0,
        "direct_time_min": direct_time_min,
        "pickup": {"point_id": f"{req_id}_P", "lat": p_lat, "lon": p_lon, "city": p_city, "area": p_city},
        "dropoff": {"point_id": f"{req_id}_D", "lat": d_lat, "lon": d_lon, "city": d_city, "area": d_city},
    }


class MockOSRMClient:
    """Deterministic Euclidean/corridor-scaled OSRM mock for unit tests."""

    base_url = "http://mock-osrm:5000"

    def get_table(self, coords) -> tuple[np.ndarray, np.ndarray]:
        pts = [
            (float(c["lat"]), float(c["lon"])) if isinstance(c, dict) else (float(c[0]), float(c[1]))
            for c in coords
        ]
        n = len(pts)
        dist_km = np.zeros((n, n), dtype=float)
        time_min = np.zeros((n, n), dtype=float)
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                lat1, lon1 = pts[i]
                lat2, lon2 = pts[j]
                km = 1.20 * math.hypot((lat2 - lat1) * 111.0, (lon2 - lon1) * 104.0)
                km = max(0.5, km)
                same_city = (lat1 < 20.7 and lat2 < 20.7) or (lat1 >= 20.7 and lat2 >= 20.7)
                speed_kmh = 42.0 if same_city else 80.0
                dist_km[i, j] = km
                time_min[i, j] = (km / speed_kmh) * 60.0
        return dist_km, time_min


def test_metrics_toy_example_exact():
    """Criterion 1: Hand-verified toy example for evaluate_trip_metrics & seat-weighted day KPIs."""
    o0 = _make_order("R0", seats=1, direct_time_min=90.0)
    o1 = _make_order("R1", seats=3, direct_time_min=95.0)
    rej = _make_order("R_REJ", seats=2, direct_time_min=95.0)

    # Nodes: 0=start, 1=P0, 2=P1, 3=D0, 4=D1
    dist_km = np.zeros((5, 5), dtype=float)
    time_min = np.zeros((5, 5), dtype=float)
    edges = [
        (0, 1, 5.0, 10.0),    # deadhead
        (1, 2, 4.0, 8.0),     # onboard = 1
        (2, 4, 100.0, 95.0),  # onboard = 4 (TB -> HN, no peak mult)
        (4, 3, 6.0, 10.0),    # onboard = 1 (HN -> HN at 08:02 -> 1.20x => 12.0 min)
    ]
    for u, v, km, t in edges:
        dist_km[u, v] = km
        time_min[u, v] = t

    stop_seq = [("PICKUP", 0), ("PICKUP", 1), ("DROPOFF", 1), ("DROPOFF", 0)]
    res = evaluate_trip_metrics(
        algorithm="S2",
        direction="TB_TO_HN",
        slot_hour=6,
        start_loc=DEPOT_TB,
        start_time_min=360.0,
        cascade_delay_min=0.0,
        accepted_orders=[o0, o1],
        rejected_orders=[rej],
        stop_sequence=stop_seq,
        dist_km_mat=dist_km,
        time_min_mat=time_min,
    )

    assert res["total_km"] == pytest.approx(115.0)
    assert res["deadhead_km"] == pytest.approx(5.0)
    assert res["loaded_km"] == pytest.approx(110.0)
    assert res["seat_km"] == pytest.approx(410.0)
    assert res["seat_km_load_factor_pct"] == pytest.approx(100.0 * 410.0 / (MAX_SEATS * 115.0))
    assert res["duration_min"] == pytest.approx(137.0)
    assert res["cycle_with_prep_min"] == pytest.approx(157.0)
    assert res["on_time_3h"] == 1
    assert res["operating_cost_vnd"] == pytest.approx(
        COST_PER_KM * 115.0 + COST_PER_MIN * 137.0 + TOLL_PER_TRIP
    )

    p0, p1 = res["passenger_results"]
    assert p0["estimated_pickup_min"] == pytest.approx(370.0)
    assert p0["estimated_dropoff_min"] == pytest.approx(494.0)
    assert p0["ride_time_min"] == pytest.approx(124.0)
    assert p0["excess_ride_min"] == pytest.approx(34.0)

    assert p1["estimated_pickup_min"] == pytest.approx(381.0)
    assert p1["estimated_dropoff_min"] == pytest.approx(479.0)
    assert p1["ride_time_min"] == pytest.approx(98.0)
    assert p1["excess_ride_min"] == pytest.approx(3.0)

    day_kpi = aggregate_day_metrics([res], scenario="S2", load_profile="LOW", seed=2026)
    # Seat-weighted excess array = [34.0, 3.0, 3.0, 3.0]
    expected_avg = (34.0 + 3.0 * 3.0) / 4.0
    expected_p95 = float(np.percentile([34.0, 3.0, 3.0, 3.0], 95))
    assert day_kpi["served_pax"] == 4
    assert day_kpi["rejected_pax"] == 2
    assert day_kpi["demand_fulfillment_pct"] == pytest.approx(100.0 * 4 / 6)
    assert day_kpi["avg_excess_ride_min"] == pytest.approx(expected_avg)
    assert day_kpi["p95_excess_ride_min"] == pytest.approx(expected_p95)
    assert day_kpi["max_excess_ride_min"] == pytest.approx(34.0)

    # Empty parked trip incurs zero toll and zero operating cost
    parked = evaluate_trip_metrics(
        "S2", "HN_TO_TB", 19, DEPOT_HN, 1140.0, 0.0, [], [], [],
        np.zeros((1, 1)), np.zeros((1, 1)), 0.0, 0.0,
    )
    assert parked["operating_cost_vnd"] == pytest.approx(0.0)


def test_validator_catches_hard_violations():
    """Criterion 2: validator catches capacity > 6, reversed dropoff-before-pickup, and early start."""
    o0 = _make_order("R0", seats=4, direct_time_min=80.0)
    o1 = _make_order("R1", seats=3, direct_time_min=80.0)
    dist_km = np.full((5, 5), 10.0)
    np.fill_diagonal(dist_km, 0.0)
    time_min = np.full((5, 5), 15.0)
    np.fill_diagonal(time_min, 0.0)

    # Violation A: onboard reaches 4 + 3 = 7 > 6
    res_cap = evaluate_trip_metrics(
        "S0", "TB_TO_HN", 6, DEPOT_TB, 360.0, 0.0,
        [o0, o1], [],
        [("PICKUP", 0), ("PICKUP", 1), ("DROPOFF", 0), ("DROPOFF", 1)],
        dist_km, time_min,
    )
    ok_cap, errs_cap = validate_trip([o0, o1], res_cap, prev_ready_min=350.0)
    assert not ok_cap
    assert any("Capacity violation" in e for e in errs_cap)

    # Violation B: DROPOFF before PICKUP
    o_a = _make_order("RA", seats=2, direct_time_min=20.0)
    res_order = {
        "slot_hour": 6,
        "start_time_min": 360.0,
        "total_km": 20.0,
        "deadhead_km": 5.0,
        "stop_sequence": [("DROPOFF", 0), ("PICKUP", 0)],
        "passenger_results": [],
    }
    ok_ord, errs_ord = validate_trip([o_a], res_order, prev_ready_min=350.0)
    assert not ok_ord
    assert any("DROPOFF before PICKUP" in e for e in errs_ord)

    # Violation C: start_time_min < prev_ready_min
    res_valid = evaluate_trip_metrics(
        "S0", "TB_TO_HN", 6, DEPOT_TB, 360.0, 0.0,
        [o_a], [], [("PICKUP", 0), ("DROPOFF", 0)],
        np.array([[0, 5, 80], [5, 0, 75], [80, 75, 0]], dtype=float),
        np.array([[0, 5, 80], [5, 0, 75], [80, 75, 0]], dtype=float),
    )
    with pytest.raises(ValidationError):
        assert_valid_trip([o_a], res_valid, prev_ready_min=370.0)


def test_fcfs_and_consistent_s0_s1_s2_day():
    """Criterion 3: FCFS consistency and S1/S2 improvement over S0 on same day."""
    # Check FCFS cutoff and skip-to-fit behavior
    orders = [
        _make_order("LATE", seats=1, direct_time_min=80.0, slot_hour=6, booking_time_min=305),  # > 300 cutoff
        _make_order("O1", seats=3, direct_time_min=80.0, slot_hour=6, booking_time_min=100),
        _make_order("O2", seats=2, direct_time_min=80.0, slot_hour=6, booking_time_min=120),
        _make_order("O3", seats=2, direct_time_min=80.0, slot_hour=6, booking_time_min=130),  # skipped (5+2>6)
        _make_order("O4", seats=1, direct_time_min=80.0, slot_hour=6, booking_time_min=140),  # fits (5+1=6)
    ]
    acc, rej = select_orders_fcfs(orders, max_seats=6, slot_hour=6)
    assert [o["request_id"] for o in acc] == ["O1", "O2", "O4"]
    assert [o["request_id"] for o in rej] == ["O3"]

    # Build a realistic 1-day synthetic dataset with spread pickups/dropoffs where NN detours heavily
    mock_osrm = MockOSRMClient()
    rng = np.random.default_rng(123)
    day_orders = []
    seq = 0
    for h in SLOT_HOURS:
        for direction in ("TB_TO_HN", "HN_TO_TB"):
            n_ord = 4 if (7 <= h <= 17) else 2
            for _ in range(n_ord):
                seq += 1
                seats = int(rng.choice([1, 2], p=[0.7, 0.3]))
                if direction == "TB_TO_HN":
                    p_lat, p_lon = float(rng.uniform(20.41, 20.49)), float(rng.uniform(106.30, 106.38))
                    d_lat, d_lon = float(rng.uniform(20.92, 21.09)), float(rng.uniform(105.72, 105.92))
                else:
                    p_lat, p_lon = float(rng.uniform(20.92, 21.09)), float(rng.uniform(105.72, 105.92))
                    d_lat, d_lon = float(rng.uniform(20.41, 20.49)), float(rng.uniform(106.30, 106.38))
                _, t_mat = mock_osrm.get_table([(p_lat, p_lon), (d_lat, d_lon)])
                day_orders.append(
                    _make_order(
                        f"M_{h}_{direction[:2]}_{seq:03d}",
                        seats=seats,
                        direct_time_min=float(t_mat[0, 1]),
                        slot_hour=h,
                        booking_time_min=max(0, h * 60 - 120),
                        direction=direction,
                        p_lat=p_lat,
                        p_lon=p_lon,
                        d_lat=d_lat,
                        d_lon=d_lon,
                    )
                )

    day_data = {"load_profile": "MEDIUM", "seed": 123, "orders": day_orders}
    s0, _ = simulate_single_day(day_data, "S0", osrm=mock_osrm)
    s1, _ = simulate_single_day(day_data, "S1", osrm=mock_osrm, time_limit_ms=250)
    s2, _ = simulate_single_day(day_data, "S2", osrm=mock_osrm, time_limit_ms=250)

    assert s0["served_pax"] == s1["served_pax"] == s2["served_pax"]
    assert s0["demand_fulfillment_pct"] == pytest.approx(s1["demand_fulfillment_pct"])
    assert s0["demand_fulfillment_pct"] == pytest.approx(s2["demand_fulfillment_pct"])
    assert s1["total_km_day"] <= s0["total_km_day"]
    assert s2["total_km_day"] <= s0["total_km_day"] * 1.02
    assert s2["p95_excess_ride_min"] <= s0["p95_excess_ride_min"]
    assert s2["p95_excess_ride_min"] <= s1["p95_excess_ride_min"] + 1e-6


def test_table_7_1_formatting():
    """Verify build_table_7_1 produces all 11 KPIs and exact formatted columns."""
    import pandas as pd

    rows = []
    for scen, mult in [("S0", 1.15), ("S1", 0.95), ("S2", 1.00)]:
        for seed in (2026, 2027):
            rows.append(
                {
                    "scenario": scen,
                    "load_profile": "MEDIUM",
                    "seed": seed,
                    "total_km_day": 3000.0 * mult,
                    "cost_per_pax_vnd": 350000.0 * mult,
                    "deadhead_ratio_pct": 12.0 * mult,
                    "seat_km_load_factor_pct": 55.0 / mult,
                    "avg_excess_ride_min": 18.0 * mult,
                    "avg_detour_factor": 1.2 * mult,
                    "p95_excess_ride_min": 35.0 * mult,
                    "max_excess_ride_min": 45.0 * mult,
                    "on_time_3h_pct": 85.0 / mult,
                    "avg_cascade_delay_min": 3.0 * mult,
                    "demand_fulfillment_pct": 90.0,
                }
            )
    tbl = build_table_7_1(pd.DataFrame(rows))
    assert len(tbl) == 11
    assert list(tbl.columns) == [
        "Chỉ số KPI",
        "Đơn vị",
        "S0 – AS-IS",
        "S1 – DARP ưu tiên chi phí",
        "S2 – DARP cân bằng chất lượng",
        "Mức thay đổi S2 so với S0",
    ]


def test_live_osrm_integration_if_running():
    """Criterion 4: When OSRM backend is reachable, verify /nearest, /table, and trip solvers."""
    client = OSRMClient(base_url=os.getenv("OSRM_URL", "http://localhost:5000"), timeout=5.0)
    if not client.is_healthy():
        pytest.skip("OSRM backend is not running on OSRM_URL; skipping live OSRM test.")

    snap_tb = client.snap_to_road(DEPOT_TB["lat"], DEPOT_TB["lon"])
    snap_hn = client.snap_to_road(DEPOT_HN["lat"], DEPOT_HN["lon"])
    assert snap_tb["distance_m"] < 300.0
    assert snap_hn["distance_m"] < 300.0

    dist_mat, time_mat = client.get_table([DEPOT_TB, DEPOT_HN])
    assert dist_mat.shape == (2, 2)
    assert 70.0 <= dist_mat[0, 1] <= 150.0
    assert 60.0 <= time_mat[0, 1] <= 180.0

    sample_day = PROJECT_ROOT / "data" / "generated" / "day_LOW_seed_2026.json"
    if sample_day.exists():
        import json
        day_data = json.loads(sample_day.read_text(encoding="utf-8"))
        s0, _ = simulate_single_day(day_data, "S0", osrm=client)
        s1, _ = simulate_single_day(day_data, "S1", osrm=client)
        s2, _ = simulate_single_day(day_data, "S2", osrm=client)
        assert s0["served_pax"] == s1["served_pax"] == s2["served_pax"]
        assert s1["total_km_day"] < s0["total_km_day"]
        assert s2["total_km_day"] < s0["total_km_day"]
        assert s2["p95_excess_ride_min"] < s0["p95_excess_ride_min"]
