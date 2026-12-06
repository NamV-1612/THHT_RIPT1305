# Sơ đồ Kiến trúc & Luồng dữ liệu (SV3)

Tài liệu này mô tả kiến trúc tổng thể và các sơ đồ tuần tự (Sequence Diagrams) bám sát cấu trúc `docker-compose.yml`, schema `init.sql` và số liệu thực nghiệm của nhóm. Bộ ảnh PNG xuất chuẩn khổ in (~6 inch) được lưu tại `reporting-and-tests/docs/images/`.

---

## 1. Sơ đồ Kiến trúc Tổng thể Hệ thống (Hình 3.1)

```mermaid
flowchart TB
    Client["Client / Script kiểm thử\n(KB1, KB2, KB3)"]

    subgraph Docker["Mạng Docker Compose: thht_ript1305_default"]
        subgraph FederationPath["Nhánh Data Federation (Service-level)"]
            FedAPI["federation-service (:8003)\nGET /federation/report/{id}\n(asyncio.gather, timeout 2.0s)"]
            FinAPI["finance-service (:8002)\nGET / PUT học phí"]
            AcadAPI["academic-service (:8001)\nGET học vụ"]
        end

        subgraph ReplicationPath["Nhánh Data Replication"]
            RepJob["replication-job\nIncremental Sync 30s"]
            RepAPI["reporting-service (:8004)\nGET /replication/report/{id}"]
        end

        subgraph PG["PostgreSQL Container: thht-postgres (:5432)"]
            FinDB[("finance_db\ntuition_accounts")]
            AcadDB[("academic_db\nstudents")]
            RepDB[("reporting_db\nstudent_reports,\nsync_metadata")]
        end
    end

    Client -->|"PUT /tuition (KB2)"| FinAPI
    Client -->|"GET /federation/report/{id}"| FedAPI
    Client -->|"GET /replication/report/{id}"| RepAPI

    FedAPI -->|"HTTP GET song song"| FinAPI
    FedAPI -->|"HTTP GET song song"| AcadAPI

    FinAPI -->|"SELECT / UPDATE"| FinDB
    AcadAPI -->|"SELECT"| AcadDB

    RepJob -->|"updated_at > watermark"| FinDB
    RepJob -->|"updated_at > watermark"| AcadDB
    RepJob -->|"UPSERT + synced_at"| RepDB
    RepAPI -->|"SELECT student_reports"| RepDB
```

---

## 2. Luồng Data Replication – Incremental Sync & Đọc bản sao (Hình 3.2)

```mermaid
sequenceDiagram
    autonumber
    participant Job as replication-job
    participant AcadDB as academic_db
    participant FinDB as finance_db
    participant RepDB as reporting_db
    participant RepAPI as reporting-service
    participant Test as Script kiểm thử

    loop Chu kỳ mỗi 30 giây
        Job->>RepDB: Lấy last_synced_at từ sync_metadata
        par Đọc thay đổi gia tăng
            Job->>AcadDB: SELECT students WHERE updated_at > last_synced_at (academic)
            AcadDB-->>Job: Bản ghi học vụ mới/sửa
        and
            Job->>FinDB: SELECT tuition_accounts WHERE updated_at > last_synced_at (finance)
            FinDB-->>Job: Bản ghi học phí mới/sửa
        end
        Job->>RepDB: UPSERT vào student_reports (cập nhật synced_at = NOW())
        Job->>RepDB: Cập nhật sync_metadata
    end

    Test->>RepAPI: GET /replication/report/{id}
    RepAPI->>RepDB: SELECT student_reports WHERE student_id = :id
    RepDB-->>RepAPI: Dữ liệu bản sao + synced_at
    RepAPI-->>Test: HTTP 200 JSON (source_status=replica, synced_at, response_time_ms)
```

---

## 3. Luồng Data Federation – Bình thường & Kịch bản 3 (Hình 3.3)

```mermaid
sequenceDiagram
    autonumber
    participant Test as Script kiểm thử
    participant FedAPI as federation-service
    participant AcadAPI as academic-service
    participant FinAPI as finance-service

    rect rgb(235, 248, 235)
        Note over Test,FinAPI: Trường hợp bình thường (KB1 / KB2)
        Test->>FedAPI: GET /federation/report/{id}
        par Gọi song song (httpx AsyncClient, timeout 2.0s)
            FedAPI->>AcadAPI: GET /academic/students/{id}
            AcadAPI-->>FedAPI: HTTP 200 (học vụ + updated_at)
        and
            FedAPI->>FinAPI: GET /finance/students/{id}
            FinAPI-->>FedAPI: HTTP 200 (học phí + updated_at)
        end
        FedAPI-->>Test: HTTP 200 JSON đầy đủ (synced_at=null, warning=null)
    end

    rect rgb(255, 240, 240)
        Note over Test,FinAPI: Kịch bản 3 (docker stop hoặc docker pause finance-service)
        Test->>FedAPI: GET /federation/report/{id}
        par Gọi song song (timeout 2.0s)
            FedAPI->>AcadAPI: GET /academic/students/{id}
            AcadAPI-->>FedAPI: HTTP 200 (dữ liệu Academic)
        and
            FedAPI->>FinAPI: GET /finance/students/{id}
            FinAPI--xFedAPI: ConnectionRefused (stop ~18,9 ms) hoặc ReadTimeout (pause ~2,0 s)
        end
        FedAPI-->>Test: HTTP 200 Partial Response: source_status.finance = unavailable | timeout, warning = "Thiếu dữ liệu từ: finance (...)"
    end
```

---

## 4. Luồng đo độ trễ cập nhật ở Kịch bản 2 – `T0`, `T1`, `T2`, `ΔT` (Hình 3.4)

```mermaid
sequenceDiagram
    autonumber
    participant Test as Script kiểm thử
    participant FinAPI as finance-service
    participant FedAPI as federation-service
    participant RepAPI as reporting-service
    participant Job as replication-job

    Note over Test: Ghi nhận mốc T0
    Test->>FinAPI: PUT /finance/students/{id}/tuition (học phí mới, updated_at=NOW())
    FinAPI-->>Test: HTTP 200 OK

    loop Polling liên tục sau T0 (mỗi 0,5s) cho tới khi thấy T2
        Test->>FedAPI: GET /federation/report/{id}
        FedAPI-->>Test: Trả học phí MỚI ngay → Ghi nhận T1 (T1 ≈ T0)
        Test->>RepAPI: GET /replication/report/{id}
        RepAPI-->>Test: Vẫn trả học phí CŨ đến khi sync xong
        Note over Job: Chu kỳ 30s tiếp theo chạy xong
        Job->>Job: Sync sang reporting_db
        Test->>RepAPI: GET /replication/report/{id}
        RepAPI-->>Test: Trả học phí MỚI kèm synced_at → Ghi nhận T2 (ΔT = T2 - T0)
    end
```
