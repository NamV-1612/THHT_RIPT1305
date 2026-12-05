# Mục 3: Thiết kế hệ thống

Tài liệu này tổng hợp thiết kế kiến trúc tổng thể, lược đồ cơ sở dữ liệu (`replication-db/init.sql`), hợp đồng API (`federation-services/openapi.yaml`) và luồng xử lý của toàn hệ thống 6 container.

---

## 3.1. Kiến trúc triển khai Docker Compose

Hệ thống chạy đồng bộ thông qua một tệp `docker-compose.yml` ở thư mục gốc gồm **6 container** kết nối trong cùng mạng nội bộ Docker (`thht_ript1305_default`):

| STT | Tên service / container | Công nghệ | Cổng (Host:Container) | Vai trò trong kiến trúc |
|---|---|---|---|---|
| 1 | `postgres` (`thht-postgres`) | PostgreSQL 16 Alpine | `${POSTGRES_PORT:-5432}:5432` | Chứa 3 database độc lập: `academic_db`, `finance_db`, `reporting_db` |
| 2 | `replication-job` (`thht-replication-job`) | Python 3.12 + `psycopg` | *(worker nền)* | Chạy Incremental Sync chu kỳ `30s` từ 2 DB nguồn sang `reporting_db` |
| 3 | `academic-service` (`academic-service`) | Python 3.13 + FastAPI + SQLAlchemy | `8001:8001` | Source API đọc dữ liệu học vụ từ `academic_db` |
| 4 | `finance-service` (`finance-service`) | Python 3.13 + FastAPI + SQLAlchemy | `8002:8002` | Source API đọc và cập nhật học phí trên `finance_db` |
| 5 | `federation-service` (`federation-service`) | Python 3.13 + FastAPI + `httpx` | `8003:8003` | Federation Aggregator gọi song song `8001` và `8002` (timeout `2.0s`) |
| 6 | `reporting-service` (`thht-reporting-service`) | Python 3.12 + FastAPI + `psycopg_pool` | `8004:8004` | Reporting API đọc trực tiếp từ bản sao `reporting_db` |

> **Ghi chú cấu hình cổng & DNS:**
> - Khi máy host trùng cổng `5432`, sử dụng biến môi trường `POSTGRES_PORT=5434` trong tệp `.env` cục bộ; bên trong mạng Docker, các service vẫn kết nối `postgres:5432`.
> - `federation-service` cấu hình `dns: 127.0.0.1` và `httpx.Limits(max_keepalive_connections=0)` để phát hiện ngay lỗi `ConnectionRefused` khi `finance-service` bị `docker stop` mà không bị treo chờ DNS ngoài.

*(Chèn Hình 3.1: Sơ đồ kiến trúc tổng thể hệ thống từ `reporting-and-tests/docs/02_so_do_kien_truc.md` Mục 1.)*

---

## 3.2. Thiết kế cơ sở dữ liệu (3 Database tách biệt)

### 3.2.1. `academic_db` – Bảng `students`
| Tên cột | Kiểu dữ liệu | Ràng buộc / Ghi chú |
|---|---|---|
| `student_id` | `VARCHAR(20)` | `PRIMARY KEY` (ví dụ `SV00001`–`SV10000`) |
| `full_name` | `VARCHAR(100)` | `NOT NULL` |
| `class_name` | `VARCHAR(50)` | `NOT NULL` |
| `registered_credits` | `INT` | `NOT NULL` |
| `updated_at` | `TIMESTAMP` | `NOT NULL DEFAULT NOW()`, có index `idx_students_updated_at` phục vụ Incremental Sync |

### 3.2.2. `finance_db` – Bảng `tuition_accounts`
| Tên cột | Kiểu dữ liệu | Ràng buộc / Ghi chú |
|---|---|---|
| `student_id` | `VARCHAR(20)` | `PRIMARY KEY`, khớp 1-1 với `academic_db.students` |
| `tuition_fee` | `NUMERIC(12, 2)` | `NOT NULL` |
| `paid_amount` | `NUMERIC(12, 2)` | `NOT NULL` |
| `status` | `VARCHAR(20)` | `NOT NULL` (`PAID`, `PARTIAL`, `UNPAID`) |
| `updated_at` | `TIMESTAMP` | `NOT NULL DEFAULT NOW()`, có index `idx_tuition_updated_at`; tự cập nhật `NOW()` khi gọi `PUT /tuition` |

### 3.2.3. `reporting_db` – Bảng `student_reports` và `sync_metadata`
- **Bảng `student_reports`** (dữ liệu đã hợp nhất cho nhánh Replication):
  - `student_id` (`VARCHAR(20) PRIMARY KEY`), `full_name` (`VARCHAR(100)`), `class_name` (`VARCHAR(50)`), `registered_credits` (`INT`), `tuition_fee` (`NUMERIC(12,2)`), `paid_amount` (`NUMERIC(12,2)`), `status` (`VARCHAR(20)`), `academic_updated_at` (`TIMESTAMP`), `finance_updated_at` (`TIMESTAMP`), `synced_at` (`TIMESTAMP NOT NULL DEFAULT NOW()`).
- **Bảng `sync_metadata`** (lưu mốc watermark đồng bộ gia tăng):
  - `source_name` (`VARCHAR(50) PRIMARY KEY`: `'academic'` hoặc `'finance'`), `last_synced_at` (`TIMESTAMP NOT NULL`).

---

## 3.3. Hợp đồng API (OpenAPI 3.1.0) & Định dạng JSON thống nhất

### 3.3.1. Danh sách Endpoint
| Endpoint | Service | Chức năng & Hành vi |
|---|---|---|
| `GET /academic/students/{student_id}` | `academic-service` (8001) | Trả thông tin học vụ kèm `updated_at` UTC (`404` nếu không có, `422` nếu sai định dạng ID) |
| `GET /finance/students/{student_id}` | `finance-service` (8002) | Trả thông tin học phí kèm `updated_at` UTC |
| `PUT /finance/students/{student_id}/tuition` | `finance-service` (8002) | Nhận `{"tuition_fee": int}`, tính lại `status` (`PAID`/`PARTIAL`/`UNPAID`) và cập nhật `updated_at = NOW()` |
| `GET /federation/report/{student_id}` | `federation-service` (8003) | Gọi song song Academic + Finance (`timeout = 2.0s`); nếu Finance lỗi/treo trả **HTTP 200 Partial Response** kèm `warning`; nếu cả 2 nguồn lỗi trả **HTTP 503** |
| `GET /replication/report/{student_id}` | `reporting-service` (8004) | Đọc bản sao từ `reporting_db.student_reports`, tính `data_updated_at = GREATEST(academic_updated_at, finance_updated_at)`, trả `source_status = {"academic": "replica", "finance": "replica"}` |
| `GET /health` | `reporting-service` (8004) | Kiểm tra kết nối `reporting_db`, tổng số dòng `student_reports` và watermark `sync_metadata` |

### 3.3.2. Cấu trúc Schema `Report` dùng chung (12 khóa JSON)
Cả `/federation/report/{student_id}` và `/replication/report/{student_id}` đều trả về chính xác 12 khóa JSON sau:
- `student_id` (`string`, regex `^[A-Za-z0-9_-]+$`, `maxLength: 20`)
- `full_name` (`string | null`), `class_name` (`string | null`), `registered_credits` (`integer | null`)
- `tuition_fee` (`integer | null`, VND), `paid_amount` (`integer | null`, VND), `status` (`"PAID" | "PARTIAL" | "UNPAID" | null`)
- `data_updated_at` (`string | null`, ISO-8601 UTC kết thúc bằng `Z`)
- `synced_at` (`string | null`, ISO-8601 UTC với Replication; luôn `null` với Federation)
- `source_status` (`{"academic": SourceStatus, "finance": SourceStatus}`, với tập giá trị `ok | not_found | timeout | unavailable | error | replica`)
- `warning` (`string | null`)
- `response_time_ms` (`number`, tính bằng `time.perf_counter()` trên server)

---

## 3.4. Sơ đồ tuần tự xử lý các kịch bản chính

*(Chèn các sơ đồ Mermaid từ `reporting-and-tests/docs/02_so_do_kien_truc.md` khi xuất sang Word:)*
- **Hình 3.2:** Luồng đồng bộ gia tăng Data Replication & truy vấn `reporting_db` (Mục 2 trong `02_so_do_kien_truc.md`).
- **Hình 3.3:** Luồng Data Federation bình thường và xử lý sự cố Kịch bản 3 `stop` / `pause` (Mục 3 trong `02_so_do_kien_truc.md`).
- **Hình 3.4:** Luồng đo độ trễ cập nhật $T_0, T_1, T_2, \Delta T$ ở Kịch bản 2 (Mục 4 trong `02_so_do_kien_truc.md`).
