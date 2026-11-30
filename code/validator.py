from __future__ import annotations

import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import MAX_SEATS


class ValidationError(ValueError):
    """Raised when a trip violates any hard operational or physical DARP constraint."""


def validate_trip(
    accepted_orders: list[dict],
    trip_result: dict,
    prev_ready_min: float | None = None,
) -> tuple[bool, list[str]]:
    """Independently check hard DARP invariants on a single solved trip."""
    errors: list[str] = []
    k = len(accepted_orders)
    stop_sequence = trip_result.get("stop_sequence", [])
    start_time_min = float(trip_result.get("start_time_min", 0.0))
    slot_hour = int(trip_result.get("slot_hour", 0))

    # 1. Start time must respect slot hour and previous vehicle readiness
    if start_time_min < slot_hour * 60.0 - 1e-6:
        errors.append(
            f"start_time_min={start_time_min:.2f} precedes slot_hour*60={slot_hour * 60.0:.2f}"
        )
    if prev_ready_min is not None and start_time_min < prev_ready_min - 1e-6:
        errors.append(
            f"actual_start_min={start_time_min:.2f} < prev_ready_min={prev_ready_min:.2f}"
        )

    # 2. Distance consistency
    total_km = float(trip_result.get("total_km", 0.0))
    deadhead_km = float(trip_result.get("deadhead_km", 0.0))
    if total_km < -1e-6:
        errors.append(f"Negative total_km={total_km:.4f}")
    if deadhead_km < -1e-6 or deadhead_km > total_km + 1e-6:
        errors.append(
            f"Invalid deadhead_km={deadhead_km:.4f} vs total_km={total_km:.4f}"
        )

    if k == 0:
        if stop_sequence:
            errors.append("Empty accepted_orders must have empty stop_sequence")
        return (len(errors) == 0, errors)

    # 3. Stop sequence structure, pickup-before-dropoff, and capacity 0 <= onboard <= MAX_SEATS
    if len(stop_sequence) != 2 * k:
        errors.append(f"Expected {2 * k} stops, got {len(stop_sequence)}")

    pickup_idx: dict[int, int] = {}
    dropoff_idx: dict[int, int] = {}
    onboard = 0

    for step_idx, item in enumerate(stop_sequence):
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            errors.append(f"Malformed stop item at step {step_idx}: {item}")
            continue
        stop_type, order_pos = item
        if not isinstance(order_pos, int) or order_pos < 0 or order_pos >= k:
            errors.append(f"Out-of-range order_pos={order_pos} at step {step_idx}")
            continue

        seats = int(accepted_orders[order_pos]["seats"])
        if stop_type == "PICKUP":
            if order_pos in pickup_idx:
                errors.append(f"Duplicate PICKUP for order_pos={order_pos}")
            pickup_idx[order_pos] = step_idx
            onboard += seats
        elif stop_type == "DROPOFF":
            if order_pos in dropoff_idx:
                errors.append(f"Duplicate DROPOFF for order_pos={order_pos}")
            if order_pos not in pickup_idx:
                errors.append(f"DROPOFF before PICKUP for order_pos={order_pos}")
            dropoff_idx[order_pos] = step_idx
            onboard -= seats
        else:
            errors.append(f"Unknown stop_type={stop_type} at step {step_idx}")

        if onboard < 0 or onboard > MAX_SEATS:
            errors.append(
                f"Capacity violation at step {step_idx} ({stop_type}, {order_pos}): onboard={onboard}"
            )

    if onboard != 0:
        errors.append(f"Vehicle did not finish empty: final onboard={onboard}")

    for i in range(k):
        if i not in pickup_idx:
            errors.append(f"Missing PICKUP for order_pos={i}")
        if i not in dropoff_idx:
            errors.append(f"Missing DROPOFF for order_pos={i}")
        if i in pickup_idx and i in dropoff_idx and pickup_idx[i] >= dropoff_idx[i]:
            errors.append(
                f"Order {i} picked up at {pickup_idx[i]} not before dropoff at {dropoff_idx[i]}"
            )

    # 4. Passenger ride time sanity
    for pax in trip_result.get("passenger_results", []):
        ride_t = float(pax["ride_time_min"])
        direct_t = float(pax["direct_time_min"])
        if ride_t < direct_t - 0.1:
            errors.append(
                f"Passenger {pax.get('request_id')} ride_time_min={ride_t:.2f} < direct_time_min-0.1 ({direct_t - 0.1:.2f})"
            )

    return (len(errors) == 0, errors)


def assert_valid_trip(
    accepted_orders: list[dict],
    trip_result: dict,
    prev_ready_min: float | None = None,
) -> None:
    """Raise ValidationError if any hard DARP constraint is violated."""
    ok, errors = validate_trip(accepted_orders, trip_result, prev_ready_min=prev_ready_min)
    if not ok:
        raise ValidationError("; ".join(errors))
