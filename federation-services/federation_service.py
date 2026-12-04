"""Federation Service (cổng 8003): ghép dữ liệu Academic và Finance tại thời điểm truy vấn.

Đây là mô hình minh họa liên hợp dữ liệu ở mức dịch vụ (gọi API rồi ghép kết quả),
không phải nền tảng Data Federation đầy đủ như Trino hay Denodo.
Service này không có CSDL và không lưu đệm: mỗi truy vấn đều gọi lại hai nguồn.
"""
import asyncio
import logging
import os
import time
from datetime import datetime

import httpx
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

from database import StudentId

ACADEMIC_URL = os.getenv("ACADEMIC_URL", "http://127.0.0.1:8001")
FINANCE_URL = os.getenv("FINANCE_URL", "http://127.0.0.1:8002")
SOURCE_TIMEOUT = float(os.getenv("SOURCE_TIMEOUT", "2"))  # giây chờ tối đa cho mỗi nguồn

logging.basicConfig(format="%(asctime)s %(message)s")
log = logging.getLogger("federation")
log.setLevel(logging.INFO)

app = FastAPI(title="Federation Service")
# Mỗi truy vấn mở kết nối mới, tránh dùng lại kết nối cũ đã chết sau khi nguồn khởi động lại.
client = httpx.AsyncClient(timeout=None, limits=httpx.Limits(max_keepalive_connections=0))


class SourceStatus(BaseModel):
    academic: str
    finance: str


class Report(BaseModel):
    student_id: str
    full_name: str | None
    class_name: str | None
    registered_credits: int | None
    tuition_fee: int | None
    paid_amount: int | None
    status: str | None
    data_updated_at: datetime | None
    synced_at: datetime | None
    source_status: SourceStatus
    warning: str | None
    response_time_ms: float


async def call_source(url: str) -> tuple[str, dict]:
    """Gọi API của một nguồn, trả về (trạng thái, dữ liệu). Nguồn lỗi thì dữ liệu rỗng."""
    try:
        async with asyncio.timeout(SOURCE_TIMEOUT):
            response = await client.get(url)
        if response.status_code == 404:
            return "not_found", {}
        response.raise_for_status()
        return "ok", response.json()
    except TimeoutError:
        return "timeout", {}
    except httpx.TransportError:
        return "unavailable", {}
    except (httpx.HTTPStatusError, ValueError):
        return "error", {}


@app.get("/federation/report/{student_id}", responses={503: {"model": Report}})
async def get_report(student_id: StudentId, response: Response) -> Report:
    start = time.perf_counter()

    # Gọi song song nên thời gian chờ bằng nguồn chậm nhất, không phải tổng hai nguồn.
    (academic_status, academic), (finance_status, finance) = await asyncio.gather(
        call_source(f"{ACADEMIC_URL}/academic/students/{student_id}"),
        call_source(f"{FINANCE_URL}/finance/students/{student_id}"),
    )

    # Academic là nguồn có thẩm quyền về việc sinh viên có tồn tại hay không.
    if academic_status == "not_found":
        raise HTTPException(404, f"Academic không có sinh viên {student_id}")

    source_status = {"academic": academic_status, "finance": finance_status}
    missing = [f"{name} ({status})" for name, status in source_status.items() if status != "ok"]
    if len(missing) == 2:
        response.status_code = 503

    updated_times = [datetime.fromisoformat(s["updated_at"]) for s in (academic, finance) if s]
    report = Report(
        student_id=student_id,
        full_name=academic.get("full_name"),
        class_name=academic.get("class_name"),
        registered_credits=academic.get("registered_credits"),
        tuition_fee=finance.get("tuition_fee"),
        paid_amount=finance.get("paid_amount"),
        status=finance.get("status"),
        data_updated_at=max(updated_times, default=None),  # lần sửa mới nhất trong hai nguồn
        synced_at=None,  # Federation không có bản sao nên không có thời điểm đồng bộ
        response_time_ms=round((time.perf_counter() - start) * 1000, 1),
        source_status=source_status,
        warning="Thiếu dữ liệu từ: " + ", ".join(missing) if missing else None,
    )
    log.info(
        "TRUY VAN %s academic=%s finance=%s tuition_fee=%s %.1f ms",
        student_id, academic_status, finance_status, report.tuition_fee, report.response_time_ms,
    )
    return report
