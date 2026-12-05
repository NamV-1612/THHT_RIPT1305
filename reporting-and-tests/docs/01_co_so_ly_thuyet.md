# Chương 1: Cơ sở lý thuyết (Bản nháp SV3 – Ngày 2)

> **Lưu ý tiến độ:** Đây là bản nháp phục vụ rà soát đầu kỳ (Ngày 2) cho Chủ đề 03: *So sánh Data Replication và Data Federation trong tích hợp thông tin*.

---

## 1.1. Tích hợp hướng thông tin (Information-oriented Integration)

Trong các hệ thống thông tin doanh nghiệp hoặc trường học, dữ liệu thường bị phân mảnh qua nhiều ứng dụng và cơ sở dữ liệu vận hành độc lập (ví dụ: hệ thống Quản lý Học vụ và hệ thống Quản lý Tài chính – Học phí). **Tích hợp hướng thông tin (Information-oriented Integration)** tập trung vào việc kết nối, hợp nhất và cung cấp một góc nhìn dữ liệu thống nhất (unified view) cho các nhu cầu tra cứu, báo cáo và phân tích từ nhiều nguồn dữ liệu khác nhau mà **không buộc các hệ thống nguồn phải hợp nhất thành một cơ sở dữ liệu duy nhất**.

Hai chiến lược phổ biến thuộc hướng tiếp cận này là **Data Replication (Sao chép dữ liệu)** và **Data Federation (Liên hợp dữ liệu)**.

---

## 1.2. Data Replication (Sao chép dữ liệu)

### Khái niệm
**Data Replication** là phương pháp trích xuất dữ liệu từ các hệ thống nguồn (Source DBs) và lưu trữ một **bản sao vật lý** tại một kho dữ liệu đích (Target/Reporting DB) theo lịch định kỳ hoặc theo dòng sự kiện. Mọi truy vấn báo cáo sau đó được thực hiện trực tiếp trên bản sao đích mà không chạm tới hệ thống nguồn tại thời điểm đọc.

### Cơ chế đồng bộ gia tăng (Incremental Replication)
Thay vì sao chép toàn bộ bảng dữ liệu trong mỗi chu kỳ (*Full Load*), hệ thống sử dụng **Incremental Sync** dựa trên cột mốc thời gian `updated_at` (watermark):
1. Lưu mốc thời gian đồng bộ thành công gần nhất (`last_synced_at`) trong bảng `sync_metadata`.
2. Ở mỗi chu kỳ (ví dụ 30 giây), job đồng bộ chỉ truy vấn các bản ghi có `updated_at > last_synced_at` từ `academic_db` và `finance_db`.
3. Thực hiện `UPSERT` (`INSERT ... ON CONFLICT DO UPDATE`) vào bảng `student_reports` của `reporting_db`, đồng thời cập nhật `synced_at = NOW()`.

### Đặc điểm kỹ thuật
- **Độ trễ dữ liệu (Propagation Lag):** Dữ liệu ở bản sao bị trễ tối đa xấp xỉ một chu kỳ đồng bộ (plus thời gian thực thi job).
- **Chi phí lưu trữ & MVCC trong PostgreSQL:** Tốn thêm dung lượng lưu trữ vật lý cho bản sao và index. Ngoài ra, cơ chế MVCC của PostgreSQL khi chạy `UPDATE` lặp lại có thể tạo ra *dead tuples* làm kích thước bảng tạm thời phình to trước khi `autovacuum` dọn dẹp.
- **Tách biệt tải & độ sẵn sàng:** Khi một hệ thống nguồn tạm ngừng, ứng dụng đọc báo cáo từ `reporting_db` vẫn hoạt động bình thường trên dữ liệu đã được sao chép trước đó.

---

## 1.3. Data Federation (Liên hợp dữ liệu)

### Khái niệm
**Data Federation** là phương pháp tích hợp tạo ra một **lớp ảo hóa/tổng hợp trung gian (Virtual/Federation Layer)** để truy vấn trực tiếp dữ liệu từ các nguồn tại thời điểm có yêu cầu (*on-demand*), hợp nhất kết quả trong bộ nhớ rồi trả về cho client mà **không lưu trữ bản sao vật lý** lâu dài.

### Phạm vi triển khai trong bài toán (Service-level Federation)
> **Giới hạn phạm vi bắt buộc:** Mô hình Data Federation trong đề tài này là **mô hình minh họa liên hợp dữ liệu ở mức dịch vụ (API/Service-level Federation)** — sử dụng một service trung gian (`Federation Aggregator`) gọi song song các REST API của từng miền (`Academic Service`, `Finance Service`) và tổng hợp JSON theo `student_id`.
>
> Mô hình này giúp minh họa trực quan các đặc tính cốt lõi (độ mới real-time, không tốn lưu trữ bản sao, phụ thuộc chặt vào tính sẵn sàng của nguồn và xử lý timeout), nhưng **khác với các hệ thống Data Federation / Distributed SQL Engine đầy đủ** như **Trino, Presto hay Denodo** — vốn hỗ trợ phân tích kế hoạch truy vấn SQL phân tán, đẩy phép lọc/kết nối xuống nguồn (*predicate/join pushdown*), quản lý metadata thống nhất và tối ưu hóa băng thông mạng trên tập dữ liệu lớn.

### Đặc điểm kỹ thuật
- **Độ mới dữ liệu:** Gần như tức thời (*real-time* tại thời điểm gọi API nguồn).
- **Chi phí lưu trữ:** Không tốn dung lượng bản sao (`0 MB` cho kho dữ liệu hợp nhất).
- **Phụ thuộc nguồn & Xử lý lỗi:** Độ trễ và khả năng thành công phụ thuộc trực tiếp vào tất cả các nguồn tham gia. Khi `Finance Service` tắt hoặc treo, lớp Federation cần áp dụng cơ chế giới hạn thời gian chờ (`timeout = 2.0s`) và trả về **Partial Response** kèm cảnh báo (`warning`) thay vì treo toàn bộ yêu cầu.

---

## 1.4. Năm tiêu chí đánh giá và so sánh

Đề tài sử dụng 5 tiêu chí định lượng và định tính để đối chiếu hai phương án trên cùng tập dữ liệu 10.000 sinh viên:

| STT | Tiêu chí | Ý nghĩa đánh giá | Chỉ số đo thực tế trong thực nghiệm |
|---|---|---|---|
| 1 | **Độ mới dữ liệu (Data Freshness)** | Mức độ phản ánh trạng thái mới nhất của hệ thống nguồn tại thời điểm truy vấn | So sánh giá trị trả về ngay sau thao tác `PUT` học phí ở KB2 |
| 2 | **Độ trễ cập nhật (Update Latency)** | Khoảng thời gian từ lúc dữ liệu nguồn thay đổi đến khi kết quả báo cáo phản ánh thay đổi đó | $T_1 - T_0$ (Federation) và $\Delta T = T_2 - T_0$ (Replication) |
| 3 | **Lưu trữ bản sao (Storage Overhead)** | Dung lượng đĩa bổ sung phải cấp phát để duy trì dữ liệu tích hợp | Dung lượng `reporting_db` (`MB`, `live_rows`, `dead_rows`) ở KB1 |
| 4 | **Phụ thuộc hệ thống nguồn (Source Coupling)** | Mức độ chịu ảnh hưởng khi một nguồn gặp sự cố mạng, quá tải hoặc bảo trì | Hành vi & mã lỗi/trạng thái ở KB3 (`stop` và `pause` Finance) |
| 5 | **Độ sẵn sàng truy vấn (Query Availability)** | Tỷ lệ đáp ứng đầy đủ hoặc chấp nhận được của dịch vụ báo cáo khi hệ thống nguồn bất ổn | Tỷ lệ HTTP 200 đủ dữ liệu vs Partial Response ở KB3 |
