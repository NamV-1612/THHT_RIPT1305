"""Phần dùng chung của Academic Service và Finance Service: kết nối CSDL.

- Có chuỗi kết nối trong biến môi trường: dùng PostgreSQL của SV1.
- Không có: tự tạo file SQLite chứa dữ liệu mock, đúng các cột đã chốt ở Ngày 1.
Câu truy vấn trong hai service giống hệt nhau ở cả hai trường hợp.
"""
import os
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Path
from pydantic import AfterValidator
from sqlalchemy import Engine, Table, create_engine, func, insert, select

# Mã sinh viên hợp lệ theo openapi.yaml; sai định dạng thì FastAPI tự trả 422.
StudentId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]+$", max_length=20)]


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:  # cột không lưu múi giờ thì coi là UTC
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# Hợp đồng API quy định mọi mốc thời gian là UTC.
UtcDatetime = Annotated[datetime, AfterValidator(to_utc)]


def connect(url_env: str, table: Table, mock_rows: list[dict]) -> Engine:
    url = os.getenv(url_env)
    if url:
        return create_engine(url, pool_pre_ping=True)

    engine = create_engine(f"sqlite:///mock_{table.name}.db")
    table.metadata.create_all(engine)
    with engine.begin() as conn:
        if conn.scalar(select(func.count()).select_from(table)) == 0:
            conn.execute(insert(table), mock_rows)
    return engine
