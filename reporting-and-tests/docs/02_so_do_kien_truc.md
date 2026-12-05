# Sơ đồ Kiến trúc & Luồng dữ liệu (Bản nháp SV3 – Ngày 2)

Tài liệu này mô tả kiến trúc tổng thể và các sơ đồ tuần tự (Sequence Diagrams) bám sát cấu trúc `docker-compose.yml` và schema `init.sql` của nhóm.

---

## 1. Sơ đồ Kiến trúc Tổng thể Hệ thống

```mermaid
flowchart TB
    Client["Client / Script kiểm thử SV3\n(KB1, KB2, KB3)"]

    subgraph Docker["Docker Compose Network"]
        subgraph PG["PostgreSQL Container (thht-postgres :5432)"]
            AcadDB[("academic_db\ntable: students")]
            FinDB[("finance_db\ntable: tuition_accounts")]
            RepDB[("reporting_db\ntables: student_reports, sync_metadata")]
        end

        subgraph ReplicationPath["Nhánh Data Replication"]
            RepJob["replication-job (SV1)\nIncremental Sync mỗi 30s"]
            RepAPI["reporting-service (SV3 :8004)\nGET /replication/report/{id}"]
        end

        subgraph FederationPath["Nhánh Data Federation (Service-level)"]
            FedAPI["federation-service (SV2 :8003)\nGET /federation/report/{id}\n(asyncio.gather, timeout 2.0s)"]
            AcadAPI["academic-service (SV2 :8001)\nGET /academic/students/{id}"]
            FinAPI["finance-service (SV2 :8002)\nGET /finance/students/{id}\nPUT /finance/students/{id}/tuition"]
        end
    end

    Client -->|"GET /replication/report/{id}"| RepAPI
    Client -->|"GET /federation/report/{id}"| FedAPI
    Client -->|"PUT /finance/students/{id}/tuition (KB2)"| FinAPI

    RepAPI -->|"SELECT student_reports"| RepDB
    RepJob -->|"SELECT WHERE updated_at > watermark"| AcadDB
    RepJob -->|"SELECT WHERE updated_at > watermark"| FinDB
    RepJob -->|"UPSERT + ghi synced_at"| RepDB

    FedAPI -->|"HTTP GET song song"| AcadAPI
    FedAPI -->|"HTTP GET song song (timeout 2s)"| FinAPI
    AcadAPI -->|"SELECT students"| AcadDB
    FinAPI -->|"SELECT / UPDATE tuition_accounts"| FinDB
```

---

## 2. Luồng Data Replication (Incremental Sync + Đọc bản sao)

```mermaid
sequenceDiagram
    autonumber
    participant Job as replication-job (SV1)
    participant AcadDB as academic_db
    participant FinDB as finance_db
    participant RepDB as reporting_db
    participant RepAPI as reporting-service (SV3)
    participant Test as Script SV3

    loop Chu kỳ mỗi 30 giây
        Job->>RepDB: Lấy watermark last_synced_at từ sync_metadata
        par Đọc thay đổi gia tăng
            Job->>AcadDB: SELECT * FROM students WHERE updated_at > last_acad
            AcadDB-->>Job: Các bản ghi học vụ mới/sửa
        and
            Job->>FinDB: SELECT * FROM tuition_accounts WHERE updated_at > last_fin
            FinDB-->>Job: Các bản ghi học phí mới/sửa
        end
        Job->>RepDB: UPSERT vào student_reports (cập nhật synced_at = NOW())
        Job->>RepDB: Cập nhật sync_metadata
    end

    Test->>RepAPI: GET /replication/report/{student_id}
    RepAPI->>RepDB: SELECT ... FROM student_reports WHERE student_id = :id
    RepDB-->>RepAPI: Dữ liệu bản sao + synced_at
    RepAPI-->>Test: HTTP 200 JSON (source_status={academic:"replica", finance:"replica"}, synced_at, response_time_ms)
```

---

## 3. Luồng Data Federation (Bình thường & Kịch bản 3: Finance ngừng/treo)

```mermaid
sequenceDiagram
    autonumber
    participant Test as Script SV3
    participant FedAPI as federation-service (SV2)
    participant AcadAPI as academic-service (SV2)
    participant FinAPI as finance-service (SV2)

    rect rgb(235, 248, 235)
        Note over Test,FinAPI: Trường hợp bình thường (KB1 / KB2)
        Test->>FedAPI: GET /federation/report/{student_id}
        par Gọi song song (httpx AsyncClient, timeout=2.0s)
            FedAPI->>AcadAPI: GET /academic/students/{id}
            AcadAPI-->>FedAPI: HTTP 200 (full_name, class_name, registered_credits, updated_at)
        and
            FedAPI->>FinAPI: GET /finance/students/{id}
            FinAPI-->>FedAPI: HTTP 200 (tuition_fee, paid_amount, status, updated_at)
        end
        FedAPI-->>Test: HTTP 200 JSON đầy đủ (synced_at=null, warning=null)
    end

    rect rgb(255, 240, 240)
        Note over Test,FinAPI: Kịch bản 3 (docker stop hoặc docker pause finance-service)
        Test->>FedAPI: GET /federation/report/{student_id}
        par Gọi song song với timeout 2.0s
            FedAPI->>AcadAPI: GET /academic/students/{id}
            AcadAPI-->>FedAPI: HTTP 200 (dữ liệu Academic)
        and
            FedAPI->>FinAPI: GET /finance/students/{id}
            FinAPI--xFedAPI: ConnectionRefused (stop ~ms) hoặc ReadTimeout (pause ~2.0s)
        end
        FedAPI-->>Test: HTTP 200 Partial Response (Finance=null, source_status.finance="unavailable/timeout", warning)
    end
```

---

## 4. Luồng đo độ trễ cập nhật ở Kịch bản 2 (`T0`, `T1`, `T2`, `ΔT`)

```mermaid
sequenceDiagram
    autonumber
    participant Test as Script SV3
    participant FinAPI as finance-service (SV2)
    participant FedAPI as federation-service (SV2)
    participant RepAPI as reporting-service (SV3)
    participant Job as replication-job (SV1)

    Note over Test: Ghi nhận mốc T0
    Test->>FinAPI: PUT /finance/students/{id}/tuition (học phí mới, updated_at=NOW())
    FinAPI-->>Test: HTTP 200 OK

    loop Polling liên tục sau T0 (ví dụ mỗi 0.5s)
        Test->>FedAPI: GET /federation/report/{id}
        FedAPI-->>Test: Trả học phí MỚI ngay lập tức -> Ghi nhận T1 (T1 ≈ T0)
        Test->>RepAPI: GET /replication/report/{id}
        RepAPI-->>Test: Vẫn trả học phí CŨ cho đến khi job sync xong
    end

    Note over Job: Chu kỳ 30s tiếp theo chạy xong
    Job->>Job: Sync bản ghi vừa sửa từ finance_db sang reporting_db

    Test->>RepAPI: GET /replication/report/{id}
    RepAPI-->>Test: Trả học phí MỚI kèm synced_at -> Ghi nhận T2
    Note over Test: Tính độ trễ ΔT = T2 - T0
```
