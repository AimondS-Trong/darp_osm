# TÀI LIỆU TỔNG HỢP KẾT QUẢ THỰC NGHIỆM MÔ HÌNH DARP (S0 vs S1 vs S2)

> **Mục đích tài liệu:** Tổng hợp đầy đủ, có hệ thống toàn bộ số liệu kết quả đã tính toán từ các tệp đầu ra (`data/results/*.xlsx`, `*.csv`, `*.png`, `SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md`) và thống kê dữ liệu đầu vào (`data/generated/`), chuẩn hóa thành **01 tài liệu Markdown duy nhất** để AI Agent đọc và soạn thảo báo cáo khoa học / bài thuyết trình chính xác tuyệt đối.

---

## PHẦN 1: QUY MÔ BỘ DỮ LIỆU & THAM SỐ CHI PHÍ ĐÃ CHẠY THỰC NGHIỆM

### 1.1. Hạ tầng bản đồ & Tập điểm đón–trả thực tế (`point_pool.csv`)
- **Mạng lưới định tuyến:** OSRM (thuật toán MLD) trên dữ liệu OpenStreetMap (`vietnam-latest`) cắt vùng Đồng bằng sông Hồng (`105.20, 20.00, 107.10, 21.50`), áp dụng hệ số tắc đường giờ cao điểm nội thành Hà Nội `+20%` (`07:00–09:00` và `16:30–19:00`).
- **Tập điểm đón–trả cố định (`250` điểm, khởi tạo với `BASE_SEED = 2026`):**
  - **TP Thái Bình (`TB`):** `100` điểm; khoảng cách snap ra đường gần nhất trung bình `49.11 m` (tối đa `273.42 m`).
  - **Nội thành Hà Nội (`HN`, 12 quận):** `150` điểm; khoảng cách snap trung bình `41.08 m` (tối đa `298.93 m`).
- **Bãi xe (Depots):** `DEPOT_TB (20.446300, 106.336600)` và `DEPOT_HN (20.980500, 105.841500)`.

### 1.2. Thống kê bộ dữ liệu đầu vào 60 ngày (`summary_60_days_input.csv`)
Thực nghiệm chạy trên **3 mức tải × 20 hạt giống (`seed = 2026..2045`) = 60 ngày mô phỏng**, tổng cộng **`8,589` đơn hàng / `11,143` lượt ghế hành khách**. Mỗi ngày có **`32` khung giờ xuất bến** (`04:00`–`19:00`, `16` lượt/chiều × `2` chiều) phục vụ bởi đội xe cố định **`6` xe 7 chỗ** (`6` ghế khách/xe, `3` xe mỗi đầu):

| Mức tải (`load_profile`) | Hệ số Poisson | Số ngày (`seed`) | Tổng đơn 20 ngày | Số đơn TB/ngày (Min–Max) | Tổng ghế 20 ngày | Số ghế TB/ngày (Min–Max) | Ghế TB/ngày chiều `TB → HN` | Ghế TB/ngày chiều `HN → TB` |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: |
| `LOW` | `1.00` | `20` (`2026..2045`) | `2,090` | `104.50` (`91–121`) | `2,725` | `136.25` (`117–155`) | `69.10` | `67.15` |
| `MEDIUM` | `1.35` | `20` (`2026..2045`) | `2,849` | `142.45` (`125–159`) | `3,682` | `184.10` (`157–208`) | `90.45` | `93.65` |
| `HIGH` | `1.70` | `20` (`2026..2045`) | `3,650` | `182.50` (`159–198`) | `4,736` | `236.80` (`196–263`) | `118.15` | `118.65` |
| **Tổng cộng** | — | **`60` ngày** | **`8,589`** | — | **`11,143`** | — | — | — |

### 1.3. Cơ cấu chi phí & ràng buộc đã áp dụng đồng nhất cho `S0`, `S1`, `S2`
- **Biến phí quãng đường (`COST_PER_KM = 2,500 đồng/km`):** gồm chi phí nhiên liệu `1,400 đồng/km` (`7 lít/100 km × 20,000 đồng/lít`) và chi phí bảo dưỡng, lốp, hao mòn `1,100 đồng/km`.
- **Phí cầu đường cao tốc (`TOLL_PER_TRIP = 100,000 đồng/lượt`):** cộng khi xe có di chuyển (`total_km > 0`).
- **Chi phí thời gian/tài xế (`COST_PER_MIN = 500 đồng/phút`):** tương đương `30,000 đồng/giờ` chạy xe.
- **Công thức chi phí một lượt:** `operating_cost_vnd = 2,500 × total_km + 500 × duration_min + (100,000 nếu total_km > 0)`.
- **Thời gian phục vụ & quay đầu:** dừng đón/trả `3 phút/điểm`, nghỉ chuẩn bị quay đầu `20 phút/lượt`, chu kỳ mục tiêu `180 phút` (`3 giờ`, tức chạy tối đa `160 phút`).
- **Ba kịch bản đối chiếu trên 60 ngày (tổng `180` lượt chạy ngày):**
  - `S0 – AS-IS`: Chốt đơn FCFS + xếp lộ trình tham lam Nearest Neighbor (đón hết rồi trả hết gần nhất từng bước).
  - `S1 – DARP ưu tiên chi phí`: OR-Tools Routing (`GUIDED_LOCAL_SEARCH`, `400 ms/chuyến`), tối ưu tối đa hàm chi phí km + thời gian + cầu đường.
  - `S2 – DARP cân bằng chất lượng`: OR-Tools Routing (`GUIDED_LOCAL_SEARCH`, `400 ms/chuyến`), giữ mục tiêu chi phí đồng thời áp trần đi vòng cho từng khách ($\text{Ride}_i \le 1.35 \times \text{Direct}_i + 15\text{ phút}$ kèm thang nới có kiểm soát) và phạt mềm `5,000 đồng/phút` nếu chuyến vượt mốc `160 phút`.

---

## PHẦN 2: KẾT QUẢ TỔNG HỢP TOÀN CỤC 60 NGÀY (BẢNG 7.1 & TỶ LỆ THẮNG)

### 2.1. Bảng 7.1 — Tổng hợp 11 KPI chính (`mean ± std` trên `60` ngày mô phỏng)
*(Nguồn: `bang_7_1_tong_hop_kpi.csv` và sheet `Bang_7_1_Tong_Hop` trong `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`)*

| Chỉ số KPI | Đơn vị | `S0 – AS-IS` | `S1 – DARP ưu tiên chi phí` | `S2 – DARP cân bằng chất lượng` | Thay đổi `S1` vs `S0` | Thay đổi `S2` vs `S0` | Thay đổi `S2` vs `S1` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tổng quãng đường ngày** | `km` | `4665.74 ± 214.48` | `4555.57 ± 191.89` | `4607.73 ± 203.69` | **`-2.36%`** | **`-1.24%`** | `+1.15%` |
| **Chi phí bình quân/hành khách** | `đồng/khách` | `129,022 ± 13,313` | `126,650 ± 13,450` | `127,724 ± 13,369` | **`-1.84%`** | **`-1.01%`** | `+0.85%` |
| **Tỷ lệ chạy rỗng (Deadhead)** | `%` | `5.75 ± 2.22` | `6.41 ± 2.33` | `6.85 ± 2.39` | `+11.47%` | `+19.16%` | `+6.90%` |
| **Hệ số lấp đầy ghế-km** | `%` | `61.13 ± 6.59` | `60.47 ± 6.67` | `60.05 ± 6.58` | `-1.08%` | `-1.76%` | `-0.69%` |
| **Thời gian đi vòng trung bình** | `phút` | `41.12 ± 4.35` | `36.74 ± 3.98` | `36.37 ± 4.05` | `-10.64%` | **`-11.55%`** | `-1.02%` |
| **Hệ số đi vòng trung bình** | `lần` | `1.48 ± 0.05` | `1.42 ± 0.05` | `1.42 ± 0.05` | `-3.71%` | **`-4.01%`** | `-0.31%` |
| **Thời gian đi vòng P95** | `phút` | `94.42 ± 8.23` | `82.78 ± 7.05` | `75.86 ± 8.16` | `-12.33%` | **`-19.66%`** | **`-8.36%`** |
| **Thời gian đi vòng tối đa** | `phút` | `128.18 ± 16.49` | `111.73 ± 12.51` | `101.59 ± 13.74` | `-12.83%` | **`-20.74%`** | **`-9.07%`** |
| **Tỷ lệ đúng chu kỳ 3 giờ** | `%` | `19.74 ± 12.03` | `21.35 ± 12.84` | `20.78 ± 12.67` | **`+8.18%`** | **`+5.28%`** | `-2.68%` |
| **Độ trễ dây chuyền trung bình** | `phút` | `28.73 ± 15.16` | `23.73 ± 13.09` | `25.39 ± 13.98` | **`-17.42%`** | **`-11.63%`** | `+7.00%` |
| **Tỷ lệ đáp ứng nhu cầu** | `%` | `76.03 ± 8.99` | `76.03 ± 8.99` | `76.03 ± 8.99` | `+0.00%` | `+0.00%` | `+0.00%` |

### 2.2. Các chỉ số quy mô ngày bổ trợ (`ket_qua_chi_tiet_60_ngay.csv`)

| Chỉ số bổ trợ (trung bình 60 ngày) | Đơn vị | `S0` | `S1` | `S2` | Chênh `S1` vs `S0` | Chênh `S2` vs `S0` |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **Tổng chi phí vận hành/ngày** | `đồng/ngày` | `17,512,319 ± 758,614` | `17,183,024 ± 691,354` | `17,332,676 ± 725,733` | **`-329,295 đ` (`-1.88%`)** | **`-179,643 đ` (`-1.03%`)** |
| **Quãng đường tiết kiệm/ngày** | `km/ngày` | `4,665.74` | `4,555.57` | `4,607.73` | **`-110.17 km/ngày`** | **`-58.01 km/ngày`** |
| **Quãng đường rỗng (`total_deadhead_km`)** | `km/ngày` | `265.57 ± 94.00` | `289.57 ± 97.14` | `313.18 ± 100.13` | `+24.00 km` (`+9.04%`) | `+47.61 km` (`+17.93%`) |
| **Tổng ghế-km (`total_seat_km`)** | `ghế·km/ngày` | `17,182.54 ± 2,516.01` | `16,591.27 ± 2,408.84` | `16,669.27 ± 2,449.30` | `-591.27` (`-3.44%`) | `-513.26` (`-2.99%`) |
| **Số khách được phục vụ (`served_pax`)** | `khách/ngày` | `137.58 ± 18.64` | `137.58 ± 18.64` | `137.58 ± 18.64` | `0` | `0` |
| **Số khách bị từ chối do hết chỗ (`rejected_pax`)** | `khách/ngày` | `48.13 ± 27.64` | `48.13 ± 27.64` | `48.13 ± 27.64` | `0` | `0` |

### 2.3. Tỷ lệ ngày chiến thắng (Win-rate trên `60` ngày ghép cặp cùng `seed`)
- **`S1` thắng `S0` về tổng chi phí ngày:** **`60 / 60` ngày (`100.0%`)**.
- **`S1` thắng `S0` về tổng quãng đường ngày:** **`60 / 60` ngày (`100.0%`)**.
- **`S2` thắng `S0` về tổng chi phí & tổng km ngày:** **`56 / 60` ngày (`93.3%`)**.
- **`S2` thắng `S0` về độ trễ dây chuyền trung bình:** **`54 / 60` ngày (`90.0%`)**.
- **`S2` thắng `S0` về thời gian đi vòng trung bình, P95 và Max:** **`60 / 60` ngày (`100.0%`)** trên cả 3 chỉ số.
- **`S2` thắng `S1` về kiểm soát đi vòng cực đoan:** tốt hơn ở **`55 / 60` ngày (`91.7%`)** cho `P95` và **`46 / 60` ngày (`76.7%`)** cho `Max`.

---

## PHẦN 3: PHÂN RÃ KẾT QUẢ THEO 3 MỨC TẢI (`LOW`, `MEDIUM`, `HIGH`)

*(Nguồn: sheet `Phan_Ra_3_Muc_Tai` trong `Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx` và `ket_qua_chi_tiet_60_ngay.csv`)*

### 3.1. Bảng đầy đủ 33 dòng KPI theo từng mức tải (`20` ngày mỗi mức)

| Mức tải | Chỉ số KPI | Đơn vị | `S0 – AS-IS` | `S1 – DARP ưu tiên chi phí` | `S2 – DARP cân bằng chất lượng` | Mức thay đổi `S2` vs `S0` |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `LOW` | Tổng quãng đường ngày | `km` | `4448.08 ± 164.63` | `4365.90 ± 157.47` | `4405.36 ± 161.96` | `-0.96%` |
| `LOW` | Chi phí bình quân/hành khách | `đồng/khách` | `144,669 ± 7,710` | `142,545 ± 7,635` | `143,529 ± 7,632` | `-0.79%` |
| `LOW` | Tỷ lệ chạy rỗng (Deadhead) | `%` | `7.72 ± 2.36` | `8.40 ± 2.50` | `8.84 ± 2.59` | `+14.50%` |
| `LOW` | Hệ số lấp đầy ghế-km | `%` | `53.45 ± 2.95` | `52.74 ± 2.94` | `52.39 ± 2.83` | `-1.97%` |
| `LOW` | Thời gian đi vòng trung bình | `phút` | `36.79 ± 2.97` | `32.69 ± 2.42` | `32.34 ± 2.39` | `-12.08%` |
| `LOW` | Hệ số đi vòng trung bình | `lần` | `1.43 ± 0.03` | `1.38 ± 0.03` | `1.37 ± 0.03` | `-3.91%` |
| `LOW` | Thời gian đi vòng P95 | `phút` | `91.09 ± 8.76` | `78.59 ± 6.94` | `71.55 ± 7.59` | `-21.46%` |
| `LOW` | Thời gian đi vòng tối đa | `phút` | `124.16 ± 17.02` | `105.00 ± 12.58` | `95.20 ± 14.84` | `-23.33%` |
| `LOW` | Tỷ lệ đúng chu kỳ 3 giờ | `%` | `33.28 ± 9.25` | `35.62 ± 9.85` | `34.38 ± 10.34` | `+3.29%` |
| `LOW` | Độ trễ dây chuyền trung bình | `phút` | `12.57 ± 4.62` | `10.09 ± 3.64` | `11.01 ± 4.25` | `-12.44%` |
| `LOW` | Tỷ lệ đáp ứng nhu cầu | `%` | `85.32 ± 4.34` | `85.32 ± 4.34` | `85.32 ± 4.34` | `+0.00%` |
| `MEDIUM` | Tổng quãng đường ngày | `km` | `4695.98 ± 137.47` | `4582.08 ± 124.64` | `4635.57 ± 133.30` | `-1.29%` |
| `MEDIUM` | Chi phí bình quân/hành khách | `đồng/khách` | `126,009 ± 5,473` | `123,596 ± 5,433` | `124,668 ± 5,401` | `-1.06%` |
| `MEDIUM` | Tỷ lệ chạy rỗng (Deadhead) | `%` | `4.98 ± 1.57` | `5.64 ± 1.75` | `6.10 ± 1.83` | `+22.42%` |
| `MEDIUM` | Hệ số lấp đầy ghế-km | `%` | `62.05 ± 2.81` | `61.32 ± 2.89` | `60.91 ± 2.84` | `-1.84%` |
| `MEDIUM` | Thời gian đi vòng trung bình | `phút` | `41.76 ± 3.15` | `37.30 ± 2.74` | `36.73 ± 2.95` | `-12.03%` |
| `MEDIUM` | Hệ số đi vòng trung bình | `lần` | `1.49 ± 0.04` | `1.43 ± 0.03` | `1.42 ± 0.03` | `-4.23%` |
| `MEDIUM` | Thời gian đi vòng P95 | `phút` | `94.69 ± 7.90` | `83.10 ± 6.06` | `77.15 ± 8.13` | `-18.52%` |
| `MEDIUM` | Thời gian đi vòng tối đa | `phút` | `130.51 ± 17.03` | `112.81 ± 10.91` | `104.55 ± 12.09` | `-19.89%` |
| `MEDIUM` | Tỷ lệ đúng chu kỳ 3 giờ | `%` | `15.78 ± 5.31` | `17.50 ± 6.28` | `17.19 ± 6.61` | `+8.91%` |
| `MEDIUM` | Độ trễ dây chuyền trung bình | `phút` | `28.93 ± 8.56` | `23.80 ± 7.31` | `25.38 ± 8.27` | `-12.28%` |
| `MEDIUM` | Tỷ lệ đáp ứng nhu cầu | `%` | `76.32 ± 4.21` | `76.32 ± 4.21` | `76.32 ± 4.21` | `+0.00%` |
| `HIGH` | Tổng quãng đường ngày | `km` | `4853.17 ± 95.08` | `4718.72 ± 85.94` | `4782.27 ± 94.05` | `-1.46%` |
| `HIGH` | Chi phí bình quân/hành khách | `đồng/khách` | `116,387 ± 5,067` | `113,808 ± 4,954` | `114,975 ± 4,868` | `-1.21%` |
| `HIGH` | Tỷ lệ chạy rỗng (Deadhead) | `%` | `4.56 ± 1.08` | `5.20 ± 1.13` | `5.63 ± 1.14` | `+23.47%` |
| `HIGH` | Hệ số lấp đầy ghế-km | `%` | `67.89 ± 2.67` | `67.36 ± 2.74` | `66.86 ± 2.67` | `-1.52%` |
| `HIGH` | Thời gian đi vòng trung bình | `phút` | `44.80 ± 2.33` | `40.24 ± 2.29` | `40.03 ± 2.32` | `-10.66%` |
| `HIGH` | Hệ số đi vòng trung bình | `lần` | `1.52 ± 0.03` | `1.46 ± 0.03` | `1.46 ± 0.03` | `-3.90%` |
| `HIGH` | Thời gian đi vòng P95 | `phút` | `97.47 ± 7.05` | `86.65 ± 5.93` | `78.87 ± 7.21` | `-19.08%` |
| `HIGH` | Thời gian đi vòng tối đa | `phút` | `129.86 ± 15.47` | `117.38 ± 11.22` | `105.02 ± 12.46` | `-19.13%` |
| `HIGH` | Tỷ lệ đúng chu kỳ 3 giờ | `%` | `10.16 ± 5.45` | `10.94 ± 5.60` | `10.78 ± 5.87` | `+6.15%` |
| `HIGH` | Độ trễ dây chuyền trung bình | `phút` | `44.69 ± 8.71` | `37.29 ± 8.71` | `39.78 ± 9.21` | `-10.99%` |
| `HIGH` | Tỷ lệ đáp ứng nhu cầu | `%` | `66.43 ± 5.11` | `66.43 ± 5.11` | `66.43 ± 5.11` | `+0.00%` |

### 3.2. Tóm tắt mức tiết kiệm tuyệt đối & phục vụ khách theo từng mức tải

| Mức tải | Phục vụ TB/ngày | Bị từ chối TB/ngày | Tổng chi phí ngày `S0` (đ) | Tiết kiệm ngày `S1` vs `S0` | Tiết kiệm ngày `S2` vs `S0` | Cắt km ngày `S1` / `S2` |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `LOW` | `116.05 ± 8.72` | `20.20 ± 7.00` | `16,730,854` | `-246,130 đ` (`-1.47%`) | `-131,693 đ` (`-0.79%`) | `-82.18 km` / `-42.72 km` |
| `MEDIUM` | `140.15 ± 8.57` | `43.95 ± 10.20` | `17,618,974` | `-338,439 đ` (`-1.92%`) | `-187,482 đ` (`-1.06%`) | `-113.90 km` / `-60.41 km` |
| `HIGH` | `156.55 ± 7.47` | `80.25 ± 17.16` | `18,187,129` | `-403,316 đ` (`-2.22%`) | `-219,754 đ` (`-1.21%`) | `-134.44 km` / `-70.89 km` |

**Quy luật rút ra theo mức tải:** Khi mật độ cầu tăng từ `LOW` → `HIGH`, đội `6` xe tiến tới bão hòa (tỷ lệ đáp ứng giảm từ `85.32%` xuống `66.43%`, độ trễ dây chuyền ở `S0` tăng vọt từ `12.57 phút` lên `44.69 phút`). Lúc này **biên lợi ích tối ưu hóa của OR-Tools ngày càng lớn**: mức tiết kiệm km của `S1` tăng từ `-1.85%` (`LOW`) lên **`-2.77%` (`HIGH`, tương đương `-134.44 km/ngày` và `-403,316 đ/ngày`)**, còn `S2` cắt liên tục từ `-0.96%` lên **`-1.46%`** km trong khi giữ đi vòng P95 ở mức `78.87 phút` (giảm `18.6 phút` so với `97.47 phút` của `S0`).

---

## PHẦN 4: LUẬN ĐIỂM PHÂN TÍCH ĐÁNH ĐỔI (TRADE-OFF) CHO AI AGENT

Để tránh hiểu nhầm khi viết nhận xét trong báo cáo, AI Agent cần nắm 3 cơ chế toán học thực tế phía sau các con số trên:

1. **Đánh đổi giữa `S1` (thuần chi phí) và `S2` (cân bằng chất lượng):**
   - `S1` thắng `S0` về **chi phí/km ở `60/60` ngày** (`-2.36%` km, `-329,295 đ/ngày`, giảm trễ dây chuyền mạnh nhất `-17.42%`). Tuy nhiên, vì không ràng buộc độ dài đi vòng cá nhân, `S1` có thể đón 1 khách ở đầu cụm rồi giữ khách đó tới cuối mới trả, khiến trần đi vòng `P95` vẫn ở mức `82.78 phút` và `Max` là `111.73 phút`.
   - `S2` chấp nhận trả thêm bình quân **`~52.2 km/ngày`** (`+1.15%` so với `S1`, tức thêm `~149,652 đ/ngày` cho cả đội `6` xe hay `+1,074 đ/khách`) để đổi lấy bước nhảy vọt về trải nghiệm hành khách: kéo **đi vòng P95 xuống `75.86 phút` (`-19.66%` vs `S0`, `-8.36%` vs `S1`)** và **đi vòng Max xuống `101.59 phút` (`-20.74%` vs `S0`, `-9.07%` vs `S1`)**. Đây là lý do thực tế khuyến nghị dùng `S2` cho vận hành thương mại.
2. **Vì sao `Tỷ lệ chạy rỗng (Deadhead)` của `S1`/`S2` cao hơn `S0` (`6.41%` và `6.85%` vs `5.75%`)?**
   - Trong `code/metrics.py`, `deadhead_km` là quãng đường xe chạy khi trên xe chưa có khách (`onboard == 0`, tức chặng từ bãi/điểm dừng trước tới điểm đón đầu tiên `P_first`, cộng thêm lượt điều xe rỗng không khách).
   - `S0` (Nearest Neighbor) luôn lao tới điểm đón gần vị trí hiện tại nhất nên đoạn rỗng ban đầu rất ngắn (`265.57 km/ngày`), nhưng sau đó phải chạy zích-zắc khi đã chở khách. Ngược lại, `S1`/`S2` chủ động đi rỗng thêm trung bình `24–48 km/ngày` (`+9%` đến `+18%`) để vươn ra đón khách ở rìa xa trước rồi gom một mạch về cửa ngõ cao tốc. Kết hợp tử số tăng nhẹ và mẫu số `total_km_day` giảm, tỷ lệ `deadhead_ratio_pct` tăng dù **tổng km toàn ngày thực chất giảm**.
3. **Vì sao `Hệ số lấp đầy ghế-km` giảm nhẹ (`61.13%` → `60.47%` → `60.05%`) và `Tỷ lệ đáp ứng nhu cầu` giữ nguyên (`76.03%`)?**
   - Thực nghiệm cố định chung tập đơn nhận theo luật FCFS (`served_pax = 137.58 khách/ngày` ở cả 3 kịch bản) nhằm cô lập thuần túy hiệu quả của **thuật toán định tuyến**.
   - `seat_km` bằng tổng `số ghế ngồi trên xe × km từng chặng có khách`. Ở `S0`, khách phải ngồi trên xe chạy lòng vòng nhiều hơn nên `total_seat_km` bị đội lên tới `17,182.5 ghế·km/ngày`. Khi `S1`/`S2` cắt ngắn quãng đường khách bị kéo đi vòng, `total_seat_km` giảm nhanh hơn tốc độ giảm tổng km xe (`-3.44%`/`-2.99%` so với `-2.36%`/`-1.24%`), kéo `seat_km / (6 × total_km)` hạ nhẹ `~1` điểm %. Như vậy ở đây, **ghế-km giảm là biểu hiện của giảm đi vòng thừa chứ không phải vắng khách hơn**.

---

## PHẦN 5: KẾT QUẢ CHI TIẾT NGÀY MẪU (`MEDIUM`, `seed = 2026`, `32` LƯỢT)

*(Nguồn: `nhat_ky_32_luot_mau.csv` và `kpi_hanh_khach_mau.csv`)*

Ngày `MEDIUM, seed=2026` có **`118` đơn / `143` khách được phục vụ**, `53` khách bị từ chối do đầy chỗ tại các giờ cao điểm (`demand_fulfillment_pct = 72.96%`).

### 5.1. Tổng quan toàn ngày mẫu `MEDIUM, seed=2026`

| Chỉ số ngày mẫu (`32` lượt) | `S0` | `S1` | `S2` | Ghi chú |
| --- | ---: | ---: | ---: | --- |
| **Tổng km ngày** (`km`) | `4,692.92` | `4,620.62` | `4,705.28` | `S1` giảm `-72.30 km` vs `S0` |
| **Km rỗng (`deadhead_km`)** | `279.40` | `295.00` | `351.07` | Có đúng `1` chuyến điều rỗng không khách |
| **Tổng chi phí ngày** (`đồng`) | `17,649,342` | `17,424,042` | `17,679,448` | `S1` tiết kiệm `-225,300 đ` ngày mẫu |
| **Chi phí / khách** (`đồng`) | `123,422` | `121,846` | `123,633` | — |
| **Đi vòng TB** (`phút`) | `43.11` | `39.16` | `38.68` | `S2` thấp nhất (`-4.44 phút`) |
| **Đi vòng P95** (`phút`) | `98.35` | `87.86` | `81.65` | `S2` giảm **`-16.70 phút`** vs `S0` |
| **Đi vòng Max** (`phút`) | `113.93` | `137.98` | `100.22` | Minh họa điểm yếu của `S1` khi không chặn trần detour |
| **Độ trễ dây chuyền TB** (`phút`) | `34.73` | `30.16` | `34.71` | `22/32` chuyến có độ trễ khởi hành `> 0` ở cả 3 kịch bản |
| **Số chuyến đạt chu kỳ 3 giờ** | `3 / 32` (`9.38%`) | `3 / 32` (`9.38%`) | `2 / 32` (`6.25%`) | — |

### 5.2. Điểm nổi bật trong nhật ký 32 lượt & 143 hành khách ngày mẫu
- **Chuyến điều rỗng bắt buộc (`05:00 HN_TO_TB`, xe `XE_HN_2`):** `0` đơn khách, xe chạy rỗng `98.589 km` từ bãi Hà Nội về bãi Thái Bình để cân bằng đầu xe (`operating_cost_vnd = 384,631 đồng` giống nhau ở cả `S0`, `S1`, `S2`).
- **Đỉnh trễ dây chuyền cuối chiều (`17:00 TB_TO_HN`):** ở `S0`, xe `XE_HN_2` bị trễ khởi hành **`124.54 phút`** (`19:05` mới chạy thay vì `17:00`, về tới HN lúc `20:56`); ở `S1` độ trễ đỉnh của `XE_HN_2` hạ xuống **`93.76 phút`** (giảm `30.78 phút`); ở `S2` đỉnh trễ là `111.23 phút` trên `XE_TB_3`.
- **Phân bố khách chịu đi vòng nặng:** Số ghế hành khách phải đi vòng `> 75 phút` giảm mạnh từ **`24` khách (`S0`)** xuống **`17` khách (`S1`)** và chỉ còn **`11` khách (`S2`)** — giảm hơn một nửa số khách bị đi vòng quá dài (`> 90 phút`: `S0 = 9`, `S1 = 6`, `S2 = 7`; ngày này cho thấy rõ lý do cần `S2` khi `S1` đẩy 1 khách lên `Max = 137.98 phút`, cao hơn cả `S0` là `113.93 phút`, còn `S2` khống chế còn `100.22 phút`).

---

## PHẦN 6: CASE STUDY ĐIỂN HÌNH 2 CHIỀU TRÊN CÙNG XE `XE_HN_1` (`HIGH`, `seed = 2034`)

*(Nguồn: `SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md`, `case_study_chuyen_dien_hinh.xlsx`, `slide_chuyen_1_S0_vs_S2.png`, `slide_chuyen_2_S0_vs_S2.png`)*

Đây là cặp chuyến **full tải tối đa `6/6` ghế cả hai chiều liền kề** trên **cùng một xe `XE_HN_1`**:
- **Chuyến 1 (`07:00 TB_TO_HN`):** `6` đơn / `6` khách.
- **Chuyến 2 nối tiếp (`10:00 HN_TO_TB`):** `5` đơn / `6` khách (xe trả khách cuối Chuyến 1 tại `HN_028` Quận Hà Đông, nghỉ `20` phút rồi xuất phát đón khách Chuyến 2).

### 6.1. Bảng tổng hợp KPI Chuyến 1, Chuyến 2 và Tổng chu kỳ 2 chiều

| Chuyến | Kịch bản | Đơn / Khách | Trễ dây chuyền | Giờ thực tế (`HH:MM`) | Thời gian chạy (`phút`) | Tổng km (`km rỗng`) | Chi phí (`đồng`) | Đi vòng TB / P95 / Max (`phút`) | Thứ tự dừng |
| --- | --- | :---: | ---: | :---: | ---: | ---: | ---: | --- | --- |
| Chuyến 1 (`07:00 TB→HN`) | `S0` | `6 / 6` | `0.0` | `07:00 → 10:26` | `206.22` | `167.704` (`0.746`) | `622,369` | `52.15` / `88.02` / `88.64` | `P0 -> P4 -> P3 -> P1 -> P5 -> P2 -> D1 -> D4 -> D2 -> D3 -> D0 -> D5` |
| Chuyến 1 (`07:00 TB→HN`) | `S1` | `6 / 6` | `0.0` | `07:00 → 10:21` | `200.62` | `154.374` (`0.746`) | `586,247` | `54.84` / `91.16` / `99.29` | `P0 -> P4 -> P5 -> P2 -> P1 -> P3 -> D1 -> D0 -> D4 -> D3 -> D2 -> D5` |
| Chuyến 1 (`07:00 TB→HN`) | `S2` | `6 / 6` | `0.0` | `07:00 → 10:18` | `197.95` | `155.806` (`0.746`) | `588,492` | `51.59` / `66.99` / `67.10` | `P4 -> P0 -> P3 -> P1 -> P2 -> P5 -> D1 -> D0 -> D4 -> D3 -> D2 -> D5` |
| Chuyến 2 (`10:00 HN→TB`) | `S0` | `5 / 6` | `46.22` | `10:46 → 14:18` | `212.07` | `178.831` (`8.204`) | `653,114` | `57.42` / `80.17` / `80.73` | `P2 -> P1 -> P0 -> P3 -> P4 -> D4 -> D2 -> D1 -> D3 -> D0` |
| Chuyến 2 (`10:00 HN→TB`) | `S1` | `5 / 6` | `40.62` | `10:41 → 13:58` | `197.42` | `164.532` (`9.705`) | `610,038` | `55.02` / `80.79` / `80.79` | `P4 -> P0 -> P3 -> P1 -> P2 -> D4 -> D3 -> D2 -> D1 -> D0` |
| Chuyến 2 (`10:00 HN→TB`) | `S2` | `5 / 6` | `37.95` | `10:38 → 13:54` | `195.91` | `165.662` (`9.705`) | `612,110` | `50.24` / `65.96` / `65.96` | `P4 -> P3 -> P0 -> P2 -> P1 -> D4 -> D3 -> D2 -> D1 -> D0` |
| **Tổng 2 chiều** | **`S0`** | `11 / 12` | `46.22` | `07:00 → 14:18` | `418.29` | `346.535` (`8.950`) | `1,275,484` | `54.79` / `88.02` / `88.64` | Khép kín 2 chiều |
| **Tổng 2 chiều** | **`S1`** | `11 / 12` | `40.62` | `07:00 → 13:58` | `398.04` | `318.906` (`10.451`) | `1,196,285` | `54.93` / `91.16` / `99.29` | Khép kín 2 chiều |
| **Tổng 2 chiều** | **`S2`** | `11 / 12` | `37.95` | `07:00 → 13:54` | `393.86` | `321.468` (`10.451`) | `1,200,602` | `50.91` / `66.99` / `67.10` | Khép kín 2 chiều |

### 6.2. So sánh từng hành khách (Giờ lên → xuống xe & Thời gian đi vòng)

| Chuyến | Mã đơn (`ghế`) | Tuyến điểm (`tọa độ đón → trả`) | Direct (`phút`) | `S0` Lên→Xuống (`đi vòng`) | `S1` Lên→Xuống (`đi vòng`) | `S2` Lên→Xuống (`đi vòng`) | Chênh `S2-S0` |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| `C1 07:00` | `H_2034_TB_07_036` (`1`) | `TB_046` (`20.468861, 106.318109`) → `HN_123` (`21.059994, 105.911056`) | `81.81` | `07:01 → 09:51` (`+88.6p`) | `07:01 → 09:15` (`+52.9p`) | `07:04 → 09:13` (`+47.2p`) | **`-41.45p`** |
| `C1 07:00` | `H_2034_TB_07_037` (`1`) | `TB_002` (`20.439457, 106.343190`) → `HN_035` (`21.014095, 105.922109`) | `74.94` | `07:22 → 08:58` (`+21.4p`) | `07:33 → 09:01` (`+12.3p`) | `07:22 → 08:56` (`+19.1p`) | `-2.34p` |
| `C1 07:00` | `H_2034_TB_07_040` (`1`) | `TB_075` (`20.460574, 106.382249`) → `HN_103` (`21.068017, 105.831612`) | `90.50` | `07:40 → 09:28` (`+16.8p`) | `07:22 → 09:50` (`+58.1p`) | `07:33 → 09:48` (`+43.7p`) | `+26.93p` |
| `C1 07:00` | `H_2034_TB_07_034` (`1`) | `TB_050` (`20.437455, 106.306218`) → `HN_103` (`21.068017, 105.831612`) | `85.55` | `07:12 → 09:31` (`+52.8p`) | `07:42 → 09:47` (`+39.8p`) | `07:12 → 09:45` (`+66.6p`) | `+13.87p` |
| `C1 07:00` | `H_2034_TB_07_039` (`1`) | `TB_046` (`20.468861, 106.318109`) → `HN_056` (`21.028383, 105.874345`) | `80.38` | `07:04 → 09:11` (`+47.2p`) | `07:04 → 09:31` (`+66.8p`) | `07:01 → 09:28` (`+67.1p`) | `+19.87p` |
| `C1 07:00` | `H_2034_TB_07_035` (`1`) | `TB_080` (`20.478462, 106.358566`) → `HN_028` (`20.949370, 105.773132`) | `85.24` | `07:32 → 10:23` (`+86.1p`) | `07:13 → 10:18` (`+99.3p`) | `07:44 → 10:15` (`+65.8p`) | **`-20.30p`** |
| `C2 10:00` | `H_2034_HN_10_078` (`2`) | `HN_070` (`21.050546, 105.744602`) → `TB_079` (`20.500055, 106.374331`) | `89.67` | `11:36 → 14:15` (`+69.9p`) | `11:05 → 13:55` (`+80.8p`) | `11:15 → 13:51` (`+66.0p`) | `-3.97p` |
| `C2 10:00` | `H_2034_HN_10_076` (`1`) | `HN_119` (`21.013558, 105.850947`) → `TB_028` (`20.471345, 106.324418`) | `79.66` | `11:14 → 13:52` (`+78.5p`) | `11:39 → 13:46` (`+47.7p`) | `11:52 → 13:42` (`+30.6p`) | **`-47.91p`** |
| `C2 10:00` | `H_2034_HN_10_081` (`1`) | `HN_144` (`20.987930, 105.818116`) → `TB_082` (`20.462792, 106.339482`) | `83.98` | `10:59 → 13:44` (`+80.7p`) | `11:55 → 13:38` (`+18.9p`) | `11:37 → 13:34` (`+32.8p`) | **`-47.92p`** |
| `C2 10:00` | `H_2034_HN_10_079` (`1`) | `HN_088` (`21.062050, 105.772634`) → `TB_019` (`20.439517, 106.358511`) | `94.42` | `11:47 → 14:04` (`+42.5p`) | `11:16 → 13:30` (`+40.1p`) | `11:06 → 13:26` (`+45.7p`) | `+3.28p` |
| `C2 10:00` | `H_2034_HN_10_082` (`1`) | `HN_043` (`21.006497, 105.746725`) → `TB_090` (`20.434012, 106.315260`) | `85.94` | `12:05 → 13:34` (`+3.0p`) | `10:52 → 13:19` (`+61.9p`) | `10:49 → 13:15` (`+60.4p`) | `+57.38p` |

### 6.3. Kết luận cốt lõi từ Case Study 2 chiều
- **Chuyến 1 (`07:00 TB → HN`):** `S0` đi `167.70 km` (`622,369 đ`), ép khách Long Biên (`H_2034_TB_07_036`) và Hà Đông (`H_2034_TB_07_035`) đi vòng `88.6p` và `86.1p`. `S1` giảm xuống `154.37 km` (`586,247 đ`) nhưng đẩy khách Hà Đông lên tới **`+99.3p`** đi vòng (tệ hơn `S0`). **`S2`** vừa cắt **`-11.90 km`** (`-33,877 đ`), vừa kéo trần đi vòng `P95` xuống **`66.99 phút`** (`-21.03p`) và `Max` xuống **`67.10 phút`** (`-21.54p` vs `S0`, `-32.19p` vs `S1`).
- **Chuyến 2 (`10:00 HN → TB`, hiệu ứng dây chuyền):** Chuyến 1 về sớm hơn `8.3 phút` nên trễ đầu Chuyến 2 giảm từ `46.22p` (`S0`) xuống `37.95p` (`S2`). Ở nội đô Hà Nội, `S2` gom dứt điểm cụm Tây trước rồi xuôi Đông nên cắt thêm **`-13.17 km`** (`-41,004 đ`), giúp 2 khách Thanh Xuân & Hai Bà Trưng giảm **`-47.9 phút`** ngồi trên xe và về bến lúc `13:54` (sớm hơn `24.4 phút` so với `14:18` của `S0`).
- **Tổng chu kỳ khép kín 2 chiều (`12` lượt khách trên cùng xe `XE_HN_1`):** **`S2` vs `S0` giảm `-25.07 km`**, **`-24.4 phút` chạy**, **`-74,882 đồng` chi phí vận hành**, đồng thời hạ trần đi vòng tối đa toàn ngày của xe từ `88.64p` (`S0`) / `99.29p` (`S1`) xuống còn **`67.10p` (`S2`)**.

*(Ghi chú: Tọa độ từng chặng chi tiết và giờ đến từng bước `0..12` của cả `S0`, `S1`, `S2` đã lưu đầy đủ trong `data/results/SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md` và `data/results/case_study_chuyen_dien_hinh.xlsx`.)*

---

## PHẦN 7: HƯỚNG DẪN ĐỌC HIỂU CÁC FILE EXCEL KẾT QUẢ CHO AI AGENT

Phần này quy định chính xác **cấu trúc từng sheet, kiểu dữ liệu, ý nghĩa từng cột và các quy tắc tránh tính sai** khi AI Agent đọc trực tiếp hai workbook kết quả trong `data/results/`.

### 7.1. Quy ước đọc kỹ thuật chung cho cả 2 file Excel
1. **Dòng 1 (`Row 1`) là tiêu đề cột trực tiếp (`header=0`):** Cả 2 file Excel đều không có dòng tiêu đề gộp ở trên; khi dùng `pandas.read_excel(path, sheet_name=...)` đọc thẳng vào bảng sạch, tổng số bản ghi dữ liệu = `max_row - 1`.
2. **Đơn vị thời gian chuẩn hóa:** Các cột `*_min` (trừ `duration_min`, `direct_time_min`, `ride_time_min`, `excess_*`, `leg_min`, `cascade_delay_min`) biểu diễn **số phút tính từ `00:00` trong ngày** (ví dụ `240.0` = `04:00`, `420.0` = `07:00`, `623.22` = `10:23`, `855.29` = `14:15`).
3. **Phân biệt `% thay đổi tương đối` vs `điểm phần trăm`:** Trong các bảng so sánh `Mức thay đổi S2 so với S0`, giá trị được tính theo **`(mean_S2 - mean_S0) / mean_S0 × 100%`**. Ví dụ `Tỷ lệ chạy rỗng` tăng từ `5.75%` lên `6.85%` ghi là **`+19.16%`** (tức tăng tương đối `+19.16%`, tương ứng `+1.10` điểm `%`), **tuyệt đối không viết nhầm là "tăng 19.16 điểm phần trăm"**.
4. **Quy tắc trọng số theo `seats`:** Một đơn hàng (`request_id`) có thể đặt `1`, `2`, hoặc `3` ghế (`seats`). Mọi chỉ số đi vòng ở cấp chuyến/ngày (`avg`, `p95`, `max`) đều tính **có trọng số theo `seats`** (`np.repeat(value, seats)`). Nếu AI Agent tự tính lại từ sheet đơn hàng mà quên nhân trọng số `seats` sẽ lệch kết quả.

---

### 7.2. Workbook 1: `data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx` (Báo cáo tổng hợp 60 ngày)

Workbook gồm **5 sheet** sắp xếp theo phễu từ tổng hợp cấp báo cáo xuống cấp từng đơn hàng:

| Thứ tự | Tên sheet | Số dòng (`gồm header`) × Cột | Dùng để làm gì trong báo cáo? | Cảnh báo / Lưu ý đặc thù cho AI Agent |
| --- | --- | --- | --- | --- |
| `1` | `Bang_7_1_Tong_Hop` | `12 × 6` | Lấy bảng đối chiếu chính thức toàn bộ **60 ngày (`mean ± std`)** giữa `S0`, `S1`, `S2` cho phần Kết quả tổng quát. | Các ô cột `S0`, `S1`, `S2` là **chuỗi văn bản** dạng `'4665.74 ± 214.48'` hoặc `'129,022 ± 13,313'`, không phải số để cộng/chia tiếp. Chỉ có cột so sánh `S2` vs `S0` (muốn so `S1` vs `S0` phải đọc sheet `3`). |
| `2` | `Phan_Ra_3_Muc_Tai` | `34 × 7` | Viết mục **Phân tích độ nhạy theo mật độ cầu** (`LOW`, `MEDIUM`, `HIGH`, mỗi mức `20` ngày × `11` KPI). | Dạng chuỗi `'mean ± std'` tương tự `Bang_7_1_Tong_Hop`, có thêm cột đầu `Mức tải`. |
| `3` | `Ket_Qua_60_Ngay` | `181 × 20` | **Bảng số liệu thô chuẩn xác nhất (`180` bản ghi = `60` ngày × `3` kịch bản)** để kiểm chứng chéo, tính `total_cost_vnd`, tính `S1 vs S0`, tính win-rate (`X/60` ngày) hoặc tách theo từng `seed`. | Mỗi khóa `(scenario, load_profile, seed)` là 1 dòng duy nhất. Tất cả `20` cột đều là số thuần hoặc nhãn chuẩn, không làm tròn thành chuỗi. |
| `4` | `Nhat_Ky_32_Luot_Mau` | `97 × 28` | Kể chi tiết lịch sử chạy trong 1 ngày cụ thể (**ngày mẫu `MEDIUM, seed=2026`**, `32` lượt × `3` kịch bản = `96` lượt) theo từng xe, từng giờ (`04:00`→`19:00`). | Dùng giải thích cơ chế **lan truyền trễ dây chuyền**, **lượt điều rỗng** (`served_orders=0`), và **thứ tự dừng (`stop_sequence`)**. |
| `5` | `KPI_Hanh_Khach_Mau` | `355 × 12` | Phân tích phân bố trải nghiệm cá nhân của **`118` đơn / `143` khách** trong ngày mẫu `MEDIUM, seed=2026` (`118 × 3 = 354` dòng). | Mỗi dòng là **1 đơn hàng**, không phải 1 khách! Phải dùng cột `seats` làm trọng số khi tính lại trung bình hay `P95`. |

#### Giải thích ý nghĩa các cột quan trọng trong 3 sheet dữ liệu thô (`Ket_Qua_60_Ngay`, `Nhat_Ky_32_Luot_Mau`, `KPI_Hanh_Khach_Mau`)

- **Trong `Ket_Qua_60_Ngay` (`180` bản ghi):**
  - Định danh: `scenario` (`S0`/`S1`/`S2`), `load_profile` (`LOW`/`MEDIUM`/`HIGH`), `seed` (`2026..2045`), `num_trips` (`32`).
  - Sản lượng phục vụ: `served_pax` (khách được đi), `rejected_pax` (khách bị từ chối do đầy 6 ghế), `demand_fulfillment_pct = 100 × served_pax / (served_pax + rejected_pax)`. (Ở cùng `load_profile, seed`, 3 kịch bản luôn có `served_pax` và `rejected_pax` bằng nhau vì dùng chung quy tắc FCFS).
  - Kinh tế & quãng đường: `total_km_day`, `total_deadhead_km`, `total_seat_km`, `total_cost_vnd`, `cost_per_pax_vnd = total_cost_vnd / served_pax`, `deadhead_ratio_pct = 100 × total_deadhead_km / total_km_day`, `seat_km_load_factor_pct = 100 × total_seat_km / (6 × total_km_day)`.
  - Chất lượng & đúng giờ: `avg_excess_ride_min`, `avg_detour_factor`, `p95_excess_ride_min`, `max_excess_ride_min` (tính có trọng số `seats` trên toàn bộ khách phục vụ trong ngày); `on_time_3h_pct` (`%` trong `32` lượt đạt chu kỳ 3 giờ) và `avg_cascade_delay_min` (trung bình trễ xuất phát trên `32` lượt).

- **Trong `Nhat_Ky_32_Luot_Mau` (`96` bản ghi):**
  - Lịch trình & dây chuyền trễ: `slot_hour` (`4..19`), `direction` (`TB_TO_HN`/`HN_TO_TB`), `car_id` (`XE_TB_1..3`, `XE_HN_1..3`), `scheduled_min` (`slot_hour × 60`), `prev_ready_min` (thời điểm xe sẵn sàng từ chuyến trước + `20` phút quay đầu), `start_time_min = max(scheduled_min, prev_ready_min)`, `cascade_delay_min = start_time_min - scheduled_min`, `end_time_min`, `duration_min = end_time_min - start_time_min`, `cycle_with_prep_min = duration_min + 20` (hoặc `0` nếu không lăn bánh).
  - Cờ đúng giờ & rỗng: `on_time_3h` chỉ nhận `1` khi **đồng thời** `cascade_delay_min == 0` **và** `cycle_with_prep_min <= 180`; `repositioned` = `True` khi có lăn bánh; khi `served_orders == 0` mà `repositioned == True`, đó là chuyến điều rỗng không khách (`deadhead_km = total_km`, `seat_km = 0`, `stop_sequence` trống).
  - Chuỗi lộ trình: `stop_sequence` ghi dạng `P0 -> P3 -> ... -> D2 -> D0` (thứ tự ghé các điểm đón `P` và trả `D` theo vị trí đơn `0..k-1`).

- **Trong `KPI_Hanh_Khach_Mau` (`354` bản ghi):**
  - `request_id` (mã đơn dạng `M_2026_TB_04_002`), `seats` (`1..3`), `estimated_pickup_min` (giờ xe tới điểm đón `P_i`), `estimated_dropoff_min` (giờ xe tới điểm trả `D_i`).
  - `ride_time_min = estimated_dropoff_min - estimated_pickup_min` (đã gồm thời gian chạy OSRM và `3` phút dừng tại các điểm trung gian ở giữa `P_i` và `D_i`, nhưng chưa cộng `3` phút trả khách tại chính `D_i`).
  - `direct_time_min`: thời gian đi thẳng 1-1 không ghép khách; `excess_ride_min = max(0, ride_time_min - direct_time_min)`; `detour_factor = ride_time_min / direct_time_min`.

---

### 7.3. Workbook 2: `data/results/case_study_chuyen_dien_hinh.xlsx` (Case study 2 chiều `HIGH, seed=2034, XE_HN_1`)

Workbook này phục vụ viết **mục Minh họa tình huống thực tế (Case Study) & thuyết minh Slide**, gồm **4 sheet**:

| Thứ tự | Tên sheet | Số dòng (`gồm header`) × Cột | Nội dung & Quy tắc đọc chính xác |
| --- | --- | --- | --- |
| `1` | `Tong_Quan_2_Chuyen` | `10 × 15` | Gồm 3 dòng `Chuyến 1 (07:00 TB_TO_HN)`, 3 dòng `Chuyến 2 (10:00 HN_TO_TB)`, và 3 dòng `Tổng cộng 2 chiều`. Lưu ý ở dòng `Tổng cộng`: `Đi vòng TB` lấy trung bình cộng 2 chuyến, `Đi vòng P95`/`Max` lấy `max(Chuyến 1, Chuyến 2)`, còn `Chi phí (đồng)` làm tròn từ tổng giá trị thực chưa làm tròn nên có thể chênh `1 đ` so với cộng 2 số nguyên đã làm tròn (`622,369 + 653,114 = 1,275,483` vs `1,275,484`). |
| `2` | `So_Sanh_Khach_S0_S1_S2` | `12 × 15` | Bảng xếp ngang **11 đơn hàng** (6 đơn Chuyến 1 + 5 đơn Chuyến 2) để so sánh trực tiếp giờ `Lên→Xuống` và `Ngồi / Đi vòng` giữa `S0`, `S1`, `S2`. Cột `Chênh đi vòng S2-S0 (phút)` mang **dấu âm (`-`) nghĩa là `S2` giúp khách giảm thời gian đi vòng** so với `S0`. |
| `3` | `Lo_Trinh_Toa_Do` | `73 × 17` | Toàn bộ từng bước `START` + `PICKUP`/`DROPOFF` của `S0`, `S1`, `S2` trên 2 chuyến (`(1+12)×3 + (1+10)×3 = 72` dòng), gồm `point_id`, `area`, `street`, `lat`, `lon`, `leg_km`, `leg_min`, `arrival_min`, `arrival_hhmm`, `onboard_after`. **Lưu ý mốc thời gian:** sau mỗi điểm đón/trả (trừ bước `0: START`), xe dừng phục vụ **`3.0` phút (`STOP_SERVICE_MIN`)** trước khi lăn bánh tới bước tiếp theo (do đó khi 2 khách trùng điểm có `leg_km=0, leg_min=0` thì `arrival_min` vẫn tăng `+3.0` phút; và `end_time_min` của chuyến = `arrival_min` bước trả cuối + `3.0` phút). |
| `4` | `Chi_Tiet_Khach_Tung_KB` | `34 × 19` | Dữ liệu phẳng tách riêng `11` đơn × `3` kịch bản (`33` dòng) ở dạng số thuần kèm `pickup_lat/lon`, `dropoff_lat/lon`, `pickup_min/hhmm`, `dropoff_min/hhmm`, `excess_ride_min`, `detour_factor`. Lưu ý đơn `H_2034_HN_10_078` có `seats = 2`. |

---

### 7.4. Checklist tự kiểm tra cho AI Agent trước khi xuất báo cáo
- [ ] **Dùng đúng sheet nguồn khi tự tính:** Mọi thống kê trung bình/tổng hợp/win-rate trên 60 ngày phải đọc từ `Ket_Qua_60_Ngay`, không parse chuỗi từ `Bang_7_1_Tong_Hop`.
- [ ] **Đúng chiều cải thiện của dấu `%`:** `km`, `chi phí`, `đi vòng`, `trễ dây chuyền` càng âm (`-`) càng tốt; `tỷ lệ đúng chu kỳ 3 giờ` càng dương (`+`) càng tốt.
- [ ] **Không nhầm `% tương đối` với `điểm phần trăm`:** Ví dụ `Deadhead` `5.75% → 6.85%` là `+19.16%` tương đối (`+1.10` điểm `%`), không phải `+19.16` điểm `%`.
- [ ] **Thống nhất cùng mẫu khách phục vụ:** Luôn nhấn mạnh `demand_fulfillment_pct = 76.03%` (`137.58` khách/ngày) giống hệt nhau giữa `S0`, `S1`, `S2`, chứng tỏ lợi ích thu được hoàn toàn đến từ **thuật toán định tuyến** chứ không phải từ việc kén đơn hay bỏ bớt khách.
- [ ] **Nhân trọng số `seats`** nếu tổng hợp bất kỳ chỉ số nào từ `KPI_Hanh_Khach_Mau` hoặc `Chi_Tiet_Khach_Tung_KB`.

---

## PHẦN 8: DANH MỤC TỆP NGUỒN ĐỂ TRÍCH XUẤT & CHÈN VÀO BÁO CÁO

| Mục tiêu trong báo cáo | Tệp dữ liệu / Hình ảnh tương ứng |
| --- | --- |
| Bảng KPI 60 ngày & Phân rã 3 mức tải | `data/results/Bao_Cao_Ket_Qua_Thuc_Nghiem_DARP.xlsx`, `data/results/bang_7_1_tong_hop_kpi.csv`, `data/results/ket_qua_chi_tiet_60_ngay.csv` |
| Nhật ký 32 lượt & 143 khách ngày mẫu (`MEDIUM, seed=2026`) | `data/results/nhat_ky_32_luot_mau.csv`, `data/results/kpi_hanh_khach_mau.csv` |
| 4 biểu đồ so sánh toàn cục 60 ngày (`Biểu đồ 7.1` → `7.4`) | `data/results/chart_1_km_va_chi_phi.png`, `chart_2_di_vong_hanh_khach.png`, `chart_3_dung_gio_va_tre.png`, `chart_4_hieu_suat_doi_xe.png` |
| Case Study cặp chuyến 2 chiều (`HIGH, seed=2034, XE_HN_1`) | `data/results/SLIDE_CHUYEN_DIEN_HINH_2_CHIEU.md`, `data/results/case_study_chuyen_dien_hinh.xlsx` |
| 2 bản đồ đối chiếu lộ trình thực tế `S0` vs `S2` | `data/results/slide_chuyen_1_S0_vs_S2.png`, `data/results/slide_chuyen_2_S0_vs_S2.png` |
| Dữ liệu đầu vào & tập điểm gốc để đối chiếu | `data/generated/Du_Lieu_Test_Dau_Vao.xlsx`, `summary_60_days_input.csv`, `point_pool.csv`, `all_orders_60_days.csv` |
