# Mục 1: Mở đầu

> **Học phần:** Nhập môn Tích hợp Hệ thống – Học viện Công nghệ Bưu chính Viễn thông (PTIT)  
> **Chủ đề 03:** *So sánh Data Replication và Data Federation trong tích hợp thông tin*

---

## 1.1. Đặt vấn đề

Trong các hệ thống thông tin tại trường đại học hoặc doanh nghiệp, dữ liệu nghiệp vụ thường được quản lý bởi nhiều phân hệ độc lập theo từng miền chức năng. Điển hình là hai hệ thống tách biệt:
- **Hệ thống Quản lý Học vụ (`Academic`)**: lưu trữ thông tin hồ sơ sinh viên, lớp hành chính và số tín chỉ đăng ký.
- **Hệ thống Quản lý Tài chính (`Finance`)**: quản lý công nợ học phí, số tiền đã nộp và trạng thái thanh toán của từng sinh viên.

Khi nhà trường cần xây dựng báo cáo tổng hợp tình trạng học tập và đóng học phí của từng sinh viên, việc hợp nhất hai cơ sở dữ liệu nguồn thành một cơ sở dữ liệu vật lý duy nhất thường không khả thi do tính tự chủ vận hành, yêu cầu bảo mật dữ liệu tài chính và chi phí tái cấu trúc hệ thống cũ. Bài toán đặt ra là lựa chọn kiến trúc **Tích hợp hướng thông tin (Information-oriented Integration)** phù hợp giữa hai phương án đối lập: **Data Replication (Sao chép dữ liệu)** và **Data Federation (Liên hợp dữ liệu)**.

---

## 1.2. Mục tiêu đề tài

1. Thiết kế và xây dựng hai nguồn dữ liệu độc lập (`academic_db`, `finance_db`) có chung khóa định danh `student_id` với quy mô **10.000 bản ghi** trên PostgreSQL.
2. Triển khai đồng thời hai kiến trúc tích hợp trên cùng một hệ thống thực nghiệm:
   - **Data Replication:** Đồng bộ gia tăng (*Incremental Sync*, chu kỳ 30 giây) từ hai DB nguồn sang `reporting_db` và cung cấp API báo cáo `GET /replication/report/{student_id}`.
   - **Data Federation:** Lớp tổng hợp trung gian gọi song song hai REST API nguồn tại thời điểm truy vấn (timeout `2.0s`, hỗ trợ *Partial Response*) qua `GET /federation/report/{student_id}`.
3. Tổ chức đo đạc tự động theo **3 kịch bản thực nghiệm (KB1–KB3)** để thu thập số liệu thực tế về dung lượng lưu trữ (`kB`/`MB`), thời gian phản hồi (`response_time_ms`), độ trễ cập nhật ($T_0, T_1, T_2, \Delta T$) và tính sẵn sàng khi nguồn gặp sự cố (`docker stop`, `docker pause`).
4. Lập **bảng so sánh định lượng theo 5 tiêu chí** dựa trên số liệu quan sát được để rút ra khuyến nghị lựa chọn phương án phù hợp cho từng bối cảnh nghiệp vụ.

---

## 1.3. Phạm vi và giới hạn hệ thống

- **Hạ tầng triển khai:** Hệ thống được đóng gói hoàn chỉnh bằng Docker Compose gồm 6 container (`thht-postgres`, `thht-replication-job`, `academic-service`, `finance-service`, `federation-service`, `thht-reporting-service`), sử dụng 1 container PostgreSQL nhưng tách thành 3 database hoàn toàn độc lập (`academic_db`, `finance_db`, `reporting_db`).
- **Tập dữ liệu thực nghiệm:** 10.000 sinh viên (`SV00001`–`SV10000`) được sinh nhất quán giữa Academic và Finance (`PAID`, `PARTIAL`, `UNPAID`).
- **Giới hạn mô hình Data Federation:** Phương án Data Federation trong bài tập lớn là **mô hình minh họa liên hợp dữ liệu ở mức dịch vụ (API/Service-level Federation)** — sử dụng dịch vụ tổng hợp gọi song song HTTP API theo `student_id` và hợp nhất JSON trong bộ nhớ. Mô hình này không bao gồm bộ tối ưu truy vấn SQL phân tán (*predicate/join pushdown*, *cost-based optimizer*) như các nền tảng chuyên dụng **Trino, Presto hay Denodo**.

---

## 1.4. Phân công công việc nhóm (3 sinh viên)

| Thành viên | Vai trò chính | Thư mục phụ trách | Sản phẩm chính |
|---|---|---|---|
| **Sinh viên 1 (SV1)** | Lớp Dữ liệu, Docker & Replication Job | `replication-db/`, `docker-compose.yml` | `init.sql` (3 DB), `seed.py` (10.000 dòng), `replication_job.py` (Incremental Sync 30s), `measure_storage.sql`, chương Data Replication |
| **Sinh viên 2 (SV2)** | Lớp Source APIs & Federation | `federation-services/` | `openapi.yaml`, `academic_service.py` (8001), `finance_service.py` (8002, có `PUT /tuition`), `federation_service.py` (8003, timeout 2s + Partial Response), chương Data Federation |
| **Sinh viên 3 (SV3)** | Lớp Reporting API, Kiểm thử & Tổng hợp | `reporting-and-tests/` | `reporting_api/main.py` (8004), `measure_scenarios.py` (KB1–KB3 xuất CSV), sơ đồ kiến trúc/tuần tự, Cơ sở lý thuyết, Thiết kế hệ thống, Thực nghiệm & Slide |

---

## 1.5. Bố cục báo cáo

Báo cáo gồm các phần chính sau:
1. **Mục 1 – Mở đầu:** Trình bày bài toán, mục tiêu, phạm vi và phân công nhóm.
2. **Mục 2 – Cơ sở lý thuyết:** Tổng quan *Information-oriented Integration*, *Data Replication*, *Data Federation* và 5 tiêu chí đánh giá.
3. **Mục 3 – Thiết kế hệ thống:** Kiến trúc tổng thể Docker, lược đồ 3 database, hợp đồng OpenAPI và các sơ đồ tuần tự.
4. **Mục 4 – Triển khai Data Replication (SV1):** Cơ chế Incremental Sync, xử lý watermark và đo dung lượng bản sao.
5. **Mục 5 – Triển khai Data Federation (SV2):** Gọi song song dịch vụ nguồn, giới hạn mức dịch vụ và cơ chế timeout/Partial Response.
6. **Mục 6 – Thực nghiệm và kết quả:** Thiết lập đo đạc KB1–KB3, số liệu log CSV thực tế và bảng so sánh 5 tiêu chí.
7. **Mục 7 – Đánh giá, kết luận, hạn chế & hướng phát triển.**
8. **Mục 8 – Phụ lục:** Công cụ AI hỗ trợ và quy trình tự kiểm chứng của nhóm.
