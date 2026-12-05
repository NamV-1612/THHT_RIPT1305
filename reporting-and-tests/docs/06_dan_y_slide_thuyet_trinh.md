# Dàn ý Slide Thuyết trình & Kịch bản Demo (Ngày 7–8)

**Chủ đề 03:** *So sánh Data Replication và Data Federation trong tích hợp thông tin*  
**Thời lượng dự kiến:** 10–12 phút thuyết trình + 3–5 phút demo trực tiếp (tổng ~15 phút).

---

## Phần A: Cấu trúc 12 Slide đề xuất

| Slide | Tiêu đề | Người trình bày | Nội dung trọng tâm & Hình ảnh/Số liệu cần đưa vào |
|---:|---|---|---|
| **1** | **Trang bìa** | SV3 | Tên đề tài, môn học *Nhập môn Tích hợp Hệ thống (PTIT)*, danh sách 3 thành viên & vai trò (SV1, SV2, SV3). |
| **2** | **Bài toán & Mục tiêu** | SV3 | Bài toán phân mảnh dữ liệu giữa `Academic` (học vụ) và `Finance` (học phí); mục tiêu so sánh 2 phương án trên 10.000 hồ sơ qua 3 kịch bản thực nghiệm. |
| **3** | **Cơ sở lý thuyết & 5 Tiêu chí** | SV3 | Khái niệm ngắn gọn *Information-oriented Integration*, *Data Replication* vs *Data Federation* + 5 tiêu chí đánh giá. *(Nhấn mạnh hộp lưu ý phạm vi Service-level Federation khác Trino/Presto/Denodo.)* |
| **4** | **Kiến trúc tổng thể Hệ thống** | SV3 | Chèn **Hình 3.1 (Sơ đồ kiến trúc 6 container Docker)**: `postgres` (3 DB tách biệt: `academic_db`, `finance_db`, `reporting_db`), `replication-job`, `academic-service` (8001), `finance-service` (8002), `federation-service` (8003), `reporting-service` (8004). |
| **5** | **Triển khai Data Replication (SV1 + SV3)** | SV1 | Lược đồ `student_reports` & `sync_metadata`; cơ chế **Incremental Sync** chu kỳ `30s` theo cột `updated_at`; ảnh chụp log `SYNC DONE` (`10000` dòng lúc nạp đầu, `finance_changed=1` lúc cập nhật). |
| **6** | **Triển khai Data Federation (SV2)** | SV2 | Gọi song song 2 REST API bằng `httpx.AsyncClient` + `asyncio.gather`, `SOURCE_TIMEOUT = 2.0s`; xử lý *Partial Response* (HTTP 200 kèm `source_status` & `warning`); nêu rõ giới hạn mức dịch vụ. |
| **7** | **Kịch bản 1 (KB1) – Lưu trữ & Độ trễ nền** | SV1 & SV3 | Bảng dung lượng từ `measure_storage.sql`: `student_reports` **2.504 kB** (`+ sync_metadata 24 kB = 2.528 kB ≈ 2,59 MB`) vs `students` **1.112 kB**, `tuition_accounts` **968 kB**; giải thích MVCC. Latency server TB: Replication **1,016 ms** vs Federation **16,967 ms**. |
| **8** | **Kịch bản 2 (KB2) – Sửa học phí & Độ trễ** | SV2 & SV3 | Chèn **Sơ đồ tuần tự KB2** (`T0`, `T1`, `T2`, `ΔT`). Bảng 3 lần đo `SV00002`: Federation thấy ngay sau **`0,015 s`**; Replication cập nhật sau **`11,213 s` / `29,375 s` / `29,232 s`** (TB **`23,273 s`**). |
| **9** | **Kịch bản 3 (KB3) – Finance ngừng / treo** | SV2 & SV3 | So sánh 2 chế độ: `docker stop` (Federation `unavailable` ~**18,9 ms**) và `docker pause` (Federation `timeout` ~**2.002,8 ms**); Replication trả đủ **100%** dữ liệu ở cả 2 tình huống (`0,767–0,979 ms`). Phục hồi sau `0,45–0,47 s`. |
| **10** | **Bảng so sánh tổng hợp 5 tiêu chí** | SV3 | Đưa nguyên **Bảng so sánh 5 tiêu chí** (Mục 4 của `03_ket_qua_thuc_nghiem.md`) với số liệu đo thực tế 100%. |
| **11** | **Kết luận, Hạn chế & Hướng phát triển** | SV3 | Khi nào dùng Replication vs Federation vs Hybrid; hạn chế (Service-level, polling 30s, môi trường local) & hướng phát triển (CDC Debezium, Circuit Breaker, Trino). |
| **12** | **Phụ lục AI & Q&A** | Cả nhóm | Tóm tắt công cụ AI hỗ trợ & 4 bước nhóm tự kiểm chứng (`pytest` 11/11, đối chiếu JSON 8003/8004, chạy thật 10.000 dòng, đối chiếu CSV); cảm ơn & mời câu hỏi. |

---

## Phần B: Kịch bản Demo trực tiếp & Dự phòng (Ngày 8)

### Phân vai khi Demo (3–5 phút)
1. **Chuẩn bị trước giờ bảo vệ:**
   - Bật sẵn cụm 6 container (`docker compose up -d`), kiểm tra `/health` port `8004` có đủ `10000` bản ghi.
   - Mở sẵn 3 cửa sổ: (1) Terminal chạy script/lệnh Docker; (2) Browser Swagger `/docs` cổng `8003` & `8004`; (3) Video quay dự phòng 3 kịch bản (dùng ngay nếu mạng/máy trục trặc).
2. **Trình tự Demo trực tiếp:**
   - **Bước 1 – Giới thiệu hạ tầng (SV1, ~45 giây):** Chạy `docker ps` cho thấy 6 container đang chạy, hiển thị log `thht-replication-job` và kết quả `measure_storage.sql` minh chứng bản sao `2.504 kB` / `10.000` dòng.
   - **Bước 2 – Demo KB1 & KB2 (SV2 + SV3, ~90 giây):** SV3 gọi `GET` cho `SV00002` trên cổng `8003` và `8004`; SV2 gọi `PUT` sửa học phí `SV00002`; SV3 chạy `measure_scenarios.py --scenario kb2 --run-id 4` hoặc gọi lại 2 cổng để cho thấy `8003` cập nhật ngay còn `8004` đợi đến chu kỳ `30s` mới đổi.
   - **Bước 3 – Demo KB3 (SV2 + SV3, ~90 giây):** SV2 chạy `docker stop finance-service` (rồi `start` và `pause`); SV3 gọi `8003` cho thấy **Partial Response** (`warning`, `tuition_fee: null`) và gọi `8004` cho thấy Replication vẫn trả đủ dữ liệu bình thường. Sau demo nhớ `docker unpause` / `start` lại `finance-service`.

### Checklist câu hỏi vấn đáp cả nhóm cần nắm vững (15% điểm)
- Tại sao `student_reports` (`2.016 kB` data) lớn hơn tổng `students` + `tuition_accounts` (`760 + 616 = 1.376 kB`)? *(Cột timestamp bổ sung + lần sync đầu INSERT Academic rồi ON CONFLICT UPDATE Finance tạo phiên bản dòng MVCC.)*
- Tại sao `replication_job.py` dùng `WHERE updated_at > last_synced_at`? Có rủi ro bỏ sót nếu nhiều dòng trùng đúng một timestamp không? *(Có `ORDER BY updated_at ASC, student_id ASC` và watermark lấy `max(updated_at)` của batch đã sync.)*
- Tại sao `federation-service` đặt `dns: 127.0.0.1` và `max_keepalive_connections=0`? *(Tránh chờ phân giải DNS ngoài và tránh dùng lại socket cũ sau khi container `finance-service` restart.)*
- Sự khác nhau về `server_response_time_ms` của Federation giữa `docker stop` (~18,9 ms) và `docker pause` (~2.002,8 ms) là do đâu? *(`stop` đóng cổng ngay -> `ConnectionRefused` tức thì; `pause` đóng băng tiến trình nhưng giữ socket mở -> phải chờ hết `SOURCE_TIMEOUT = 2s`.)*
