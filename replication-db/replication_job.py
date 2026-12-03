"""Incremental Data Replication job syncing academic_db & finance_db -> reporting_db."""

import argparse
import os
import signal
import sys
import time
from datetime import datetime

import psycopg

DEFAULT_EPOCH = datetime(1970, 1, 1, 0, 0, 0)
_STOP_REQUESTED = False


def _handle_signal(signum, _frame) -> None:
    global _STOP_REQUESTED
    print(f"[REPLICATION] Received signal {signum}, shutting down cleanly...", flush=True)
    _STOP_REQUESTED = True


def get_conn(dbname: str) -> psycopg.Connection:
    """Open a PostgreSQL connection using environment variables or local defaults."""
    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "admin"),
        password=os.getenv("DB_PASSWORD", "admin123"),
        dbname=dbname,
    )


def wait_for_db(max_attempts: int = 20, delay_seconds: float = 2.0) -> None:
    """Block until PostgreSQL accepts connections for reporting_db."""
    for attempt in range(1, max_attempts + 1):
        try:
            with get_conn("reporting_db") as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
            return
        except psycopg.Error as exc:
            print(f"[REPLICATION] Waiting for PostgreSQL ({attempt}/{max_attempts}): {exc}", flush=True)
            time.sleep(delay_seconds)
    raise RuntimeError("PostgreSQL did not become ready in time.")


def get_last_synced(cur: psycopg.Cursor, source_name: str) -> datetime:
    """Fetch last synced watermark for a source database."""
    cur.execute(
        "SELECT last_synced_at FROM sync_metadata WHERE source_name = %s;",
        (source_name,),
    )
    row = cur.fetchone()
    return row[0] if row else DEFAULT_EPOCH


def update_last_synced(cur: psycopg.Cursor, source_name: str, watermark: datetime) -> None:
    """Persist new watermark for a source database."""
    cur.execute(
        """
        INSERT INTO sync_metadata (source_name, last_synced_at)
        VALUES (%s, %s)
        ON CONFLICT (source_name) DO UPDATE SET last_synced_at = EXCLUDED.last_synced_at;
        """,
        (source_name, watermark),
    )


def run_sync_cycle() -> tuple[int, int, float, str]:
    """Execute one incremental replication cycle across Academic and Finance sources."""
    started = time.perf_counter()

    with get_conn("reporting_db") as rep_conn, get_conn("academic_db") as acad_conn, get_conn("finance_db") as fin_conn:
        with rep_conn.cursor() as rep_cur:
            last_acad = get_last_synced(rep_cur, "academic")
            last_fin = get_last_synced(rep_cur, "finance")

        with acad_conn.cursor() as acad_cur:
            acad_cur.execute(
                """
                SELECT student_id, full_name, class_name, registered_credits, updated_at
                FROM students
                WHERE updated_at > %s
                ORDER BY updated_at ASC, student_id ASC;
                """,
                (last_acad,),
            )
            acad_rows = acad_cur.fetchall()

        with fin_conn.cursor() as fin_cur:
            fin_cur.execute(
                """
                SELECT student_id, tuition_fee, paid_amount, status, updated_at
                FROM tuition_accounts
                WHERE updated_at > %s
                ORDER BY updated_at ASC, student_id ASC;
                """,
                (last_fin,),
            )
            fin_rows = fin_cur.fetchall()

        with rep_conn.cursor() as rep_cur:
            rep_cur.execute("SELECT NOW();")
            db_now = rep_cur.fetchone()[0]

            if acad_rows:
                rep_cur.executemany(
                    """
                    INSERT INTO student_reports (
                        student_id, full_name, class_name, registered_credits, academic_updated_at, synced_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (student_id) DO UPDATE SET
                        full_name = EXCLUDED.full_name,
                        class_name = EXCLUDED.class_name,
                        registered_credits = EXCLUDED.registered_credits,
                        academic_updated_at = EXCLUDED.academic_updated_at,
                        synced_at = EXCLUDED.synced_at;
                    """,
                    [(r[0], r[1], r[2], r[3], r[4], db_now) for r in acad_rows],
                )
                max_acad_ts = max(r[4] for r in acad_rows)
                update_last_synced(rep_cur, "academic", max_acad_ts)

            if fin_rows:
                rep_cur.executemany(
                    """
                    INSERT INTO student_reports (
                        student_id, tuition_fee, paid_amount, status, finance_updated_at, synced_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (student_id) DO UPDATE SET
                        tuition_fee = EXCLUDED.tuition_fee,
                        paid_amount = EXCLUDED.paid_amount,
                        status = EXCLUDED.status,
                        finance_updated_at = EXCLUDED.finance_updated_at,
                        synced_at = EXCLUDED.synced_at;
                    """,
                    [(r[0], r[1], r[2], r[3], r[4], db_now) for r in fin_rows],
                )
                max_fin_ts = max(r[4] for r in fin_rows)
                update_last_synced(rep_cur, "finance", max_fin_ts)

        rep_conn.commit()

    elapsed_ms = (time.perf_counter() - started) * 1000
    return len(acad_rows), len(fin_rows), elapsed_ms, db_now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def main() -> None:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    parser = argparse.ArgumentParser(description="Incremental Replication Job")
    parser.add_argument("--once", action="store_true", help="Run one sync cycle and exit")
    parser.add_argument(
        "--interval",
        type=int,
        default=int(os.getenv("SYNC_INTERVAL_SECONDS", "30")),
        help="Sync interval in seconds (default: 30)",
    )
    args = parser.parse_args()

    wait_for_db()
    print(f"[REPLICATION] Started (interval={args.interval}s, host={os.getenv('DB_HOST', 'localhost')})", flush=True)

    while not _STOP_REQUESTED:
        try:
            acad_cnt, fin_cnt, duration_ms, db_ts = run_sync_cycle()
            local_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            print(
                f"[{local_ts}] SYNC DONE | academic_changed={acad_cnt} | "
                f"finance_changed={fin_cnt} | duration_ms={duration_ms:.1f} | db_synced_at={db_ts}",
                flush=True,
            )
        except psycopg.Error as exc:
            local_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            print(f"[{local_ts}] SYNC ERROR: {exc}", file=sys.stderr, flush=True)

        if args.once:
            break

        for _ in range(args.interval):
            if _STOP_REQUESTED:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()
