# TÀI LIỆU TỔNG KẾT THAM SỐ MÔ HÌNH & HỆ THỐNG CHỈ SỐ ĐÁNH GIÁ (KPI) DARP

> **Mục đích tài liệu:** Cung cấp bản đặc tả đầy đủ, không mơ hồ về toàn bộ **tham số đầu vào**, **tham số điều khiển thuật toán**, **chỉ số kiểm chứng ràng buộc cứng**, và **hệ thống chỉ số đánh giá (KPI) ở 4 cấp độ** (Hành khách $\to$ Chuyến $\to$ Ngày $\to$ Bảng tổng hợp 60 ngày) để AI Agent hiểu đúng bản chất toán học, hướng tối ưu và tránh sai sót khi phân tích hoặc viết báo cáo.

---

## PHẦN 1: BỘ THAM SỐ CẤU HÌNH HỆ THỐNG (`code/config.py`)

### 1.1. Tham số vận hành cố định (Giữ nguyên across S0, S1, S2)

| Tên biến trong code | Giá trị | Đơn vị | Ý nghĩa & Vai trò đánh giá |
|---|---:|---|---|
| `VEHICLES_PER_SIDE` | `3` | xe/đầu | Đội xe gồm cố định `6` xe 7 chỗ (`3` xe ở Thái Bình + `3` xe ở Hà Nội lúc `04:00`). |
| `MAX_SEATS` | `6` | ghế khách/xe | Sức chứa thương mại tối đa (không tính tài xế). Là trần cứng trong `Capacity` và mẫu số tính `seat_km_load_factor_pct`. |
| `SLOT_HOURS` | `4..19` | giờ trong ngày | `16` khung giờ/chiều $\times 2$ chiều = **`32` lượt/ngày** (từ `04:00` đến `19:00`). |
| `LOCK_BEFORE_MIN` | `60.0` | phút | Chốt danh sách FCFS trước giờ khởi hành `60 phút` (`booking_time_min <= slot_hour*60 - 60`). |
| `STOP_SERVICE_MIN` | `3.0` | phút/điểm | Thời gian dừng đón hoặc trả tại mỗi điểm dừng (cộng vào thời gian chuyến sau khi tới nút). |
| `TURNAROUND_PREP_MIN` | `20.0` | phút/lượt | Thời gian nghỉ, vệ sinh, chuẩn bị của xe sau khi trả khách cuối trước khi nhận lượt ngược chiều. |
| `TARGET_CYCLE_MIN` | `180.0` | phút | Chu kỳ quay đầu mục tiêu `3 giờ` (= thời gian chạy + `20 phút` chuẩn bị). |
| `SAFE_TRIP_MIN` | `160.0` | phút | Thời gian vận hành tối đa trên đường để kịp chu kỳ `180 phút` (`160 + 20 = 180`). |
| `DEPOT_TB` | `(20.446300, 106.336600)` | lat, lon | Bãi xe TP Thái Bình (điểm xuất phát ban đầu của `XE_TB_1..3` và đích điều rỗng về TB). |
| `DEPOT_HN` | `(20.980500, 105.841500)` | lat, lon | Bãi xe Nội thành Hà Nội (điểm xuất phát ban đầu của `XE_HN_1..3` và đích điều rỗng về HN). |
| `HN_PEAK_WINDOWS` | `[(420, 540), (990, 1140)]` | phút từ `00:00` | Khung giờ cao điểm nội thành Hà Nội: `07:00–09:00` và `16:30–19:00`. |
| `HN_PEAK_MULTIPLIER` | `1.20` | hệ số | Nhân `+20%` thời gian di chuyển cho mọi chặng có cả 2 đầu nằm trong `"HN"` khi khởi hành chặng rơi vào `HN_PEAK_WINDOWS`. |

### 1.2. Tham số chi phí kinh tế (Đã hiệu chỉnh thực tế cho xe 7 chỗ)

| Tên biến | Giá trị | Đơn vị | Vai trò |
|---|---:|---|---|
| `FUEL_CONSUMPTION_L_PER_100KM` | `7.0` | lít/100 km | Định mức tiêu hao nhiên liệu xe 7 chỗ. |
| `FUEL_PRICE_VND_PER_L` | `20,000.0` | đồng/lít | Đơn giá xăng giả định. |
| `FUEL_COST_PER_KM` | `1,400.0` | đồng/km | Chi phí nhiên liệu/km ($7 / 100 \times 20{,}000$). |
| `MAINTENANCE_COST_PER_KM` | `1,100.0` | đồng/km | Chi phí bảo dưỡng định kỳ, lốp, dầu nhớt, hao mòn theo km. |
| `COST_PER_KM` | `2,500.0` | đồng/km | Tổng biến phí theo km (`FUEL_COST_PER_KM + MAINTENANCE_COST_PER_KM`). |
| `TOLL_PER_TRIP` | `100,000.0` | đồng/lượt | Phí cầu đường cao tốc mỗi lượt chạy liên tỉnh (chỉ cộng khi `total_km > 0`). |
| `COST_PER_MIN` | `500.0` | đồng/phút | Đơn giá biến đổi theo thời gian vận hành (`30,000 đ/giờ` chi phí thời gian/tài xế). |

### 1.3. Tham số thuật toán & thực nghiệm (Phân biệt S0, S1, S2 và 60 ngày)

| Tên biến | Giá trị | Áp dụng cho | Ý nghĩa |
|---|---:|---|---|
| `S2_ALPHA` | `1.35` | `S2` | Hệ số nhân thời gian đi vòng tối đa chuẩn: $\text{Ride}_i \le 1.35 \times \text{Direct}_i + 15\text{ phút}$. |
| `S2_DELTA_MIN` | `15.0` | `S2` | Biên cộng cố định (`phút`) trong giới hạn đi vòng của hành khách. |
| `S2_FALLBACK_LADDER` | `(1.35,15) -> (1.50,25) -> (1.75,35) -> (2.00,45) -> None` | `S2` | Thang nới bậc có kiểm soát khi tập điểm đón–trả của chuyến không có nghiệm khả thi ở mức chặt hơn. |
| `S2_SOFT_END_PENALTY` | `500` | `S2` | Phạt mềm `500` đơn vị cho mỗi `0.1 phút` (`= 5,000 đồng/phút`) nếu thời gian kết thúc chuyến vượt `SAFE_TRIP_MIN = 160 phút`. |
| `time_limit_ms` | `400` | `S1`, `S2` | Thời gian tìm kiếm tối đa của metaheuristic `GUIDED_LOCAL_SEARCH` cho mỗi chuyến. |
| `LOAD_PROFILES` | `{"LOW": 1.00, "MEDIUM": 1.35, "HIGH": 1.70}` | `data_generator` | 3 mức cường độ cầu thực nghiệm nhân vào $\lambda_{\text{gốc}}$ Poisson. |
| `NUM_SEEDS` / `BASE_SEED` | `20` / `2026` | `data_generator` | `20` ngày độc lập mỗi mức tải (`seed 2026..2045`), tổng cộng `60 ngày`. |

---

## PHẦN 2: CÁC THAM SỐ ĐÁNH GIÁ CẤP HÀNH KHÁCH (`kpi_hanh_khach_mau.csv`)

Mỗi dòng tương ứng với **1 đơn hàng (`request_id`) được chấp nhận** trong chuyến (lưu ý khi tổng hợp lên cấp chuyến/ngày phải nhân trọng số `seats`):

| Cột / Tham số | Đơn vị | Công thức xác định | Ý nghĩa |
|---|---|---|---|
| `seats` | ghế | `1, 2, hoặc 3` | Số hành khách thuộc đơn. Dùng làm **trọng số** (`np.repeat(..., seats)`) khi tính `avg`, `p95`, `max`. |
| `estimated_pickup_min` | phút từ `00:00` | Thời điểm xe tới nút đón $P_i$ | Giờ đón dự kiến tài xế báo cho khách tại mốc chốt chuyến `T - 60`. |
| `estimated_dropoff_min` | phút từ `00:00` | Thời điểm xe tới nút trả $D_i$ | Giờ trả khách tại địa chỉ đến. |
| `direct_time_min` | phút | OSRM `/table` giữa $(P_i, D_i)$ | Thời gian chạy thẳng không ghép khách, làm chuẩn đối chiếu. |
| `ride_time_min` | phút | `estimated_dropoff_min - estimated_pickup_min` | Tổng thời gian thực tế khách ngồi trên xe (bao gồm các lần dừng 3 phút và chặng đón/trả khách khác). |
| `excess_ride_min` | phút | $\max(0.0,\ \text{ride\_time\_min} - \text{direct\_time\_min})$ | **Thời gian đi vòng dôi ra** của đơn khách. **Nhỏ hơn là tốt hơn.** |
| `detour_factor` | lần | $\frac{\text{ride\_time\_min}}{\max(1.0,\ \text{direct\_time\_min})}$ | **Hệ số đi vòng tương đối** (VD `1.42` = lâu hơn đi thẳng 42%). **Nhỏ hơn là tốt hơn** (lý tưởng gần `1.0`). |

---

## PHẦN 3: CÁC THAM SỐ ĐÁNH GIÁ CẤP CHUYẾN (`nhat_ky_32_luot_mau.csv`)

Mỗi ngày có `32` dòng/kịch bản (ứng với `16` giờ $\times$ `2` chiều). Các tham số cấp chuyến dùng để truy vết nguyên nhân chậm/trễ/chi phí:

### 3.1. Nhóm thời gian & quay đầu chuyến
- `scheduled_min` (`phút`): Giờ khởi hành theo lịch (`slot_hour * 60`).
- `prev_ready_min` (`phút`): Thời điểm xe được gán sẵn sàng xong lượt trước (đã cộng `20 phút` nghỉ).
- `start_time_min` (`phút`): Giờ xuất phát thực tế = $\max(\text{scheduled\_min}, \text{prev\_ready\_min})$.
- `end_time_min` (`phút`): Thời điểm hoàn thành trả khách cuối (đã cộng `3 phút` dừng đỗ tại điểm trả cuối).
- `cascade_delay_min` (`phút`): Độ trễ dây chuyền nhận từ lượt trước = $\max(0.0, \text{prev\_ready\_min} - \text{scheduled\_min})$ (bằng `0.0` nếu lượt 0 khách và xe nghỉ tại chỗ).
- `duration_min` (`phút`): Thời gian vận hành chuyến = `end_time_min - start_time_min` (hoặc `reposition_time_min` nếu điều xe rỗng).
- `cycle_with_prep_min` (`phút`): `duration_min + 20.0` (nếu có lăn bánh) hoặc `0.0` (nếu 0 khách và nghỉ tại chỗ).
- `on_time_3h` (`0` hoặc `1`): Bằng `1` khi và chỉ khi `cascade_delay_min == 0.0` **VÀ** `cycle_with_prep_min <= 180.0`.
- `repositioned` (`True`/`False`): `True` nếu xe có di chuyển sang đầu kia (có khách hoặc điều xe rỗng); `False` nếu 0 khách và nghỉ tại chỗ (từ 17h trở đi khi đầu kia đủ xe).

### 3.2. Nhóm sản lượng phục vụ, quãng đường & chi phí chuyến
- `served_orders`, `rejected_orders`: Số đơn được nhận / bị từ chối ở lượt này.
- `served_seats`, `rejected_seats`: Số ghế được phục vụ (`0..6`) / bị từ chối ở lượt này.
- `total_km` (`km`): Tổng quãng đường xe lăn bánh trong lượt.
- `deadhead_km` (`km`): Quãng đường chạy với `onboard == 0` (tiếp cận điểm đón đầu tiên hoặc chạy điều xe rỗng).
- `loaded_km` (`km`): Quãng đường chạy với `onboard >= 1` (`total_km - deadhead_km`).
- `seat_km` (`ghế·km`): $\sum_{\text{chặng}} \text{onboard}_{\text{chặng}} \times \text{leg\_km}$.
- `deadhead_ratio_pct` (`%`): $100 \times \text{deadhead\_km} / \max(10^{-6}, \text{total\_km})$.
- `seat_km_load_factor_pct` (`%`): $100 \times \text{seat\_km} / \max(10^{-6}, 6 \times \text{total\_km})$.
- `operating_cost_vnd` (`đồng`): $2{,}500 \times \text{total\_km} + 500 \cdot \text{duration\_min} + \mathbb{1}_{\text{total\_km} > 0} \cdot 100{,}000$.
- `trip_avg_excess_min`, `trip_p95_excess_min`, `trip_max_excess_min` (`phút`): Trung bình, P95 và Max thời gian đi vòng cấp chuyến (đều có trọng số `seats`).
- `stop_sequence`: Chuỗi thứ tự dừng thực tế (ví dụ `P2 -> P1 -> ... -> D2`).

---

## PHẦN 4: 11 CHỈ SỐ KPI CHÍNH THỨC CẤP NGÀY & BẢNG 7.1 (60 NGÀY)

Tệp `ket_qua_chi_tiet_60_ngay.csv` chứa `180` dòng (`60 ngày × 3 kịch bản`), và `bang_7_1_tong_hop_kpi.csv` tổng hợp thành **11 KPI chuẩn**:

| # | Mã trường (`ket_qua_chi_tiet`) | Tên KPI (Bảng 7.1) | Đơn vị | Công thức cấp ngày (32 lượt) | Hướng tốt | Ý nghĩa & Lưu ý cho AI khi phân tích |
|---:|---|---|---|---|---|---|
| 1 | `total_km_day` | **Tổng quãng đường ngày** | `km` | $\sum_{t=1}^{32} \text{total\_km}_t$ | **Nhỏ hơn tốt hơn** | Đo hiệu quả gom tuyến vật lý. `S1` thường thấp nhất; `S2` thấp hơn `S0` và nhỉnh hơn `S1` một chút để đổi lấy giảm đi vòng cho khách. |
| 2 | `cost_per_pax_vnd` | **Chi phí bình quân/hành khách** | `đồng/khách` | $\frac{\sum_{t=1}^{32} \text{operating\_cost}_t}{\max(1,\ \text{served\_pax})}$ | **Nhỏ hơn tốt hơn** | KPI kinh tế quan trọng nhất. Vì `served_pax` giống hệt nhau giữa `S0/S1/S2`, mọi mức giảm đều là tiết kiệm chi phí thật. *(Lưu ý: chi phí/khách ở `HIGH` thấp hơn `LOW` do hiệu ứng kinh tế theo quy mô khi xe đầy ghế hơn.)* |
| 3 | `deadhead_ratio_pct` | **Tỷ lệ chạy rỗng (Deadhead)** | `%` | $100 \times \frac{\sum \text{deadhead\_km}_t}{\max(10^{-6},\ \text{total\_km\_day})}$ | **Nhỏ hơn tốt hơn** *(nhưng phụ thuộc biến động liên lượt)* | **LƯU Ý QUAN TRỌNG:** Khi `S1`/`S2` thay đổi điểm trả cuối của lượt trước để tối ưu tổng tuyến hoặc tránh đi vòng, điểm xuất phát của lượt sau có thể xa điểm đón đầu hơn một chút, khiến `deadhead_ratio_pct` của `S2` (`6.85%`) hơi cao hơn `S0` (`5.75%`). Cần diễn giải đây là sự đánh đổi hợp lý vì `total_km_day` và `cost_per_pax_vnd` chung vẫn giảm! |
| 4 | `seat_km_load_factor_pct` | **Hệ số lấp đầy ghế-km** | `%` | $100 \times \frac{\sum \text{seat\_km}_t}{\max(10^{-6},\ 6 \times \text{total\_km\_day})}$ | **Cẩn trọng khi đọc** *(Không phải cứ cao hơn là tốt hơn)* | **BẪY PHÂN TÍCH HAY GẶP:** `S0` (`61.13%`) hơi cao hơn `S2` (`60.05%`) không phải vì `S0` chở nhiều khách hơn (`served_pax` bằng nhau), mà vì `S0` đi vòng đường dài hơn trong khi trên xe đang chất 5–6 khách nên `onboard * leg_km` tăng giả tạo! AI viết báo cáo tuyệt đối không được kết luận `S0` lấp đầy hiệu quả hơn `S2`. |
| 5 | `avg_excess_ride_min` | **Thời gian đi vòng trung bình** | `phút` | $\text{mean}(\text{repeat}(\text{excess\_ride}_i,\ \text{seats}_i))$ | **Nhỏ hơn tốt hơn** | Đo chất lượng trải nghiệm trung bình của toàn thể hành khách. |
| 6 | `avg_detour_factor` | **Hệ số đi vòng trung bình** | `lần` | $\text{mean}(\text{repeat}(\text{detour\_factor}_i,\ \text{seats}_i))$ | **Nhỏ hơn tốt hơn** | Chuẩn hóa độ kéo dài chuyến đi theo quãng đường gốc (`1.42` vs `1.48`). |
| 7 | `p95_excess_ride_min` | **Thời gian đi vòng P95** | `phút` | $\text{percentile}_{95}(\text{repeat}(\text{excess\_ride}_i,\ \text{seats}_i))$ | **Nhỏ hơn tốt hơn** | **KPI chất lượng dịch vụ cốt lõi của S2.** Phản ánh trải nghiệm nhóm 5% khách chịu thiệt thòi nhất (`S2` giảm `-19.71%` so với `S0`, và giảm sâu hơn `S1`). |
| 8 | `max_excess_ride_min` | **Thời gian đi vòng tối đa** | `phút` | $\max_i(\text{excess\_ride}_i)$ | **Nhỏ hơn tốt hơn** | Đo trường hợp cực đoan nhất trong ngày (`S2` giảm `-20.34%` so với `S0`). |
| 9 | `on_time_3h_pct` | **Tỷ lệ đúng chu kỳ 3 giờ** | `%` | $100 \times \frac{1}{32}\sum_{t=1}^{32} \text{on\_time\_3h}_t$ | **Lớn hơn tốt hơn** | Đo độ tin cậy vận hành liên hoàn của đội 6 xe. Cần phân tích rõ sự sụt giảm theo tải (`~34%` ở `LOW` $\to$ `~17%` ở `MEDIUM` $\to$ `~11%` ở `HIGH`) để chỉ ra nút thắt công suất đội xe 6 chiếc. |
| 10 | `avg_cascade_delay_min` | **Độ trễ dây chuyền trung bình** | `phút` | $\frac{1}{32}\sum_{t=1}^{32} \text{cascade\_delay\_min}_t$ | **Nhỏ hơn tốt hơn** | Đo mức dồn ứ chậm giờ khởi hành từ lượt này sang lượt sau (`S2` giảm `-11.09%` so với `S0`). |
| 11 | `demand_fulfillment_pct` | **Tỷ lệ đáp ứng nhu cầu** | `%` | $100 \times \frac{\text{served\_pax}}{\max(1,\ \text{served\_pax} + \text{rejected\_pax})}$ | **Lớn hơn tốt hơn** *(Bất biến giữa S0/S1/S2)* | **KIỂM ĐỊNH ĐẦU VÀO:** Bắt buộc phải bằng nhau tuyệt đối giữa `S0`, `S1`, `S2` trên từng ngày và trên 60 ngày (`76.03%`). Nếu khác nhau tức là so sánh không công bằng. |

---

## PHẦN 5: BỘ THAM SỐ KIỂM CHỨNG RÀNG BUỘC CỨNG (`code/validator.py`)

Mọi kết quả đánh giá chỉ hợp lệ khi vượt qua **100% kiểm tra độc lập (0% vi phạm)** ở từng chuyến với 6 bất biến:
1. **Ràng buộc sức chứa:** $0 \le \text{onboard} \le 6$ ở mọi điểm dừng, kết thúc chuyến $\text{onboard} = 0$.
2. **Đủ & đúng thứ tự cặp Đón–Trả:** Mỗi đơn được đón đúng 1 lần, trả đúng 1 lần, vị trí `PICKUP` luôn đứng trước `DROPOFF` (`len(stop_sequence) == 2k`).
3. **Không âm & nhất quán quãng đường:** $\text{total\_km} \ge 0$ và $0 \le \text{deadhead\_km} \le \text{total\_km}$.
4. **Tính hợp lý thời gian trên xe:** Với mọi khách, $\text{ride\_time\_min} \ge \text{direct\_time\_min} - 0.1$ (tránh sai số dữ liệu hoặc đi ngược vật lý).
5. **Tuân thủ giờ xuất phát theo lịch:** $\text{start\_time\_min} \ge \text{slot\_hour} \times 60$.
6. **Tuân thủ tính liên tục vật lý của xe:** $\text{start\_time\_min} \ge \text{prev\_ready\_min}$ (xe không thể khởi hành lượt mới khi chưa hoàn tất lượt cũ + `20 phút` chuẩn bị).

---

## PHẦN 6: QUY ƯỚC THỐNG KÊ & ĐỌC KẾT QUẢ BẢNG 7.1

1. **Thống kê mô tả trong Bảng 7.1 & Bảng phân rã 3 mức tải:**
   - Mọi giá trị trong ô kịch bản biểu diễn dưới dạng: **`Mean ± SD`** với độ lệch chuẩn mẫu **`ddof = 1`** ($n = 60$ cho Bảng 7.1 tổng hợp; $n = 20$ cho từng mức tải `LOW`, `MEDIUM`, `HIGH`).
   - Riêng `cost_per_pax_vnd` làm tròn hàng đơn vị có dấu phân cách hàng nghìn (`127,724 ± 13,369`); 10 KPI còn lại làm tròn 2 chữ số thập phân (`4607.73 ± 203.69`).
2. **Công thức cột so sánh `Mức thay đổi S2 so với S0`:**
   $$\Delta\% = \frac{\overline{\text{KPI}}_{S2} - \overline{\text{KPI}}_{S0}}{|\overline{\text{KPI}}_{S0}|} \times 100\%$$
   - Với các chỉ số "nhỏ hơn là tốt hơn" (`total_km_day`, `cost_per_pax_vnd`, `avg_excess_ride_min`, `avg_detour_factor`, `p95_excess_ride_min`, `max_excess_ride_min`, `avg_cascade_delay_min`), **dấu âm (`-`) là cải thiện tích cực**.
   - Với `on_time_3h_pct`, **dấu dương (`+`) là cải thiện tích cực**.
3. **Nguồn dữ liệu tham chiếu cho AI viết báo cáo:**
   - Số liệu tổng hợp: `data/results/bang_7_1_tong_hop_kpi.csv` & sheet `Phan_Ra_3_Muc_Tai` trong `data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`.
   - Số liệu ngày & chuyến ví dụ: `data/results/ket_qua_chi_tiet_60_ngay.csv`, `data/results/nhat_ky_32_luot_mau.csv`, `data/results/kpi_hanh_khach_mau.csv`.
   - 4 biểu đồ PNG đối chứng Chương VII: `data/results/chart_1_km_va_chi_phi.png` .. `chart_4_hieu_suat_doi_xe.png`.
