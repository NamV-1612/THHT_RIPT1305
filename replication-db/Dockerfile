FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY replication_job.py .

ENV PYTHONUNBUFFERED=1
CMD ["python", "replication_job.py"]
