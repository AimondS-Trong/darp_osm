# TỔNG HỢP CÁC KỊCH BẢN SINH DỮ LIỆU MẪU THỰC NGHIỆM DARP (THÁI BÌNH – HÀ NỘI)

> **Mục đích tài liệu:** Mô tả đầy đủ cấu trúc không gian, phân phối thời gian, 3 kịch bản mức tải (`LOW`, `MEDIUM`, `HIGH`), bộ tham số sinh đơn và số liệu thống kê kiểm chứng thực tế trên toàn bộ 60 ngày dữ liệu đã sinh (`8.589` đơn / `11.143` ghế), để AI Agent cập nhật chính xác vào phần Thiết kế dữ liệu & Thực nghiệm của báo cáo.

---

## 1. Kiến trúc tổng thể của bộ sinh dữ liệu (`code/data_generator.py`)

Bộ dữ liệu thực nghiệm được thiết kế theo nguyên tắc **tái lập tuyệt đối (deterministic reproducibility)** và **đồng nhất đầu vào giữa các kịch bản thuật toán** (`S0`, `S1`, `S2`):

- **Đơn vị mô phỏng:** Sinh độc lập theo **từng ngày vận hành** (từ `04:00` đến `19:00`, `16` khung giờ/chiều $\times$ `2` chiều = `32` lượt/ngày).
- **Quy mô thực nghiệm:** **3 kịch bản mức tải** $\times$ **20 hạt giống ngẫu nhiên** (`seed = 2026..2045`) = **60 ngày dữ liệu** (`1.920` lượt chuyến đầu vào).
- **Nền tảng bản đồ thực tế:** Mọi tọa độ và khoảng cách/thời gian di chuyển trực tiếp đều lấy từ mạng lưới đường ô tô thực tế **OSRM (MLD)** dựng trên bản đồ OpenStreetMap Việt Nam (cắt vùng Đồng bằng sông Hồng).

---

## 2. Kịch bản không gian: Tập 250 điểm đón–trả trên đường thực (`point_pool`)

Thay vì dùng tọa độ hình chữ nhật thô (bounding box) dễ rơi vào ao hồ, sông ngòi hoặc ngoại thành xa, hệ thống lấy mẫu điểm đón–trả bên trong **đa giác ranh giới hành chính chính thức từ OpenStreetMap**:

1. **Vùng TP Thái Bình cũ (`data/geo/tp_thai_binh.geojson`, OSM relation `R7128397`):**
   - Sinh **100 điểm** (`TB_001` $\dots$ `TB_100`).
   - Phạm vi tọa độ thực tế: vĩ độ `20.4039° – 20.5001°`, kinh độ `106.3029° – 106.3880°`.
   - Khoảng cách hiệu chỉnh lên mặt đường (`/nearest` của OSRM): trung bình **`49.11 m`**, trung vị **`28.80 m`**, lớn nhất **`273.42 m`** (100% thỏa điều kiện `< 300 m`).

2. **Vùng Nội thành Hà Nội (`data/geo/noi_thanh_ha_noi.geojson` – hợp nhất 12 quận):**
   - Sinh **150 điểm** (`HN_001` $\dots$ `HN_150`) phân bổ theo diện tích tự nhiên trên 12 quận nội thành (Long Biên: `45`, Bắc Từ Liêm: `21`, Hà Đông: `18`, Hoàng Mai: `13`, Nam Từ Liêm: `12`, Tây Hồ: `8`, Cầu Giấy: `7`, Hoàn Kiếm: `6`, Hai Bà Trưng: `6`, Thanh Xuân: `5`, Ba Đình: `4`, Đống Đa: `4`, vùng đệm biên giới quận: `1`).
   - Phạm vi tọa độ thực tế: vĩ độ `20.9276° – 21.1061°`, kinh độ `105.7222° – 105.9338°`.
   - Khoảng cách snap lên mặt đường thực: trung bình **`41.08 m`**, trung vị **`21.21 m`**, lớn nhất **`298.93 m`** (`< 300 m`).

3. **Đặc trưng tuyến liên tỉnh đo được từ OSRM `/table`:**
   - Chiều `TB_TO_HN` (`4.313` đơn): Quãng đường đi thẳng trung bình **`106.81 ± 6.49 km`** (`89.87 – 131.70 km`), thời gian chạy thẳng trung bình **`86.06 ± 6.57 phút`** (`67.90 – 110.43 phút`).
   - Chiều `HN_TO_TB` (`4.276` đơn): Quãng đường đi thẳng trung bình **`106.44 ± 6.30 km`** (`90.42 – 127.29 km`), thời gian chạy thẳng trung bình **`86.00 ± 6.39 phút`** (`69.74 – 107.72 phút`).

4. **Ví dụ một số điểm mẫu trong `data/generated/point_pool.csv`:**

| `point_id` | Thành phố | Khu vực (`area`) | Tên đường OSRM (`street`) | Vĩ độ (`lat`) | Kinh độ (`lon`) | Độ lệch snap (`m`) |
|---|---|---|---|---:|---:|---:|
| `TB_001` | `TB` | TP Thái Bình | — | `20.467689` | `106.314553` | `54.58` |
| `TB_002` | `TB` | TP Thái Bình | — | `20.439457` | `106.343190` | `12.56` |
| `TB_003` | `TB` | TP Thái Bình | Đường Vũ Chính | `20.431921` | `106.361567` | `24.11` |
| `HN_001` | `HN` | Quận Long Biên | — | `21.002627` | `105.898377` | `1.79` |
| `HN_002` | `HN` | Quận Nam Từ Liêm | — | `21.038890` | `105.739600` | `16.76` |
| `HN_003` | `HN` | Quận Long Biên | — | `21.015228` | `105.878352` | `9.90` |

*(Tập 250 điểm này được giữ cố định xuyên suốt 60 ngày test để loại bỏ nhiễu biến thiên hình học địa lý khi so sánh 3 mức tải.)*

---

## 3. Ba kịch bản mức tải nhu cầu (`LOW`, `MEDIUM`, `HIGH`)

Với năng lực thiết kế tối đa của đội 6 xe là `32 lượt/ngày × 6 ghế = 192 ghế/ngày` (nếu mọi lượt đều kín 100%), bộ dữ liệu chia thành **3 kịch bản mức tải** bằng cách nhân hệ số `LOAD_PROFILES` vào cường độ đơn gốc $\lambda_{\text{gốc}}$:

| Kịch bản tải | Hệ số nhân | Số ngày (`seeds`) | Số đơn/ngày (`Mean ± SD`, Min–Max) | Số ghế/ngày (`Mean ± SD`, Min–Max) | Ghế `TB→HN` / `HN→TB` TB | Lượt 0 khách / 640 lượt | Lượt cầu $> 6$ ghế / 640 lượt | Vai trò thực nghiệm |
|---|---:|---:|---|---|---|---|---|---|
| **LOW** (Thấp) | `1.00` | 20 (`2026–2045`) | `104.50 ± 9.32` (`91–121`) | `136.25 ± 11.26` (`117–155`) | `69.10` / `67.15` | `35` (`5.47%`) | `130` (`20.31%`) | Kiểm tra ngày vắng, xuất hiện các lượt điều xe rỗng đầu sáng |
| **MEDIUM** (Trung bình) | `1.35` | 20 (`2026–2045`) | `142.45 ± 11.02` (`125–159`) | `184.10 ± 14.36` (`157–208`) | `90.45` / `93.65` | `9` (`1.41%`) | `252` (`39.38%`) | Kịch bản vận hành chuẩn tiệm cận công suất trần đội xe |
| **HIGH** (Cao) | `1.70` | 20 (`2026–2045`) | `182.50 ± 12.25` (`159–198`) | `236.80 ± 19.13` (`196–263`) | `118.15` / `118.65` | `7` (`1.09%`) | `333` (`52.03%`) | Kiểm tra áp lực quá tải giờ cao điểm & sức chịu tải chu kỳ 3h |

---

## 4. Kịch bản phân bố theo khung giờ & chiều đi (Poisson lệch pha)

Số đơn đặt xe tại khung giờ $h \in \{4, 5, \dots, 19\}$ và chiều $\text{dir} \in \{\text{TB\_TO\_HN}, \text{HN\_TO\_TB}\}$ được sinh ngẫu nhiên theo **phân phối Poisson**:
$$N_{h, \text{dir}} \sim \text{Poisson}\left(\lambda_{\text{gốc}}(h, \text{dir}) \times \text{LOAD\_PROFILE}\right)$$

Cường độ $\lambda_{\text{gốc}}$ mô phỏng đặc trưng di chuyển bất đối xứng hai chiều trong ngày:
- **Chiều `TB_TO_HN`:** Tăng cao vào **sáng sớm `04:00–08:00`** ($\lambda=4.6$), giảm vào **trưa `09:00–13:00`** ($\lambda=2.4$), tăng nhẹ **đầu chiều `14:00–17:00`** ($\lambda=3.4$) và thấp vào **tối `18:00–19:00`** ($\lambda=1.8$).
- **Chiều `HN_TO_TB`:** Rất thấp vào **sáng sớm `04:00–07:00`** ($\lambda=1.6$), trung bình **trưa `08:00–13:00`** ($\lambda=3.0$) và tăng vọt vào **chiều tối `14:00–19:00`** ($\lambda=4.6$).

### Bảng số đơn và số ghế trung bình thực tế theo từng giờ (trung bình trên 20 ngày/mức tải)

| Giờ | $\lambda$ `TB→HN` | `TB→HN` LOW | `TB→HN` MEDIUM | `TB→HN` HIGH | $\lambda$ `HN→TB` | `HN→TB` LOW | `HN→TB` MEDIUM | `HN→TB` HIGH |
|---:|---:|---|---|---|---:|---|---|---|
| `04:00` | `4.6` | 4.85 đơn (6.35 ghế) | 6.20 đơn (7.75 ghế) | 8.05 đơn (9.95 ghế) | `1.6` | 1.70 đơn (2.20 ghế) | 1.55 đơn (1.90 ghế) | 2.25 đơn (2.75 ghế) |
| `05:00` | `4.6` | 4.25 đơn (5.85 ghế) | 5.40 đơn (6.80 ghế) | 9.10 đơn (12.30 ghế) | `1.6` | 1.40 đơn (1.80 ghế) | 1.65 đơn (2.20 ghế) | 2.60 đơn (3.00 ghế) |
| `06:00` | `4.6` | 4.45 đơn (5.95 ghế) | 6.20 đơn (7.95 ghế) | 8.40 đơn (10.60 ghế) | `1.6` | 1.35 đơn (1.75 ghế) | 2.85 đơn (3.60 ghế) | 2.45 đơn (2.80 ghế) |
| `07:00` | `4.6` | 5.30 đơn (6.85 ghế) | 6.10 đơn (8.00 ghế) | 7.90 đơn (10.35 ghế) | `1.6` | 1.70 đơn (2.00 ghế) | 2.15 đơn (2.90 ghế) | 2.70 đơn (3.25 ghế) |
| `08:00` | `4.6` | 3.95 đơn (5.00 ghế) | 6.15 đơn (7.65 ghế) | 7.05 đơn (9.20 ghế) | `3.0` | 2.80 đơn (4.05 ghế) | 4.00 đơn (5.85 ghế) | 4.35 đơn (5.95 ghế) |
| `09:00` | `2.4` | 2.55 đơn (3.10 ghế) | 3.45 đơn (4.05 ghế) | 4.65 đơn (5.50 ghế) | `3.0` | 2.65 đơn (3.75 ghế) | 4.05 đơn (5.15 ghế) | 4.95 đơn (6.10 ghế) |
| `10:00` | `2.4` | 2.75 đơn (3.20 ghế) | 3.85 đơn (5.00 ghế) | 4.60 đơn (5.45 ghế) | `3.0` | 3.35 đơn (4.35 ghế) | 4.25 đơn (5.05 ghế) | 5.00 đơn (6.95 ghế) |
| `11:00` | `2.4` | 2.15 đơn (3.00 ghế) | 2.85 đơn (4.05 ghế) | 4.25 đơn (5.75 ghế) | `3.0` | 2.50 đơn (3.35 ghế) | 4.10 đơn (5.40 ghế) | 5.40 đơn (7.30 ghế) |
| `12:00` | `2.4` | 2.35 đơn (2.90 ghế) | 3.75 đơn (4.75 ghế) | 3.95 đơn (5.10 ghế) | `3.0` | 3.50 đơn (4.65 ghế) | 4.20 đơn (6.10 ghế) | 5.55 đơn (7.15 ghế) |
| `13:00` | `2.4` | 1.95 đơn (2.50 ghế) | 2.40 đơn (3.40 ghế) | 5.10 đơn (6.75 ghế) | `3.0` | 2.70 đơn (3.65 ghế) | 4.40 đơn (5.55 ghế) | 5.70 đơn (7.10 ghế) |
| `14:00` | `3.4` | 3.55 đơn (4.30 ghế) | 5.00 đơn (6.30 ghế) | 4.55 đơn (5.90 ghế) | `4.6` | 4.65 đơn (6.55 ghế) | 6.45 đơn (9.00 ghế) | 8.00 đơn (10.60 ghế) |
| `15:00` | `3.4` | 3.75 đơn (5.15 ghế) | 4.20 đơn (5.70 ghế) | 6.55 đơn (8.50 ghế) | `4.6` | 5.15 đơn (6.70 ghế) | 6.25 đơn (7.65 ghế) | 8.45 đơn (11.65 ghế) |
| `16:00` | `3.4` | 4.00 đơn (4.95 ghế) | 4.65 đơn (6.10 ghế) | 4.95 đơn (6.20 ghế) | `4.6` | 3.95 đơn (4.80 ghế) | 6.15 đơn (7.80 ghế) | 8.35 đơn (10.95 ghế) |
| `17:00` | `3.4` | 3.65 đơn (4.90 ghế) | 5.40 đơn (7.35 ghế) | 6.00 đơn (8.10 ghế) | `4.6` | 4.25 đơn (5.20 ghế) | 5.80 đơn (7.35 ghế) | 8.50 đơn (11.25 ghế) |
| `18:00` | `1.8` | 1.85 đơn (2.75 ghế) | 2.25 đơn (2.80 ghế) | 3.25 đơn (4.05 ghế) | `4.6` | 5.20 đơn (6.80 ghế) | 6.75 đơn (9.20 ghế) | 8.05 đơn (11.10 ghế) |
| `19:00` | `1.8` | 2.05 đơn (2.35 ghế) | 2.50 đơn (2.80 ghế) | 3.55 đơn (4.45 ghế) | `4.6` | 4.25 đơn (5.55 ghế) | 7.50 đơn (8.95 ghế) | 8.30 đơn (10.75 ghế) |

---

## 5. Kịch bản thuộc tính đơn khách & Ví dụ dữ liệu mẫu

### 5.1. Quy tắc sinh từng đơn đặt xe
- **Kích thước nhóm khách (`seats`):** Chọn theo xác suất `[0.75, 0.20, 0.05]` cho `[1, 2, 3]` ghế. Thực tế trên 8.589 đơn: đơn `1 ghế` chiếm **`75.98%`**, `2 ghế` chiếm **`18.30%`**, `3 ghế` chiếm **`5.72%`** (trung bình `1.30` ghế/đơn).
- **Thời gian đặt vé (`booking_time_min`):** Thời gian đặt trước `lead_min` sinh ngẫu nhiên trong khoảng `65 – 360 phút` (`mean = 209.34 phút`), gán `booking_time_min = max(0, slot_hour * 60 - lead_min)`. Với các chuyến sáng sớm (`04:00`, `05:00`) có khách đặt từ tối hôm trước (`slot_hour * 60 - lead_min <= 0`), giá trị được kẹp về mốc `0` (`00:00`) và phân định thứ tự FCFS bằng `request_id`.
- **Điểm đón – điểm trả:** Bốc ngẫu nhiên đồng đều từ 100 điểm TP Thái Bình và 150 điểm Nội thành Hà Nội theo đúng chiều di chuyển.

### 5.2. Trích 8 đơn đặt xe mẫu thực tế từ ngày `MEDIUM, seed=2026`

| `request_id` | Chiều đi | Giờ chạy | Giờ đặt (`phút`) | Ghế | Điểm đón (`area`) | Điểm trả (`area`) | `direct_km` | `direct_time_min` |
|---|---|---:|---:|---:|---|---|---:|---:|
| `M_2026_TB_04_001` | `TB_TO_HN` | `04:00` | `126` (`02:06`) | `1` | `TB_010` (TP Thái Bình) | `HN_045` (Q. Long Biên) | `102.552` | `79.172` |
| `M_2026_TB_04_002` | `TB_TO_HN` | `04:00` | `0` (`<=00:00`) | `2` | `TB_097` (TP Thái Bình) | `HN_043` (Q. Nam Từ Liêm) | `109.563` | `87.135` |
| `M_2026_TB_04_003` | `TB_TO_HN` | `04:00` | `0` (`<=00:00`) | `2` | `TB_012` (TP Thái Bình) | `HN_078` (Q. Tây Hồ) | `107.487` | `89.637` |
| `M_2026_TB_04_004` | `TB_TO_HN` | `04:00` | `75` (`01:15`) | `1` | `TB_083` (TP Thái Bình) | `HN_070` (Q. Bắc Từ Liêm) | `111.504` | `89.035` |
| `M_2026_TB_04_005` | `TB_TO_HN` | `04:00` | `0` (`<=00:00`) | `1` | `TB_015` (TP Thái Bình) | `HN_034` (Q. Long Biên) | `99.234` | `77.982` |
| `M_2026_TB_04_006` | `TB_TO_HN` | `04:00` | `0` (`<=00:00`) | `1` | `TB_053` (TP Thái Bình) | `HN_041` (Q. Bắc Từ Liêm) | `118.992` | `99.695` |
| `M_2026_TB_04_007` | `TB_TO_HN` | `04:00` | `0` (`<=00:00`) | `1` | `TB_047` (TP Thái Bình) | `HN_068` (Q. Hoàn Kiếm) | `100.357` | `81.000` |
| `M_2026_HN_04_008` | `HN_TO_TB` | `04:00` | `114` (`01:54`) | `1` | `HN_055` (Nội thành HN) | `TB_097` (TP Thái Bình) | `123.639` | `100.847` |

*(Trong ví dụ khung `04:00 TB_TO_HN` ở trên: tổng cầu là `9 ghế` gồm `7 đơn`, vượt sức chứa `6 ghế`; bộ lọc FCFS sẽ chấp nhận 4 đơn đặt lúc `0` hoặc theo thứ tự `002 (2 ghế) + 003 (2 ghế) + 005 (1 ghế) + 006 (1 ghế) = 6 ghế`, và từ chối `007`, `004`, `001`.)*

---

## 6. Bộ tệp dữ liệu mẫu đã xuất (`data/generated/`)

- `point_pool.json` & `point_pool.csv`: Danh sách 250 điểm đón–trả đã snap OSRM (`< 300 m`).
- `day_{PROFILE}_seed_{SEED}.json` (**60 file**): Dữ liệu đầu vào theo từng ngày cho mô-đun mô phỏng (`LOW`, `MEDIUM`, `HIGH` $\times$ `seed 2026..2045`).
- `summary_60_days_input.csv`: Bảng tổng hợp số đơn và số ghế từng chiều của 60 ngày.
- `all_orders_60_days.csv`: Toàn bộ `8.589` đơn hàng dạng bảng phẳng.
- `Du_Lieu_Test_Dau_Vao.xlsx`: Sổ làm việc Excel định dạng Times New Roman gồm 4 sheet (`Tong_Quan_60_Ngay`, `Point_Pool_TB_HN`, `Mau_MEDIUM_Seed_2026`, `Toan_Bo_Don_60_Ngay`) để nộp kèm báo cáo.
