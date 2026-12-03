-- Script đo dung lượng lưu trữ bổ sung cho Kịch bản 1 (KB1)
-- Chạy bằng psql: psql -U admin -f measure_storage.sql
-- Hoặc trong DBeaver: mở từng database và chạy phần SELECT bên dưới tương ứng.

\connect academic_db;
SELECT
    current_database() AS db_name,
    relname AS table_name,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows,
    pg_size_pretty(pg_relation_size(relid)) AS table_data_only,
    pg_size_pretty(pg_indexes_size(relid)) AS indexes_size,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_total_relation_size(relid) AS total_bytes,
    pg_size_pretty(pg_database_size(current_database())) AS full_db_size
FROM pg_stat_user_tables;

\connect finance_db;
SELECT
    current_database() AS db_name,
    relname AS table_name,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows,
    pg_size_pretty(pg_relation_size(relid)) AS table_data_only,
    pg_size_pretty(pg_indexes_size(relid)) AS indexes_size,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_total_relation_size(relid) AS total_bytes,
    pg_size_pretty(pg_database_size(current_database())) AS full_db_size
FROM pg_stat_user_tables;

\connect reporting_db;
SELECT
    current_database() AS db_name,
    relname AS table_name,
    n_live_tup AS live_rows,
    n_dead_tup AS dead_rows,
    pg_size_pretty(pg_relation_size(relid)) AS table_data_only,
    pg_size_pretty(pg_indexes_size(relid)) AS indexes_size,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_total_relation_size(relid) AS total_bytes,
    pg_size_pretty(pg_database_size(current_database())) AS full_db_size
FROM pg_stat_user_tables;

SELECT source_name, last_synced_at FROM sync_metadata;
