# Chốt Chỉ số Đo đạc & Hợp đồng API (Đã thống nhất SV2 – SV3 tại Sync 1)

Tài liệu này tổng hợp danh sách chỉ số cần ghi nhận cho 3 kịch bản thực nghiệm (KB1–KB3) và quy ước hợp đồng API giữa `Federation Service` (SV2) và `Reporting API` (SV3) dựa trên schema `reporting_db` của SV1 (`replication-db/init.sql`).

---

## 1. Danh sách chỉ số cần log (Ngày 1)

| Ký hiệu | Tên cột CSV | Đơn vị / Định dạng | Ý nghĩa & Cách thu thập |
|---|---|---|---|
| `T0` | `t0_put_timestamp` | ISO-8601 (local system clock) | Thời điểm bắt đầu gọi `PUT /finance/students/{id}/tuition` ở KB2 |
| `T1` | `t1_federation_seen` | ISO-8601 | Thời điểm đầu tiên `GET /federation/report/{id}` trả về giá trị học phí mới |
| `T2` | `t2_replication_seen` | ISO-8601 | Thời điểm đầu tiên `GET /replication/report/{id}` trả về giá trị học phí mới (sau khi job sync chạy xong) |
| `ΔT` | `delta_t_seconds` | Giây (`float`, làm tròn 3 chữ số) | Độ trễ cập nhật của Replication: $\Delta T = T2 - T0$ (so với chu kỳ sync 30s của `replication-job`) |
| `response_time_ms` | `client_rtt_ms`, `server_response_time_ms` | Milliseconds (`float`) | Thời gian phản hồi đo từ phía client (`time.perf_counter()`) và giá trị `response_time_ms` do API trả về |
| `MB` | `size_mb`, `live_rows`, `dead_rows` | MB / Số dòng | Dung lượng bảng và toàn DB đo từ `replication-db/measure_storage.sql` (`pg_total_relation_size`, `pg_database_size`, `n_live_tup`, `n_dead_tup`) |

> **Chốt hạ tầng chạy thí nghiệm (Mục C1):** Toàn bộ cụm Docker (`postgres`, `replication-job`, `academic-service`, `finance-service`, `federation-service`, `reporting-service`) sẽ chạy trên **máy SV3** (cùng host với script đo `measure_scenarios.py` để dùng chung đồng hồ hệ thống; máy SV2 có PostgreSQL khác chiếm cổng `5432`).

---

## 2. Hợp đồng API & Quy ước JSON đã chốt (A1–A7)

### Cổng (Port) thống nhất toàn hệ thống (A7)
| Service | Phụ trách | Port |
|---|---|---|
| `postgres` | SV1 | `5432` |
| `academic-service` | SV2 | `8001` |
| `finance-service` | SV2 | `8002` |
| `federation-service` | SV2 | `8003` |
| `reporting-service` | SV3 | `8004` |

### Định dạng JSON chuẩn (12 khóa cấp cao nhất)
Ví dụ response từ `GET /replication/report/{id}` (cổng `8004`):
```json
{
  "student_id": "SV00001",
  "full_name": "Nguyen Van An",
  "class_name": "D22CQCN01-B",
  "registered_credits": 18,
  "tuition_fee": 11700000,
  "paid_amount": 5850000,
  "status": "PARTIAL",
  "data_updated_at": "2026-01-01T00:00:00Z",
  "synced_at": "2026-12-04T09:30:05.123456Z",
  "source_status": {
    "academic": "replica",
    "finance": "replica"
  },
  "warning": null,
  "response_time_ms": 2.45
}
```

### Quy ước chi tiết từng trường & mã lỗi (A1–A5)
| Hạng mục | Quy ước đã chốt |
|---|---|
| `status` học phí (A3) | Giá trị hợp lệ: `PAID`, `PARTIAL`, `UNPAID`; tiền tệ (`tuition_fee`, `paid_amount`) là số nguyên `int` (đơn vị VND) theo `openapi.yaml` của SV2 |
| `data_updated_at` (A1) | Timestamp ISO-8601 UTC lớn nhất giữa 2 nguồn (`GREATEST(academic_updated_at, finance_updated_at)`) |
| `synced_at` | Timestamp ISO-8601 UTC từ `student_reports.synced_at` (`null` đối với Federation) |
| Bộ ID test chuẩn (SV1) | KB1/test chung: `SV00001`–`SV00010` (`SV00001=PARTIAL`, `SV00002=UNPAID`, `SV00003=PAID`); KB2 dùng riêng `SV00002` (hoặc `SV09999`) |
| `source_status` (A2) | **Cùng là object** `{"academic": ..., "finance": ...}`. Federation trả `ok` / `unavailable` / `timeout` / `not_found` / `error`; Replication trả `replica` (hoặc `not_found` nếu bản sao chưa có trường nguồn đó) |
| Mã lỗi HTTP (A3) | Không tìm thấy `student_id` -> `404`; sai định dạng `student_id` -> `422`; DB/cả 2 nguồn đều ngừng -> `503` |
| `PUT` học phí KB2 (A5) | `PUT http://localhost:8002/finance/students/{id}/tuition` với JSON body `{"tuition_fee": 15000000}` |

---

## 3. Lưu ý vận hành KB3 (A6) & Quy ước CSV

### Lưu ý khi chạy KB3 với container `finance-service`
1. Đặt timeout HTTP phía client kiểm thử khoảng **10 giây** (vì khi `docker pause finance-service`, `federation-service` chờ timeout 2.0s rồi mới trả Partial Response).
2. Khi thử chứng minh khả năng tách biệt nguồn ở KB3, lưu ý dừng cả `replication-job` nếu muốn cô lập hoàn toàn phía nguồn (vì `replication-job` đọc thẳng `finance_db`, không đi qua `finance-service`). Trong mọi trường hợp, `reporting-service` chỉ đọc `reporting_db` nên luôn trả đủ dữ liệu.
3. **Sau mỗi lần thử (`stop` hoặc `pause`)**, thực hiện `docker start finance-service` / `docker unpause finance-service` và chờ `source_status.finance == "ok"` trên `GET /federation/report/{id}` rồi mới đo lượt tiếp theo.

### Các file CSV đầu ra tại `reporting-and-tests/results/`
- `kb1_baseline_latency.csv`: `run_id, method, student_id, http_status, tuition_fee, client_rtt_ms, server_response_time_ms, synced_at, warning, timestamp`
- `kb2_freshness_lag.csv`: `run_id, student_id, t0_put, t1_federation_seen, t2_replication_seen, delta_t_seconds, old_tuition_fee, new_tuition_fee, sync_interval_s`
- `kb2_polling_trace.csv`: `run_id, elapsed_from_t0_s, method, http_status, tuition_fee, data_updated_at, synced_at, client_rtt_ms`
- `kb3_resilience.csv`: `run_id, fault_mode, method, student_id, http_status, has_academic_data, has_finance_data, source_status, warning, client_rtt_ms, server_response_time_ms, timestamp`
