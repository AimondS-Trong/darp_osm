# Hướng dẫn Mã nguồn Mở rộng (`new/`)

Thư mục này chứa mã nguồn, dữ liệu ma trận OSRM offline và kết quả chạy cho mô hình mở rộng (`18` xe chia `3` vùng Hà Nội, nhu cầu `×2.5`), tách biệt hoàn toàn với bộ gốc `6` xe ở thư mục cha.

*(Chi tiết kiến trúc tổng thể và so sánh với bộ gốc xem tại [../README.md](../README.md).)*

## Cấu trúc tệp

- [code/config.py](code/config.py): Cấu hình `18` xe (`3` vùng × `3` xe/đầu), ánh xạ quận Hà Nội sang `Z1/Z2/Z3`, hệ số `DEMAND_SCALE = 2.5` và chế độ tràn vùng `DEFAULT_ZONE_POLICY = "overflow"`.
- [code/osrm_matrix.py](code/osrm_matrix.py): Xây dựng và tra cứu ma trận đường bộ OSRM `255×255` lưu tại [data/osrm_matrix_255.npz](data/osrm_matrix_255.npz).
- [code/data_generator.py](code/data_generator.py): Sinh `60` tệp ngày đầu vào `day_*.json` (`×2.5`) và `summary_60_days_x25.csv` trong `data/generated/`.
- [code/solvers.py](code/solvers.py): Cài đặt `S0`, `S1`, `S2` cấp chuyến cho từng xe vùng.
- [code/simulate_scale.py](code/simulate_scale.py): Điều phối `96` lượt/ngày (`3` bước gồm tràn vùng `<= 160` phút) trên `60` ngày × `3` kịch bản.
- [code/metrics.py](code/metrics.py): Tổng hợp KPI mở rộng và tạo bảng đối chứng với bộ gốc `6` xe.
- [code/plot_charts.py](code/plot_charts.py): Xuất `5` biểu đồ PNG vào `results/`.

## Lệnh chạy nhanh

```bash
# 1. (Tùy chọn) Dựng lại ma trận OSRM 255x255
python new/code/osrm_matrix.py

# 2. (Tùy chọn) Sinh lại 60 ngày dữ liệu x2.5
python new/code/data_generator.py

# 3. Chạy mô phỏng 60 ngày x 3 kịch bản (--policy overflow | strict, tùy chọn --skip-charts)
python new/code/simulate_scale.py

# 4. Vẽ lại 5 biểu đồ từ kết quả CSV đã có
python new/code/plot_charts.py
```
