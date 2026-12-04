"""Finance Service (cổng 8002): nguồn dữ liệu học phí, có API sửa học phí."""
import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Column, DateTime, MetaData, String, Table, case, func, select, update

from database import StudentId, UtcDatetime, connect
from mock_data import finance_rows

logging.basicConfig(format="%(asctime)s %(message)s")
log = logging.getLogger("finance")
log.setLevel(logging.INFO)

tuition = Table(
    "tuition_accounts",
    MetaData(),
    Column("student_id", String, primary_key=True),
    Column("tuition_fee", BigInteger),
    Column("paid_amount", BigInteger),
    Column("status", String),
    Column("updated_at", DateTime(timezone=True)),
)
engine = connect("FINANCE_DB_URL", tuition, finance_rows())
app = FastAPI(title="Finance Service")


class FinanceStudent(BaseModel):
    student_id: str
    tuition_fee: int
    paid_amount: int
    status: str
    updated_at: UtcDatetime


class TuitionUpdate(BaseModel):
    tuition_fee: int = Field(ge=0, le=1_000_000_000, examples=[15_000_000])


def find(conn, student_id: str) -> FinanceStudent:
    row = conn.execute(select(tuition).where(tuition.c.student_id == student_id)).mappings().first()
    if row is None:
        raise HTTPException(404, f"Finance không có sinh viên {student_id}")
    return FinanceStudent(**row)


@app.get("/finance/students/{student_id}")
def get_student(student_id: StudentId) -> FinanceStudent:
    with engine.connect() as conn:
        return find(conn, student_id)


@app.put("/finance/students/{student_id}/tuition")
def update_tuition(student_id: StudentId, body: TuitionUpdate) -> FinanceStudent:
    fee = body.tuition_fee
    # Học phí đổi thì trạng thái đóng tiền phải tính lại theo số đã đóng.
    status = case(
        (tuition.c.paid_amount >= fee, "PAID"),
        (tuition.c.paid_amount > 0, "PARTIAL"),
        else_="UNPAID",
    )
    # updated_at = NOW() của CSDL, để job Replication của SV1 nhận ra bản ghi vừa đổi.
    with engine.begin() as conn:
        conn.execute(
            update(tuition)
            .where(tuition.c.student_id == student_id)
            .values(tuition_fee=fee, status=status, updated_at=func.now())
        )
        result = find(conn, student_id)
    log.info("SUA HOC PHI %s tuition_fee=%s status=%s", student_id, result.tuition_fee, result.status)
    return result
