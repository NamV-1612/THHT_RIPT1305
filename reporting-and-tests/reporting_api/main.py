"""Reporting API (SV3) reading replicated student reports from reporting_db."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
import os
import time
from typing import Any, Iterator

from fastapi import Depends, FastAPI, HTTPException, Path
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel


def build_conninfo() -> str:
    """Build PostgreSQL connection string aligned with SV1 environment variables."""
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    user = os.getenv("DB_USER", "admin")
    password = os.getenv("DB_PASSWORD", "admin123")
    dbname = os.getenv("DB_NAME", "reporting_db")
    return f"host={host} port={port} user={user} password={password} dbname={dbname} connect_timeout=5"


class StudentReportResponse(BaseModel):
    """Standardized response contract shared between Replication and Federation endpoints."""

    student_id: str
    full_name: str | None = None
    class_name: str | None = None
    registered_credits: int | None = None
    tuition_fee: int | None = None
    paid_amount: int | None = None
    status: str | None = None
    data_updated_at: datetime | None = None
    synced_at: datetime | None = None
    source_status: dict[str, str]
    warning: str | None = None
    response_time_ms: float


class HealthResponse(BaseModel):
    """Health check payload showing DB reachability and replication metadata."""

    status: str
    database: str
    total_reports: int
    sync_metadata: dict[str, datetime | None]


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Manage a shared PostgreSQL connection pool across app lifecycle."""
    pool = ConnectionPool(
        conninfo=build_conninfo(),
        min_size=0,
        max_size=10,
        kwargs={"row_factory": dict_row},
        open=False,
    )
    pool.open(wait=False)
    application.state.pool = pool
    try:
        yield
    finally:
        pool.close()


app = FastAPI(
    title="THHT Reporting Service (Data Replication)",
    description="Service đọc dữ liệu báo cáo sinh viên từ bản sao reporting_db (SV3).",
    version="0.1.0",
    lifespan=lifespan,
)


def get_db_conn() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Provide a PostgreSQL connection from the pool, falling back to direct connect."""
    pool: ConnectionPool | None = getattr(app.state, "pool", None)
    conn_ctx = (
        pool.connection(timeout=5.0)
        if pool is not None
        else psycopg.connect(build_conninfo(), row_factory=dict_row)
    )
    try:
        with conn_ctx as conn:
            yield conn
    except HTTPException:
        raise
    except (psycopg.Error, PoolTimeout) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"reporting_db unavailable: {exc}",
        ) from exc


def _to_int(value: Decimal | float | int | None) -> int | None:
    return int(value) if value is not None else None


def _ensure_utc(dt: datetime | None) -> datetime | None:
    """Tag naive timestamps from PostgreSQL TIMESTAMP columns as UTC for ISO-8601 output."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_data_updated_at(
    academic_ts: datetime | None,
    finance_ts: datetime | None,
) -> datetime | None:
    timestamps = [ts for ts in (_ensure_utc(academic_ts), _ensure_utc(finance_ts)) if ts is not None]
    return max(timestamps) if timestamps else None


def _build_source_status(row: dict[str, Any]) -> dict[str, str]:
    return {
        "academic": "replica" if row.get("full_name") is not None else "not_found",
        "finance": "replica" if row.get("tuition_fee") is not None else "not_found",
    }


def _build_partial_warning(row: dict[str, Any]) -> str | None:
    missing_sources: list[str] = []
    if row.get("full_name") is None:
        missing_sources.append("academic")
    if row.get("tuition_fee") is None:
        missing_sources.append("finance")
    if not missing_sources:
        return None
    joined = ", ".join(missing_sources)
    return f"Partial data in replica: missing {joined} fields"


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(conn: psycopg.Connection[dict[str, Any]] = Depends(get_db_conn)) -> HealthResponse:
    """Verify reporting_db connectivity, row count, and last sync watermarks."""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM student_reports;")
            count_row = cur.fetchone()
            total_reports = int(count_row["total"]) if count_row else 0

            cur.execute("SELECT source_name, last_synced_at FROM sync_metadata ORDER BY source_name;")
            meta_rows = cur.fetchall()
            sync_meta = {r["source_name"]: _ensure_utc(r["last_synced_at"]) for r in meta_rows}
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail=f"reporting_db unavailable: {exc}") from exc

    return HealthResponse(
        status="ok",
        database=os.getenv("DB_NAME", "reporting_db"),
        total_reports=total_reports,
        sync_metadata=sync_meta,
    )


@app.get("/replication/report/{student_id}", response_model=StudentReportResponse, tags=["Replication"])
def get_replication_report(
    student_id: str = Path(
        ...,
        min_length=1,
        max_length=20,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Student identifier (e.g. SV00001)",
    ),
    conn: psycopg.Connection[dict[str, Any]] = Depends(get_db_conn),
) -> StudentReportResponse:
    """Fetch student report directly from the replicated reporting_db table."""
    started = time.perf_counter()

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    student_id,
                    full_name,
                    class_name,
                    registered_credits,
                    tuition_fee,
                    paid_amount,
                    status,
                    academic_updated_at,
                    finance_updated_at,
                    GREATEST(academic_updated_at, finance_updated_at) AS data_updated_at,
                    synced_at
                FROM student_reports
                WHERE student_id = %s;
                """,
                (student_id,),
            )
            row = cur.fetchone()
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail=f"reporting_db error: {exc}") from exc

    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Student '{student_id}' not found in reporting_db",
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    data_updated_at = _ensure_utc(row.get("data_updated_at")) or _compute_data_updated_at(
        row.get("academic_updated_at"),
        row.get("finance_updated_at"),
    )

    return StudentReportResponse(
        student_id=row["student_id"],
        full_name=row["full_name"],
        class_name=row["class_name"],
        registered_credits=row["registered_credits"],
        tuition_fee=_to_int(row["tuition_fee"]),
        paid_amount=_to_int(row["paid_amount"]),
        status=row["status"],
        data_updated_at=data_updated_at,
        synced_at=_ensure_utc(row["synced_at"]),
        source_status=_build_source_status(row),
        warning=_build_partial_warning(row),
        response_time_ms=elapsed_ms,
    )
