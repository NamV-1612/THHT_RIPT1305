# Bài tập lớn Nhập môn Tích hợp Hệ thống – Chủ đề 03
## So sánh Data Replication và Data Federation trong tích hợp thông tin

### Cấu trúc thư mục
- `docker-compose.yml`: Khởi chạy cụm PostgreSQL (3 database tách biệt: `academic_db`, `finance_db`, `reporting_db`) và `replication-job`.
- `replication-db/` *(SV1)*:
  - `init.sql`: Tạo 3 database, bảng và index trên `updated_at`.
  - `seed.py`: Sinh dữ liệu giả lập (mặc định 10.000 sinh viên) khớp `student_id` giữa `academic_db` và `finance_db`.
  - `replication_job.py`: Job đồng bộ gia tăng (Incremental Replication) chu kỳ 30 giây sang `reporting_db`.
  - `Dockerfile`: Đóng gói `replication-job` chạy trong Docker.
  - `measure_storage.sql`: Câu lệnh SQL đo dung lượng bản sao (`pg_total_relation_size`, index, dead tuples).
- `federation-services/` *(SV2)*: Academic Service, Finance Service, Federation Aggregator.
- `reporting-and-tests/` *(SV3)*: Reporting API, script kiểm thử 3 kịch bản, báo cáo và slide.

### Hướng dẫn chạy phần Dữ liệu & Replication (SV1)

1. Khởi động Docker Desktop trên Windows, sau đó chạy cụm Docker:
   ```powershell
   docker compose up --build -d
   ```
2. Nạp 10.000 bản ghi mẫu vào `academic_db` và `finance_db`:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r replication-db/requirements.txt
   python replication-db/seed.py --count 10000 --reset
   ```
3. Theo dõi log job đồng bộ chạy mỗi 30 giây (hoặc chạy tay 1 lượt với `--once`):
   ```powershell
   docker compose logs -f replication-job
   ```
4. Đo dung lượng lưu trữ cho Kịch bản 1:
   ```powershell
   Get-Content .\replication-db\measure_storage.sql -Raw | docker exec -i thht-postgres psql -U admin
   ```
