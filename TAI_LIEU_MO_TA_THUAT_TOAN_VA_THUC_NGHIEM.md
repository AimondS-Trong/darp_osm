# TÀI LIỆU MÔ TẢ HỆ THỐNG, THUẬT TOÁN, HÀM MỤC TIÊU VÀ KẾT QUẢ THỰC NGHIỆM DARP (THÁI BÌNH – HÀ NỘI)

> **Mục đích tài liệu:** Tổng hợp đầy đủ cơ sở toán học, hàm mục tiêu, ràng buộc, thuật toán điều phối (`S0`, `S1`, `S2`), quy trình sinh dữ liệu, hệ thống 11 chỉ số KPI và số liệu thực nghiệm 60 ngày đã kiểm chứng trên OSRM thực tế để phục vụ viết báo cáo môn Khoa học dịch vụ (INT3501).

---

## 1. Tổng quan bài toán & Hạ tầng thực nghiệm

- **Tuyến dịch vụ mô phỏng:** Xe ghép 7 chỗ đón–trả tận nơi hai chiều **TP Thái Bình cũ ↔ Nội thành Hà Nội**.
- **Đội xe cố định:** **6 xe** 7 chỗ, sức chứa tối đa **6 hành khách/xe** (`MAX_SEATS = 6`, không tính tài xế). Lúc `04:00` (`240 phút`), bố trí `3 xe` tại TP Thái Bình (`XE_TB_1`, `XE_TB_2`, `XE_TB_3`) và `3 xe` tại Nội thành Hà Nội (`XE_HN_1`, `XE_HN_2`, `XE_HN_3`).
- **Tần suất khai thác:** `1 giờ/chuyến` ở mỗi chiều từ `04:00` đến `19:00` (`16` chuyến/chiều = **32 lượt/ngày**).
- **Chu kỳ quay đầu mục tiêu:** `180 phút` (`3 giờ`)/lượt, gồm tối đa `160 phút` vận hành trên đường (`SAFE_TRIP_MIN = 160.0`) và `20 phút` nghỉ/chuẩn bị lượt ngược chiều (`TURNAROUND_PREP_MIN = 20.0`).
- **Hạ tầng kỹ thuật (Docker Compose):**
  - Container `darp-osrm-backend`: Chạy công cụ định tuyến `osrm-routed` (`--algorithm mld --max-table-size 1000`) trên cổng `5000`. Dữ liệu đường bộ trích từ `vietnam-latest.osm.pbf` (Geofabrik), cắt vùng Đồng bằng sông Hồng (`105.20, 20.00, 107.10, 21.50`) bằng `osmium-tool` và tiền xử lý qua 3 bước MLD (`osrm-extract -p /opt/car.lua`, `osrm-partition`, `osrm-customize`).
  - Container `darp-app`: Môi trường Python 3.11 + Google OR-Tools (`9.15.6755`) + Shapely + Pandas + NumPy + OpenPyXL + Matplotlib + Pytest.
  - Dữ liệu ranh giới hành chính (`data/geo/`): Trích xuất từ OpenStreetMap Nominatim gồm `tp_thai_binh.geojson` (OSM relation `R7128397` – TP Thái Bình cũ) và `noi_thanh_ha_noi.geojson` (hợp nhất 12 quận nội thành Hà Nội: Hoàn Kiếm, Ba Đình, Đống Đa, Hai Bà Trưng, Tây Hồ, Cầu Giấy, Thanh Xuân, Hoàng Mai, Long Biên, Nam Từ Liêm, Bắc Từ Liêm, Hà Đông).

---

## 2. Cơ chế sinh dữ liệu khách hàng & Ma trận thực nghiệm 60 ngày

Quá trình sinh dữ liệu được cài đặt trong `code/data_generator.py` theo cấu trúc 4 tầng để vừa phản ánh đúng thực tế giao thông, vừa đảm bảo công bằng tuyệt đối giữa các thuật toán:

### 2.1. Tập tọa độ thực tế (Spatial Pool)
- Sinh ngẫu nhiên **100 điểm** bên trong đa giác TP Thái Bình cũ và **150 điểm** bên trong đa giác 12 quận Nội thành Hà Nội.
- Toàn bộ 250 điểm được hiệu chỉnh lên mặt đường ô tô thật bằng API `/nearest` của OSRM với điều kiện khoảng cách snap `< 300 m` (thực tế max = `298.93 m`). Tập 250 điểm này được giữ cố định dùng chung cho cả 60 ngày thực nghiệm (`data/generated/point_pool.json`).
- Khoảng cách chạy thẳng (`direct_km`) và thời gian chạy thẳng (`direct_time_min`) của mọi cặp điểm đi–đến được lấy trực tiếp từ OSRM `/table`.

### 2.2. Ma trận 3 mức tải × 20 hạt giống (60 ngày test độc lập)
Hệ thống mô phỏng **60 ngày độc lập** (không gộp tháng), chia thành 3 nhóm mức tải (`seed = 2026..2045` cho mỗi mức tải):
- **LOW (`1.00`)** — 20 ngày thấp tải (trung bình `104.50` đơn/ngày, `136.25` ghế/ngày).
- **MEDIUM (`1.35`)** — 20 ngày trung bình (trung bình `142.45` đơn/ngày, `184.10` ghế/ngày).
- **HIGH (`1.70`)** — 20 ngày cao tải (trung bình `182.50` đơn/ngày, `236.80` ghế/ngày).
- **Tổng toàn bộ 60 ngày:** `8.589` đơn đặt xe (`11.143` lượt ghế khách).

### 2.3. Phân phối Poisson lệch pha theo giờ & chiều đi
Tại mỗi khung giờ $h \in \{4 \dots 19\}$ và mỗi chiều, số đơn đặt xe được sinh theo phân phối Poisson:
$$N_{h, \text{dir}} \sim \text{Poisson}\left(\lambda_{\text{gốc}}(h, \text{dir}) \times \text{LOAD\_PROFILE}\right)$$
trong đó $\lambda_{\text{gốc}}$ mô phỏng hiện tượng "thủy triều" đi làm sáng – về quê chiều:
- **Chiều `TB_TO_HN`:** Sáng `04–08h` ($\lambda=4.6$), Trưa `09–13h` ($\lambda=2.4$), Chiều `14–17h` ($\lambda=3.4$), Tối `18–19h` ($\lambda=1.8$).
- **Chiều `HN_TO_TB`:** Sáng `04–07h` ($\lambda=1.6$), Trưa `08–13h` ($\lambda=3.0$), Chiều tối `14–19h` ($\lambda=4.6$).

### 2.4. Thuộc tính từng đơn đặt xe
- **Số ghế mỗi đơn (`seats`):** Bốc theo phân phối rời rạc `[1, 2, 3]` với xác suất `[0.75, 0.20, 0.05]` (kỳ vọng `1.30` ghế/đơn; tỷ lệ thực tế qua 60 ngày là `75.98% / 18.30% / 5.72%`).
- **Thời điểm đặt vé (`booking_time_min`):** Sinh theo công thức $\max(0,\ 60h - \text{UniformInt}(65, 360))$, đảm bảo mọi đơn hợp lệ đều đặt trước giờ chạy ít nhất 65 phút.

---

## 3. Cơ chế điều phối đội xe 6 chiếc trong 1 ngày (`code/simulate_day.py`)

Hàm `simulate_single_day()` duyệt tuần tự 32 khung giờ theo thứ tự `(hour = 4..19, direction in ["TB_TO_HN", "HN_TO_TB"])`:

1. **Chọn xe khả dụng:** Trong các xe đang ở thành phố xuất phát (`origin_city`), chọn xe có thời điểm sẵn sàng `ready_time_min` nhỏ nhất (tie-break theo `car_id`).
2. **Xác định trễ dây chuyền & giờ xuất phát thực tế:**
   $$\text{cascade\_delay\_min} = \max(0,\ \text{prev\_ready\_min} - 60h)$$
   $$\text{actual\_start\_min} = \max(60h,\ \text{prev\_ready\_min})$$
3. **Chốt đơn FCFS:** Lọc đơn có $\text{booking\_time\_min} \le 60h - 60$, sắp tăng dần theo `(booking_time_min, request_id)` và nhận dần cho tới tối đa `6` ghế (đơn vượt chỗ trống còn lại chuyển sang `rejected_orders`, tiếp tục xét đơn nhỏ hơn phía sau).
4. **Xử lý lượt 0 khách (`len(accepted_orders) == 0`):**
   - Kiểm tra `need_reposition = (cars_at_dest < remaining_dest_slots)`.
   - Nếu phía bên kia còn thiếu xe cho các khung giờ còn lại trong ngày (thường là các lượt trước `17:00`), xe chạy điều rỗng sang bãi đỗ đầu kia (`DEPOT_HN` hoặc `DEPOT_TB`), tính toàn bộ quãng đường vào `deadhead_km`.
   - Nếu từ `17:00` trở đi đầu kia đã đủ xe cho các lượt còn lại, xe nghỉ tại chỗ (`total_km = 0`, `cycle_with_prep_min = 0`).
5. **Giải tuyến & cập nhật trạng thái xe:** Gọi bộ giải tương ứng (`S0`, `S1`, hoặc `S2`), kiểm chứng bằng `validator.assert_valid_trip()`. Nếu xe di chuyển sang đầu kia, cập nhật `car["city"] = dest_city`, `car["loc"] = res["end_loc"]`, và `car["ready_time_min"] = res["end_time_min"] + 20.0`.
6. **Hiệu ứng giao thông cao điểm nội thành Hà Nội:** Khi đánh giá tuyến, bất kỳ chặng nào có **cả điểm đi và điểm đến nằm trong `"HN"`** và thời điểm bắt đầu chặng `curr_time` rơi vào `[420, 540]` (`07:00–09:00`) hoặc `[990, 1140]` (`16:30–19:00`) thì thời gian chạy chặng đó bị nhân `HN_PEAK_MULTIPLIER = 1.20`.

---

## 4. Chi tiết 3 thuật toán lập tuyến & Hàm mục tiêu (S0, S1, S2)

> **Nguyên tắc bình đẳng đầu vào:** Cả `S0`, `S1`, `S2` nhận **cùng một tập đơn đã chốt FCFS** ($k$ đơn, vị trí $i \in \{0 \dots k-1\}$) và **cùng ma trận khoảng cách $d_{u,v}$ (km), thời gian $t_{u,v}$ (phút)** từ OSRM cho tập nút $V = \{0\} \cup \{1 \dots k\} \cup \{k+1 \dots 2k\}$ (trong đó `0` là `start_loc` của xe, `1+i` là điểm đón $P_i$, `1+k+i` là điểm trả $D_i$).

### 4.1. Kịch bản S0 – AS-IS: Thuật toán Tham lam Láng giềng gần nhất 2 pha (`code/as_is_solver.py`)

- **Bản chất:** Không sử dụng bộ giải tối ưu toán học; mô phỏng cách sắp tuyến trực giác của điều phối viên truyền thống.
- **Không có hàm mục tiêu toàn cục:** Tại mỗi bước chỉ tối thiểu hóa khoảng cách đường bộ tới điểm kế tiếp trong pha hiện tại (greedy local minimization).
- **Quy trình 2 pha:**
  1. **Pha Đón:** Đặt $u = 0$, $U_P = \{0 \dots k-1\}$. Lặp khi $U_P \neq \emptyset$: chọn $i^* = \arg\min_{i \in U_P} d_{u, 1+i}$ (tie-break theo chỉ số $i$), thêm `("PICKUP", i*)` vào lộ trình, đặt $u \leftarrow 1 + i^*$, loại $i^*$ khỏi $U_P$.
  2. **Pha Trả:** Giữ nguyên $u$ (là điểm đón cuối cùng), đặt $U_D = \{0 \dots k-1\}$. Lặp khi $U_D \neq \emptyset$: chọn $j^* = \arg\min_{j \in U_D} d_{u, 1+k+j}$, thêm `("DROPOFF", j*)` vào lộ trình, đặt $u \leftarrow 1 + k + j^*$, loại $j^*$ khỏi $U_D$.
- **Hạn chế:** Vì pha đón và pha trả độc lập, thứ tự đón không tương thích với thứ tự trả. Khách được đón đầu tiên có rủi ro cao bị trả cuối cùng, đẩy thời gian đi vòng P95 và Max lên rất cao.

---

### 4.2. Mô hình toán học chung cho S1 & S2 (Google OR-Tools DARP – `code/to_be_ortools_solver.py`)

Cả **S1** và **S2** giải bài toán **Dial-A-Ride Problem (DARP)** một phương tiện trên đồ thị có hướng mở gồm $2k + 2$ nút:
- Nút bắt đầu: $0$ (tại `start_loc`).
- Nút đón: $P = \{1, \dots, k\}$.
- Nút trả: $D = \{k+1, \dots, 2k\}$.
- Nút kết thúc giả: $\text{dummy\_end} = 2k + 1$ (có khoảng cách và chi phí tới mọi nút bằng `0` để xe kết thúc thực tế tại điểm trả cuối cùng).

#### Ma trận thời gian nhận thức cao điểm trong bộ giải (`eff_time_min_mat`)
Trước khi đưa vào OR-Tools:
- Nếu chiều là `HN_TO_TB` và `start_time_min` (hoặc `+15 phút`) rơi vào khung cao điểm Hà Nội, các chặng nội bộ Hà Nội (`0..k × 0..k`) được nhân `1.20`.
- Nếu chiều là `TB_TO_HN` và thời điểm ước lượng tới Hà Nội (`start_time_min + median(cross_legs) + k * 3.0`) rơi vào khung cao điểm, các chặng trả nội bộ Hà Nội (`k+1..2k × k+1..2k`) được nhân `1.20`.

#### Các biến quyết định & Chiều ràng buộc (Dimensions)
1. **Biến nhị phân cung đường $x_{u,v} \in \{0, 1\}$:** $x_{u,v} = 1$ nếu xe đi trực tiếp từ nút $u$ đến nút $v$.
2. **Chi phí cung (`ArcCost`):**
   $$c_{u,v} = \begin{cases} 0 & \text{nếu } u = 2k+1 \text{ hoặc } v = 2k+1 \\ \text{round}\left(2{,}500 \cdot d_{u,v} + 500 \cdot t^{\text{eff}}_{u,v}\right) & \text{ngược lại} \end{cases}$$
   *(Đơn vị đồng VNĐ: `FUEL_COST_PER_KM = 1,400 đ/km` + `MAINTENANCE_COST_PER_KM = 1,100 đ/km` = `COST_PER_KM = 2,500 đ/km`; `COST_PER_MIN = 500 đ/phút`. Ngoài ra, hàm đánh giá `metrics.py` cộng thêm `TOLL_PER_TRIP = 100,000 đ/lượt` phí cầu đường cao tốc khi xe lăn bánh `total_km > 0`.)*
3. **Chiều thời gian `Time` (đơn vị: `0.1 phút`, tức `decimin`):**
   - Biến tích lũy $T_u = \text{CumulVar}(u)$ biểu diễn thời điểm (tương đối từ lúc khởi hành `0`) mà xe đến nút $u$.
   - Thời gian chuyển cung $(u, v)$:
     $$\Delta T_{u,v} = \underbrace{\mathbb{1}_{1 \le u \le 2k} \cdot 30}_{\text{3.0 phút dừng đỗ tại } u} + \underbrace{\mathbb{1}_{v \neq 2k+1} \cdot \text{round}(10 \cdot t^{\text{eff}}_{u,v})}_{\text{thời gian di chuyển}}$$
     *(Lưu ý: với cung cuối $u \to 2k+1$, vẫn cộng 3.0 phút trả khách tại $u$, nhờ vậy $T_{2k+1} = \text{CumulVar}(\text{End})$ khớp chính xác tuyệt đối với `duration_min * 10` của chuyến.)*
4. **Chiều sức chứa `Capacity`:**
   - Lượng khách lên/xuống tại nút $u$: $q_{1+i} = +s_i$, $q_{1+k+i} = -s_i$, $q_0 = q_{2k+1} = 0$.
   - Ràng buộc tải tích lũy tại mọi nút: $0 \le Q_u \le 6$.

#### Hệ thống ràng buộc cứng chung
- **Ghép cặp đón–trả (`AddPickupAndDelivery`):** Mọi đơn $i \in \{0 \dots k-1\}$ đều bắt buộc được phục vụ trên cùng 1 xe và đón trước khi trả:
  $$T_{1+i} \le T_{1+k+i}$$
- **Bất biến tuyến liên tỉnh một chiều (chống quay đầu rỗng giữa chuyến):**
  $$\text{NextVar}(1+k+j) \neq (1+i) \quad \text{và} \quad T_{1+i} \le T_{1+k+j} \quad \forall i, j \in \{0 \dots k-1\}$$
  Ràng buộc này ép toàn bộ $k$ điểm đón ở tỉnh xuất phát phải hoàn tất trước khi xe vượt cao tốc sang tỉnh đến trả $k$ điểm, loại bỏ hoàn toàn hiện tượng bộ giải tách chuyến thành 2 vòng `TB -> HN -> TB -> HN` để giảm thời gian ngồi xe cho từng khách.

---

### 4.3. Kịch bản S1 – TO-BE DARP ưu tiên chi phí (`mode="S1"`)

- **Hàm mục tiêu đầy đủ:**
  $$\min Z_{\text{S1}} = \sum_{u=0}^{2k} \sum_{v=0}^{2k} \text{round}\left(2{,}500 \cdot d_{u,v} + 500 \cdot t^{\text{eff}}_{u,v}\right) x_{u,v}$$
- **Ràng buộc bổ sung:** Không có (`ride_bound = None`, không có phạt mềm `End`).
- **Ý nghĩa:** Tối thiểu hóa thuần túy chi phí vận hành của nhà xe. Trong một chuyến có 4–6 điểm đón và 4–6 điểm trả, `S1` tối ưu cả hai đầu nhưng không ngăn cản việc một khách cụ thể bị trả sau cùng và chịu đi vòng lớn nếu thứ tự đó giúp tổng km toàn xe nhỏ nhất.

---

### 4.4. Kịch bản S2 – TO-BE DARP cân bằng chi phí và chất lượng (`mode="S2"`)

- **Hàm mục tiêu đầy đủ:** Kết hợp chi phí vận hành và **phạt mềm vượt chu kỳ an toàn** (`SAFE_TRIP_MIN = 160.0 phút` $\leftrightarrow 1600$ decimin, hệ số phạt `S2_SOFT_END_PENALTY = 500` cho mỗi `0.1 phút` vượt ngưỡng, tương đương phạt `5,000 đồng/phút` trễ):
  $$\min Z_{\text{S2}} = \sum_{u=0}^{2k} \sum_{v=0}^{2k} \text{round}\left(2{,}500 \cdot d_{u,v} + 500 \cdot t^{\text{eff}}_{u,v}\right) x_{u,v} \;+\; 500 \cdot \max\left(0,\ T_{\text{End}} - 1600\right)$$
- **Ràng buộc cứng bảo vệ chất lượng hành khách (trần thời gian ngồi xe):**
  Với mỗi hành khách $i \in \{0 \dots k-1\}$, thời gian ngồi thực tế trên xe bị chặn trên theo thời gian đi thẳng $\text{direct}_i$:
  $$T_{1+k+i} - T_{1+i} \le \text{round}\left(10 \cdot \left(\alpha \cdot \text{direct}_i + \Delta\right)\right)$$
  - Ngưỡng thiết kế chuẩn: **$\alpha = 1.35$, $\Delta = 15.0\text{ phút}$** (cho phép ngồi tối đa gấp `1.35` lần đi thẳng cộng `15 phút`).
  - **Thang nới bậc dự phòng (Fallback Ladder):** Do các điểm đón–trả trên thực tế có thể rải khắp 12 quận Hà Nội khiến một chuyến 5–6 khách không tồn tại bất kỳ hoán vị nào thỏa mãn đồng thời $(1.35, 15.0)$, bộ giải thử tuần tự theo thang:
    $$(1.35,\ 15.0) \;\longrightarrow\; (1.50,\ 25.0) \;\longrightarrow\; (1.75,\ 35.0) \;\longrightarrow\; (2.00,\ 45.0) \;\longrightarrow\; \text{không ràng buộc cứng}$$
    và dừng ngay tại bậc chặt nhất đầu tiên tìm được nghiệm khả thi.

### 4.5. Cơ chế tìm kiếm của OR-Tools cho S1 & S2
- **Khởi tạo nghiệm (`FirstSolutionStrategy`):** Thử `PARALLEL_CHEAPEST_INSERTION` trước; nếu không dựng được nghiệm ban đầu dưới ràng buộc chặt của `S2`, chuyển sang `PATH_CHEAPEST_ARC` cho cùng mức $(\alpha, \Delta)$ trước khi nới sang bậc tiếp theo.
- **Tối ưu hóa cục bộ (`LocalSearchMetaheuristic`):** Chạy `GUIDED_LOCAL_SEARCH` (GLS) với `time_limit = 400 ms`/chuyến (trường hợp $k = 1$ chỉ có duy nhất một hành trình `[("PICKUP", 0), ("DROPOFF", 0)]`).

---

## 5. Công thức 11 chỉ số KPI & Trọng số hành khách (`code/metrics.py`)

Mọi chuyến sau khi giải xong đều được tính lại chính xác theo từng chặng trên ma trận OSRM gốc bằng hàm `evaluate_trip_metrics()` (áp dụng hệ số cao điểm Hà Nội `1.20x` theo thời gian thực `curr_time` tại thời điểm khởi hành từng chặng):

- **Tại mỗi chặng $(u \to v)$:**
  - `total_km += leg_km`
  - Nếu `onboard == 0`: `deadhead_km += leg_km`; ngược lại `loaded_km += leg_km`, `seat_km += onboard * leg_km`.
  - Thời điểm đến nút $v$: `pickup_time[i] = curr_time + leg_min` (nếu đón) hoặc `dropoff_time[i] = curr_time + leg_min` (nếu trả), sau đó cộng `+3.0 phút` dừng đỗ.
- **Chi phí chuyến:** $\text{operating\_cost} = 2{,}500 \cdot \text{total\_km} + 500 \cdot \text{duration\_min} + \mathbb{1}_{\text{total\_km} > 0} \cdot 100{,}000$ (gồm `1,400 đ/km` nhiên liệu + `1,100 đ/km` bảo dưỡng/hao mòn + `500 đ/phút` tài xế + `100,000 đ/lượt` phí cầu đường cao tốc khi xe lăn bánh).
- **Tổng hợp cấp ngày (`aggregate_day_metrics`, trên 32 lượt) & Trọng số ghế:**
  Mỗi đơn khách có `seats` người được lặp lại `seats` lần (`np.repeat(..., seats)`) để tính bình quân và phân vị theo từng **hành khách thực tế**:

| STT | Tên chỉ số (Mã cột) | Đơn vị | Công thức tính |
|---:|---|---|---|
| 1 | Tổng quãng đường ngày (`total_km_day`) | `km` | $\sum_{t=1}^{32} \text{total\_km}_t$ |
| 2 | Chi phí bình quân/khách (`cost_per_pax_vnd`) | `đồng/khách` | $\sum_{t=1}^{32} \text{operating\_cost}_t \; / \; \max(1, \text{served\_pax})$ |
| 3 | Tỷ lệ chạy rỗng (`deadhead_ratio_pct`) | `%` | $100 \times \sum \text{deadhead\_km}_t \; / \; \max(10^{-6}, \text{total\_km\_day})$ |
| 4 | Hệ số lấp đầy ghế-km (`seat_km_load_factor_pct`) | `%` | $100 \times \sum \text{seat\_km}_t \; / \; \max(10^{-6}, 6 \times \text{total\_km\_day})$ |
| 5 | Thời gian đi vòng trung bình (`avg_excess_ride_min`) | `phút` | Trung bình có trọng số ghế của $\max(0, \text{ride}_i - \text{direct}_i)$ |
| 6 | Hệ số đi vòng trung bình (`avg_detour_factor`) | `lần` | Trung bình có trọng số ghế của $\text{ride}_i / \max(1, \text{direct}_i)$ |
| 7 | Thời gian đi vòng P95 (`p95_excess_ride_min`) | `phút` | Phân vị thứ 95 (`np.percentile(..., 95)`) theo trọng số ghế |
| 8 | Thời gian đi vòng tối đa (`max_excess_ride_min`) | `phút` | $\max_i(\text{excess\_ride}_i)$ |
| 9 | Tỷ lệ đúng chu kỳ 3 giờ (`on_time_3h_pct`) | `%` | $100 \times \text{mean}(\mathbb{1}\{\text{cascade\_delay}_t = 0 \land \text{cycle\_with\_prep}_t \le 180\})$ |
| 10 | Độ trễ dây chuyền trung bình (`avg_cascade_delay_min`) | `phút` | $\frac{1}{32}\sum_{t=1}^{32} \text{cascade\_delay}_t$ |
| 11 | Tỷ lệ đáp ứng nhu cầu (`demand_fulfillment_pct`) | `%` | $100 \times \text{served\_pax} \; / \; \max(1, \text{served\_pax} + \text{rejected\_pax})$ |

---

## 6. Kết quả thực nghiệm & Kiểm thử đã xác nhận

### 6.1. Kết quả kiểm thử tự động (`pytest tests/test_pipeline.py -v`)
- Đạt **5/5 PASSED trong 40.20 giây** bên trong Docker `darp-app` kết nối trực tiếp `darp-osrm-backend`:
  1. `test_metrics_toy_example_exact`: Khớp tuyệt đối 100% phép tính tay 2 đơn (1 ghế & 3 ghế), cao điểm HN `1.20x`, phí cầu đường `100,000 đ/lượt` (bằng `0` khi xe nghỉ tại chỗ) và trung bình/P95 có trọng số ghế.
  2. `test_validator_catches_hard_violations`: Phát hiện chính xác lỗi vượt 6 ghế, trả trước đón và khởi hành sớm hơn `prev_ready_min`.
  3. `test_fcfs_and_consistent_s0_s1_s2_day`: Xác nhận lọc hạn đặt vé, bỏ qua đơn vượt chỗ trống còn lại và đồng nhất số khách `served_pax` giữa 3 kịch bản.
  4. `test_table_7_1_formatting`: Kiểm tra định dạng Bảng 7.1 đủ 11 KPI và 6 cột.
  5. `test_live_osrm_integration_if_running`: Kiểm thử trực tiếp API `/nearest`, `/table` của OSRM và chạy trọn 1 ngày thực `day_LOW_seed_2026.json`.

### 6.2. Bảng 7.1 — Tổng hợp kết quả 60 ngày × 3 kịch bản (180 lượt ngày, 5.760 chuyến)
*(Định dạng: $\text{Mean} \pm \text{SD}$ với `ddof=1`; nguồn: `data/results/bang_7_1_tong_hop_kpi.csv`)*

| Chỉ số KPI | Đơn vị | S0 – AS-IS | S1 – DARP ưu tiên chi phí | S2 – DARP cân bằng chất lượng | Mức thay đổi S2 so với S0 |
|---|---|---:|---:|---:|---:|
| Tổng quãng đường ngày | km | 4665.74 ± 214.48 | 4555.57 ± 191.89 | 4607.73 ± 203.69 | -1.24% |
| Chi phí bình quân/hành khách | đồng/khách | 129,022 ± 13,313 | 126,650 ± 13,450 | 127,724 ± 13,369 | -1.01% |
| Tỷ lệ chạy rỗng (Deadhead) | % | 5.75 ± 2.22 | 6.41 ± 2.33 | 6.85 ± 2.39 | +19.16% |
| Hệ số lấp đầy ghế-km | % | 61.13 ± 6.59 | 60.47 ± 6.67 | 60.05 ± 6.58 | -1.76% |
| Thời gian đi vòng trung bình | phút | 41.12 ± 4.35 | 36.74 ± 3.98 | 36.37 ± 4.05 | -11.55% |
| Hệ số đi vòng trung bình | lần | 1.48 ± 0.05 | 1.42 ± 0.05 | 1.42 ± 0.05 | -4.01% |
| Thời gian đi vòng P95 | phút | 94.42 ± 8.23 | 82.78 ± 7.05 | 75.86 ± 8.16 | -19.66% |
| Thời gian đi vòng tối đa | phút | 128.18 ± 16.49 | 111.73 ± 12.51 | 101.59 ± 13.74 | -20.74% |
| Tỷ lệ đúng chu kỳ 3 giờ | % | 19.74 ± 12.03 | 21.35 ± 12.84 | 20.78 ± 12.67 | +5.28% |
| Độ trễ dây chuyền trung bình | phút | 28.73 ± 15.16 | 23.73 ± 13.09 | 25.39 ± 13.98 | -11.63% |
| Tỷ lệ đáp ứng nhu cầu | % | 76.03 ± 8.99 | 76.03 ± 8.99 | 76.03 ± 8.99 | +0.00% |

### 6.3. Phân rã kết quả theo 3 mức tải (`LOW`, `MEDIUM`, `HIGH` — mỗi mức 20 ngày)

| Mức tải | Chỉ số KPI | Đơn vị | S0 – AS-IS | S1 – DARP chi phí | S2 – DARP cân bằng | S2 vs S0 |
|---|---|---|---:|---:|---:|---:|
| **LOW** | Tổng quãng đường ngày | km | 4448.08 ± 164.63 | 4365.90 ± 157.47 | 4405.36 ± 161.96 | -0.96% |
| **LOW** | Chi phí/hành khách | đồng/khách | 144,669 ± 7,710 | 142,545 ± 7,635 | 143,529 ± 7,632 | -0.79% |
| **LOW** | Đi vòng trung bình | phút | 36.79 ± 2.97 | 32.69 ± 2.42 | 32.34 ± 2.39 | -12.08% |
| **LOW** | Đi vòng P95 | phút | 91.09 ± 8.76 | 78.59 ± 6.94 | 71.55 ± 7.59 | -21.46% |
| **LOW** | Đúng chu kỳ 3 giờ | % | 33.28 ± 9.25 | 35.62 ± 9.85 | 34.38 ± 10.34 | +3.29% |
| **LOW** | Đáp ứng nhu cầu | % | 85.32 ± 4.34 | 85.32 ± 4.34 | 85.32 ± 4.34 | +0.00% |
| **MEDIUM** | Tổng quãng đường ngày | km | 4695.98 ± 137.47 | 4582.08 ± 124.64 | 4635.57 ± 133.30 | -1.29% |
| **MEDIUM** | Chi phí/hành khách | đồng/khách | 126,009 ± 5,473 | 123,596 ± 5,433 | 124,668 ± 5,401 | -1.06% |
| **MEDIUM** | Đi vòng trung bình | phút | 41.76 ± 3.15 | 37.30 ± 2.74 | 36.73 ± 2.95 | -12.03% |
| **MEDIUM** | Đi vòng P95 | phút | 94.69 ± 7.90 | 83.10 ± 6.06 | 77.15 ± 8.13 | -18.52% |
| **MEDIUM** | Đúng chu kỳ 3 giờ | % | 15.78 ± 5.31 | 17.50 ± 6.28 | 17.19 ± 6.61 | +8.91% |
| **MEDIUM** | Đáp ứng nhu cầu | % | 76.32 ± 4.21 | 76.32 ± 4.21 | 76.32 ± 4.21 | +0.00% |
| **HIGH** | Tổng quãng đường ngày | km | 4853.17 ± 95.08 | 4718.72 ± 85.94 | 4782.27 ± 94.05 | -1.46% |
| **HIGH** | Chi phí/hành khách | đồng/khách | 116,387 ± 5,067 | 113,808 ± 4,954 | 114,975 ± 4,868 | -1.21% |
| **HIGH** | Đi vòng trung bình | phút | 44.80 ± 2.33 | 40.24 ± 2.29 | 40.03 ± 2.32 | -10.66% |
| **HIGH** | Đi vòng P95 | phút | 97.47 ± 7.05 | 86.65 ± 5.93 | 78.87 ± 7.21 | -19.08% |
| **HIGH** | Đúng chu kỳ 3 giờ | % | 10.16 ± 5.45 | 10.94 ± 5.60 | 10.78 ± 5.87 | +6.15% |
| **HIGH** | Đáp ứng nhu cầu | % | 66.43 ± 5.11 | 66.43 ± 5.11 | 66.43 ± 5.11 | +0.00% |

---

## 7. Ý nghĩa kết luận rút ra cho Chương VII của báo cáo

1. **Hiệu quả tối ưu hóa tuyến (S1/S2 vs S0):** Việc chuyển từ tham lam Nearest Neighbor (`S0`) sang tối ưu hóa DARP bằng Google OR-Tools giúp giảm đồng thời chi phí/hành khách (`-1.01%` ở `S2`, `-1.84%` ở `S1`), rút ngắn quãng đường xe chạy (`-1.24%` ở `S2`), tăng tỷ lệ đúng chu kỳ 3 giờ (`+5.28%`) và giảm độ trễ dây chuyền (`-11.63%` ở `S2`).
2. **Giá trị cốt lõi của ràng buộc chất lượng S2 so với S1:** Dù `S1` có quãng đường thấp nhất (`4555.57` km), `S1` vẫn để thời gian đi vòng tối đa trung bình lên tới `111.73 phút` và P95 là `82.78 phút`. Trong khi đó, `S2` chỉ đánh đổi thêm khoảng `~52.2 km/ngày` (`+1.15%` so với `S1`, vẫn thấp hơn `S0` `-1.24%`) nhưng **kéo giảm mạnh P95 đi vòng xuống còn `75.86 phút` (`-19.66%` so với `S0`) và Max xuống `101.59 phút` (`-20.74%` so với `S0`)**, chứng minh tính ưu việt của mô hình cân bằng chất lượng – chi phí.
3. **Phát hiện giới hạn năng lực đội xe 6 chiếc:** Khi nhu cầu đạt mức `MEDIUM`–`HIGH` và điểm đón–trả trải rộng khắp 12 quận nội thành Hà Nội, thời gian hoàn thành một lượt đầy tải thường vượt ngưỡng `160 phút`, khiến tỷ lệ đúng chu kỳ 3 giờ giảm từ `34.38%` (`LOW`) xuống `17.19%` (`MEDIUM`) và `10.78%` (`HIGH`). Đây là cơ sở định lượng đề xuất các hướng mở rộng trong tương lai (chia vùng phục vụ Hà Nội thành cụm Đông/Tây, tăng số lượng xe giờ cao điểm hoặc áp dụng cửa sổ gom khách đa lượt).

---

## 8. Danh mục tệp dữ liệu & biểu đồ đầu ra phục vụ trích dẫn

- **Mã nguồn thuật toán:** `code/config.py`, `code/osrm_client.py`, `code/data_generator.py`, `code/metrics.py`, `code/validator.py`, `code/as_is_solver.py`, `code/to_be_ortools_solver.py`, `code/simulate_day.py`, `code/plot_charts.py`.
- **Dữ liệu đầu vào:** `data/generated/Du_Lieu_Test_Dau_Vao.xlsx`, `data/generated/summary_60_days_input.csv`, `data/generated/point_pool.csv`.
- **Bảng tổng hợp & nhật ký mẫu:** `data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`, `data/results/bang_7_1_tong_hop_kpi.csv`, `data/results/ket_qua_chi_tiet_60_ngay.csv`, `data/results/nhat_ky_32_luot_mau.csv`, `data/results/kpi_hanh_khach_mau.csv`.
- **4 biểu đồ PNG Chương VII:**
  - `data/results/chart_1_km_va_chi_phi.png` (Tổng km/ngày & Chi phí/khách)
  - `data/results/chart_2_di_vong_hanh_khach.png` (Đi vòng TB & Đi vòng P95)
  - `data/results/chart_3_dung_gio_va_tre.png` (Đúng chu kỳ 3h & Trễ dây chuyền TB)
  - `data/results/chart_4_hieu_suat_doi_xe.png` (Tỷ lệ chạy rỗng & Lấp đầy ghế-km)
