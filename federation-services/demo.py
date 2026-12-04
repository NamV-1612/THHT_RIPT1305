"""Demo phần Federation: Kịch bản 2 (sửa học phí) và Kịch bản 3 (Finance ngừng / treo).

Chạy:  python demo.py [mã sinh viên]
Cần Docker đang chạy các service. Kết quả in ra màn hình và lưu vào thư mục logs/.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

STUDENT = sys.argv[1] if len(sys.argv) > 1 else "SV00001"
TUITION_URL = f"http://127.0.0.1:8002/finance/students/{STUDENT}/tuition"
REPORT_URL = f"http://127.0.0.1:8003/federation/report/{STUDENT}"
SO_LAN = 3

sys.stdout.reconfigure(encoding="utf-8")
log_path = Path(__file__).parent / "logs" / f"demo-{datetime.now():%Y%m%d-%H%M%S}.log"
log_path.parent.mkdir(exist_ok=True)
log_file = log_path.open("w", encoding="utf-8")


def log(text: str = "") -> None:
    line = f"[{datetime.now():%H:%M:%S.%f}"[:-3] + f"] {text}" if text else ""
    print(line)
    print(line, file=log_file, flush=True)


def call(method: str, url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            code, result = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        code, result = error.code, json.load(error)
    log(f"{method} {url.split('/', 3)[3]} {json.dumps(body) if body else ''} -> HTTP {code}")
    log("    " + json.dumps(result, ensure_ascii=False))
    if code not in (200, 503):
        sys.exit(f"Không chạy tiếp được: HTTP {code}")
    return result


def docker(action: str) -> None:
    log(f"$ docker {action} finance-service")
    subprocess.run(["docker", action, "finance-service"], check=True, stdout=subprocess.DEVNULL)


def average(values: list[float]) -> str:
    return f"{sum(values) / len(values):.1f} ms (các lần: {', '.join(f'{v:.1f}' for v in values)})"


def kich_ban_2() -> str:
    log("===== KỊCH BẢN 2: sửa học phí trong Finance =====")
    old_fee = call("GET", REPORT_URL)["tuition_fee"]
    if old_fee is None:
        sys.exit("Không lấy được học phí ban đầu, kiểm tra lại Finance Service.")
    delays = []
    try:
        for i in range(1, SO_LAN + 1):
            new_fee = old_fee + i * 500_000
            log(f"--- Lần {i}: đổi học phí thành {new_fee}. T0 = lúc gửi PUT")
            t0 = time.perf_counter()
            call("PUT", TUITION_URL, {"tuition_fee": new_fee})
            while call("GET", REPORT_URL)["tuition_fee"] != new_fee:
                pass
            delays.append((time.perf_counter() - t0) * 1000)
            log(f"T1 = Federation trả số mới. T1 - T0 = {delays[-1]:.1f} ms")
    finally:
        log("--- Trả học phí về giá trị ban đầu")
        call("PUT", TUITION_URL, {"tuition_fee": old_fee})
    return f"KB2  Federation thấy học phí mới sau: {average(delays)}"


def kich_ban_3(action: str, undo: str, label: str) -> str:
    log()
    log(f"===== KỊCH BẢN 3: {label} =====")
    times = []
    docker(action)
    try:
        for _ in range(SO_LAN):
            report = call("GET", REPORT_URL)
            if report["source_status"]["finance"] == "ok":
                sys.exit("Finance vẫn trả lời, kịch bản không hợp lệ.")
            times.append(report["response_time_ms"])
    finally:
        docker(undo)
    log("Chờ Finance hoạt động lại")
    while call("GET", REPORT_URL)["source_status"]["finance"] != "ok":
        time.sleep(0.5)
    return f"KB3  {label}: trả dữ liệu Academic kèm cảnh báo sau {average(times)}"


summary = [
    kich_ban_2(),
    kich_ban_3("stop", "start", "Finance dừng hẳn (docker stop)"),
    kich_ban_3("pause", "unpause", "Finance bị treo (docker pause)"),
]
log()
log("===== TÓM TẮT =====")
for line in summary:
    log(line)
print(f"\nĐã lưu log: {log_path}")
