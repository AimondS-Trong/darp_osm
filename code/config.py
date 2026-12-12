import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
GEO_DIR = DATA_DIR / "geo"
GENERATED_DIR = DATA_DIR / "generated"
RESULTS_DIR = DATA_DIR / "results"

OSRM_URL = os.getenv("OSRM_URL", "http://osrm-backend:5000")

VEHICLES_PER_SIDE = 3
MAX_SEATS = 6
SLOT_HOURS = list(range(4, 20))     # 04:00 -> 19:00 (32 lượt/ngày)
LOCK_BEFORE_MIN = 60.0              # Chốt chuyến trước 1 giờ
TARGET_CYCLE_MIN = 180.0            # Chu kỳ mục tiêu 3 giờ
SAFE_TRIP_MIN = 160.0               # 160p chạy + 20p chuẩn bị = 180p
TURNAROUND_PREP_MIN = 20.0          # Thời gian chuẩn bị giữa 2 lượt (phút)
STOP_SERVICE_MIN = 3.0              # Thời gian dừng tại mỗi điểm đón hoặc trả (phút)

DEPOT_TB = {"lat": 20.446300, "lon": 106.336600, "area": "Bai_Xe_TP_Thai_Binh", "city": "TB"}
DEPOT_HN = {"lat": 20.980500, "lon": 105.841500, "area": "Bai_Xe_Noi_Thanh_Ha_Noi", "city": "HN"}

# Chi phí vận hành thực tế (xe 7 chỗ Thái Bình <-> Hà Nội)
FUEL_CONSUMPTION_L_PER_100KM = 7.0  # 7 lít / 100 km
FUEL_PRICE_VND_PER_L = 20000.0      # 20,000 đồng / lít
FUEL_COST_PER_KM = (FUEL_CONSUMPTION_L_PER_100KM / 100.0) * FUEL_PRICE_VND_PER_L  # 1,400 đồng/km
MAINTENANCE_COST_PER_KM = 1100.0    # Bảo dưỡng, lốp, hao mòn theo km (đồng/km)
COST_PER_KM = FUEL_COST_PER_KM + MAINTENANCE_COST_PER_KM  # 2,500 đồng/km
TOLL_PER_TRIP = 100000.0            # Phí cầu đường cao tốc mỗi lượt chạy liên tỉnh (đồng/lượt)
COST_PER_MIN = 500.0                # Chi phí thời gian/tài xế (đồng/phút = 30,000 đồng/giờ)

# Ngưỡng kịch bản TO-BE S2
S2_ALPHA = 1.35                     # Ride_i <= 1.35 * Direct_i + 15 phút
S2_DELTA_MIN = 15.0
S2_SOFT_END_PENALTY = 500           # Phạt mềm mỗi 0.1 phút vượt SAFE_TRIP_MIN

# Giao thông giờ cao điểm nội thành Hà Nội (+20% thời gian di chuyển)
HN_PEAK_WINDOWS = [(7 * 60, 9 * 60), (16 * 60 + 30, 19 * 60)]
HN_PEAK_MULTIPLIER = 1.20

# Ma trận thực nghiệm 60 ngày
LOAD_PROFILES = {"LOW": 1.00, "MEDIUM": 1.35, "HIGH": 1.70}
NUM_SEEDS = 20
BASE_SEED = 2026
