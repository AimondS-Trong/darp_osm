from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import (
    BASE_SEED,
    DEMAND_SCALE,
    LOAD_PROFILES,
    NEW_GENERATED_DIR,
    NUM_SEEDS,
    SLOT_HOURS,
)
from osrm_matrix import OSRMMatrixClient, load_points_and_hubs

# Base Poisson demand rates per slot hour by direction (Spec 5.3)
TB_TO_HN_LAMBDA = {
    **{h: 4.6 for h in range(4, 9)},
    **{h: 2.4 for h in range(9, 14)},
    **{h: 3.4 for h in range(14, 18)},
    **{h: 1.8 for h in range(18, 20)},
}
HN_TO_TB_LAMBDA = {
    **{h: 1.6 for h in range(4, 8)},
    **{h: 3.0 for h in range(8, 14)},
    **{h: 4.6 for h in range(14, 20)},
}


def generate_scaled_datasets(osrm: OSRMMatrixClient | None = None, force: bool = False) -> Path:
    """Generate 60 daily JSON files with 2.5x Poisson demand backed by real OSRM direct distances."""
    NEW_GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    summary_csv = NEW_GENERATED_DIR / "summary_60_days_x25.csv"
    sample_day = NEW_GENERATED_DIR / f"day_MEDIUM_seed_{BASE_SEED}.json"
    if sample_day.exists() and summary_csv.exists() and not force:
        return summary_csv

    client = osrm or OSRMMatrixClient()
    _, _, pool = load_points_and_hubs()
    tb_points = pool["TB"]
    hn_points = pool["HN"]

    summary_rows: list[dict] = []
    for profile, mult in LOAD_PROFILES.items():
        for seed_offset in range(NUM_SEEDS):
            seed = BASE_SEED + seed_offset
            rng = np.random.default_rng(seed)
            day_orders: list[dict] = []
            seq = 0

            for slot_hour in SLOT_HOURS:
                for direction in ("TB_TO_HN", "HN_TO_TB"):
                    base_lam = (
                        TB_TO_HN_LAMBDA[slot_hour]
                        if direction == "TB_TO_HN"
                        else HN_TO_TB_LAMBDA[slot_hour]
                    )
                    n_orders = int(rng.poisson(base_lam * mult * DEMAND_SCALE))
                    for _ in range(n_orders):
                        seq += 1
                        seats = int(rng.choice([1, 2, 3], p=[0.75, 0.20, 0.05]))
                        if direction == "TB_TO_HN":
                            pickup = tb_points[int(rng.integers(0, len(tb_points)))]
                            dropoff = hn_points[int(rng.integers(0, len(hn_points)))]
                            hn_zone = str(dropoff["zone"])
                        else:
                            pickup = hn_points[int(rng.integers(0, len(hn_points)))]
                            dropoff = tb_points[int(rng.integers(0, len(tb_points)))]
                            hn_zone = str(pickup["zone"])

                        d_km, d_min = client.get_pair(pickup["point_id"], dropoff["point_id"])
                        lead_min = int(rng.integers(65, 361))
                        booking_time_min = int(max(0, slot_hour * 60 - lead_min))
                        req_id = f"{profile[0]}25_{seed}_{direction[:2]}_{slot_hour:02d}_{seq:03d}"

                        day_orders.append(
                            {
                                "request_id": req_id,
                                "load_profile": profile,
                                "seed": seed,
                                "direction": direction,
                                "slot_hour": int(slot_hour),
                                "booking_time_min": booking_time_min,
                                "seats": seats,
                                "hn_zone": hn_zone,
                                "pickup": pickup,
                                "dropoff": dropoff,
                                "direct_km": round(d_km, 3),
                                "direct_time_min": round(d_min, 3),
                            }
                        )

            day_path = NEW_GENERATED_DIR / f"day_{profile}_seed_{seed}.json"
            day_path.write_text(
                json.dumps({"load_profile": profile, "seed": seed, "orders": day_orders}, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            summary_rows.append(
                {
                    "load_profile": profile,
                    "seed": seed,
                    "num_orders": len(day_orders),
                    "total_seats": sum(o["seats"] for o in day_orders),
                    "tb_to_hn_seats": sum(o["seats"] for o in day_orders if o["direction"] == "TB_TO_HN"),
                    "hn_to_tb_seats": sum(o["seats"] for o in day_orders if o["direction"] == "HN_TO_TB"),
                    "z1_seats": sum(o["seats"] for o in day_orders if o["hn_zone"] == "Z1"),
                    "z2_seats": sum(o["seats"] for o in day_orders if o["hn_zone"] == "Z2"),
                    "z3_seats": sum(o["seats"] for o in day_orders if o["hn_zone"] == "Z3"),
                }
            )

    pd.DataFrame(summary_rows).to_csv(summary_csv, index=False, encoding="utf-8-sig")
    return summary_csv


if __name__ == "__main__":
    out = generate_scaled_datasets(force=True)
    df = pd.read_csv(out)
    print(f"Generated 60 scaled (x2.5) daily datasets at {NEW_GENERATED_DIR}")
    print(df.groupby("load_profile")[["num_orders", "total_seats", "z1_seats", "z2_seats", "z3_seats"]].mean().round(1))
