# DARP Xe Ghép Hai Chiều Thái Bình – Hà Nội (`final_2`)

Hệ thống mô phỏng và tối ưu điều phối xe ghép hai chiều Thái Bình ↔ Hà Nội (`TB–HN` / `HN–TB`) bằng Google OR-Tools và OSRM, so sánh quy trình cơ sở (**AS-IS / Greedy**) với mô hình tối ưu (**TO-BE / OR-Tools 2-Stage + Residual + Joint Refinement**).

---

## 1. Tổng quan & Quy mô bài toán (`final_2`)

- **Đội xe**: 16 xe (`8 TB + 8 HN`), sức chứa **6 chỗ = 6 khách/xe** (`capacity = 6`), vận hành theo khung giờ `04:00–18:00` (+ tối đa 2 giờ bù `19:00–20:00` cho đơn được hoãn).
- **Phạm vi địa lý**:
  - **Thái Bình (`TB`)**: giới hạn trong khu vực TP Thái Bình cũ (`bbox: [106.305, 20.415, 106.385, 20.485]`) với 6 cụm phường trung tâm.
  - **Hà Nội (`HN`)**: 12 quận nội thành (Hoàn Kiếm, Ba Đình, Đống Đa, Hai Bà Trưng, Tây Hồ, Cầu Giấy, Thanh Xuân, Hoàng Mai, Long Biên, Nam Từ Liêm, Bắc Từ Liêm, Hà Đông).
- **Nhu cầu (`daily_140_180`)**: **140–180 khách/ngày**, phân bổ ngẫu nhiên không đều giữa 2 chiều (`tb_hn_share_range = [0.35, 0.65]`) và nhiễu trọng số theo giờ (`slot_noise_alpha = 0.45`).
- **Chi phí vận hành**: **`2.500 VND/km`** (`cost_per_km_vnd = 2500`, `cost_per_trip_vnd = 0`).
- **Ràng buộc dịch vụ cứng (SLA)**:
  - Thời lượng mỗi chuyến tối đa **180 phút** (`trip_limit_min = 180`), thời gian nghỉ quay đầu xe **15 phút** (`turnaround_min = 15` trong benchmark).
  - Thời gian đi vòng tối đa **+45 phút** so với tuyến trực tiếp (`max_detour_min = 45`).
  - Cửa sổ đón theo khách hàng (`pickup_window_min = 45`, `pickup_tolerance_min = 10`), dừng đón `120s`, dừng trả `60s`.

---

## 2. Quy tắc điều phối & Thuật toán

### Thứ tự ưu tiên mục tiêu
1. **Tối đa hóa lượng khách phục vụ** (ưu tiên ghép chuyến **≥ 4 khách** ở lượt chính).
2. **Giảm quãng đường pha gom đón** (`pickup_distance_weight = 50`).
3. **Tăng độ thuận tiện tuyến trả & tổng thời gian** (`dropoff_distance_weight = 1`, `time_span_weight = 5`).

### Quy tắc linh hoạt hai chiều (`TB-HN` & `HN-TB`)
- **Chấp nhận chuyến ít khách ở lượt bổ sung**: đơn dư hoặc slot `< 4` khách vẫn được đón nếu có xe phù hợp (`allow_under_min_pax = true`), được nén vào số xe ít nhất nhờ chi phí cố định bổ sung (`under_min_pax_vehicle_fixed_cost = 2_000_000`).
- **Tự động điều xe rỗng bù đầu thiếu hụt**: khi một đầu còn xe nhàn rỗi vượt dự phòng (`min_origin_reserve = 1`) trong khi đầu kia thiếu so với định mức `reposition_target_dest_fleet = 8`, xe tự động di chuyển rỗng sang đầu kia.
- **Khởi hành linh hoạt**: hỗ trợ xuất phát sớm tối đa 15 phút (`pre_dispatch_min = 15`) để kịp đón vùng xa và nhận xe quay đầu trễ trong `[0, +15 phút]` (`max_start_delay_min = 15`), vẫn đảm bảo thời gian thực chạy mỗi chuyến `<= 180 phút`.
- **Hoãn chuyến sang giờ khả thi kế tiếp (tối đa 2 giờ)**: khi toàn bộ xe ở một khu vực đã hết hoặc không kịp đón trong khung hiện tại, yêu cầu được hoãn tối đa 2 khung giờ kế tiếp (`max_slot_deferrals = 2`); chỉ hủy khi không thể phục vụ trong vòng 2 giờ.

### Hai phương pháp so sánh
- **AS-IS (`solve_greedy_batch`)**: xếp khách theo thứ tự đặt chỗ (FCFS), gán lần lượt vào xe khả thi.
- **TO-BE (`solve_ortools_batch`)**:
  1. **Giai đoạn 1 (`solve_cpsat_stage1`)**: gom cụm không gian–thời gian đa điểm xuất phát bằng OR-Tools CP-SAT + tìm thứ tự chính xác từng xe.
  2. **Giai đoạn 2 (`_solve_ortools_core`)**: OR-Tools RoutingModel với Local Search (GLS) khởi tạo ấm từ phương án tốt nhất.
  3. **Lượt bổ sung & Joint Refinement**: gom phần khách dư `< 4` khách và chạy tinh chỉnh đa xe hợp nhất khi vẫn còn khách chưa phục vụ; mọi nghiệm đều qua hàm kiểm định độc lập `evaluate` / `evaluate_batch`.

---

## 3. Cấu trúc dự án

```text
darp_osm/
├── config.json              # Cấu hình đội xe, vùng địa lý, chi phí, ràng buộc và flex_rules
├── compose.yaml             # Cấu hình Docker Compose cho OSRM và Python app
├── Dockerfile               # Image Python 3.11 + OR-Tools + PyOsmium + Shapely + Folium
├── requirements.txt
├── src/
│   ├── core.py              # Mô hình dữ liệu, ma trận OSRM/synthetic, ràng buộc & kiểm định evaluate
│   ├── rules.py             # DispatchPolicy: luật ưu tiên, điều xe rỗng, hoãn chuyến 2 giờ
│   ├── solvers.py           # AS-IS Greedy và TO-BE OR-Tools (CP-SAT + RoutingModel + Joint)
│   └── main.py              # CLI: extract, generate, benchmark, sweep-fleet, map
├── tests/
│   └── test_core.py         # 13 unit test kiểm định ràng buộc, OR-Tools, điều xe rỗng và hoãn 2h
└── results/
    ├── final_1/             # Bản mốc final_1 (trước tối ưu hoãn 2h & cân bằng đội xe)
    └── final_2/             # Bản hoàn thiện final_2 (100% kịch bản đạt > 85%)
```

---

## 4. Hướng dẫn chạy bằng Docker

### Chế độ kiểm thử nhanh offline (`--synthetic`, không cần tải PBF/OSRM)

```powershell
# 1. Build image Python + OR-Tools
docker compose build app

# 2. Chạy toàn bộ 13 unit test
docker compose run --rm --no-deps app python -m unittest discover -s tests -v

# 3. Chạy bộ benchmark chuẩn (6 tổ hợp: 3 seed x 2 mức traffic, turnaround 15 phút)
docker compose run --rm --no-deps app python src/main.py benchmark --synthetic --scenarios daily_140_180 --seeds 11 22 33 --traffic 1.0 1.15 --turnaround 15 --solver-seconds 2 --output results/final_2
```

> **Lưu ý**: Chế độ `--synthetic` dùng khoảng cách đường thẳng `× 1.25` với vận tốc `55 km/h` để kiểm thử thuật toán ngoại tuyến, không thay thế số đo mạng lưới đường bộ thực từ OSRM.

### Chế độ mạng đường thực OSRM (khi cần chạy với OpenStreetMap)

```bash
# Tải bản đồ Việt Nam & dựng đồ thị OSRM MLD
docker compose --profile setup run --rm download
docker compose --profile setup run --rm prepare osrm-extract -p /opt/car.lua /data/vietnam-latest.osm.pbf
docker compose --profile setup run --rm prepare osrm-partition /data/vietnam-latest.osrm
docker compose --profile setup run --rm prepare osrm-customize /data/vietnam-latest.osrm
docker compose up -d osrm
docker compose build app

# Trích xuất POI, sinh dữ liệu, chạy benchmark và xuất bản đồ HTML
docker compose run --rm app python src/main.py extract
docker compose run --rm app python src/main.py generate --scenarios daily_140_180 --seeds 11 22 33
docker compose run --rm app python src/main.py benchmark --scenarios daily_140_180 --seeds 11 22 33 --traffic 1.0 1.15 --turnaround 15 --output results/osrm_run
docker compose run --rm app python src/main.py map --routes results/osrm_run/routes.json --scenario daily_140_180 --seed 11 --hour 7 --direction TB-HN --method ortools --output results/map_tobe.html
```

Nếu muốn lọc chính xác ranh giới quận/phường thay cho `bbox` / `approx_zones`, đặt tệp `data/areas.geojson` (FeatureCollection WGS84 với `properties.city` là `TB`/`HN` và `properties.name`) trước khi chạy `extract`.

---

## 5. Kết quả benchmark (`final_1` vs `final_2`, chế độ `--synthetic`, OR-Tools)

Số liệu ghi nhận từ `results/final_1/summary.csv` và `results/final_2/summary.csv` (`daily_140_180`, `turnaround_min = 15`, `2.500 VND/km`, `16 xe`):

| Kịch bản | `final_1` Phục vụ | `final_2` Phục vụ | Đúng khung gốc (`+0h`) | Hoãn khả thi (`+1h / +2h`) | Đón/khách `f1 → f2` | Chi phí/khách `f1 → f2` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Seed 11, `traffic=1.0` | 90.48% (152/168) | **100.00%** (168/168) | 91.67% | 14 (`9 / 5`) | 3.33 → 3.76 km | 122.959 → 118.254 đ |
| Seed 11, `traffic=1.15` | 70.24% (118/168) | **98.81%** (166/168) | 83.33% | 26 (`24 / 2`) | 3.70 → 3.76 km | 167.953 → 130.408 đ |
| Seed 22, `traffic=1.0` | 86.49% (128/148) | **97.97%** (145/148) | 83.78% | 21 (`16 / 5`) | 3.96 → 4.21 km | 131.009 → 130.037 đ |
| Seed 22, `traffic=1.15` | 75.00% (111/148) | **94.59%** (140/148) | 73.65% | 31 (`21 / 10`) | 4.01 → 4.08 km | 156.548 → 141.914 đ |
| Seed 33, `traffic=1.0` | 79.55% (140/176) | **93.75%** (165/176) | 84.09% | 17 (`12 / 5`) | 3.83 → 4.16 km | 114.965 → 113.558 đ |
| Seed 33, `traffic=1.15` | 76.70% (135/176) | **88.64%** (156/176) | 75.00% | 24 (`14 / 10`) | 3.46 → 3.68 km | 124.275 → 122.947 đ |

---

## 6. Kết quả đầu ra (`results/<run>/`)

- `summary.csv`: KPI tổng hợp theo từng ngày/seed/phương pháp (tỷ lệ phục vụ, đơn hoãn `+1h`/`+2h`, số chuyến `< 4` khách, số chuyến chạy rỗng, quãng đường đón/trả, chi phí/khách, thời gian đi vòng P90, độ cân bằng tài xế).
- `paired_comparison.csv`: so sánh theo cặp `TO-BE - AS-IS` cho từng seed.
- `config_used.json`: bản sao cấu hình dùng cho lần chạy.
- `trips.csv`, `passengers.csv`, `routes.json`, `requests.csv`, `stops.csv`: chi tiết lịch trình, trạng thái từng hành khách và tọa độ dừng (được loại trừ khỏi Git qua `.gitignore` để giữ repo gọn nhẹ).

---

## Tài liệu tham khảo

- https://download.geofabrik.de/asia/vietnam.html
- https://github.com/Project-OSRM/osrm-backend
- https://developers.google.com/optimization/routing/pickup_delivery
- https://www.openstreetmap.org/copyright (OpenStreetMap contributors, ODbL)
