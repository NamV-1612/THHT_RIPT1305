"""Automated benchmark and scenario measurement runner (SV3) exporting CSV logs."""

import argparse
import asyncio
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

import httpx

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)


async def _fetch_report(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    student_id: str,
    run_id: int,
) -> dict[str, Any]:
    started = time.perf_counter()
    timestamp = _now_iso()
    try:
        resp = await client.get(url)
        client_rtt_ms = round((time.perf_counter() - started) * 1000, 3)
        try:
            payload = resp.json() if "application/json" in resp.headers.get("content-type", "") else {}
        except ValueError:
            payload = {}
        return {
            "run_id": run_id,
            "method": method,
            "student_id": student_id,
            "http_status": resp.status_code,
            "payload": payload,
            "client_rtt_ms": client_rtt_ms,
            "timestamp": timestamp,
        }
    except httpx.HTTPError as exc:
        client_rtt_ms = round((time.perf_counter() - started) * 1000, 3)
        return {
            "run_id": run_id,
            "method": method,
            "student_id": student_id,
            "http_status": 0,
            "payload": {"warning": str(exc)},
            "client_rtt_ms": client_rtt_ms,
            "timestamp": timestamp,
        }


async def run_kb1(
    replication_url: str,
    federation_url: str,
    student_id: str,
    repeats: int,
    replication_only: bool,
    results_dir: Path = RESULTS_DIR,
) -> Path:
    """KB1: Measure baseline latency across Replication and Federation."""
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for run_id in range(1, repeats + 1):
            tasks = [
                _fetch_report(
                    client,
                    "replication",
                    f"{replication_url.rstrip('/')}/replication/report/{student_id}",
                    student_id,
                    run_id,
                )
            ]
            if not replication_only:
                tasks.append(
                    _fetch_report(
                        client,
                        "federation",
                        f"{federation_url.rstrip('/')}/federation/report/{student_id}",
                        student_id,
                        run_id,
                    )
                )

            results = await asyncio.gather(*tasks)
            for item in results:
                payload = item["payload"]
                rows.append(
                    {
                        "run_id": item["run_id"],
                        "method": item["method"],
                        "student_id": item["student_id"],
                        "http_status": item["http_status"],
                        "tuition_fee": payload.get("tuition_fee"),
                        "client_rtt_ms": item["client_rtt_ms"],
                        "server_response_time_ms": payload.get("response_time_ms"),
                        "synced_at": payload.get("synced_at"),
                        "warning": payload.get("warning"),
                        "timestamp": item["timestamp"],
                    }
                )

    out_path = results_dir / "kb1_baseline_latency.csv"
    _write_csv(
        out_path,
        [
            "run_id",
            "method",
            "student_id",
            "http_status",
            "tuition_fee",
            "client_rtt_ms",
            "server_response_time_ms",
            "synced_at",
            "warning",
            "timestamp",
        ],
        rows,
    )
    print(f"[KB1] Wrote {len(rows)} rows to {out_path}")
    return out_path


async def run_kb2(
    replication_url: str,
    federation_url: str,
    finance_url: str,
    student_id: str,
    new_tuition_fee: int,
    poll_interval_s: float,
    max_wait_s: float,
    sync_interval_s: int,
    run_id: int,
    results_dir: Path = RESULTS_DIR,
) -> tuple[Path, Path]:
    """KB2: Update tuition fee at T0 and poll both methods until Replication reflects T2."""
    rep_endpoint = f"{replication_url.rstrip('/')}/replication/report/{student_id}"
    fed_endpoint = f"{federation_url.rstrip('/')}/federation/report/{student_id}"
    put_endpoint = f"{finance_url.rstrip('/')}/finance/students/{student_id}/tuition"

    async with httpx.AsyncClient(timeout=10.0) as client:
        before_resp = await client.get(rep_endpoint)
        before_resp.raise_for_status()
        old_tuition_fee = before_resp.json().get("tuition_fee")

        target_tuition_fee = int(new_tuition_fee)
        if old_tuition_fee is not None and int(old_tuition_fee) == target_tuition_fee:
            target_tuition_fee = int(new_tuition_fee) + 100000
            print(
                f"[KB2] old_tuition_fee already equals {new_tuition_fee}; "
                f"using {target_tuition_fee} so sync lag is measurable."
            )

        t0_perf = time.perf_counter()
        t0_iso = _now_iso()
        put_resp = await client.put(put_endpoint, json={"tuition_fee": target_tuition_fee})
        put_resp.raise_for_status()

        t1_iso: str | None = None
        t2_iso: str | None = None
        delta_t_seconds: float | None = None
        trace_rows: list[dict[str, Any]] = []

        while (time.perf_counter() - t0_perf) <= max_wait_s:
            fed_res, rep_res = await asyncio.gather(
                _fetch_report(client, "federation", fed_endpoint, student_id, run_id),
                _fetch_report(client, "replication", rep_endpoint, student_id, run_id),
            )
            elapsed = round(time.perf_counter() - t0_perf, 3)

            for item in (fed_res, rep_res):
                payload = item["payload"]
                fee_val = payload.get("tuition_fee")
                trace_rows.append(
                    {
                        "run_id": run_id,
                        "elapsed_from_t0_s": elapsed,
                        "method": item["method"],
                        "http_status": item["http_status"],
                        "tuition_fee": fee_val,
                        "data_updated_at": payload.get("data_updated_at"),
                        "synced_at": payload.get("synced_at"),
                        "client_rtt_ms": item["client_rtt_ms"],
                    }
                )
                if fee_val is not None and int(fee_val) == target_tuition_fee:
                    if item["method"] == "federation" and t1_iso is None:
                        t1_iso = item["timestamp"]
                    if item["method"] == "replication" and t2_iso is None:
                        t2_iso = item["timestamp"]
                        delta_t_seconds = elapsed

            if t1_iso is not None and t2_iso is not None:
                break
            await asyncio.sleep(poll_interval_s)

    summary_path = results_dir / "kb2_freshness_lag.csv"
    trace_path = results_dir / "kb2_polling_trace.csv"
    _write_csv(
        summary_path,
        [
            "run_id",
            "student_id",
            "t0_put",
            "t1_federation_seen",
            "t2_replication_seen",
            "delta_t_seconds",
            "old_tuition_fee",
            "new_tuition_fee",
            "sync_interval_s",
        ],
        [
            {
                "run_id": run_id,
                "student_id": student_id,
                "t0_put": t0_iso,
                "t1_federation_seen": t1_iso,
                "t2_replication_seen": t2_iso,
                "delta_t_seconds": delta_t_seconds,
                "old_tuition_fee": old_tuition_fee,
                "new_tuition_fee": target_tuition_fee,
                "sync_interval_s": sync_interval_s,
            }
        ],
    )
    _write_csv(
        trace_path,
        [
            "run_id",
            "elapsed_from_t0_s",
            "method",
            "http_status",
            "tuition_fee",
            "data_updated_at",
            "synced_at",
            "client_rtt_ms",
        ],
        trace_rows,
    )
    print(f"[KB2] Wrote summary to {summary_path} (delta_t_seconds={delta_t_seconds})")
    return summary_path, trace_path


async def run_kb3(
    replication_url: str,
    federation_url: str,
    student_id: str,
    fault_mode: str,
    repeats: int,
    results_dir: Path = RESULTS_DIR,
) -> Path:
    """KB3: Measure availability and Partial Response behavior when Finance is stopped/paused."""
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for run_id in range(1, repeats + 1):
            fed_res, rep_res = await asyncio.gather(
                _fetch_report(
                    client,
                    "federation",
                    f"{federation_url.rstrip('/')}/federation/report/{student_id}",
                    student_id,
                    run_id,
                ),
                _fetch_report(
                    client,
                    "replication",
                    f"{replication_url.rstrip('/')}/replication/report/{student_id}",
                    student_id,
                    run_id,
                ),
            )
            for item in (rep_res, fed_res):
                payload = item["payload"]
                source_status = payload.get("source_status")
                rows.append(
                    {
                        "run_id": item["run_id"],
                        "fault_mode": fault_mode,
                        "method": item["method"],
                        "student_id": item["student_id"],
                        "http_status": item["http_status"],
                        "has_academic_data": payload.get("full_name") is not None,
                        "has_finance_data": payload.get("tuition_fee") is not None,
                        "source_status": json.dumps(source_status) if isinstance(source_status, dict) else source_status,
                        "warning": payload.get("warning"),
                        "client_rtt_ms": item["client_rtt_ms"],
                        "server_response_time_ms": payload.get("response_time_ms"),
                        "timestamp": item["timestamp"],
                    }
                )

    out_path = results_dir / "kb3_resilience.csv"
    _write_csv(
        out_path,
        [
            "run_id",
            "fault_mode",
            "method",
            "student_id",
            "http_status",
            "has_academic_data",
            "has_finance_data",
            "source_status",
            "warning",
            "client_rtt_ms",
            "server_response_time_ms",
            "timestamp",
        ],
        rows,
    )
    print(f"[KB3] Wrote {len(rows)} rows (fault_mode={fault_mode}) to {out_path}")
    return out_path


async def wait_for_finance_ok(
    federation_url: str,
    student_id: str,
    timeout_s: float = 30.0,
    poll_interval_s: float = 0.5,
) -> float:
    """Poll Federation until source_status.finance returns 'ok' after start/unpause (A6)."""
    fed_endpoint = f"{federation_url.rstrip('/')}/federation/report/{student_id}"
    started = time.perf_counter()

    async with httpx.AsyncClient(timeout=10.0) as client:
        while (time.perf_counter() - started) <= timeout_s:
            try:
                resp = await client.get(fed_endpoint)
                if resp.status_code == 200:
                    payload = resp.json()
                    source_status = payload.get("source_status")
                    if isinstance(source_status, dict) and source_status.get("finance") == "ok":
                        waited_s = round(time.perf_counter() - started, 3)
                        print(f"[WAIT] source_status.finance == 'ok' after {waited_s}s")
                        return waited_s
            except (httpx.HTTPError, ValueError):
                pass
            await asyncio.sleep(poll_interval_s)

    raise TimeoutError(
        f"Federation did not report source_status.finance == 'ok' within {timeout_s}s"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SV3 Benchmark & Scenario Test Runner")
    parser.add_argument(
        "--scenario",
        choices=["kb1", "kb2", "kb3", "wait-finance-ok"],
        required=True,
    )
    parser.add_argument("--replication-url", default="http://localhost:8004")
    parser.add_argument("--federation-url", default="http://localhost:8003")
    parser.add_argument("--finance-url", default="http://localhost:8002")
    parser.add_argument(
        "--student-id",
        default=None,
        help="Student ID (default: SV00001 for kb1/kb3, SV00002 for kb2)",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--replication-only", action="store_true", help="Run KB1 against Replication API only")
    parser.add_argument("--new-tuition-fee", type=int, default=15000000)
    parser.add_argument("--poll-interval", type=float, default=0.5)
    parser.add_argument("--max-wait", type=float, default=45.0)
    parser.add_argument("--sync-interval", type=int, default=30)
    parser.add_argument("--run-id", type=int, default=1)
    parser.add_argument("--fault-mode", choices=["stop", "pause"], default="stop")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    student_id = args.student_id or ("SV00002" if args.scenario == "kb2" else "SV00001")
    if args.scenario == "kb1":
        asyncio.run(
            run_kb1(
                replication_url=args.replication_url,
                federation_url=args.federation_url,
                student_id=student_id,
                repeats=args.repeats,
                replication_only=args.replication_only,
            )
        )
    elif args.scenario == "kb2":
        asyncio.run(
            run_kb2(
                replication_url=args.replication_url,
                federation_url=args.federation_url,
                finance_url=args.finance_url,
                student_id=student_id,
                new_tuition_fee=args.new_tuition_fee,
                poll_interval_s=args.poll_interval,
                max_wait_s=args.max_wait,
                sync_interval_s=args.sync_interval,
                run_id=args.run_id,
            )
        )
    elif args.scenario == "kb3":
        asyncio.run(
            run_kb3(
                replication_url=args.replication_url,
                federation_url=args.federation_url,
                student_id=student_id,
                fault_mode=args.fault_mode,
                repeats=args.repeats,
            )
        )
    else:
        asyncio.run(
            wait_for_finance_ok(
                federation_url=args.federation_url,
                student_id=student_id,
                timeout_s=args.max_wait,
                poll_interval_s=args.poll_interval,
            )
        )


if __name__ == "__main__":
    main()
