-- 1. Tạo 3 database độc lập
CREATE DATABASE academic_db;
CREATE DATABASE finance_db;
CREATE DATABASE reporting_db;

-- 2. Tạo bảng cho Academic DB
\connect academic_db;
CREATE TABLE students (
    student_id VARCHAR(20) PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    class_name VARCHAR(50) NOT NULL,
    registered_credits INT NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_students_updated_at ON students (updated_at);

-- 3. Tạo bảng cho Finance DB
\connect finance_db;
CREATE TABLE tuition_accounts (
    student_id VARCHAR(20) PRIMARY KEY,
    tuition_fee NUMERIC(12, 2) NOT NULL,
    paid_amount NUMERIC(12, 2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_tuition_updated_at ON tuition_accounts (updated_at);

-- 4. Tạo bảng cho Reporting DB (Replication) + bảng lưu mốc đồng bộ
\connect reporting_db;
CREATE TABLE student_reports (
    student_id VARCHAR(20) PRIMARY KEY,
    full_name VARCHAR(100),
    class_name VARCHAR(50),
    registered_credits INT,
    tuition_fee NUMERIC(12, 2),
    paid_amount NUMERIC(12, 2),
    status VARCHAR(20),
    academic_updated_at TIMESTAMP,
    finance_updated_at TIMESTAMP,
    synced_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE sync_metadata (
    source_name VARCHAR(50) PRIMARY KEY,
    last_synced_at TIMESTAMP NOT NULL
);
