from __future__ import annotations

import os
from pathlib import Path

NEW_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = NEW_ROOT.parent

NEW_DATA_DIR = NEW_ROOT / "data"
NEW_GENERATED_DIR = NEW_DATA_DIR / "generated"
NEW_RESULTS_DIR = NEW_ROOT / "results"
OSRM_MATRIX_PATH = NEW_DATA_DIR / "osrm_matrix_255.npz"

ORIG_POINT_POOL = PROJECT_ROOT / "data" / "generated" / "point_pool.json"
ORIG_DAILY_CSV = PROJECT_ROOT / "data" / "results" / "ket_qua_chi_tiet_60_ngay.csv"

OSRM_URL = os.getenv("OSRM_URL", "https://router.project-osrm.org")

# Scaled fleet configuration: 3 zones x 3 cars/side/zone = 18 vehicles (9 TB + 9 HN)
VEHICLES_PER_ZONE_PER_SIDE = 3
ZONE_IDS = ("Z1", "Z2", "Z3")
MAX_SEATS = 6
SLOT_HOURS = list(range(4, 20))     # 04:00 -> 19:00 whole hours (16h x 2 dir x 3 zones = 96 trips/day)
LOCK_BEFORE_MIN = 60.0
TARGET_CYCLE_MIN = 180.0
SAFE_TRIP_MIN = 160.0
TURNAROUND_PREP_MIN = 20.0
STOP_SERVICE_MIN = 3.0

# Scaled demand & zoning policy
DEMAND_SCALE = 2.5
DEFAULT_ZONE_POLICY = "overflow"    # "overflow" (spill if <= SAFE_TRIP_MIN) or "strict"

DEPOT_TB = {
    "point_id": "DEPOT_TB",
    "lat": 20.446300,
    "lon": 106.336600,
    "area": "Bai_Xe_TP_Thai_Binh",
    "city": "TB",
}
DEPOT_HN = {
    "point_id": "DEPOT_HN",
    "lat": 20.980500,
    "lon": 105.841500,
    "area": "Bai_Xe_Noi_Thanh_Ha_Noi",
    "city": "HN",
}

ZONES_META = {
    "Z1": {
        "id": "Z1",
        "name": "Vùng 1 · Đông & Cửa ngõ",
        "desc": "Long Biên, Hoàng Mai, Hai Bà Trưng, Hoàn Kiếm",
        "color": "#0284c7",
    },
    "Z2": {
        "id": "Z2",
        "name": "Vùng 2 · Bắc & Tây Bắc",
        "desc": "Bắc Từ Liêm, Tây Hồ, Cầu Giấy, Ba Đình",
        "color": "#7c3aed",
    },
    "Z3": {
        "id": "Z3",
        "name": "Vùng 3 · Tây & Tây Nam",
        "desc": "Hà Đông, Nam Từ Liêm, Thanh Xuân, Đống Đa",
        "color": "#ea580c",
    },
}

HN_AREA_TO_ZONE = {
    "Quận Long Biên": "Z1",
    "Quận Hoàng Mai": "Z1",
    "Quận Hai Bà Trưng": "Z1",
    "Quận Hoàn Kiếm": "Z1",
    "Quận Bắc Từ Liêm": "Z2",
    "Quận Tây Hồ": "Z2",
    "Quận Cầu Giấy": "Z2",
    "Quận Ba Đình": "Z2",
    "Nội thành Hà Nội": "Z2",
    "Quận Hà Đông": "Z3",
    "Quận Nam Từ Liêm": "Z3",
    "Quận Thanh Xuân": "Z3",
    "Quận Đống Đa": "Z3",
}

# Operating costs matching original benchmark
FUEL_CONSUMPTION_L_PER_100KM = 7.0
FUEL_PRICE_VND_PER_L = 20000.0
FUEL_COST_PER_KM = (FUEL_CONSUMPTION_L_PER_100KM / 100.0) * FUEL_PRICE_VND_PER_L  # 1,400 đ/km
MAINTENANCE_COST_PER_KM = 1100.0
COST_PER_KM = FUEL_COST_PER_KM + MAINTENANCE_COST_PER_KM  # 2,500 đ/km
TOLL_PER_TRIP = 100000.0
COST_PER_MIN = 500.0

# TO-BE S2 thresholds
S2_ALPHA = 1.35
S2_DELTA_MIN = 15.0
S2_SOFT_END_PENALTY_PER_MIN = 5000.0  # 500 đ / 0.1 min = 5,000 đ / min

# Hanoi peak multiplier
HN_PEAK_WINDOWS = [(7 * 60, 9 * 60), (16 * 60 + 30, 19 * 60)]
HN_PEAK_MULTIPLIER = 1.20

# 60-day experimental matrix
LOAD_PROFILES = {"LOW": 1.00, "MEDIUM": 1.35, "HIGH": 1.70}
NUM_SEEDS = 20
BASE_SEED = 2026
