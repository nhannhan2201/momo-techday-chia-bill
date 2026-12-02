# Chạy AI bao? (FastAPI + web app) trong một container. Một worker: giới hạn đăng nhập và tự nhắc chạy trong bộ nhớ.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
COPY src ./src
COPY web ./web
EXPOSE 8000
# Render, Railway... đặt biến PORT; chạy máy riêng thì mặc định 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
