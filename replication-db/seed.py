"""Seed 5,000-10,000 matching student records into academic_db and finance_db."""

import argparse
import os
import random
import time
from datetime import datetime

import psycopg

SURNAMES = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Huynh", "Phan", "Vu", "Vo", "Dang", "Bui", "Do"]
MIDDLES = ["Van", "Thi", "Minh", "Hoang", "Ngoc", "Quang", "Thanh", "Duc", "Anh", "Khanh"]
GIVENS = ["An", "Binh", "Chi", "Dung", "Giang", "Hai", "Huy", "Khanh", "Linh", "Long", "Mai", "Nam", "Phong", "Quynh", "Trang", "Tuan"]
CLASSES = [f"D22CQCN{i:02d}-B" for i in range(1, 11)]
CREDIT_UNIT_FEE = 650000
INITIAL_UPDATED_AT = datetime(2026, 1, 1, 0, 0, 0)


def get_conn(dbname: str) -> psycopg.Connection:
    """Open a PostgreSQL connection using environment variables or local defaults."""
    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "admin"),
        password=os.getenv("DB_PASSWORD", "admin123"),
        dbname=dbname,
    )


def generate_dataset(count: int, seed_value: int = 42):
    """Generate deterministic matching records for Academic and Finance databases."""
    rng = random.Random(seed_value)
    academic_rows = []
    finance_rows = []

    for idx in range(1, count + 1):
        student_id = f"SV{idx:05d}"
        full_name = f"{rng.choice(SURNAMES)} {rng.choice(MIDDLES)} {rng.choice(GIVENS)}"
        class_name = rng.choice(CLASSES)
        credits = rng.randint(14, 24)

        tuition_fee = credits * CREDIT_UNIT_FEE
        payment_case = idx % 3
        if payment_case == 0:
            paid_amount = tuition_fee
            status = "PAID"
        elif payment_case == 1:
            paid_amount = tuition_fee // 2
            status = "PARTIAL"
        else:
            paid_amount = 0
            status = "UNPAID"

        academic_rows.append((student_id, full_name, class_name, credits, INITIAL_UPDATED_AT))
        finance_rows.append((student_id, tuition_fee, paid_amount, status, INITIAL_UPDATED_AT))

    return academic_rows, finance_rows


def seed_databases(count: int, reset: bool = False) -> None:
    """Insert generated records into academic_db and finance_db."""
    start = time.perf_counter()
    academic_rows, finance_rows = generate_dataset(count)

    with get_conn("academic_db") as conn:
        with conn.cursor() as cur:
            if reset:
                cur.execute("TRUNCATE TABLE students;")
            cur.executemany(
                """
                INSERT INTO students (student_id, full_name, class_name, registered_credits, updated_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (student_id) DO NOTHING;
                """,
                academic_rows,
            )
            cur.execute("SELECT COUNT(*) FROM students;")
            academic_total = cur.fetchone()[0]
        conn.commit()

    with get_conn("finance_db") as conn:
        with conn.cursor() as cur:
            if reset:
                cur.execute("TRUNCATE TABLE tuition_accounts;")
            cur.executemany(
                """
                INSERT INTO tuition_accounts (student_id, tuition_fee, paid_amount, status, updated_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (student_id) DO NOTHING;
                """,
                finance_rows,
            )
            cur.execute("SELECT COUNT(*) FROM tuition_accounts;")
            finance_total = cur.fetchone()[0]
        conn.commit()

    if reset:
        with get_conn("reporting_db") as conn:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE student_reports;")
                cur.execute("TRUNCATE TABLE sync_metadata;")
            conn.commit()

    elapsed_ms = (time.perf_counter() - start) * 1000
    print(
        f"[SEED DONE] requested={count} | academic_total={academic_total} | "
        f"finance_total={finance_total} | elapsed_ms={elapsed_ms:.1f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed sample students for Chủ đề 03")
    parser.add_argument("--count", type=int, default=int(os.getenv("SEED_COUNT", "10000")))
    parser.add_argument("--reset", action="store_true", help="Truncate tables before seeding")
    args = parser.parse_args()
    seed_databases(count=args.count, reset=args.reset)


if __name__ == "__main__":
    main()
