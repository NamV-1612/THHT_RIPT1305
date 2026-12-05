# Mục 7 & Mục 8: Đánh giá, Kết luận & Phụ lục AI

> **Lưu ý tiến độ:** Bản nháp hoàn chỉnh của SV3 để cả nhóm (SV1, SV2, SV3) cùng rà soát và bổ sung thêm nhận xét thực tế từ quá trình code của SV1 & SV2 trước khi đóng bản Word cuối (Sync 4).

---

## Mục 7: Đánh giá, Kết luận, Hạn chế & Hướng phát triển

### 7.1. Đánh giá tổng hợp dựa trên số liệu thực nghiệm
Qua thực nghiệm trên 10.000 hồ sơ sinh viên với 3 kịch bản KB1–KB3, nhóm rút ra các nhận định định lượng sau:

1. **Đánh đổi giữa Độ mới dữ liệu (Freshness) và Độ sẵn sàng (Availability):**
   - **Data Federation** cung cấp dữ liệu gần như tức thời (`T1 - T0` trung bình `0,015 giây` ở KB2) mà không tốn bất kỳ dung lượng lưu trữ bản sao nào (`0 MB`). Tuy nhiên, hệ thống phụ thuộc hoàn toàn vào tình trạng của các nguồn: khi `finance-service` ngừng hoạt động (`docker stop`) hoặc bị treo (`docker pause`), tỷ lệ trả đủ thông tin học phí giảm xuống `0%` (trả *Partial Response* thiếu dữ liệu Finance, và trong tình huống treo mạng thì thời gian phản hồi tăng vọt lên `~2.002,8 ms` bằng đúng ngưỡng `SOURCE_TIMEOUT = 2.0s`).
   - **Data Replication** đánh đổi bằng **độ trễ cập nhật** phụ thuộc vào chu kỳ đồng bộ (`ΔT` trung bình `23,273 giây` với chu kỳ `30s`) và **dung lượng lưu trữ bổ sung** (`2.528 kB`, gồm `2.504 kB` cho `student_reports` và `24 kB` cho `sync_metadata`). Đổi lại, tốc độ truy vấn phía server nhanh hơn ~16,7 lần (`1,016 ms` so với `16,967 ms`) và đạt độ sẵn sàng **100% đầy đủ dữ liệu** ngay cả khi dịch vụ Finance ngừng hoặc treo hoàn toàn.

2. **Tối ưu đồng bộ gia tăng (Incremental Sync) & tác động MVCC:**
   - Nhờ cột `updated_at` và bảng watermark `sync_metadata`, job đồng bộ của Replication chỉ kéo đúng những dòng thay đổi (`finance_changed=1` với `42–84 ms` cho mỗi lần sửa học phí) thay vì sao chép lại toàn bộ 10.000 dòng.
   - Cơ chế MVCC của PostgreSQL khi cập nhật tạo ra *dead tuples* (`dead_rows = 3` sau 3 lần `PUT` trong KB2) và khiến `student_reports` (`2.016 kB` dữ liệu) chiếm dung lượng lớn hơn tổng phần dữ liệu hai bảng nguồn (`760 + 616 = 1.376 kB`), đòi hỏi theo dõi cấu hình `autovacuum` khi vận hành lâu dài.

### 7.2. Kết luận & Khuyến nghị lựa chọn kiến trúc
Không có phương án nào tối ưu tuyệt đối cho mọi bài toán; việc lựa chọn phụ thuộc vào ưu tiên nghiệp vụ:
- **Chọn Data Replication** cho các màn hình **báo cáo tổng hợp, thống kê cuối ngày, dashboard lãnh đạo** — nơi chấp nhận độ trễ vài chục giây nhưng cần thời gian phản hồi nhanh, không gây tải truy vấn lên CSDL nghiệp vụ (OLTP) và vẫn xem được báo cáo khi phân hệ nguồn đang bảo trì.
- **Chọn Data Federation** cho các tác vụ **tra cứu trực tiếp, đối soát thu ngân hoặc kiểm tra công nợ ngay trước khi thanh toán** — nơi yêu cầu độ chính xác dữ liệu tức thời tại thời điểm gọi và không muốn duy trì bản sao đồng bộ.
- **Kiến trúc kết hợp (Hybrid)** là hướng tối ưu trong thực tế: dùng Replication cho hệ thống báo cáo chung, và gọi API nguồn trực tiếp ở các bước xác nhận giao dịch quan trọng.

### 7.3. Hạn chế của mô hình hiện tại
1. **Phạm vi Data Federation mức dịch vụ:** Hệ thống Federation minh họa hiện chỉ tổng hợp theo từng khóa `student_id` qua HTTP REST API; chưa hỗ trợ truy vấn phân tích phức tạp nhiều bản ghi (`GROUP BY`, `JOIN` liên nguồn quy mô lớn) hay bộ tối ưu hóa truy vấn phân tán như **Trino, Presto, Denodo**.
2. **Độ trễ đồng bộ theo chu kỳ cố định (Polling):** Cơ chế kéo theo chu kỳ `30s` vẫn tạo ra khoảng trễ `0–30s` giữa nguồn và bản sao; nếu giảm chu kỳ xuống quá thấp sẽ tăng tần suất truy vấn thăm dò vào DB nguồn.
3. **Môi trường thử nghiệm cục bộ:** Toàn bộ 6 container chạy trên cùng một máy host thông qua mạng bridge Docker nên chưa phản ánh đầy đủ độ trễ truyền dẫn mạng WAN/LAN thực tế giữa các phòng ban tách biệt.

### 7.4. Hướng phát triển
- **Nâng cấp Replication sang Change Data Capture (CDC):** Tích hợp đọc PostgreSQL WAL (ví dụ **Debezium + Kafka**) để đồng bộ theo sự kiện thời gian thực, rút ngắn $\Delta T$ xuống mức dưới giây và bỏ truy vấn polling định kỳ.
- **Bổ sung Circuit Breaker & Caching ngắn hạn cho Federation:** Khi `finance-service` lỗi liên tiếp, ngắt mạch tạm thời (*circuit breaker*) để tránh chờ `timeout 2.0s` cho mọi request kế tiếp, đồng thời cải thiện trải nghiệm người dùng.
- **Thử nghiệm Distributed SQL Engine:** Nếu bài toán mở rộng sang báo cáo phân tích đa chiều trên hàng triệu dòng, có thể đánh giá thêm **Trino / PostgreSQL FDW** làm lớp Data Federation chuẩn SQL.

---

## Mục 8: Phụ lục – Công cụ AI hỗ trợ & Cách nhóm tự kiểm chứng

### 8.1. Các công cụ AI đã sử dụng và phạm vi hỗ trợ
*(Nhóm tổng hợp trung thực mức độ sử dụng công cụ AI trong quá trình thực hiện đề tài Chủ đề 03:)*
- **Công cụ sử dụng:** Trợ lý lập trình AI trong Antigravity IDE (dòng mô hình Gemini).
- **Phạm vi hỗ trợ:**
  - Tham vấn kiến trúc tách 3 database trên 1 container PostgreSQL và chuẩn hóa hợp đồng JSON/OpenAPI 3.1.0 giữa các service.
  - Gợi ý khung mã nguồn Python (`FastAPI`, `psycopg`/`psycopg_pool`, `httpx.AsyncClient`), Dockerfile, script đo đạc 3 kịch bản (`measure_scenarios.py`) và bộ unit test `pytest`.
  - Hỗ trợ dựng sơ đồ Mermaid (kiến trúc tổng thể, sơ đồ tuần tự) và biên tập cấu trúc tài liệu, dàn ý thuyết trình.

### 8.2. Quy trình nhóm tự kiểm chứng kết quả (Không tin mặc định vào đầu ra AI)
Để đảm bảo độ chính xác kỹ thuật và toàn bộ thành viên nắm vững hệ thống khi bảo vệ, nhóm thực hiện 4 lớp kiểm chứng độc lập:
1. **Kiểm tra chéo hợp đồng API & mã nguồn:** Cả 3 thành viên cùng rà soát schema `init.sql`, `openapi.yaml` và các điểm khác biệt (phát hiện và sửa kịp thời driver `postgresql+psycopg://`, kiểu tiền tệ số nguyên VND `int`, chuẩn UTC ISO-8601 `Z`, cổng `POSTGRES_PORT=5434` tránh xung đột máy cá nhân).
2. **Kiểm thử đơn vị tự động (`pytest`):** Chạy 11 unit test kiểm chứng riêng từng nhánh xử lý (`200`, `404`, `422`, `503`, `Partial Response`, bảng `sync_metadata` rỗng) đạt `11/11 passed`.
3. **Thực nghiệm trực tiếp trên cụm 6 container Docker thật với 10.000 bản ghi:** Chạy toàn bộ hệ thống trên máy thật, đối chiếu trực tiếp JSON giữa cổng `8003` và `8004`, kiểm tra log stdout của `thht-replication-job` và kết quả truy vấn `measure_storage.sql` trên PostgreSQL.
4. **Kiểm chứng số liệu thực nghiệm:** Toàn bộ số liệu đưa vào bảng so sánh đều được trích trực tiếp từ 4 file CSV log thô (`reporting-and-tests/results/*.csv`), giữ nguyên sai lệch thực tế (ví dụ độ trễ cold-start ở lần gọi đầu tiên của KB1 và `dead_rows = 3` ở KB2) để phân tích kỹ thuật trung thực.
