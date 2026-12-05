# Báo cáo Kết quả Thực nghiệm Chính thức (Ngày 5 – 10.000 bản ghi)

Tài liệu này tổng hợp nguyên văn số liệu đo thực tế từ cụm 6 container Docker (`thht-postgres`, `thht-replication-job`, `academic-service`, `finance-service`, `federation-service`, `thht-reporting-service`) với tập dữ liệu **10.000 sinh viên** và chu kỳ đồng bộ `SYNC_INTERVAL_SECONDS = 30`.

Nguồn log CSV thô lưu tại `reporting-and-tests/results/`:
- `kb1_baseline_latency.csv`
- `kb2_freshness_lag.csv`
- `kb2_polling_trace.csv`
- `kb3_resilience.csv`

---

## 1. Kịch bản 1 (KB1) – Lưu trữ & Độ trễ nền

### 1.1. Dung lượng lưu trữ PostgreSQL (`replication-db/measure_storage.sql`)

| Database | Bảng | Live rows | Dead rows (trước / sau KB2) | Table data | Indexes | Tổng dung lượng bảng | Full DB size |
|---|---|---:|---:|---:|---:|---:|---:|
| `academic_db` | `students` | 10.000 | 0 / 0 | 760 kB | 320 kB | **1.112 kB** (1.138.688 B) | 8.655 kB |
| `finance_db` | `tuition_accounts` | 10.000 | 0 / 3 | 616 kB | 320 kB | **968 kB** (991.232 B) | 8.511 kB |
| `reporting_db` | `student_reports` | 10.000 | 0 / 3 | 2.016 kB | 456 kB | **2.504 kB** (2.564.096 B) | 10.079 kB |
| `reporting_db` | `sync_metadata` | 2 | 0 / 3 | 8.192 B | 16 kB | **24 kB** (24.576 B) | 10.079 kB |

**Nhận xét kỹ thuật (MVCC & lưu trữ bản sao):**
- Phương án **Replication** tốn thêm **2.528 kB** (`~2,47 MiB` / `2,59 MB`, riêng `student_reports` là `2.504 kB`) cho 10.000 dòng và bảng watermark, trong khi **Federation** tốn **0 MB** lưu trữ bản sao.
- Bảng `student_reports` (`2.016 kB` phần dữ liệu) lớn hơn tổng `students + tuition_accounts` (`760 + 616 = 1.376 kB`) vì: (1) lưu thêm 3 cột timestamp (`academic_updated_at`, `finance_updated_at`, `synced_at`), và (2) trong lần sync đầu tiên `replication_job.py` thực hiện `INSERT` 10.000 dòng từ Academic rồi `ON CONFLICT DO UPDATE` 10.000 dòng từ Finance, khiến cơ chế MVCC của PostgreSQL cấp phát trang nhớ cho phiên bản dòng mới. Sau 3 lượt `PUT` ở KB2, `dead_rows` xuất hiện đúng `3` ở cả `tuition_accounts`, `student_reports` và `sync_metadata` trước khi `autovacuum` dọn dẹp.

### 1.2. Độ trễ truy vấn nền (`SV00001`, 3 lần chạy)

| Lần | Replication `server_ms` | Replication `client_rtt_ms` | Federation `server_ms` | Federation `client_rtt_ms` |
|---:|---:|---:|---:|---:|
| 1 | 0,977 | 77,866 | 9,4 | 27,553 |
| 2 | 1,005 | 8,793 | 11,2 | 16,752 |
| 3 | 1,067 | 11,611 | 30,3 | 36,907 |
| **Trung bình** | **1,016 ms** | **32,757 ms** | **16,967 ms** | **27,071 ms** |

> *Giải thích số liệu:* Phía server, Replication chỉ đọc 1 bảng đã hợp nhất tại `reporting_db` nên nhanh hơn ~16,7 lần (`1,016 ms` so với `16,967 ms` của Federation do Federation phải gọi song song 2 HTTP service và truy vấn 2 DB nguồn). Ở phía client, lần 1 Replication có RTT `77,866 ms` do chi phí khởi tạo kết nối HTTP/TCP ban đầu của client kiểm thử; từ lần 2–3 khi tái sử dụng kết nối, client RTT của Replication giảm xuống còn `8,793–11,611 ms`, thấp hơn Federation (`16,752–36,907 ms`).

---

## 2. Kịch bản 2 (KB2) – Sửa học phí & Độ trễ cập nhật (`SV00002`, chu kỳ sync 30s)

| Lần | Học phí cũ → mới (VND) | `T0` (UTC) | `T1` Federation (UTC) | `T1 - T0` (s) | `T2` Replication (UTC) | $\Delta T = T2 - T0$ (s) |
|---:|---|---|---|---:|---|---:|
| 1 | 9.750.000 → 15.000.000 | `14:33:08.571Z` | `14:33:08.589Z` | 0,018 | `14:33:19.760Z` | **11,213** |
| 2 | 15.000.000 → 16.000.000 | `14:33:20.594Z` | `14:33:20.607Z` | 0,013 | `14:33:49.944Z` | **29,375** |
| 3 | 16.000.000 → 17.000.000 | `14:33:50.772Z` | `14:33:50.785Z` | 0,013 | `14:34:19.978Z` | **29,232** |
| **Trung bình** | — | — | — | **0,015 s** | — | **23,273 s** |

Log `thht-replication-job` ghi nhận mỗi chu kỳ Incremental Sync sau từng lần `PUT` chỉ kéo đúng `finance_changed=1` bản ghi thay vì quét lại 10.000 dòng (`duration_ms` lần lượt `83,8 ms`, `75,9 ms`, `42,1 ms`).

---

## 3. Kịch bản 3 (KB3) – Tình huống `finance-service` tạm ngừng / treo (`SV00001`, 3 lần mỗi chế độ)

*(Trong lúc đo KB3, `thht-replication-job` được tạm dừng để cô lập hoàn toàn phía nguồn và khôi phục lại sau khi đo.)*

| Tình huống | Phương án | HTTP Status | Đầy đủ dữ liệu Finance | `server_ms` TB | `client_rtt_ms` TB | Hành vi ghi nhận (`source_status` & `warning`) |
|---|---|---:|---:|---:|---:|---|
| **`docker stop finance-service`** | Replication | 200 | **100%** (3/3) | **0,767 ms** | **10,483 ms** | `{"academic": "replica", "finance": "replica"}`, `warning = null` |
| **`docker stop finance-service`** | Federation | 200 (Partial) | **0%** (0/3) | **18,900 ms** | **42,955 ms** | `{"academic": "ok", "finance": "unavailable"}`, `warning = "Thiếu dữ liệu từ: finance (unavailable)"` |
| **`docker pause finance-service`** | Replication | 200 | **100%** (3/3) | **0,979 ms** | **10,640 ms** | `{"academic": "replica", "finance": "replica"}`, `warning = null` |
| **`docker pause finance-service`** | Federation | 200 (Partial) | **0%** (0/3) | **2.002,800 ms** | **2.042,391 ms** | `{"academic": "ok", "finance": "timeout"}`, `warning = "Thiếu dữ liệu từ: finance (timeout)"` |

Sau khi chạy `docker start` / `docker unpause finance-service`, `GET /federation/report/SV00001` phục hồi `source_status.finance == "ok"` lần lượt sau **`0,465 s`** (sau `stop`) và **`0,446 s`** (sau `pause`).

---

## 4. Bảng so sánh tổng hợp theo 5 tiêu chí (Mục 6 – Số liệu thực tế)

| Tiêu chí | Kỳ vọng lý thuyết | Data Replication (số liệu đo) | Data Federation (số liệu đo) |
|---|---|---|---|
| **Độ mới dữ liệu** | Federation mới hơn (real-time) | Cũ hơn trong khoảng chu kỳ sync 30s (vẫn giữ giá trị cũ trước mốc `T2`) | **Mới tức thời** tại thời điểm gọi (`T1 ≈ T0`, lệch trung bình `0,015 s`) |
| **Độ trễ cập nhật** | Replication có $\Delta T$ theo chu kỳ đồng bộ | $\Delta T$ TB = **23,273 giây** (3 lần: `11,213s`; `29,375s`; `29,232s`) | $\approx$ **0 giây** (`T1 - T0` TB = `0,015 giây`) |
| **Lưu trữ bản sao** | Replication tốn thêm dung lượng | **2.528 kB** (`~2,59 MB` gồm `student_reports` 2.504 kB + `sync_metadata` 24 kB) / 10.000 dòng | **0 MB** (không lưu bản sao vật lý) |
| **Phụ thuộc hệ thống nguồn** | Federation phụ thuộc cao | **Thấp lúc đọc** (đọc trực tiếp `reporting_db`, server TB `0,767–1,016 ms`) | **Cao** (phải gọi 2 API nguồn; khi `finance-service` ngừng thì `unavailable` ~`18,9 ms`, khi treo thì chờ timeout ~`2.002,8 ms`) |
| **Độ sẵn sàng truy vấn** | Replication cao hơn khi nguồn lỗi | **100% đầy đủ dữ liệu** ở cả KB3 `stop` và `pause` (6/6 lượt HTTP 200 đủ Academic + Finance) | **0% đầy đủ dữ liệu Finance** ở KB3 (6/6 lượt trả Partial Response thiếu Finance; 100% giữ được dữ liệu Academic nhờ fallback) |
