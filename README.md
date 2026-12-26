<<<<<<< HEAD
# Hệ thống Mô phỏng & Tối ưu hóa Xe ghép DARP (Thái Bình – Hà Nội)

Triển khai theo [specification.md](specification.md): đánh giá đối chứng giữa quy trình hiện tại (**S0 – AS-IS**: FCFS + Nearest Neighbor 2 pha) và mô hình tối ưu (**S1 – DARP ưu tiên chi phí**, **S2 – DARP cân bằng chất lượng**) bằng **Google OR-Tools** trên mạng lưới đường thực **OSRM (MLD)**.
=======
# Hệ thống Mô phỏng & Tối ưu hóa Xe ghép Liên tỉnh DARP (Thái Bình ↔ Hà Nội)

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![OR-Tools](https://img.shields.io/badge/Google%20OR--Tools-%3E%3D9.9-4285F4?logo=google&logoColor=white)
![OSRM](https://img.shields.io/badge/OSRM-MLD%20Routing-2E8B57)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Pytest](https://img.shields.io/badge/Tests-Pytest%20(5%20cases)-0A9EDC?logo=pytest&logoColor=white)

Hệ thống mô phỏng và tối ưu hóa vận hành dịch vụ **xe ghép 7 chỗ đón–trả tận nơi hai chiều (TP Thái Bình cũ ↔ Nội thành Hà Nội)** phục vụ nghiên cứu và báo cáo môn **Khoa học dịch vụ (INT3501)**. Dự án đối chứng định lượng giữa quy trình điều phối truyền thống (**S0 – AS-IS**) và hai mô hình tối ưu **Dial-A-Ride Problem (DARP)** bằng **Google OR-Tools** (**S1**, **S2**) trên mạng lưới giao thông thực tế từ **OpenStreetMap / OSRM (MLD)** qua **60 ngày thực nghiệm** (`8,589` đơn hàng / `11,143` lượt ghế hành khách).
>>>>>>> 11dcf1989f9c156074c788a44123e3fa8177647a

## Cấu trúc thư mục

<<<<<<< HEAD
- `docker-compose.yml`, `Dockerfile`, `requirements.txt`: Hạ tầng Docker gồm `osrm-backend` (cổng `5000`) và `darp-app` (Python 3.11 + OR-Tools + GIS + Excel).
- `osrm_data/build_osrm.sh`: Tải `vietnam-latest.osm.pbf` từ Geofabrik, cắt vùng Đồng bằng sông Hồng (Hà Nội – Thái Bình) bằng `osmium-tool` (hoặc chạy toàn VN khi đặt `SKIP_CROP=1`), chạy `osrm-extract`, `osrm-partition`, `osrm-customize` (MLD).
- `data/geo/`: Polygon GeoJSON chính thức từ OpenStreetMap cho TP Thái Bình cũ và 12 quận Nội thành Hà Nội.
- `code/`: Toàn bộ mã nguồn (`config.py`, `osrm_client.py`, `data_generator.py`, `metrics.py`, `validator.py`, `as_is_solver.py`, `to_be_ortools_solver.py`, `simulate_day.py`, `plot_charts.py`).
- `tests/test_pipeline.py`: Bộ kiểm thử đơn vị và kiểm thử tích hợp OSRM.

## Hướng dẫn chạy

1. **Tiền xử lý bản đồ OSRM (chạy 1 lần):**
   ```bash
   bash osrm_data/build_osrm.sh
   ```
2. **Khởi động Docker services:**
   ```bash
   docker compose up -d
   ```
3. **Chạy kiểm thử đơn vị & tích hợp OSRM:**
   ```bash
   docker compose exec darp-app pytest tests/test_pipeline.py -v
   ```
4. **Sinh dữ liệu 60 ngày test và chạy mô phỏng đầy đủ + xuất bảng biểu & biểu đồ:**
   ```bash
   docker compose exec darp-app python code/data_generator.py
   docker compose exec darp-app python code/simulate_day.py --mode full
   ```
   Toàn bộ kết quả được xuất tại `data/results/`:
   - `bang_7_1_tong_hop_kpi.csv`
   - `ket_qua_chi_tiet_60_ngay.csv`
   - `nhat_ky_32_luot_mau.csv`, `kpi_hanh_khach_mau.csv`
   - `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`
   - 4 biểu đồ PNG đối chứng cho Chương VII (`chart_1_*.png` .. `chart_4_*.png`).
=======
## Mục lục

- [1. Tổng quan bài toán & Kịch bản đối chứng](#1-tổng-quan-bài-toán--kịch-bản-đối-chứng)
- [2. Kiến trúc hệ thống & Công nghệ](#2-kiến-trúc-hệ-thống--công-nghệ)
- [3. Cấu trúc thư mục](#3-cấu-trúc-thư-mục)
- [4. Tham số cấu hình chính (`code/config.py`)](#4-tham-số-cấu-hình-chính-codeconfigpy)
- [5. Hướng dẫn cài đặt & Chạy thực nghiệm](#5-hướng-dẫn-cài-đặt--chạy-thực-nghiệm)
- [6. Kết quả thực nghiệm nổi bật (60 ngày × 3 kịch bản)](#6-kết-quả-thực-nghiệm-nổi-bật-60-ngày--3-kịch-bản)
- [7. Sản phẩm đầu ra & Tài liệu chi tiết](#7-sản-phẩm-đầu-ra--tài-liệu-chi-tiết)

---

## 1. Tổng quan bài toán & Kịch bản đối chứng

### Quy tắc vận hành mô phỏng

- **Đội xe cố định:** `6` xe 7 chỗ, sức chứa thương mại tối đa **`6` hành khách/xe** (`MAX_SEATS = 6`). Lúc `04:00`, bố trí `3` xe tại TP Thái Bình cũ (`XE_TB_1..3`) và `3` xe tại Nội thành Hà Nội (`XE_HN_1..3`).
- **Tần suất khai thác:** `1 giờ/chuyến` mỗi chiều từ `04:00` đến `19:00` (`16` khung giờ/chiều × `2` chiều = **`32` lượt/ngày**).
- **Chu kỳ quay đầu mục tiêu:** **`180` phút (`3` giờ)/lượt**, gồm tối đa `160` phút chạy trên đường (`SAFE_TRIP_MIN = 160.0`) và `20` phút nghỉ/chuẩn bị lượt ngược chiều (`TURNAROUND_PREP_MIN = 20.0`).
- **Chốt đơn & Phục vụ:**
  - Chốt danh sách trước giờ khởi hành `60` phút (`LOCK_BEFORE_MIN = 60.0`) theo quy tắc **FCFS** (xét thứ tự `(booking_time_min, request_id)` tới khi đủ `6` ghế; đơn vượt chỗ trống còn lại được chuyển sang danh sách từ chối để đảm bảo công bằng đầu vào giữa `S0`, `S1`, `S2`).
  - Thời gian dừng đỗ tại mỗi điểm đón hoặc trả: `3.0` phút (`STOP_SERVICE_MIN = 3.0`).
  - Hiệu ứng tắc đường nội thành Hà Nội: cộng thêm **`+20%`** thời gian di chuyển (`HN_PEAK_MULTIPLIER = 1.20`) cho các chặng có cả hai đầu nằm trong Hà Nội vào khung `07:00–09:00` và `16:30–19:00`.
  - Xử lý lượt `0` khách: xe chạy điều rỗng sang bãi đỗ đầu kia nếu đầu kia còn thiếu xe cho các khung giờ còn lại; ngược lại nghỉ tại chỗ (`0` km, `0` đồng).

### Ba kịch bản đối chứng

| Kịch bản | Thuật toán (`code/`) | Mục tiêu & Ràng buộc chính |
| --- | --- | --- |
| **`S0` – AS-IS** | Tham lam Nearest Neighbor 2 pha ([as_is_solver.py](code/as_is_solver.py)) | Đón hết các điểm gần nhất theo từng bước rồi trả hết các điểm gần nhất; không tối ưu toàn cục, dễ gây đi vòng dài. |
| **`S1` – DARP ưu tiên chi phí** | Google OR-Tools + `GUIDED_LOCAL_SEARCH` `400 ms` ([to_be_ortools_solver.py](code/to_be_ortools_solver.py)) | Tối thiểu hóa tổng chi phí cung đường (`2,500 đ/km + 500 đ/phút`) dưới ràng buộc sức chứa `6` ghế, ghép cặp đón–trả và bất biến 1 chiều liên tỉnh. |
| **`S2` – DARP cân bằng chất lượng** | Google OR-Tools + `GUIDED_LOCAL_SEARCH` `400 ms` ([to_be_ortools_solver.py](code/to_be_ortools_solver.py)) | Giữ mục tiêu chi phí như `S1`, bổ sung **trần đi vòng cho từng khách** ($\text{Ride}_i \le 1.35 \times \text{Direct}_i + 15\text{ phút}$ với thang nới bậc `(1.35, 15) → (1.50, 25) → (1.75, 35) → (2.00, 45) → None`) và **phạt mềm** `500`/0.1 phút (`5,000 đ/phút`) nếu vượt `160` phút. |

---

## 2. Kiến trúc hệ thống & Công nghệ

```mermaid
flowchart LR
    OSM["OSM PBF & GeoJSON<br/>(osrm_data/, data/geo/)"] --> OSRM["osrm-backend<br/>(MLD, cổng 5000)"]
    OSRM --> GEN["data_generator.py<br/>(250 điểm snap &lt; 300m,<br/>60 ngày Poisson)"]
    GEN --> SIM["simulate_day.py<br/>(Điều phối 6 xe, 32 lượt/ngày)"]
    OSRM --> SIM
    SIM --> S0["as_is_solver.py<br/>(S0 – AS-IS)"]
    SIM --> S12["to_be_ortools_solver.py<br/>(S1 &amp; S2 – OR-Tools DARP)"]
    S0 --> MET["metrics.py &amp; validator.py<br/>(Single Source of Truth &amp; 0% vi phạm)"]
    S12 --> MET
    MET --> OUT["data/results/<br/>(CSV, Excel, 4 Biểu đồ, Case Study)"]
```

- **Định tuyến thực tế:** `ghcr.io/project-osrm/osrm-backend:latest` chạy thuật toán **MLD** (`--max-table-size 1000`), tiền xử lý từ dữ liệu OpenStreetMap (`vietnam-latest.osm.pbf` cắt vùng Đồng bằng sông Hồng bằng `osmium-tool`).
- **Tối ưu hóa & Tính toán:** `Python 3.11`, `ortools>=9.9`, `numpy>=1.26`, `pandas>=2.1`, `shapely>=2.0`, `requests>=2.31`.
- **Xuất báo cáo & Kiểm thử:** `openpyxl>=3.1`, `matplotlib>=3.8`, `pytest>=8.0`.
- **Triển khai:** Container hóa hoàn chỉnh qua [Dockerfile](Dockerfile) và [docker-compose.yml](docker-compose.yml) gồm 2 service `osrm-backend` và `darp-app`.

---

## 3. Cấu trúc thư mục

```text
darp_osm/
├── .gitignore
├── Dockerfile                                  # Image Python 3.11 + OR-Tools + GIS + Excel
├── docker-compose.yml                          # 2 service: osrm-backend (:5000) & darp-app
├── requirements.txt                            # Thư viện Python cho chạy cục bộ / Docker
├── README.md
├── specification.md                            # Đặc tả kỹ thuật ban đầu của hệ thống
├── TAI_LIEU_MO_TA_KICH_BAN_SINH_DU_LIEU.md     # Thống kê không gian, Poisson & 60 ngày đầu vào
├── TAI_LIEU_MO_TA_THUAT_TOAN_VA_THUC_NGHIEM.md # Mô hình toán học S0/S1/S2 & kết quả thực nghiệm
├── TAI_LIEU_TONG_HOP_KET_QUA_THUC_NGHIEM.md    # Tổng hợp kết quả chi tiết & hướng dẫn đọc Excel
├── TAI_LIEU_TONG_KET_THAM_SO_VA_KPI_DANH_GIA.md# Đặc tả tham số & 11 KPI đánh giá 4 cấp độ
├── osrm_data/
│   └── build_osrm.sh                           # Script tải PBF, cắt vùng ĐBSH & build OSRM MLD
├── code/
│   ├── config.py                               # Tham số đội xe, chi phí, S2, giờ cao điểm, ma trận test
│   ├── osrm_client.py                          # Client gọi OSRM (/nearest, /table) kèm cache cặp điểm
│   ├── data_generator.py                       # Sinh 250 điểm trong đa giác & 60 ngày đơn hàng (.json/.csv/.xlsx)
│   ├── metrics.py                              # Single Source of Truth tính KPI chuyến, ngày & Bảng 7.1
│   ├── validator.py                            # Kiểm chứng độc lập các ràng buộc cứng DARP
│   ├── as_is_solver.py                         # Bộ lọc FCFS & thuật toán S0 (Nearest Neighbor 2 pha)
│   ├── to_be_ortools_solver.py                 # Bộ giải OR-Tools DARP cho S1 & S2
│   ├── simulate_day.py                         # Điều phối 6 xe liên tục (1 ngày mẫu & lô 60 ngày)
│   ├── plot_charts.py                          # Vẽ 4 biểu đồ đối chứng Chương VII
│   └── export_case_study.py                    # Xuất Case Study 2 chiều & ảnh bản đồ S0 vs S2
├── data/
│   ├── geo/                                    # Polygon GeoJSON TP Thái Bình cũ & 12 quận Nội thành Hà Nội
│   ├── generated/                              # 60 file ngày (.json), point_pool (.json/.csv) & dữ liệu đầu vào (.csv/.xlsx)
│   └── results/                                # Bảng KPI (.csv), báo cáo (.xlsx), biểu đồ (.png) & slide case study
└── tests/
    └── test_pipeline.py                        # 5 bài kiểm thử đơn vị & tích hợp OSRM
```

---

## 4. Tham số cấu hình chính (`code/config.py`)

| Nhóm | Tham số | Giá trị hiện hành | Mô tả |
| --- | --- | --- | --- |
| Đội xe & Lịch trình | `VEHICLES_PER_SIDE` / `MAX_SEATS` | `3` xe/đầu / `6` ghế | Tổng `6` xe 7 chỗ (`XE_TB_1..3`, `XE_HN_1..3`), tối đa `6` khách/xe |
| Lịch trình & Thời gian | `SLOT_HOURS` / `LOCK_BEFORE_MIN` | `4..19` / `60.0` phút | `32` lượt/ngày (`04:00–19:00`), chốt đơn FCFS trước `60` phút |
| Quay đầu & Phục vụ | `SAFE_TRIP_MIN` / `TURNAROUND_PREP_MIN` / `STOP_SERVICE_MIN` | `160.0` / `20.0` / `3.0` phút | Chu kỳ mục tiêu `180` phút (`160` chạy + `20` chuẩn bị); dừng `3` phút/điểm |
| Chi phí theo km | `COST_PER_KM` | `2,500` đ/km | Gồm `1,400` đ/km nhiên liệu (`7L/100km × 20,000 đ/L`) + `1,100` đ/km bảo dưỡng |
| Chi phí cố định & Thời gian | `TOLL_PER_TRIP` / `COST_PER_MIN` | `100,000` đ/lượt / `500` đ/phút | Phí cầu đường cao tốc khi `total_km > 0` và chi phí thời gian (`30,000 đ/giờ`) |
| Ràng buộc `S2` | `S2_ALPHA` / `S2_DELTA_MIN` / `S2_SOFT_END_PENALTY` | `1.35` / `15.0` phút / `500` | Trần đi vòng $\text{Ride}_i \le 1.35 \times \text{Direct}_i + 15\text{ phút}$; phạt mềm vượt `160` phút |
| Cao điểm Hà Nội | `HN_PEAK_WINDOWS` / `HN_PEAK_MULTIPLIER` | `07:00–09:00`, `16:30–19:00` / `1.20` | Nhân `1.20` thời gian di chuyển cho các chặng nội bộ Hà Nội trong giờ cao điểm |
| Thực nghiệm 60 ngày | `LOAD_PROFILES` / `NUM_SEEDS` / `BASE_SEED` | `LOW: 1.00`, `MEDIUM: 1.35`, `HIGH: 1.70` / `20` / `2026` | `3` mức tải × `20` seed (`2026..2045`) = `60` ngày (`8,589` đơn / `11,143` ghế) |

---

## 5. Hướng dẫn cài đặt & Chạy thực nghiệm

### Yêu cầu môi trường

- **Docker** và **Docker Compose** (cách khuyến nghị, tự động dựng cả `osrm-backend` và `darp-app`).
- **Bash** (trên Windows có thể dùng Git Bash hoặc WSL) để chạy script tiền xử lý bản đồ `osrm_data/build_osrm.sh`.

### Quy trình chạy bằng Docker (khuyến nghị)

1. **Tiền xử lý bản đồ OSRM (chạy 1 lần):**

   Script tự động tải `vietnam-latest.osm.pbf` từ Geofabrik, cắt vùng Đồng bằng sông Hồng (`RRD_BBOX=105.20,20.00,107.10,21.50`) bằng `osmium-tool` và chạy `osrm-extract`, `osrm-partition`, `osrm-customize` (MLD):

   ```bash
   bash osrm_data/build_osrm.sh
   ```

   *(Đặt `SKIP_CROP=1 bash osrm_data/build_osrm.sh` nếu muốn build toàn bộ bản đồ Việt Nam thay vì cắt vùng.)*

2. **Khởi động hệ thống Docker:**

   ```bash
   docker compose up -d
   docker compose ps
   ```

   Chờ `darp-osrm-backend` chuyển sang trạng thái `healthy` (cổng `5000`).

3. **Chạy bộ kiểm thử đơn vị & tích hợp OSRM (5 test case):**

   ```bash
   docker compose exec darp-app pytest tests/test_pipeline.py -v
   ```

4. **Sinh bộ dữ liệu thực nghiệm 60 ngày:**

   ```bash
   docker compose exec darp-app python code/data_generator.py
   ```

   *(Thêm `--force-pool` nếu muốn tái tạo lại tập `250` điểm đón–trả từ GeoJSON + OSRM `/nearest`.)*

5. **Chạy mô phỏng & xuất báo cáo/biểu đồ:**

   - **Chạy thử nghiệm 1 ngày mẫu:**
     ```bash
     docker compose exec darp-app python code/simulate_day.py --mode sample --profile MEDIUM --seed 2026
     ```
   - **Chạy đầy đủ 60 ngày × 3 kịch bản + xuất CSV, Excel & 4 biểu đồ Chương VII:**
     ```bash
     docker compose exec darp-app python code/simulate_day.py --mode full
     ```
     *(Hỗ trợ thêm tùy chọn `--workers`, `--time-limit-ms`, `--skip-charts`.)*
   - **Vẽ lại 4 biểu đồ từ kết quả đã có:**
     ```bash
     docker compose exec darp-app python code/plot_charts.py
     ```
   - **Xuất Case Study điển hình 2 chiều & 2 bản đồ lộ trình `S0` vs `S2`:**
     ```bash
     docker compose exec darp-app python code/export_case_study.py --profile HIGH --seed 2034 --car-id XE_HN_1
     ```

### Chạy cục bộ không qua container Python (tùy chọn)

Nếu muốn chạy trực tiếp mã Python trên máy host (vẫn giữ `osrm-backend` chạy trên cổng `5000`):

```bash
pip install -r requirements.txt
OSRM_URL=http://localhost:5000 pytest tests/test_pipeline.py -v
OSRM_URL=http://localhost:5000 python code/simulate_day.py --mode full
```

---

## 6. Kết quả thực nghiệm nổi bật (60 ngày × 3 kịch bản)

Tổng hợp trên **`180` lượt mô phỏng ngày** (`60` ngày × `3` kịch bản = `5,760` lượt chuyến; nguồn: [bang_7_1_tong_hop_kpi.csv](data/results/bang_7_1_tong_hop_kpi.csv)):

| Chỉ số KPI | Đơn vị | S0 – AS-IS | S1 – DARP ưu tiên chi phí | S2 – DARP cân bằng chất lượng | Mức thay đổi S2 so với S0 |
| --- | --- | ---: | ---: | ---: | ---: |
| Tổng quãng đường ngày | km | `4665.74 ± 214.48` | `4555.57 ± 191.89` | `4613.77 ± 204.46` | **`-1.11%`** |
| Chi phí bình quân/hành khách | đồng/khách | `129,022 ± 13,313` | `126,650 ± 13,450` | `127,853 ± 13,364` | **`-0.91%`** |
| Tỷ lệ chạy rỗng (Deadhead) | % | `5.75 ± 2.22` | `6.41 ± 2.33` | `6.94 ± 2.38` | `+20.62%` |
| Hệ số lấp đầy ghế-km | % | `61.13 ± 6.59` | `60.47 ± 6.67` | `59.98 ± 6.58` | `-1.89%` |
| Thời gian đi vòng trung bình | phút | `41.12 ± 4.35` | `36.74 ± 3.98` | `36.26 ± 4.02` | **`-11.81%`** |
| Hệ số đi vòng trung bình | lần | `1.48 ± 0.05` | `1.42 ± 0.05` | `1.42 ± 0.05` | **`-4.09%`** |
| Thời gian đi vòng P95 | phút | `94.42 ± 8.23` | `82.78 ± 7.05` | `73.51 ± 7.48` | **`-22.14%`** |
| Thời gian đi vòng tối đa | phút | `128.18 ± 16.49` | `111.73 ± 12.51` | `99.41 ± 13.09` | **`-22.44%`** |
| Tỷ lệ đúng chu kỳ 3 giờ | % | `19.74 ± 12.03` | `21.35 ± 12.84` | `20.78 ± 12.67` | **`+5.28%`** |
| Độ trễ dây chuyền trung bình | phút | `28.73 ± 15.16` | `23.73 ± 13.09` | `25.61 ± 13.95` | **`-10.87%`** |
| Tỷ lệ đáp ứng nhu cầu | % | `76.03 ± 8.99` | `76.03 ± 8.99` | `76.03 ± 8.99` | `+0.00%` |

### Điểm nhấn chính

- **Công bằng đầu vào tuyệt đối:** Cả `S0`, `S1`, `S2` phục vụ cùng số khách (`demand_fulfillment_pct = 76.03%`, trung bình `137.58` khách/ngày) do dùng chung quy tắc chốt đơn FCFS, cô lập thuần túy hiệu quả của thuật toán định tuyến.
- **`S2` cân bằng chi phí và trải nghiệm hành khách:** So với `S0`, `S2` cắt giảm đồng thời quãng đường (`-1.11%`), chi phí/khách (`-0.91%`), trễ dây chuyền (`-10.87%`), thời gian đi vòng trung bình (`-11.81%`), và đặc biệt kéo giảm mạnh **đi vòng P95 (`-22.14%`, từ `94.42` xuống `73.51` phút)** và **đi vòng tối đa (`-22.44%`, từ `128.18` xuống `99.41` phút)**.
- **Cách đọc đúng các chỉ số đánh đổi (`Deadhead` & `Ghế-km`):**
  - `Tỷ lệ chạy rỗng (Deadhead)` ở `S1`/`S2` tăng nhẹ (`6.41%` / `6.94%` vs `5.75%`) vì bộ giải chủ động đi rỗng một đoạn ngắn để đón khách ở rìa xa trước rồi gom một mạch về cao tốc, giúp **tổng km toàn ngày vẫn giảm**.
  - `Hệ số lấp đầy ghế-km` giảm nhẹ (`61.13%` → `59.98%`) không phải do chở ít khách hơn, mà do giảm quãng đường khách bị kéo đi vòng thừa khi xe đang đầy tải.
- **Case Study 2 chiều (`HIGH`, `seed=2034`, xe `XE_HN_1`):** Theo dõi cặp chuyến đầy tải `6/6` ghế (`07:00 TB → HN` và `10:00 HN → TB`), `S2` giảm **`-25.07` km**, **`-24.4` phút** chạy, **`-74,882` đồng** chi phí và hạ trần đi vòng tối đa từ `88.64` phút (`S0`) / `99.29` phút (`S1`) xuống còn **`67.10` phút**.

<details>
<summary>Xem trước các biểu đồ & bản đồ đối chứng trong <code>data/results/</code></summary>

| Biểu đồ 7.1: Tổng km & Chi phí/khách | Biểu đồ 7.2: Đi vòng TB & P95 |
| :---: | :---: |
| ![Biểu đồ 7.1](data/results/chart_1_km_va_chi_phi.png) | ![Biểu đồ 7.2](data/results/chart_2_di_vong_hanh_khach.png) |

| Biểu đồ 7.3: Đúng chu kỳ 3h & Trễ dây chuyền | Biểu đồ 7.4: Chạy rỗng & Lấp đầy ghế-km |
| :---: | :---: |
| ![Biểu đồ 7.3](data/results/chart_3_dung_gio_va_tre.png) | ![Biểu đồ 7.4](data/results/chart_4_hieu_suat_doi_xe.png) |

| Case Study Chuyến 1 (`07:00 TB → HN`) | Case Study Chuyến 2 (`10:00 HN → TB`) |
| :---: | :---: |
| ![Chuyến 1 S0 vs S2](data/results/slide_chuyen_1_S0_vs_S2.png) | ![Chuyến 2 S0 vs S2](data/results/slide_chuyen_2_S0_vs_S2.png) |

</details>

---

## 7. Sản phẩm đầu ra & Tài liệu chi tiết

### Tệp dữ liệu đầu vào (`data/generated/`)

- `point_pool.json`, `point_pool.csv`: Tập `250` điểm đón–trả (`100` TP Thái Bình cũ + `150` Nội thành Hà Nội) đã hiệu chỉnh lên đường thực qua OSRM (`/nearest < 300 m`).
- `day_{LOW|MEDIUM|HIGH}_seed_{2026..2045}.json` (`60` tệp): Dữ liệu đầu vào từng ngày cho bộ mô phỏng.
- [summary_60_days_input.csv](data/generated/summary_60_days_input.csv), [all_orders_60_days.csv](data/generated/all_orders_60_days.csv), [Du_Lieu_Test_Dau_Vao.xlsx](data/generated/Du_Lieu_Test_Dau_Vao.xlsx): Bảng tổng hợp và toàn bộ `8,589` đơn hàng.

### Tệp kết quả mô phỏng (`data/results/`)

- [bang_7_1_tong_hop_kpi.csv](data/results/bang_7_1_tong_hop_kpi.csv): Bảng tổng hợp 11 KPI chính thức trên 60 ngày (`Mean ± SD`).
- [ket_qua_chi_tiet_60_ngay.csv](data/results/ket_qua_chi_tiet_60_ngay.csv): Kết quả chi tiết `180` dòng (`60` ngày × `3` kịch bản).
- [nhat_ky_32_luot_mau.csv](data/results/nhat_ky_32_luot_mau.csv), [kpi_hanh_khach_mau.csv](data/results/kpi_hanh_khach_mau.csv): Nhật ký `32` lượt và chi tiết từng đơn khách ngày mẫu (`MEDIUM`, `seed=2026`).
- [Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx](data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx): Báo cáo Excel 5 sheet (`Bang_7_1_Tong_Hop`, `Phan_Ra_3_Muc_Tai`, `Ket_Qua_60_Ngay`, `Nhat_Ky_32_Luot_Mau`, `KPI_Hanh_Khach_Mau`).
- [case_study_chuyen_dien_hinh.xlsx](data/results/case_study_chuyen_dien_hinh.xlsx), [SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md](data/results/SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md): Dữ liệu & thuyết minh cặp chuyến điển hình `XE_HN_1` (`HIGH`, `seed=2034`).
- `chart_1_km_va_chi_phi.png`, `chart_2_di_vong_hanh_khach.png`, `chart_3_dung_gio_va_tre.png`, `chart_4_hieu_suat_doi_xe.png`, `slide_chuyen_1_S0_vs_S2.png`, `slide_chuyen_2_S0_vs_S2.png`: 6 hình ảnh trực quan hóa kết quả.

### Tài liệu tham khảo trong repo

- [specification.md](specification.md) — Đặc tả thiết kế hệ thống và quy chuẩn mô-đun.
- [TAI_LIEU_MO_TA_KICH_BAN_SINH_DU_LIEU.md](TAI_LIEU_MO_TA_KICH_BAN_SINH_DU_LIEU.md) — Chi tiết bộ sinh dữ liệu không gian & Poisson 60 ngày.
- [TAI_LIEU_MO_TA_THUAT_TOAN_VA_THUC_NGHIEM.md](TAI_LIEU_MO_TA_THUAT_TOAN_VA_THUC_NGHIEM.md) — Công thức toán học, ràng buộc OR-Tools & phân tích thực nghiệm.
- [TAI_LIEU_TONG_HOP_KET_QUA_THUC_NGHIEM.md](TAI_LIEU_TONG_HOP_KET_QUA_THUC_NGHIEM.md) — Tổng hợp kết quả theo mức tải, win-rate & hướng dẫn đọc Excel.
- [TAI_LIEU_TONG_KET_THAM_SO_VA_KPI_DANH_GIA.md](TAI_LIEU_TONG_KET_THAM_SO_VA_KPI_DANH_GIA.md) — Tham số hệ thống (`code/config.py`) và định nghĩa 11 KPI.

---

## 8. Phiên bản Mở rộng (18 xe · 3 khu vực Hà Nội · ×2.5 khách) & Demo Web

Thư mục [`new/`](new/README.md) lưu bản mã nguồn và thực nghiệm độc lập cho kịch bản mở rộng quy mô (**giữ nguyên hoàn toàn bộ gốc 6 xe**):

- **Quy mô đội xe & lịch chạy:** **`18` xe** (`×3`), chia thành **3 khu vực Hà Nội** (`Vùng 1`: Long Biên, Hoàng Mai, Hai Bà Trưng, Hoàn Kiếm; `Vùng 2`: Bắc Từ Liêm, Tây Hồ, Cầu Giấy, Ba Đình; `Vùng 3`: Hà Đông, Nam Từ Liêm, Thanh Xuân, Đống Đa), mỗi vùng gồm **`3` xe đầu Thái Bình + `3` xe đầu Hà Nội**, xuất bến **16 giờ tròn (`04:00–19:00`)** tạo **`96` lượt/ngày**.
- **Quy tắc điều phối mặc định:** **Tràn vùng có điều kiện** — khách vượt trần `6` ghế của một vùng được ghép sang xe vùng khác còn chỗ trong cùng khung giờ nếu tổng thời gian chuyến sau khi nhận vẫn **`≤ 160` phút**.
- **Nhu cầu & dữ liệu OSRM:** Nhu cầu Poisson **`×2.5`** ở cả 3 mức tải (`LOW` / `MEDIUM` / `HIGH`, `60` ngày × `3` kịch bản = `180` lượt mô phỏng ngày), sử dụng ma trận đường bộ OSRM thực tế `255×255` cache sẵn tại [osrm_matrix_255.npz](new/data/osrm_matrix_255.npz).

### Chạy lại thực nghiệm bản mở rộng (`new/`)

```bash
python new/code/osrm_matrix.py      # Dựng/cache ma trận OSRM thực tế 255x255
python new/code/data_generator.py   # Sinh 60 ngày dữ liệu nhu cầu x2.5
python new/code/simulate_scale.py   # Chạy 60 ngày x 3 kịch bản (96 lượt/ngày) & vẽ biểu đồ
```

### Đối chiếu kết quả 60 ngày OSRM thực tế: Gốc (`6 xe · 1×`) vs Mới (`18 xe · 3 vùng · ×2.5`)

Nguồn: [so_sanh_goc_6xe_vs_moi_18xe.csv](new/results/so_sanh_goc_6xe_vs_moi_18xe.csv) (xem thêm [bang_tong_hop_kpi_18xe.csv](new/results/bang_tong_hop_kpi_18xe.csv) và [phan_ra_3_muc_tai_18xe.csv](new/results/phan_ra_3_muc_tai_18xe.csv)):

| Chỉ số KPI (`S2`, trung bình 60 ngày) | Đơn vị | Gốc `S2` (6 xe · 1×) | Mới `S2` (18 xe · 3 vùng · ×2.5) | Chênh lệch |
| --- | --- | ---: | ---: | ---: |
| Số khách phục vụ/ngày | khách | `137.58 ± 18.64` | `381.85 ± 54.81` | **`+177.54%`** |
| Tỷ lệ đáp ứng nhu cầu | % | `76.03 ± 8.99` | `84.63 ± 7.75` | **`+11.31%`** |
| Chi phí bình quân/hành khách | đồng/khách | `127,853 ± 13,364` | `129,159 ± 15,059` | `+1.02%` |
| Quãng đường bình quân/khách | km/khách | `33.99 ± 3.50` | `33.98 ± 3.90` | `-0.04%` |
| Tỷ lệ chạy rỗng (Deadhead) | % | `6.94 ± 2.38` | `8.33 ± 2.67` | `+20.06%` |
| Hệ số lấp đầy ghế-km | % | `59.98 ± 6.58` | `58.27 ± 7.01` | `-2.84%` |
| Thời gian đi vòng trung bình | phút | `36.26 ± 4.02` | `28.18 ± 2.41` | **`-22.29%`** |
| Hệ số đi vòng trung bình | lần | `1.42 ± 0.05` | `1.32 ± 0.03` | **`-7.00%`** |
| Thời gian đi vòng P95 | phút | `73.51 ± 7.48` | `57.42 ± 4.13` | **`-21.88%`** |
| Thời gian đi vòng tối đa | phút | `99.41 ± 13.09` | `81.00 ± 10.93` | **`-18.52%`** |
| Tỷ lệ đúng chu kỳ 3 giờ | % | `20.78 ± 12.67` | `45.07 ± 15.07` | **`+116.88%`** |
| Độ trễ dây chuyền trung bình | phút | `25.61 ± 13.95` | `8.50 ± 4.64` | **`-66.81%`** |

<details>
<summary>Xem trước 5 biểu đồ kết quả bản mở rộng trong <code>new/results/</code></summary>

| So sánh Gốc 6 xe vs Mới 18 xe | Tổng km & Chi phí/khách (18 xe) |
| :---: | :---: |
| ![So sánh 6 xe vs 18 xe](new/results/chart_5_so_sanh_6xe_vs_18xe.png) | ![Biểu đồ 1 (18 xe)](new/results/chart_1_km_va_chi_phi.png) |

| Đi vòng TB & P95 (18 xe) | Đúng chu kỳ 3h & Trễ (18 xe) | Chạy rỗng & Lấp đầy (18 xe) |
| :---: | :---: | :---: |
| ![Biểu đồ 2 (18 xe)](new/results/chart_2_di_vong_hanh_khach.png) | ![Biểu đồ 3 (18 xe)](new/results/chart_3_dung_gio_va_tre.png) | ![Biểu đồ 4 (18 xe)](new/results/chart_4_hieu_suat_doi_xe.png) |

</details>

### Giao diện Web tĩnh tương tác (`web/`)

Mở trực tiếp bằng trình duyệt (không cần cài server):

- [web/index.html](web/index.html) (tạo từ [build_static_viewer.py](code/build_static_viewer.py)) — Trình phát lại 32 lượt ngày mẫu `MEDIUM_2026` qua 3 kịch bản `S0` / `S1` / `S2` kèm Timeline và Bảng 7.1.
- [web/dispatch.html](web/dispatch.html) (tạo từ [build_dispatch_console.py](code/build_dispatch_console.py)) — Bảng điều phối 6 xe trên bản đồ đường bộ (Google Maps / Carto / Esri + lộ trình OSRM thực tế), Timeline theo giờ và lọc từng xe.
- [web/dispatch_scale.html](web/dispatch_scale.html) (tạo từ [build_scale_demo.py](code/build_scale_demo.py)) — Demo tương tác 18 xe chia 3 khu vực Hà Nội tô 3 màu, nhu cầu `×2.5` và mặc định tràn vùng `≤ 160` phút.
