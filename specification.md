# SPECIFICATION TRIỂN KHAI HỆ THỐNG MÔ PHỎNG & TỐI ƯU HÓA XE GHÉP DARP (THÁI BÌNH – HÀ NỘI)

## 1. Bối cảnh & Quy tắc vận hành bắt buộc
Hệ thống mô phỏng dịch vụ xe ghép 7 chỗ đón–trả tận nơi hai chiều **TP Thái Bình cũ ↔ Nội thành Hà Nội** phục vụ báo cáo môn Khoa học dịch vụ (INT3501).

- **Đội xe:** Cố định **6 xe** 7 chỗ, sức chứa tối đa **6 hành khách/xe**.
- **Bố trí lúc 04:00 đầu ngày:**
  - **3 xe tại TP Thái Bình cũ** (`XE_TB_1`, `XE_TB_2`, `XE_TB_3`) xuất phát lượt đầu lúc `04:00`, `05:00`, `06:00` đi Hà Nội.
  - **3 xe tại Nội thành Hà Nội** (`XE_HN_1`, `XE_HN_2`, `XE_HN_3`) xuất phát lượt đầu lúc `04:00`, `05:00`, `06:00` về Thái Bình.
- **Lịch chạy:** Tần suất **1 giờ/chuyến** mỗi chiều từ `04:00` đến `19:00` (16 chuyến/chiều = **32 lượt/ngày**, kết thúc dự kiến ~`22:00`).
- **Chu kỳ quay đầu mục tiêu:** **180 phút (3 giờ)**/lượt = thời gian vận hành đón–trả + **20 phút** nghỉ và chuẩn bị cho lượt ngược chiều.
- **Quy trình đặt vé & chốt chuyến:**
  - Khách chọn **mốc giờ chuyến** (`04:00`, `05:00`, ...), không chọn khung giờ đón riêng.
  - Đơn hợp lệ phải đặt trước giờ khởi hành ít nhất 1 giờ (`booking_time_min <= slot_hour * 60 - 60`).
  - Tại mốc trước giờ khởi hành 1 giờ (`T - 60 phút`), tổng đài chốt danh sách theo **FCFS** (tối đa 6 ghế/chuyến), chạy thuật toán lập tuyến (AS-IS hoặc OR-Tools DARP) để tạo ra thứ tự đón–trả và **giờ đón dự kiến (`estimated_pickup_min`)** cho từng khách.

---

## 2. Cấu trúc thư mục bắt buộc

```text
xe_ghep_darp_project/
├── docker-compose.yml              # 2 service: osrm-backend (VN) & darp-app (Python)
├── Dockerfile                      # Python 3.11 + OR-Tools + GIS + Excel
├── requirements.txt
├── osrm_data/
│   └── build_osrm.sh               # Tiền xử lý vietnam-latest.osm.pbf (MLD)
├── data/
│   ├── geo/                        # GeoJSON polygon TP Thái Bình cũ & Nội thành Hà Nội
│   ├── generated/                  # Dữ liệu test sinh ra (.json cho code; .csv & .xlsx để nộp)
│   └── results/                    # Kết quả mô phỏng 1 ngày & 60 ngày (.csv, .xlsx, .png)
├── code/
│   ├── config.py                   # Toàn bộ hằng số, tham số chi phí, giờ cao điểm
│   ├── osrm_client.py              # Client gọi OSRM local (/nearest, /table) + cache
│   ├── data_generator.py           # Sinh tọa độ trong polygon + snap OSRM + sinh nhu cầu 2 chiều
│   ├── metrics.py                  # [TRUNG TÂM] Tính toàn bộ KPI cấp Chuyến, Ngày & Bảng 7.1 (60 ngày)
│   ├── validator.py                # Kiểm tra độc lập 0% vi phạm ràng buộc cứng
│   ├── as_is_solver.py             # [FILE 1] Giải 1 chuyến AS-IS: FCFS + Tham lam Nearest Neighbor
│   ├── to_be_ortools_solver.py     # [FILE 2] Giải 1 chuyến TO-BE: Google OR-Tools DARP (S1 & S2)
│   ├── simulate_day.py             # [FILE 3] Điều phối 6 xe liên tục 1 ngày (32 lượt) & chạy lô 60 ngày
│   └── plot_charts.py              # Vẽ 4 biểu đồ đối chứng cho Chương VII
└── tests/
    └── test_pipeline.py            # Kiểm thử đơn vị cho metrics, FCFS, AS-IS, OR-Tools và 1 ngày
```

---

## 3. Cấu hình tham số chuẩn (`code/config.py`)

```python
import os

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

# Chi phí vận hành
COST_PER_KM = 12000.0               # đồng/km
COST_PER_MIN = 500.0                # đồng/phút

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
```

---

## 4. Đặc tả chi tiết MÔ-ĐUN TÍNH TOÁN CHỈ SỐ (`code/metrics.py`) — BẮT BUỘC

**Nguyên tắc cốt lõi (Single Source of Truth):**
Cả `as_is_solver.py` và `to_be_ortools_solver.py` **TUYỆT ĐỐI KHÔNG tự viết lại công thức tính km, chi phí hay đi vòng riêng**. Cả hai chỉ tìm ra `stop_sequence` rồi gọi chung hàm `evaluate_trip_metrics()` trong `code/metrics.py`.

### 4.1. Hàm 1 — `evaluate_trip_metrics(...)` (Tính chỉ số cho 1 chuyến)
**Chữ ký hàm:**
```python
def evaluate_trip_metrics(
    algorithm: str,
    direction: str,
    slot_hour: int,
    start_loc: dict,
    start_time_min: float,
    cascade_delay_min: float,
    accepted_orders: list[dict],
    rejected_orders: list[dict],
    stop_sequence: list[tuple[str, int]],   # VD: [("PICKUP", 0), ("PICKUP", 2), ..., ("DROPOFF", 0)]
    dist_km_mat: np.ndarray,                # Ma trận (2k+1)x(2k+1): 0=start_loc, 1..k=pickup, k+1..2k=dropoff
    time_min_mat: np.ndarray,
    reposition_dist_km: float = 0.0,        # Chỉ dùng khi chuyến có 0 khách nhưng phải điều rỗng sang đầu kia
    reposition_time_min: float = 0.0,
) -> dict:
```

**Thuật toán tính chi tiết từng bước:**
1. **Trường hợp chuyến không có khách (`len(accepted_orders) == 0`):**
   - `total_km = reposition_dist_km`, `deadhead_km = reposition_dist_km`, `loaded_km = 0.0`, `seat_km = 0.0`.
   - `duration_min = reposition_time_min`, `cycle_with_prep_min = reposition_time_min + TURNAROUND_PREP_MIN` (nếu có chạy điều rỗng) hoặc `0.0`.
   - `operating_cost_vnd = COST_PER_KM * total_km + COST_PER_MIN * duration_min`.
   - `served_seats = 0`, `rejected_seats = sum(o["seats"] for o in rejected_orders)`, `passenger_results = []`.
   - `on_time_3h = 1` nếu `cascade_delay_min == 0` và `cycle_with_prep_min <= TARGET_CYCLE_MIN` else `0`.
2. **Trường hợp chuyến có khách (`k = len(accepted_orders) > 0`):**
   - Khởi tạo: `curr_idx = 0`, `curr_time = float(start_time_min)`, `onboard = 0`, `total_km = 0.0`, `deadhead_km = 0.0`, `loaded_km = 0.0`, `seat_km = 0.0`.
   - Xác định thành phố của từng nút `0..2k`:
     - Nếu `direction == "TB_TO_HN"`: nút `0..k` ở `"TB"`, nút `k+1..2k` ở `"HN"`.
     - Nếu `direction == "HN_TO_TB"`: nút `0..k` ở `"HN"`, nút `k+1..2k` ở `"TB"`.
   - Lặp qua từng `(stop_type, order_pos)` trong `stop_sequence`:
     - `next_idx = (1 + order_pos)` nếu `stop_type == "PICKUP"` else `(1 + k + order_pos)`.
     - `leg_km = float(dist_km_mat[curr_idx, next_idx])`.
     - `leg_min = float(time_min_mat[curr_idx, next_idx])`.
     - **Áp dụng giờ cao điểm nội thành Hà Nội:** Nếu cả `curr_idx` và `next_idx` thuộc `"HN"` VÀ `curr_time` rơi vào một trong các khung `HN_PEAK_WINDOWS`, nhân `leg_min *= HN_PEAK_MULTIPLIER`.
     - Cộng dồn quãng đường:
       - `total_km += leg_km`
       - Nếu `onboard == 0`: `deadhead_km += leg_km`
       - Ngược lại: `loaded_km += leg_km` và `seat_km += onboard * leg_km`
     - Cập nhật thời gian đến nút: `curr_time += leg_min`.
     - Nếu `stop_type == "PICKUP"`:
       - Lưu `pickup_time[order_pos] = curr_time` (đây chính là **giờ đón dự kiến** tài xế báo cho khách trước 1 giờ).
       - `onboard += int(accepted_orders[order_pos]["seats"])`.
     - Nếu `stop_type == "DROPOFF"`:
       - Lưu `dropoff_time[order_pos] = curr_time`.
       - `onboard -= int(accepted_orders[order_pos]["seats"])`.
     - Cộng thời gian dừng đỗ: `curr_time += STOP_SERVICE_MIN`.
     - Cập nhật `curr_idx = next_idx`.
   - Kết thúc vòng lặp:
     - `end_time_min = curr_time`
     - `duration_min = end_time_min - start_time_min`
     - `cycle_with_prep_min = duration_min + TURNAROUND_PREP_MIN`
     - `operating_cost_vnd = COST_PER_KM * total_km + COST_PER_MIN * duration_min`
     - `deadhead_ratio_pct = 100.0 * deadhead_km / max(1e-6, total_km)`
     - `seat_km_load_factor_pct = 100.0 * seat_km / max(1e-6, MAX_SEATS * total_km)`
     - `on_time_3h = 1 if (cascade_delay_min == 0.0 and cycle_with_prep_min <= TARGET_CYCLE_MIN) else 0`
     - `end_loc`: tọa độ `dropoff` của nút cuối cùng `curr_idx`.
   - Tính chỉ số cho **từng đơn khách** trong `accepted_orders`:
     - `ride_time_min = dropoff_time[i] - pickup_time[i]`
     - `direct_time_min = float(order["direct_time_min"])`
     - `excess_ride_min = max(0.0, ride_time_min - direct_time_min)`
     - `detour_factor = ride_time_min / max(1.0, direct_time_min)`
     - Đưa vào `passenger_results` gồm: `request_id`, `seats`, `estimated_pickup_min`, `estimated_dropoff_min`, `direct_time_min`, `ride_time_min`, `excess_ride_min`, `detour_factor`.
   - Tính thêm thống kê nhanh cấp chuyến (mở rộng theo `seats`): `trip_avg_excess_min`, `trip_p95_excess_min`, `trip_max_excess_min`.

### 4.2. Hàm 2 — `aggregate_day_metrics(trip_results: list[dict], scenario: str, load_profile: str, seed: int) -> dict`
Tổng hợp đủ **11 chỉ số Bảng 7.1** cho trọn 1 ngày (32 lượt):
1. `total_km_day = sum(t["total_km"] for t in trip_results)`
2. `total_deadhead_km = sum(t["deadhead_km"] for t in trip_results)`
3. `total_seat_km = sum(t["seat_km"] for t in trip_results)`
4. `total_cost_vnd = sum(t["operating_cost_vnd"] for t in trip_results)`
5. `served_pax = sum(t["served_seats"] for t in trip_results)`
6. `rejected_pax = sum(t["rejected_seats"] for t in trip_results)`
7. **Mở rộng theo số ghế (QUAN TRỌNG):** Gom mọi `p` trong `t["passenger_results"]` của cả 32 lượt:
   - `excess_all = np.repeat([p["excess_ride_min"] for p in all_pax], [p["seats"] for p in all_pax])`
   - `detour_all = np.repeat([p["detour_factor"] for p in all_pax], [p["seats"] for p in all_pax])`
8. Trả về `dict` 11 chỉ số chính:
   - `total_km_day` (`km`)
   - `cost_per_pax_vnd = total_cost_vnd / max(1, served_pax)` (`đồng/khách`)
   - `deadhead_ratio_pct = 100.0 * total_deadhead_km / max(1e-6, total_km_day)` (`%`)
   - `seat_km_load_factor_pct = 100.0 * total_seat_km / max(1e-6, MAX_SEATS * total_km_day)` (`%`)
   - `avg_excess_ride_min = float(np.mean(excess_all))` (`phút`)
   - `avg_detour_factor = float(np.mean(detour_all))` (`lần`)
   - `p95_excess_ride_min = float(np.percentile(excess_all, 95))` (`phút`)
   - `max_excess_ride_min = float(np.max(excess_all))` (`phút`)
   - `on_time_3h_pct = 100.0 * np.mean([t["on_time_3h"] for t in trip_results])` (`%`)
   - `avg_cascade_delay_min = float(np.mean([t["cascade_delay_min"] for t in trip_results]))` (`phút`)
   - `demand_fulfillment_pct = 100.0 * served_pax / max(1, served_pax + rejected_pax)` (`%`)

### 4.3. Hàm 3 — `build_table_7_1(daily_df: pd.DataFrame) -> pd.DataFrame`
Nhận DataFrame 60 ngày × 3 kịch bản (180 dòng) và trả về đúng **Bảng 7.1** của báo cáo:
- Các cột: `Chỉ số KPI`, `Đơn vị`, `S0 – AS-IS`, `S1 – DARP ưu tiên chi phí`, `S2 – DARP cân bằng chất lượng`, `Mức thay đổi S2 so với S0`.
- Định dạng mỗi ô kịch bản: `f"{mean:.2f} ± {std:.2f}"` (với `ddof=1`; riêng `cost_per_pax_vnd` làm tròn hàng đơn vị `f"{mean:,.0f} ± {std:,.0f}"`).
- Cột `Mức thay đổi S2 so với S0`: `f"{((mean_s2 - mean_s0) / abs(mean_s0)) * 100:+.2f}%"`.
- Cung cấp thêm hàm phụ `build_breakdown_by_load(daily_df)` để tạo sheet so sánh tách riêng cho 3 mức tải `LOW`, `MEDIUM`, `HIGH`.

---

## 5. Đặc tả các mô-đun còn lại

### 5.1. Dựng OSRM toàn Việt Nam & Docker (`osrm_data/build_osrm.sh`, `docker-compose.yml`, `Dockerfile`)
- Tải `vietnam-latest.osm.pbf` đặt trong `osrm_data/`, chạy 3 bước MLD (`osrm-extract -p /opt/car.lua`, `osrm-partition`, `osrm-customize`).
- `docker-compose.yml` chạy `osrm-backend` (cổng `5000`, `--algorithm mld --max-table-size 1000`) và `darp-app` (Python 3.11 + `ortools`, `pandas`, `numpy`, `requests`, `shapely`, `openpyxl`, `matplotlib`, `pytest`, mount `./data:/app/data`).

### 5.2. Client OSRM (`code/osrm_client.py`)
- `snap_to_road(lat, lon)` gọi `GET /nearest/v1/driving/{lon},{lat}?number=1`.
- `get_table(coords: list[tuple[float, float]])` gọi `GET /table/v1/driving/{lon,lat;...}?annotations=distance,duration` (**lưu ý thứ tự `lon,lat`**), trả về `(dist_km_mat, time_min_mat)`.

### 5.3. Sinh dữ liệu test (`code/data_generator.py`)
- Sinh tọa độ ngẫu nhiên nằm trong đa giác GeoJSON của **TP Thái Bình cũ** (100 điểm) và **Nội thành Hà Nội** (150 điểm), toàn bộ đều qua `snap_to_road()` với khoảng cách snap `< 300m`.
- Phân bổ khách 2 chiều theo phân phối Poisson lệch giờ cao điểm:
  - `TB_TO_HN`: sáng `04–08h` ($\lambda=4.6$), trưa `09–13h` ($\lambda=2.4$), chiều `14–17h` ($\lambda=3.4$), tối `18–19h` ($\lambda=1.8$).
  - `HN_TO_TB`: sáng `04–07h` ($\lambda=1.6$), trưa `08–13h` ($\lambda=3.0$), chiều tối `14–19h` ($\lambda=4.6$).
  - Nhân hệ số `LOAD_PROFILES[profile]`, số ghế chọn theo `[0.75, 0.20, 0.05]` cho `[1, 2, 3]`, `booking_time_min = max(0, slot_hour*60 - rng.integers(65, 361))`.
- Xuất **JSON** (`data/generated/day_{profile}_seed_{seed}.json`) cho code đọc nhanh và xuất **CSV + Excel** (`data/generated/Du_Lieu_Test_Dau_Vao.xlsx`) để nộp báo cáo.

### 5.4. File 1 — `code/as_is_solver.py` (AS-IS: FCFS + Nearest Neighbor)
- Hàm `select_orders_fcfs(trip_orders, max_seats=6)`: lọc đơn có `booking_time_min <= slot_hour*60 - 60`, sắp tăng dần theo `(booking_time_min, request_id)`, nhận dần cho tới tối đa 6 ghế.
- Hàm `solve_trip_asis(...)`:
  1. Gọi `select_orders_fcfs`.
  2. Gọi `osrm_client.get_table([start_loc] + pickups + dropoffs)`.
  3. Lập `stop_sequence` bằng **Nearest Neighbor 2 pha**: từ nút `0` chọn điểm đón gần nhất theo `dist_km_mat` cho tới hết; rồi từ điểm đón cuối chọn điểm trả gần nhất cho tới hết.
  4. **Gọi `metrics.evaluate_trip_metrics(...)`** và trả về kết quả chuẩn.

### 5.5. File 2 — `code/to_be_ortools_solver.py` (TO-BE: Google OR-Tools DARP)
- Hàm `solve_trip_ortools(..., mode="S2")`:
  1. Dùng chung `select_orders_fcfs` và chung ma trận OSRM `(dist_km_mat, time_min_mat)` với File 1.
  2. Khởi tạo `RoutingIndexManager(2*k + 2, 1, [0], [2*k + 1])` (nút `2*k + 1` là dummy end chi phí 0).
  3. Khai báo `ArcCost` = `int(round(12000 * km + 500 * mins))`, chiều `Time` (đơn vị `0.1 phút`, cộng `3.0 phút` dừng đỗ), chiều `Capacity` (tối đa `6` ghế), `AddPickupAndDelivery(p_i, d_i)` + `CumulVar(p_i) <= CumulVar(d_i)`.
  4. Nếu `mode == "S2"`: thêm ràng buộc `CumulVar(d_i) - CumulVar(p_i) <= int(round((S2_ALPHA * direct_i + S2_DELTA_MIN) * 10))` (có fallback nới bậc `(1.50, 25)` $\rightarrow$ `(1.75, 35)` $\rightarrow$ không ràng buộc cứng nếu vô nghiệm) và `SetCumulVarSoftUpperBound(routing.End(0), int(SAFE_TRIP_MIN * 10), S2_SOFT_END_PENALTY)`.
  5. Tham số tìm kiếm: `PARALLEL_CHEAPEST_INSERTION` + `GUIDED_LOCAL_SEARCH`, `time_limit = 400ms`.
  6. Trích xuất `stop_sequence` từ nghiệm OR-Tools rồi **gọi chính xác cùng hàm `metrics.evaluate_trip_metrics(...)`** để trả về kết quả chuẩn.

### 5.6. Kiểm chứng độc lập (`code/validator.py`)
Kiểm tra mỗi chuyến sau khi giải: `0 <= onboard <= 6` ở mọi chặng; đón đúng 1 lần trước khi trả; `deadhead_km <= total_km`; `ride_time_min >= direct_time_min - 0.1`; `actual_start_min >= prev_ready_min`.

### 5.7. File 3 — `code/simulate_day.py` (Điều phối liên tục 1 ngày & Chạy 60 ngày)
- Khởi tạo 6 xe lúc `04:00` (`240 phút`): 3 xe tại `DEPOT_TB`, 3 xe tại `DEPOT_HN`.
- Duyệt `hour = 4..19` ở cả hai chiều `TB_TO_HN` và `HN_TO_TB`:
  - Chọn xe ở đúng thành phố có `ready_time_min` nhỏ nhất.
  - Tính `cascade_delay_min = max(0.0, car["ready_time_min"] - hour * 60.0)` và `actual_start_min = max(hour * 60.0, car["ready_time_min"])`.
  - Gọi `solve_trip_asis` (`S0`) hoặc `solve_trip_ortools` (`S1`, `S2`), kiểm tra qua `validator.py`.
  - Cập nhật trạng thái xe sau lượt: `car["city"] = dest_city`, `car["loc"] = res["end_loc"]`, `car["ready_time_min"] = res["end_time_min"] + TURNAROUND_PREP_MIN`.
- Gọi `metrics.aggregate_day_metrics(...)` cho từng ngày và `metrics.build_table_7_1(...)` khi chạy xong lô 60 ngày.
- Xuất toàn bộ tệp tại `data/results/`:
  - `bang_7_1_tong_hop_kpi.csv`
  - `ket_qua_chi_tiet_60_ngay.csv`
  - `nhat_ky_32_luot_mau.csv` và `kpi_hanh_khach_mau.csv`
  - `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx` (nhiều sheet: `Bang_7_1_Tong_Hop`, `Phan_Ra_3_Muc_Tai`, `Ket_Qua_60_Ngay`, `Nhat_Ky_32_Luot_Mau`, `KPI_Hanh_Khach_Mau`, định dạng font Times New Roman).

---

## 6. Tiêu chí nghiệm thu bắt buộc (`tests/test_pipeline.py`)
1. **Test `metrics.py` bằng ví dụ tính tay (toy example):** Tạo 1 chuyến giả định 2 đơn (1 đơn 1 ghế, 1 đơn 3 ghế) với ma trận khoảng cách/thời gian biết trước; xác nhận `evaluate_trip_metrics` tính khớp 100% từng chữ số cho `total_km`, `deadhead_km`, `seat_km_load_factor_pct`, `operating_cost_vnd`, và `aggregate_day_metrics` tính đúng `avg_excess_ride_min` & `p95_excess_ride_min` **có nhân trọng số số ghế (`seats`)**.
2. **Test `validator.py`:** Bắt đúng lỗi nếu cố tình vượt 6 ghế hoặc đảo ngược trả trước đón.
3. **Test đồng nhất dữ liệu đầu vào:** Xác nhận `S0`, `S1`, `S2` trên cùng 1 ngày có cùng `served_pax` và `demand_fulfillment_pct`, đồng thời `S1`/`S2` cải thiện quãng đường và thời gian đi vòng P95 so với `S0`.
4. **Test hạ tầng Docker + OSRM:** `docker compose up -d` chạy ổn định, `simulate_day.py --mode full` hoàn tất 60 ngày không lỗi và xuất đủ CSV + XLSX.