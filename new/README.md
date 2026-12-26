# Phiên bản Mở rộng (×3 Xe · 3 Khu vực Hà Nội · ×2.5 Khách)

Thư mục `new/` chứa bản code và thực nghiệm độc lập hoàn toàn với bộ gốc (không sửa đổi bất kỳ file nào ngoài `new/`), mô phỏng hệ thống xe ghép 7 chỗ liên tỉnh **Thái Bình ↔ Hà Nội** khi mở rộng quy mô:

- **Đội xe:** **18 xe** (×3 so với 6 xe gốc), chia đều cho **3 khu vực Hà Nội** (`Z1`, `Z2`, `Z3`), mỗi vùng có **3 xe đầu Thái Bình + 3 xe đầu Hà Nội**.
- **Tần suất:** **96 lượt/ngày** (16 khung giờ tròn `04:00–19:00` × 2 chiều × 3 khu vực, chu kỳ mục tiêu 3 giờ).
- **Quy tắc điều phối:** Mặc định **Tràn vùng có điều kiện** — khách vượt trần 6 ghế của một vùng được chuyển sang xe vùng khác còn chỗ trong cùng khung giờ nếu tổng thời gian chuyến sau khi nhận vẫn `≤ 160` phút.
- **Nhu cầu:** **×2.5** cường độ Poisson ở cả 3 mức tải `LOW` / `MEDIUM` / `HIGH` (60 ngày thực nghiệm × 3 kịch bản `S0`, `S1`, `S2` = **180 lượt mô phỏng ngày**), sử dụng **ma trận đường bộ OSRM thực tế `255×255`** lưu sẵn trong `new/data/osrm_matrix_255.npz`.

---

## Cấu trúc thư mục `new/`

```text
new/
├── README.md
├── code/
│   ├── config.py              # Tham số 18 xe, 3 vùng HN, ×2.5 khách, chi phí & cao điểm
│   ├── osrm_matrix.py         # Tải & cache ma trận OSRM thực tế 255×255
│   ├── data_generator.py      # Sinh 60 ngày dữ liệu ×2.5 nhu cầu
│   ├── solvers.py             # Giải S0 (AS-IS NN), S1 (tối ưu chi phí), S2 (trần đi vòng + phạt mềm)
│   ├── metrics.py             # Tính KPI chuyến/ngày và bảng đối chiếu 6 xe vs 18 xe
│   ├── simulate_scale.py      # Chạy đủ 60 ngày × 3 kịch bản (96 lượt/ngày)
│   └── plot_charts.py         # Xuất 5 biểu đồ so sánh PNG (200 DPI)
├── data/
│   ├── osrm_matrix_255.npz    # Ma trận đường bộ OSRM thực tế (255 điểm × 255 điểm)
│   └── generated/             # 60 file ngày ×2.5 JSON + summary_60_days_x25.csv
└── results/
    ├── bang_tong_hop_kpi_18xe.csv
    ├── phan_ra_3_muc_tai_18xe.csv
    ├── so_sanh_goc_6xe_vs_moi_18xe.csv
    ├── ket_qua_chi_tiet_60_ngay_18xe.csv
    ├── nhat_ky_96_luot_mau.csv
    ├── kpi_hanh_khach_mau.csv
    └── chart_1..5_*.png
```

---

## Cách chạy lại thực nghiệm

```powershell
# 1. (Tuỳ chọn) Dựng lại ma trận OSRM 255x255
python new/code/osrm_matrix.py

# 2. (Tuỳ chọn) Sinh lại 60 ngày dữ liệu x2.5 nhu cầu
python new/code/data_generator.py

# 3. Chạy mô phỏng 60 ngày x 3 kịch bản và xuất CSV + 5 biểu đồ
python new/code/simulate_scale.py
```

---

## Kết quả 60 ngày OSRM thực tế (18 xe · 3 vùng · ×2.5 khách · Tràn vùng ≤ 160p)

### 1. Bảng tổng hợp 3 kịch bản `S0` / `S1` / `S2` ([bang_tong_hop_kpi_18xe.csv](results/bang_tong_hop_kpi_18xe.csv))

| Chỉ số KPI | Đơn vị | S0 – AS-IS (18 xe) | S1 – DARP chi phí (18 xe) | S2 – DARP cân bằng (18 xe) | S2 vs S0 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Tổng quãng đường ngày | km | 12780.26 ± 462.89 | 12574.10 ± 419.15 | 12765.30 ± 472.67 | -0.12% |
| Số khách phục vụ/ngày | khách | 381.58 ± 54.52 | 382.55 ± 54.89 | 381.85 ± 54.81 | +0.07% |
| Chi phí bình quân/hành khách | đồng/khách | 129,507 ± 15,045 | 127,655 ± 15,191 | 129,159 ± 15,059 | -0.27% |
| Quãng đường bình quân/khách | km/khách | 34.04 ± 3.91 | 33.42 ± 3.96 | 33.98 ± 3.90 | -0.18% |
| Tỷ lệ chạy rỗng (Deadhead) | % | 7.35 ± 2.74 | 7.95 ± 2.75 | 8.33 ± 2.67 | +13.40% |
| Hệ số lấp đầy ghế-km | % | 59.03 ± 7.10 | 58.53 ± 7.12 | 58.27 ± 7.01 | -1.28% |
| Pha đón nội thành Hà Nội | phút | 42.66 ± 4.56 | 43.72 ± 4.82 | 44.71 ± 5.04 | +4.82% |
| Thời gian đi vòng trung bình | phút | 32.60 ± 2.94 | 29.43 ± 2.67 | 28.18 ± 2.41 | -13.57% |
| Hệ số đi vòng trung bình | lần | 1.37 ± 0.03 | 1.33 ± 0.03 | 1.32 ± 0.03 | -3.91% |
| Thời gian đi vòng P95 | phút | 75.34 ± 5.36 | 68.78 ± 5.21 | 57.42 ± 4.13 | -23.78% |
| Thời gian đi vòng tối đa | phút | 118.83 ± 15.52 | 110.63 ± 14.93 | 81.00 ± 10.93 | -31.84% |
| Tỷ lệ đúng chu kỳ 3 giờ | % | 42.78 ± 15.10 | 45.36 ± 15.24 | 45.07 ± 15.07 | +5.36% |
| Độ trễ dây chuyền trung bình | phút | 10.17 ± 5.47 | 8.24 ± 4.53 | 8.50 ± 4.64 | -16.45% |
| Tỷ lệ đáp ứng nhu cầu | % | 84.58 ± 7.79 | 84.79 ± 7.77 | 84.63 ± 7.75 | +0.06% |

### 2. So sánh Bản gốc `S2` (6 xe · 1×) vs Bản mới `S2` (18 xe · 3 vùng · ×2.5) ([so_sanh_goc_6xe_vs_moi_18xe.csv](results/so_sanh_goc_6xe_vs_moi_18xe.csv))

| Chỉ số KPI | Đơn vị | Gốc S2 (6 xe · 1×) | Mới S2 (18 xe · 3 vùng · ×2.5) | Chênh lệch |
| :--- | :---: | :---: | :---: | :---: |
| Số khách phục vụ/ngày | khách | 137.58 ± 18.64 | 381.85 ± 54.81 | **+177.54%** |
| Tỷ lệ đáp ứng nhu cầu | % | 76.03 ± 8.99 | 84.63 ± 7.75 | **+11.31%** |
| Chi phí bình quân/hành khách | đồng/khách | 127,853 ± 13,364 | 129,159 ± 15,059 | +1.02% |
| Quãng đường bình quân/khách | km/khách | 33.99 ± 3.50 | 33.98 ± 3.90 | -0.04% |
| Tỷ lệ chạy rỗng (Deadhead) | % | 6.94 ± 2.38 | 8.33 ± 2.67 | +20.06% |
| Hệ số lấp đầy ghế-km | % | 59.98 ± 6.58 | 58.27 ± 7.01 | -2.84% |
| Thời gian đi vòng trung bình | phút | 36.26 ± 4.02 | 28.18 ± 2.41 | **-22.29%** |
| Hệ số đi vòng trung bình | lần | 1.42 ± 0.05 | 1.32 ± 0.03 | **-7.00%** |
| Thời gian đi vòng P95 | phút | 73.51 ± 7.48 | 57.42 ± 4.13 | **-21.88%** |
| Thời gian đi vòng tối đa | phút | 99.41 ± 13.09 | 81.00 ± 10.93 | **-18.52%** |
| Tỷ lệ đúng chu kỳ 3 giờ | % | 20.78 ± 12.67 | 45.07 ± 15.07 | **+116.88%** |
| Độ trễ dây chuyền trung bình | phút | 25.61 ± 13.95 | 8.50 ± 4.64 | **-66.81%** |

*(Ghi chú: Ở tải `HIGH`, chi phí/khách của bản mới giảm nhẹ `-0.88%` xuống `114,096 đ`, tỷ lệ đúng chu kỳ 3 giờ tăng `+186.47%` từ `10.78%` lên `30.89%`; riêng tỷ lệ chạy rỗng tăng nhẹ ở tải `LOW` do giữ 3 vùng cố định vào khung giờ vắng).*
