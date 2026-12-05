# Phần việc SV3 – Reporting API, Kiểm thử & Tài liệu

Thư mục `reporting-and-tests/` chứa toàn bộ sản phẩm của **Sinh viên 3**:
1. **`docs/` (Ngày 1–7):**
   - `docs/00_mo_dau.md`: Mục 1 – Mở đầu (bài toán, mục tiêu, phạm vi, phân công nhóm).
   - `docs/01_co_so_ly_thuyet.md`: Mục 2 – Cơ sở lý thuyết & 5 tiêu chí so sánh (kèm giới hạn Service-level Federation).
   - `docs/02_so_do_kien_truc.md`: Bộ sơ đồ Mermaid (Kiến trúc tổng thể, Luồng Replication, Luồng Federation/KB3, Luồng đo độ trễ KB2).
   - `docs/04_thiet_ke_he_thong.md`: Mục 3 – Thiết kế hệ thống (kiến trúc 6 container, schema 3 DB, OpenAPI contract).
   - `docs/03_ket_qua_thuc_nghiem.md`: Mục 6 – Kết quả thực nghiệm chính thức KB1–KB3 & Bảng so sánh 5 tiêu chí.
   - `docs/05_ket_luan_va_phu_luc_ai.md`: Mục 7 & 8 – Đánh giá, kết luận, hạn chế, hướng phát triển & Phụ lục AI.
   - `docs/06_dan_y_slide_thuyet_trinh.md`: Dàn ý 12 Slide thuyết trình, kịch bản Demo Ngày 8 & bộ câu hỏi vấn đáp.
   - `docs/metrics_and_contract.md`: Chốt chỉ số đo (`T0`, `T1`, `T2`, `ΔT`, `response_time_ms`, `MB`), cổng (`8001`–`8004`) và hợp đồng JSON/CSV.
2. **`reporting_api/` (Ngày 2–3):**
   - `main.py`: FastAPI service cung cấp `GET /replication/report/{student_id}` và `GET /health`, kết nối tới `reporting_db` của SV1.
   - `Dockerfile` & `requirements.txt`: Sẵn sàng đóng gói thành container `reporting-service` (port `8004`) khi ghép ở Sync 2.
3. **`tests/` (Ngày 2–5):**
   - `tests/test_reporting_api.py` & `tests/test_measure_scenarios.py`: Unit test tự động bằng `pytest`.
   - `tests/measure_scenarios.py`: Script chạy tự động 3 kịch bản (KB1, KB2, KB3) và xuất log ra `results/*.csv`.

---

## 1. Chạy kiểm thử nhanh `Reporting API` ở máy local

> **Ghi chú (Mục C1):** Máy SV3 sẽ là máy chạy chính toàn bộ cụm Docker Compose và script đo đạc (vì máy SV2 có PostgreSQL khác chiếm cổng `5432`).

### Cài thư viện (nên dùng chung `.venv` ở thư mục gốc repo)
```powershell
pip install -r reporting-and-tests/reporting_api/requirements.txt
```

### Chạy Unit Test (không cần bật Docker/Postgres)
```powershell
pytest reporting-and-tests/tests -v
```

### Chạy `Reporting API` nối vào PostgreSQL Docker của SV1
1. Vì cổng `5432` trên máy Windows đang bận, tạo file `.env` (đã có trong `.gitignore`, không commit lên Git) ở thư mục gốc `THHT_RIPT1305/.env` với nội dung:
   ```env
   POSTGRES_PORT=5434
   ```
   *(Lưu ý: các container trong `docker-compose.yml` vẫn giữ `DB_PORT=5432`, chỉ script chạy trực tiếp trên Windows như `seed.py` hoặc `uvicorn` mới truyền `$env:DB_PORT="5434"`.)*
2. Đảm bảo cụm Docker của SV1 đang chạy (`docker compose up -d`) và đã seed 10.000 bản ghi:
   ```powershell
   $env:DB_PORT="5434"
   python replication-db/seed.py --count 10000 --reset
   ```
3. Khởi động `Reporting API` trên cổng `8004` (khi chạy trực tiếp ngoài Docker):
   ```powershell
   $env:DB_PORT="5434"
   uvicorn main:app --app-dir reporting-and-tests/reporting_api --reload --port 8004
   ```
4. Mở Swagger UI để kiểm tra trực tiếp: `http://localhost:8004/docs`
5. Chạy thử KB1 riêng cho nhánh Replication (khi chưa ghép SV2):
   ```powershell
   python reporting-and-tests/tests/measure_scenarios.py --scenario kb1 --replication-only --repeats 3
   ```

### Chạy KB3 và khôi phục giữa các lượt thử (theo mục A6 của SV2)
- Trước khi thử KB3, có thể dừng thêm `replication-job` nếu muốn cô lập phía nguồn hoàn toàn (`docker stop thht-replication-job`).
- Chạy kịch bản `stop` hoặc `pause` với `finance-service`:
  ```powershell
  docker stop finance-service
  python reporting-and-tests/tests/measure_scenarios.py --scenario kb3 --fault-mode stop --repeats 3
  docker start finance-service
  python reporting-and-tests/tests/measure_scenarios.py --scenario wait-finance-ok
  ```

---

## 2. Đoạn cấu hình ghép vào `docker-compose.yml` ở Sync 2 (Ngày 3)

Khi nhóm ghép toàn bộ các service vào `docker-compose.yml` ở mốc Sync 2 (bao gồm `include` file compose của SV2), bổ sung service sau cho SV3:

```yaml
  reporting-service:
    build:
      context: ./reporting-and-tests/reporting_api
      dockerfile: Dockerfile
    container_name: thht-reporting-service
    depends_on:
      postgres:
        condition: service_healthy
    environment:
      DB_HOST: postgres
      DB_PORT: 5432
      DB_USER: ${POSTGRES_USER:-admin}
      DB_PASSWORD: ${POSTGRES_PASSWORD:-admin123}
      DB_NAME: reporting_db
    ports:
      - "8004:8004"
    restart: unless-stopped
```
