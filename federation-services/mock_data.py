"""Dữ liệu giả lập, chỉ dùng khi chưa nối vào CSDL của SV1.

100 sinh viên SV00001..SV00100. Riêng SV00100 không có bản ghi Finance
để thử trường hợp một nguồn thiếu dữ liệu.
"""
from datetime import datetime, timezone

HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng"]
DEM = ["Văn", "Thị", "Minh", "Đức", "Ngọc"]
TEN = ["An", "Bình", "Chi", "Dũng", "Giang", "Hà", "Khánh", "Linh", "Nam", "Phương", "Trang"]
DON_GIA_TIN_CHI = 600_000
NGAY_TAO = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)


def _credits(i: int) -> int:
    return 12 + i % 9


def academic_rows() -> list[dict]:
    return [
        {
            "student_id": f"SV{i:05d}",
            "full_name": f"{HO[i % 7]} {DEM[i % 5]} {TEN[i % 11]}",
            "class_name": f"D22-HTTT{i % 4 + 1:02d}",
            "registered_credits": _credits(i),
            "updated_at": NGAY_TAO,
        }
        for i in range(1, 101)
    ]


def finance_rows() -> list[dict]:
    rows = []
    for i in range(1, 100):
        fee = _credits(i) * DON_GIA_TIN_CHI
        status, paid = [("UNPAID", 0), ("PAID", fee), ("PARTIAL", fee // 2)][i % 3]
        rows.append(
            {
                "student_id": f"SV{i:05d}",
                "tuition_fee": fee,
                "paid_amount": paid,
                "status": status,
                "updated_at": NGAY_TAO,
            }
        )
    return rows
