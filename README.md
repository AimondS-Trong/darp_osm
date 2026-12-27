# Hướng dẫn Mã nguồn & Thực thi — Mô phỏng Tối ưu hóa Định tuyến Xe ghép (`darp_osm`)

Kho lưu trữ này chứa toàn bộ mã nguồn, dữ liệu không gian, tập kiểm thử và giao diện trực quan hóa phục vụ bài tập lớn môn **Khoa học Dịch vụ (`INT3501 1`)** về bài toán định tuyến xe ghép liên tỉnh đón–trả tận nơi hai chiều **Thái Bình ↔ Hà Nội**.

Tài liệu này tập trung vào **cấu trúc mã nguồn, ý nghĩa từng tệp và hướng dẫn chạy lại toàn bộ thực nghiệm** cho cả hai phiên bản:
- **Bộ gốc (`code/`):** Mô hình đội xe `6` chiếc (`1` xe/khung giờ/chiều) chạy với `Google OR-Tools` và server `osrm-backend`.
- **Bộ mở rộng (`new/`):** Mô hình đội xe `18` chiếc chia `3` khu vực Hà Nội (`3` xe/vùng/đầu bến) sử dụng ma trận OSRM cache sẵn (`osrm_matrix_255.npz`).

*(Phần cơ sở lý thuyết, quy trình nghiệp vụ, công thức thuật toán và phân tích kết quả thực nghiệm được trình bày đầy đủ trong báo cáo chính.)*

---

## 1. Cây thư mục tổng quan

```text
darp_osm/
├── README.md                                   # Hướng dẫn kỹ thuật & thực thi (tệp này)
├── Dockerfile                                  # Môi trường Python 3.11 + OR-Tools + GIS + Matplotlib
├── docker-compose.yml                          # Khởi chạy 2 container: osrm-backend (:5000) & darp-app
├── requirements.txt                            # Danh sách thư viện Python cho chạy cục bộ
├── .gitignore
├── osrm_data/                                  # Script & dữ liệu bản đồ đường bộ OSM/OSRM (MLD)
│   └── build_osrm.sh
├── code/                                       # Mã nguồn bộ gốc (6 xe) & bộ sinh HTML web demo
├── data/
│   ├── geo/                                    # Ranh giới hành chính GeoJSON (Thái Bình & 12 quận HN)
│   ├── generated/                              # 250 điểm chuẩn & 60 tệp ngày đầu vào (.json/.csv/.xlsx)
│   └── results/                                # Bảng KPI (.csv/.xlsx), biểu đồ (.png) & case study
├── tests/
│   └── test_pipeline.py                        # Bộ kiểm thử Pytest cho bộ gốc (5 test case)
├── web/                                        # Giao diện web tĩnh mở trực tiếp trên trình duyệt
│   ├── index.html
│   ├── dispatch.html
│   └── dispatch_scale.html
├── new/                                        # Phiên bản mở rộng độc lập (18 xe · 3 vùng · ×2.5 khách)
│   ├── code/                                   # Mã nguồn mô phỏng 18 xe
│   ├── data/                                   # Ma trận OSRM 255×255 & 60 tệp ngày ×2.5
│   └── results/                                # Bảng KPI & biểu đồ bản mở rộng
└── *.md                                        # Tài liệu đặc tả kỹ thuật & mô tả tham số bổ sung
```

---

## 2. Ý nghĩa chi tiết từng tệp và luồng đọc mã nguồn

### 2.1. Luồng đọc mã nguồn nhanh

Để hiểu cách hệ thống hoạt động trong mã nguồn, nên đọc các mô-đun theo đúng luồng xử lý dữ liệu:

```text
config.py  ──▶  osrm_client.py / osrm_matrix.py  ──▶  data_generator.py
                                                            │
metrics.py & validator.py  ◀──  simulate_day / simulate_scale  ◀──  solvers (S0/S1/S2)
        │
        ▼
plot_charts.py / export_case_study.py / build_*.py
```

### 2.2. Hạ tầng & Bản đồ (`osrm_data/`, gốc dự án)

| Tệp | Ý nghĩa |
| :--- | :--- |
| [Dockerfile](Dockerfile) | Dựng image `Python 3.11-slim` cài sẵn `ortools`, `shapely`, `numpy`, `pandas`, `openpyxl`, `matplotlib`, `pytest` và `requests`. |
| [docker-compose.yml](docker-compose.yml) | Định nghĩa 2 service: `osrm-backend` (chạy MLD trên cổng `5000`, gắn `./osrm_data`) và `darp-app` (mount mã nguồn & dữ liệu). |
| [requirements.txt](requirements.txt) | Danh sách các gói Python cần thiết nếu chạy trực tiếp trên máy host không qua Docker. |
| [osrm_data/build_osrm.sh](osrm_data/build_osrm.sh) | Script Bash tải `vietnam-latest.osm.pbf` từ Geofabrik, tùy chọn cắt vùng Đồng bằng sông Hồng qua `osmium-tool`, sau đó chạy `osrm-extract`, `osrm-partition`, `osrm-customize`. |

### 2.3. Bộ mã nguồn gốc 6 xe (`code/` & `tests/`)

| Tệp | Ý nghĩa & Chức năng chính |
| :--- | :--- |
| [code/config.py](code/config.py) | Khai báo toàn bộ hằng số cố định: quy mô `VEHICLES_PER_SIDE = 3`, `MAX_SEATS = 6`, khung giờ `4..19`, đơn giá vận hành, ngưỡng `S2`, khung cao điểm Hà Nội và ma trận `60` ngày (`3` mức tải × `20` seed `2026..2045`). |
| [code/osrm_client.py](code/osrm_client.py) | Wrapper gọi HTTP tới `osrm-backend` (`/nearest`, `/table`), hỗ trợ `prewarm_points()` theo block và bộ nhớ đệm theo cặp tọa độ. |
| [code/data_generator.py](code/data_generator.py) | Lấy mẫu `100` điểm TP Thái Bình + `150` điểm `12` quận Hà Nội bám đường thực (`< 300 m`), sinh `60` tệp `day_*.json`, `all_orders_60_days.csv` và `Du_Lieu_Test_Dau_Vao.xlsx`. |
| [code/as_is_solver.py](code/as_is_solver.py) | Cài đặt quy tắc chốt đơn `select_orders_fcfs()` (`T - 60` phút) và bộ giải tham chiếu `S0` (Nearest Neighbor 2 pha `solve_trip_asis()`). |
| [code/to_be_ortools_solver.py](code/to_be_ortools_solver.py) | Mô hình hóa và giải bài toán định tuyến trên `Google OR-Tools` (`pywrapcp.RoutingModel`) cho kịch bản `S1` (tối ưu chi phí cung đường) và `S2` (thêm thang ràng buộc đi vòng + phạt mềm mốc `160` phút). |
| [code/simulate_day.py](code/simulate_day.py) | Điều phối tuần tự `32` lượt/ngày trên `6` xe (`simulate_single_day()`), điều rỗng cuối ngày khi cần, hỗ trợ chạy song song `60` ngày (`--mode full`) hoặc `1` ngày mẫu (`--mode sample`). |
| [code/metrics.py](code/metrics.py) | Nguồn tính toán duy nhất (Single Source of Truth) cho mọi KPI cấp chuyến, cấp ngày, bảng tổng hợp KPI và xuất tệp Excel định dạng sẵn. |
| [code/validator.py](code/validator.py) | Hàm `assert_valid_trip()` kiểm chứng độc lập sau mỗi chuyến để bảo đảm không vi phạm sức chứa, thứ tự đón–trả, bất biến 1 chiều hay thời điểm sẵn sàng của xe. |
| [code/plot_charts.py](code/plot_charts.py) | Đọc `ket_qua_chi_tiet_60_ngay.csv` và xuất `4` biểu đồ PNG đối chứng `chart_1..4_*.png`. |
| [code/export_case_study.py](code/export_case_study.py) | Trích xuất cặp chuyến 2 chiều liên tiếp trên cùng 1 xe, gọi OSRM dựng bản đồ lộ trình thực tế `S0` vs `S2` (`slide_chuyen_1/2_S0_vs_S2.png`), tệp Excel và ghi chú markdown. |
| [code/build_static_viewer.py](code/build_static_viewer.py) | Đóng gói dữ liệu mẫu và kết quả thành trang web tĩnh [web/index.html](web/index.html). |
| [code/build_dispatch_console.py](code/build_dispatch_console.py) | Sinh trang điều phối tương tác bản đồ đường bộ [web/dispatch.html](web/dispatch.html) cho mô hình 6 xe. |
| [tests/test_pipeline.py](tests/test_pipeline.py) | Gồm `5` bài test Pytest kiểm tra tính đúng đắn của `metrics`, `validator`, nhất quán đầu vào `FCFS` và kết nối tích hợp OSRM. |

### 2.4. Bộ mã nguồn mở rộng 18 xe (`new/code/`)

| Tệp | Ý nghĩa & Khác biệt chính |
| :--- | :--- |
| [new/code/config.py](new/code/config.py) | Cấu hình `18` xe (`VEHICLES_PER_ZONE_PER_SIDE = 3` × `3` vùng `Z1/Z2/Z3`), bảng ánh xạ quận vào vùng `HN_AREA_TO_ZONE`, `DEMAND_SCALE = 2.5` và `DEFAULT_ZONE_POLICY = "overflow"`. |
| [new/code/osrm_matrix.py](new/code/osrm_matrix.py) | Tính toán và lưu nén ma trận khoảng cách–thời gian thực tế `255×255` (`250` điểm mẫu + `2` bãi gốc + `3` trạm trung tâm vùng HN) vào `new/data/osrm_matrix_255.npz`; cung cấp `OSRMMatrixClient` tra cứu $O(1)$ không cần server Docker. |
| [new/code/data_generator.py](new/code/data_generator.py) | Sinh `60` ngày dữ liệu `×2.5` nhu cầu (`day_*.json`, `summary_60_days_x25.csv`), gắn nhãn `hn_zone` theo vùng và tính trước quãng đường đi thẳng từ `osrm_matrix_255.npz`. |
| [new/code/solvers.py](new/code/solvers.py) | Chứa bộ giải `S0` và bộ giải duyệt hoán vị 2 pha có cắt tỉa `solve_sequence_ortools_like()` cho từng xe vùng (`k <= 6`), tối ưu tốc độ để phục vụ bước kiểm tra tràn vùng. |
| [new/code/simulate_scale.py](new/code/simulate_scale.py) | Mô phỏng `96` lượt/ngày trên `18` xe theo quy trình 3 bước (gom cùng vùng → tràn vùng có điều kiện `<= 160` phút → giải tuyến & điều rỗng từng vùng), xuất toàn bộ CSV kết quả và gọi `plot_charts.py`. |
| [new/code/metrics.py](new/code/metrics.py) | Tính KPI mở rộng (gồm `spilled_orders`, `spilled_seats`, pha đón nội thành HN, số khách phục vụ) và tạo bảng đối chứng `so_sanh_goc_6xe_vs_moi_18xe.csv`. |
| [new/code/plot_charts.py](new/code/plot_charts.py) | Vẽ `5` biểu đồ PNG cho mô hình `18` xe (`chart_1..4` và `chart_5_so_sanh_6xe_vs_18xe.png`). |

### 2.5. Dữ liệu, Kết quả & Giao diện Web

- **`data/geo/`**: Gồm `tp_thai_binh.geojson`, `noi_thanh_ha_noi.geojson`, `noi_thanh_ha_noi_12_quan.geojson` dùng để lấy mẫu tọa độ đúng ranh giới hành chính và vẽ bản đồ.
- **`data/generated/`**: Gồm `point_pool.json/.csv` (`250` điểm), `60` tệp `day_{LOW|MEDIUM|HIGH}_seed_{2026..2045}.json`, `all_orders_60_days.csv`, `summary_60_days_input.csv`, `Du_Lieu_Test_Dau_Vao.xlsx`.
- **`data/results/`**: Gồm `bang_7_1_tong_hop_kpi.csv`, `ket_qua_chi_tiet_60_ngay.csv`, `nhat_ky_32_luot_mau.csv`, `kpi_hanh_khach_mau.csv`, `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`, `case_study_chuyen_dien_hinh.xlsx`, `SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md` và các biểu đồ/bản đồ PNG.
- **`new/data/` & `new/results/`**: Chứa `osrm_matrix_255.npz`, `60` tệp ngày `×2.5`, `bang_tong_hop_kpi_18xe.csv`, `phan_ra_3_muc_tai_18xe.csv`, `so_sanh_goc_6xe_vs_moi_18xe.csv`, `ket_qua_chi_tiet_60_ngay_18xe.csv`, `nhat_ky_96_luot_mau.csv`, `kpi_hanh_khach_mau.csv` và `chart_1..5_*.png`.
- **`web/`**:
  - [web/index.html](web/index.html): Trình xem lại `32` lượt ngày mẫu `MEDIUM` (`seed=2026`) và bảng tổng hợp KPI 6 xe.
  - [web/dispatch.html](web/dispatch.html): Bản đồ điều phối trực quan mô hình 6 xe.
  - [web/dispatch_scale.html](web/dispatch_scale.html): Demo tương tác mô hình 18 xe chia 3 vùng tô màu và tràn vùng `<= 160` phút.

---

## 3. Hướng dẫn Cài đặt & Chạy Mã nguồn

### 3.1. Chạy bộ gốc 6 xe bằng Docker Compose (Khuyến nghị)

Yêu cầu máy đã cài **Docker**, **Docker Compose** và **Bash** (trên Windows dùng Git Bash hoặc WSL để chạy script tiền xử lý bản đồ).

1. **Tiền xử lý bản đồ đường bộ OSRM (chạy 1 lần duy nhất):**
   ```bash
   bash osrm_data/build_osrm.sh
   ```
   *(Mặc định cắt vùng Đồng bằng sông Hồng theo `RRD_BBOX=105.20,20.00,107.10,21.50`. Đặt `SKIP_CROP=1 bash osrm_data/build_osrm.sh` nếu muốn build toàn bộ bản đồ Việt Nam.)*

2. **Khởi động dịch vụ Docker:**
   ```bash
   docker compose up -d
   docker compose ps
   ```
   Đợi container `osrm-backend` chuyển sang trạng thái `healthy` trên cổng `5000`.

3. **Chạy kiểm thử đơn vị & tích hợp (5 test case):**
   ```bash
   docker compose exec darp-app pytest tests/test_pipeline.py -v
   ```

4. **Sinh lại dữ liệu đầu vào 60 ngày (tùy chọn vì đã có sẵn trong `data/generated/`):**
   ```bash
   docker compose exec darp-app python code/data_generator.py
   # Thêm --force-pool nếu muốn lấy mẫu lại 250 điểm mới từ GeoJSON + OSRM
   ```

5. **Chạy mô phỏng & xuất báo cáo / biểu đồ:**
   - Chạy thử 1 ngày mẫu (xuất `nhat_ky_32_luot_mau.csv` và `kpi_hanh_khach_mau.csv`):
     ```bash
     docker compose exec darp-app python code/simulate_day.py --mode sample --profile MEDIUM --seed 2026
     ```
   - Chạy toàn bộ 60 ngày × 3 kịch bản (xuất CSV, Excel và `4` biểu đồ):
     ```bash
     docker compose exec darp-app python code/simulate_day.py --mode full
     # Tùy chọn thêm: --workers <số_luồng> --time-limit-ms 400 --skip-charts
     ```
   - Vẽ lại 4 biểu đồ từ tệp CSV kết quả đã có:
     ```bash
     docker compose exec darp-app python code/plot_charts.py
     ```
   - Xuất Case Study cặp chuyến 2 chiều & ảnh bản đồ đối chiếu `S0` vs `S2`:
     ```bash
     docker compose exec darp-app python code/export_case_study.py --profile HIGH --seed 2034 --car-id XE_HN_1
     ```
   - Dựng lại các tệp web demo trong `web/`:
     ```bash
     docker compose exec darp-app python code/build_static_viewer.py
     docker compose exec darp-app python code/build_dispatch_console.py
     ```

*(Nếu muốn chạy mã Python trực tiếp trên máy host thay cho container `darp-app`, cài `pip install -r requirements.txt`, giữ `osrm-backend` chạy ở cổng `5000` và đặt biến môi trường `OSRM_URL=http://localhost:5000`.)*

---

### 3.2. Chạy bộ mở rộng 18 xe (`new/`)

Thư mục `new/` sử dụng sẵn ma trận đường bộ thực tế đã nén trong [new/data/osrm_matrix_255.npz](new/data/osrm_matrix_255.npz), do đó **chạy trực tiếp bằng Python trên máy tính thông thường mà không cần khởi động Docker**.

1. **Cài thư viện Python (nếu chưa có):**
   ```bash
   pip install -r requirements.txt
   ```

2. **(Tùy chọn) Dựng lại ma trận OSRM `255×255` từ API OSRM:**
   ```bash
   python new/code/osrm_matrix.py
   ```

3. **(Tùy chọn) Sinh lại 60 ngày dữ liệu nhu cầu `×2.5`:**
   ```bash
   python new/code/data_generator.py
   ```

4. **Chạy đủ 60 ngày × 3 kịch bản (`96` lượt/ngày) & xuất toàn bộ CSV + 5 biểu đồ:**
   ```bash
   python new/code/simulate_scale.py
   ```
   Các tùy chọn dòng lệnh của `simulate_scale.py`:
   - `--policy overflow` *(mặc định)*: cho phép tràn vùng có điều kiện `<= 160` phút.
   - `--policy strict`: khóa cứng theo vùng, không cho phép tràn vùng.
   - `--skip-charts`: bỏ qua bước vẽ lại 5 biểu đồ PNG.

5. **Vẽ lại 5 biểu đồ bản mở rộng từ kết quả CSV đã có:**
   ```bash
   python new/code/plot_charts.py
   ```

---

### 3.3. Mở giao diện Web trực quan hóa

Không cần chạy web server, mở trực tiếp các tệp sau bằng trình duyệt:
- [web/index.html](web/index.html) — Xem lại `32` lượt ngày mẫu của bộ gốc 6 xe.
- [web/dispatch.html](web/dispatch.html) — Giao diện bản đồ điều phối 6 xe.
- [web/dispatch_scale.html](web/dispatch_scale.html) — Giao diện bản đồ điều phối 18 xe chia 3 vùng.

---

## 4. Hướng dẫn xem kết quả nhóm đã chạy (`data/results/` & `new/results/`)

Toàn bộ kết quả mô phỏng `60` ngày đã được nhóm chạy sẵn và lưu trong hai thư mục kết quả (không cần chạy lại mã nguồn vẫn có thể mở xem ngay bằng Excel, trình xem ảnh hoặc trình duyệt).

### 4.1. Kết quả bộ gốc 6 xe (`data/results/`)

Nên xem theo thứ tự từ tổng hợp đến chi tiết:

1. **Mở sổ tay Excel tổng hợp chính — [data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx](data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx) (`5` sheet):**
   - `Bang_7_1_Tong_Hop`: Bảng so sánh `11` KPI (`Mean ± SD`) giữa `S0`, `S1`, `S2` và `%` thay đổi `S2 vs S0` (tương ứng [data/results/bang_7_1_tong_hop_kpi.csv](data/results/bang_7_1_tong_hop_kpi.csv)).
   - `Phan_Ra_3_Muc_Tai`: Tách riêng bảng KPI theo `3` mức tải `LOW`, `MEDIUM`, `HIGH`.
   - `Ket_Qua_60_Ngay`: Đủ `180` dòng kết quả từng ngày (`60` ngày × `3` kịch bản; tương ứng [data/results/ket_qua_chi_tiet_60_ngay.csv](data/results/ket_qua_chi_tiet_60_ngay.csv)).
   - `Nhat_Ky_32_Luot_Mau`: Nhật ký chi tiết `32` lượt chạy của ngày mẫu (`MEDIUM`, `seed=2026`; tương ứng [data/results/nhat_ky_32_luot_mau.csv](data/results/nhat_ky_32_luot_mau.csv)), trong đó `stop_sequence` ghi thứ tự đón–trả (`P0 -> P2 -> D0...`), `cascade_delay_min` là độ trễ truyền từ lượt trước, `on_time_3h = 1` nếu đạt chu kỳ `<= 180` phút.
   - `KPI_Hanh_Khach_Mau`: Chỉ số chi tiết từng đơn khách ngày mẫu (`direct_time_min`, `ride_time_min`, `excess_ride_min`, `detour_factor`; tương ứng [data/results/kpi_hanh_khach_mau.csv](data/results/kpi_hanh_khach_mau.csv)).

2. **Xem cặp chuyến điển hình hai chiều — [data/results/case_study_chuyen_dien_hinh.xlsx](data/results/case_study_chuyen_dien_hinh.xlsx) (`4` sheet):**
   - `Tong_Quan_2_Chuyen`: Bảng so sánh cặp chuyến `07:00 TB → HN` và `10:00 HN → TB` trên xe `XE_HN_1` (`HIGH`, `seed=2034`).
   - `So_Sanh_Khach_S0_S1_S2`: Thời gian ngồi xe và đi vòng của từng khách trên cả 3 kịch bản.
   - `Lo_Trinh_Toa_Do` & `Chi_Tiet_Khach_Tung_KB`: Tọa độ từng chặng và nhật ký đón–trả chi tiết.
   - Thuyết minh tóm tắt đọc tại [data/results/SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md](data/results/SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md).

3. **Xem 6 hình ảnh trực quan hóa (`data/results/*.png`):**
   - `chart_1_km_va_chi_phi.png`, `chart_2_di_vong_hanh_khach.png`, `chart_3_dung_gio_va_tre.png`, `chart_4_hieu_suat_doi_xe.png`: 4 biểu đồ đối chứng theo 3 mức tải.
   - `slide_chuyen_1_S0_vs_S2.png`, `slide_chuyen_2_S0_vs_S2.png`: 2 bản đồ lộ trình thực tế `S0` vs `S2` tại Thái Bình và Nội thành Hà Nội.

### 4.2. Kết quả bộ mở rộng 18 xe · 3 vùng (`new/results/`)

| Tệp trong `new/results/` | Cách đọc & Nội dung chính |
| :--- | :--- |
| [new/results/bang_tong_hop_kpi_18xe.csv](new/results/bang_tong_hop_kpi_18xe.csv) | Mở bằng Excel để xem bảng tổng hợp `14` KPI trên `60` ngày giữa `S0`, `S1`, `S2` (đội `18` xe). |
| [new/results/phan_ra_3_muc_tai_18xe.csv](new/results/phan_ra_3_muc_tai_18xe.csv) | Xem hiệu năng `18` xe tách theo `LOW`, `MEDIUM`, `HIGH`. |
| [new/results/so_sanh_goc_6xe_vs_moi_18xe.csv](new/results/so_sanh_goc_6xe_vs_moi_18xe.csv) | Đối chứng trực tiếp phương án `S2` giữa bản gốc (`6` xe · `1×`) và bản mới (`18` xe · `3` vùng · `×2,5`) ở phạm vi `ALL` và từng mức tải. |
| [new/results/ket_qua_chi_tiet_60_ngay_18xe.csv](new/results/ket_qua_chi_tiet_60_ngay_18xe.csv) | `180` dòng dữ liệu từng ngày, gồm cả số lượt chạy (`active_trips`), số lượt điều rỗng (`empty_reposition_trips`), `spilled_orders`, `spilled_seats`. |
| [new/results/nhat_ky_96_luot_mau.csv](new/results/nhat_ky_96_luot_mau.csv) & [new/results/kpi_hanh_khach_mau.csv](new/results/kpi_hanh_khach_mau.csv) | Nhật ký `96` lượt và chi tiết từng khách ngày mẫu (`MEDIUM`, `seed=2026`); cột `is_spill = True` đánh dấu khách được điều phối tràn sang vùng lân cận. |
| `new/results/chart_1..5_*.png` | `4` biểu đồ KPI của `18` xe và `chart_5_so_sanh_6xe_vs_18xe.png` đối chiếu 2 mô hình. |

*(Ngoài ra có thể mở trực tiếp [web/dispatch_scale.html](web/dispatch_scale.html) trên trình duyệt để xem bản đồ trực quan mô hình 18 xe chia 3 vùng.)*

---

## 5. Quy ước định dạng dữ liệu đầu vào & đầu ra

- **Tệp ngày (`day_{LOAD}_seed_{SEED}.json`):** Chứa đối tượng JSON gồm `load_profile`, `seed` và mảng `orders` (mỗi đơn có `request_id`, `direction`, `slot_hour`, `booking_time_min`, `seats`, `pickup`, `dropoff`, `direct_km`, `direct_time_min`; riêng tệp trong `new/` có thêm trường `hn_zone`).
- **Tệp tổng hợp kết quả (`*.csv`, `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`):** Lưu bằng mã hóa `UTF-8 with BOM` (`utf-8-sig`) để mở trực tiếp trong Microsoft Excel không bị lỗi font tiếng Việt.
- **Tài liệu mô tả bổ sung trong kho lưu trữ:** [specification.md](specification.md), [TAI_LIEU_MO_TA_KICH_BAN_SINH_DU_LIEU.md](TAI_LIEU_MO_TA_KICH_BAN_SINH_DU_LIEU.md), [TAI_LIEU_MO_TA_THUAT_TOAN_VA_THUC_NGHIEM.md](TAI_LIEU_MO_TA_THUAT_TOAN_VA_THUC_NGHIEM.md), [TAI_LIEU_TONG_HOP_KET_QUA_THUC_NGHIEM.md](TAI_LIEU_TONG_HOP_KET_QUA_THUC_NGHIEM.md), [TAI_LIEU_TONG_KET_THAM_SO_VA_KPI_DANH_GIA.md](TAI_LIEU_TONG_KET_THAM_SO_VA_KPI_DANH_GIA.md).
