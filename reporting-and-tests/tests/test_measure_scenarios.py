"""Unit tests for SV3 automated scenario measurement script (KB1, KB2, KB3)."""

import asyncio
import csv
import json
from pathlib import Path
import sys

import httpx

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import measure_scenarios as ms  # noqa: E402


def _patch_mock_transport(monkeypatch, handler):
    real_async_client = httpx.AsyncClient

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ms.httpx, "AsyncClient", _factory)


def test_kb1_writes_csv_for_both_methods(monkeypatch, tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "replication.test":
            return httpx.Response(
                200,
                json={
                    "student_id": "SV00001",
                    "full_name": "Nguyen Van An",
                    "tuition_fee": 11700000,
                    "synced_at": "2026-12-04T09:00:30",
                    "warning": None,
                    "response_time_ms": 1.5,
                },
            )
        return httpx.Response(
            200,
            json={
                "student_id": "SV00001",
                "full_name": "Nguyen Van An",
                "tuition_fee": 11700000,
                "synced_at": None,
                "warning": None,
                "response_time_ms": 5.2,
            },
        )

    _patch_mock_transport(monkeypatch, handler)
    out_path = asyncio.run(
        ms.run_kb1(
            replication_url="http://replication.test",
            federation_url="http://federation.test",
            student_id="SV00001",
            repeats=2,
            replication_only=False,
            results_dir=tmp_path,
        )
    )

    assert out_path.exists()
    with out_path.open("r", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 4
    assert {r["method"] for r in rows} == {"replication", "federation"}
    assert all(r["http_status"] == "200" for r in rows)


def test_kb2_captures_t1_before_t2(monkeypatch, tmp_path: Path):
    state = {"current_tuition": 11700000, "rep_tuition": 11700000, "rep_polls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and request.url.host == "finance.test":
            body = json.loads(request.content.decode("utf-8"))
            state["current_tuition"] = body["tuition_fee"]
            state["rep_polls"] = 0
            return httpx.Response(200, json={"status": "updated"})

        if request.url.host == "federation.test":
            return httpx.Response(
                200,
                json={
                    "student_id": "SV00001",
                    "tuition_fee": state["current_tuition"],
                    "data_updated_at": "2026-12-04T10:00:00",
                    "synced_at": None,
                    "response_time_ms": 4.0,
                },
            )

        state["rep_polls"] += 1
        if state["rep_polls"] >= 2:
            state["rep_tuition"] = state["current_tuition"]

        return httpx.Response(
            200,
            json={
                "student_id": "SV00001",
                "tuition_fee": state["rep_tuition"],
                "data_updated_at": "2026-12-04T10:00:00",
                "synced_at": "2026-12-04T10:00:01",
                "response_time_ms": 1.2,
            },
        )

    _patch_mock_transport(monkeypatch, handler)
    summary_path, trace_path = asyncio.run(
        ms.run_kb2(
            replication_url="http://replication.test",
            federation_url="http://federation.test",
            finance_url="http://finance.test",
            student_id="SV00002",
            new_tuition_fee=15000000,
            poll_interval_s=0.01,
            max_wait_s=1.0,
            sync_interval_s=30,
            run_id=1,
            results_dir=tmp_path,
        )
    )

    assert summary_path.exists() and trace_path.exists()
    with summary_path.open("r", encoding="utf-8") as handle:
        summary_rows = list(csv.DictReader(handle))

    assert len(summary_rows) == 1
    assert summary_rows[0]["old_tuition_fee"] == "11700000"
    assert summary_rows[0]["new_tuition_fee"] == "15000000"
    assert float(summary_rows[0]["delta_t_seconds"]) >= 0.0


def test_kb3_records_partial_federation_and_full_replication(monkeypatch, tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "replication.test":
            return httpx.Response(
                200,
                json={
                    "student_id": "SV00001",
                    "full_name": "Nguyen Van An",
                    "tuition_fee": 11700000,
                    "source_status": {"academic": "replica", "finance": "replica"},
                    "warning": None,
                    "response_time_ms": 1.1,
                },
            )
        return httpx.Response(
            200,
            json={
                "student_id": "SV00001",
                "full_name": "Nguyen Van An",
                "tuition_fee": None,
                "source_status": {"academic": "ok", "finance": "unavailable"},
                "warning": "Finance service unavailable",
                "response_time_ms": 12.4,
            },
        )

    _patch_mock_transport(monkeypatch, handler)
    out_path = asyncio.run(
        ms.run_kb3(
            replication_url="http://replication.test",
            federation_url="http://federation.test",
            student_id="SV00001",
            fault_mode="stop",
            repeats=1,
            results_dir=tmp_path,
        )
    )

    with out_path.open("r", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    by_method = {r["method"]: r for r in rows}
    assert by_method["replication"]["has_finance_data"] == "True"
    assert by_method["federation"]["has_academic_data"] == "True"
    assert by_method["federation"]["has_finance_data"] == "False"
    assert by_method["federation"]["warning"] == "Finance service unavailable"


def test_wait_for_finance_ok_recovers(monkeypatch):
    attempts = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        finance_state = "unavailable" if attempts["count"] < 3 else "ok"
        return httpx.Response(
            200,
            json={"source_status": {"academic": "ok", "finance": finance_state}},
        )

    _patch_mock_transport(monkeypatch, handler)
    waited_s = asyncio.run(
        ms.wait_for_finance_ok(
            federation_url="http://federation.test",
            student_id="SV00001",
            timeout_s=2.0,
            poll_interval_s=0.01,
        )
    )
    assert attempts["count"] == 3
    assert waited_s >= 0.0
