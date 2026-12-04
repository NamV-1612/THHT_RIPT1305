"""Academic Service (cổng 8001): nguồn dữ liệu học vụ."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, select

from database import StudentId, UtcDatetime, connect
from mock_data import academic_rows

students = Table(
    "students",
    MetaData(),
    Column("student_id", String, primary_key=True),
    Column("full_name", String),
    Column("class_name", String),
    Column("registered_credits", Integer),
    Column("updated_at", DateTime(timezone=True)),
)
engine = connect("ACADEMIC_DB_URL", students, academic_rows())
app = FastAPI(title="Academic Service")


class AcademicStudent(BaseModel):
    student_id: str
    full_name: str
    class_name: str
    registered_credits: int
    updated_at: UtcDatetime


@app.get("/academic/students/{student_id}")
def get_student(student_id: StudentId) -> AcademicStudent:
    with engine.connect() as conn:
        row = conn.execute(select(students).where(students.c.student_id == student_id)).mappings().first()
    if row is None:
        raise HTTPException(404, f"Academic không có sinh viên {student_id}")
    return AcademicStudent(**row)
