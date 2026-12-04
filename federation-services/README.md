# Lớp API và Federation (SV2)

Ba service FastAPI chạy độc lập. Federation Service không có CSDL: mỗi lần truy vấn, nó gọi song song API của Academic và Finance rồi ghép kết quả.

| Service | Cổng | Mã nguồn | Thử trực tiếp trên Swagger |
|---|---|---|---|
| Academic | 8001 | `academic_service.py` | http://localhost:8001/docs |
| Finance | 8002 | `finance_service.py` | http://localhost:8002/docs |
| Federation | 8003 | `federation_service.py` | http://localhost:8003/docs |

Hợp đồng API chung của cả nhóm (5 endpoint) nằm trong `openapi.yaml`.

> Đây là mô hình minh họa liên hợp dữ liệu **ở mức dịch vụ**, không phải nền tảng Data Federation đầy đủ như Trino, Presto hay Denodo.

## Cài đặt và chạy

Cần Docker Desktop đang bật. Riêng `demo.py` cần thêm Python 3.10 trở lên, không phải cài thư viện.

**Cả hệ thống, dùng CSDL thật:** chạy ở thư mục gốc của repo, rồi nạp dữ liệu bằng `seed.py` theo README ở đó.

```
docker compose up -d --build
```

**Chỉ phần này, dùng dữ liệu mock:** chạy cùng lệnh trên trong thư mục `federation-services`. Dữ liệu mock có 100 sinh viên `SV00001` đến `SV00100`; riêng `SV00100` không có học phí, để thử trường hợp thiếu dữ liệu.

Mở http://localhost:8003/federation/report/SV00001 để thử. Dừng bằng `docker compose down`.

## Demo Kịch bản 2 và 3

Chạy tự động, log được lưu vào `logs/`:

```
python demo.py
```

Làm bằng tay khi thuyết trình:

1. Mở báo cáo của `SV00001` ở cổng 8003, ghi lại `tuition_fee`.
2. Vào http://localhost:8002/docs, gọi `PUT /finance/students/{student_id}/tuition` với số mới.
3. Tải lại báo cáo: số mới hiện ra ngay.
4. `docker stop finance-service`, tải lại: vẫn có dữ liệu Academic, phần học phí là `null` kèm `warning`.
5. `docker start finance-service`, tải lại: dữ liệu đầy đủ trở lại.
6. `docker pause finance-service`, tải lại: phải chờ 2 giây rồi mới có cảnh báo `timeout`. Xong thì `docker unpause finance-service`.

## Federation trả gì khi có lỗi

| Tình huống | HTTP | `source_status` | Dữ liệu |
|---|---|---|---|
| Finance dừng hẳn | 200 | `finance: unavailable` | Chỉ có Academic, kèm `warning` |
| Finance bị treo quá 2 giây | 200 | `finance: timeout` | Chỉ có Academic, kèm `warning` |
| Finance không có sinh viên này | 200 | `finance: not_found` | Chỉ có Academic, kèm `warning` |
| Academic ngừng | 200 | `academic: unavailable` | Chỉ có Finance, kèm `warning` |
| Cả hai nguồn ngừng | 503 | cả hai đều lỗi | Không có |
| Academic không có sinh viên này | 404 | | Không có |
| Mã sinh viên sai định dạng | 422 | | Không có |
