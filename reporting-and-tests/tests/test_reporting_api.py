"""Unit tests for SV3 Reporting API without requiring a live PostgreSQL instance."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import psycopg

# Ensure reporting_api can be imported when running pytest from reporting-and-tests/ or repo root.
REPORTING_API_DIR = Path(__file__).resolve().parents[1] / "reporting_api"
if str(REPORTING_API_DIR) not in sys.path:
    sys.path.insert(0, str(REPORTING_API_DIR))

from main import app, get_db_conn  # type: ignore  # noqa: E402


class FakeCursor:
    """Minimal cursor stub returning predefined rows sequentially."""

    def __init__(self, responses: list[dict | list[dict] | None], raise_error: bool = False):
        self._responses = list(responses)
        self._current = None
        self._raise_error = raise_error

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _sql: str, _params=None) -> None:
        if self._raise_error:
            raise psycopg.OperationalError("simulated connection failure")
        self._current = self._responses.pop(0) if self._responses else None

    def fetchone(self):
        return self._current

    def fetchall(self):
        return self._current or []


class FakeConnection:
    """Minimal connection stub wrapping FakeCursor."""

    def __init__(self, responses: list[dict | list[dict] | None], raise_error: bool = False):
        self._responses = responses
        self._raise_error = raise_error

    def cursor(self):
        return FakeCursor(self._responses, raise_error=self._raise_error)


def _override_db(responses: list[dict | list[dict] | None], raise_error: bool = False):
    def _dep():
        yield FakeConnection(responses, raise_error=raise_error)

    app.dependency_overrides[get_db_conn] = _dep


def test_get_replication_report_success():
    sample_row = {
        "student_id": "SV00001",
        "full_name": "Nguyen Van An",
        "class_name": "D22CQCN01-B",
        "registered_credits": 18,
        "tuition_fee": Decimal("11700000.00"),
        "paid_amount": Decimal("5850000.00"),
        "status": "PARTIAL",
        "academic_updated_at": datetime(2026, 1, 1, 0, 0, 0),
        "finance_updated_at": datetime(2026, 12, 4, 9, 0, 0),
        "synced_at": datetime(2026, 12, 4, 9, 0, 30),
    }
    _override_db([sample_row])
    client = TestClient(app)

    try:
        resp = client.get("/replication/report/SV00001")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["student_id"] == "SV00001"
    assert body["tuition_fee"] == 11700000
    assert isinstance(body["tuition_fee"], int)
    assert body["paid_amount"] == 5850000
    assert isinstance(body["paid_amount"], int)
    assert body["data_updated_at"] == "2026-12-04T09:00:00Z"
    assert body["synced_at"] == "2026-12-04T09:00:30Z"
    assert body["source_status"] == {"academic": "replica", "finance": "replica"}
    assert body["warning"] is None
    assert body["response_time_ms"] >= 0


def test_get_replication_report_partial_replica():
    partial_row = {
        "student_id": "SV00002",
        "full_name": "Tran Thi Binh",
        "class_name": "D22CQCN02-B",
        "registered_credits": 16,
        "tuition_fee": None,
        "paid_amount": None,
        "status": None,
        "academic_updated_at": datetime(2026, 1, 1, 0, 0, 0),
        "finance_updated_at": None,
        "synced_at": datetime(2026, 12, 4, 9, 0, 30),
    }
    _override_db([partial_row])
    client = TestClient(app)

    try:
        resp = client.get("/replication/report/SV00002")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["source_status"] == {"academic": "replica", "finance": "not_found"}
    assert body["warning"] == "Partial data in replica: missing finance fields"
    assert body["data_updated_at"] == "2026-01-01T00:00:00Z"


def test_get_replication_report_not_found():
    _override_db([None])
    client = TestClient(app)

    try:
        resp = client.get("/replication/report/SV99999")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 404


def test_get_replication_report_invalid_id_returns_422():
    _override_db([])
    client = TestClient(app)

    try:
        resp = client.get("/replication/report/SV@INVALID")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 422


def test_get_replication_report_db_error():
    _override_db([], raise_error=True)
    client = TestClient(app)

    try:
        resp = client.get("/replication/report/SV00001")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 503


def test_health_endpoint():
    _override_db(
        [
            {"total": 10000},
            [
                {"source_name": "academic", "last_synced_at": datetime(2026, 1, 1, 0, 0, 0)},
                {"source_name": "finance", "last_synced_at": datetime(2026, 1, 1, 0, 0, 0)},
            ],
        ]
    )
    client = TestClient(app)

    try:
        resp = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["total_reports"] == 10000
    assert body["sync_metadata"] == {
        "academic": "2026-01-01T00:00:00Z",
        "finance": "2026-01-01T00:00:00Z",
    }


def test_health_endpoint_empty_db():
    _override_db([{"total": 0}, []])
    client = TestClient(app)

    try:
        resp = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["total_reports"] == 0
    assert body["sync_metadata"] == {}

