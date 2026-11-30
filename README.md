# Hệ thống Mô phỏng & Tối ưu hóa Xe ghép DARP (Thái Bình – Hà Nội)

Triển khai theo [specification.md](specification.md): đánh giá đối chứng giữa quy trình hiện tại (**S0 – AS-IS**: FCFS + Nearest Neighbor 2 pha) và mô hình tối ưu (**S1 – DARP ưu tiên chi phí**, **S2 – DARP cân bằng chất lượng**) bằng **Google OR-Tools** trên mạng lưới đường thực **OSRM (MLD)**.

## Cấu trúc thư mục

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
