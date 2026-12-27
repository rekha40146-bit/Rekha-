FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    PROXY_URL="" \
    YTDLP_COOKIES_FILE="" \
    YTDLP_COOKIES_B64=""

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    ca-certificates \
    curl \
    nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt && pip install -U --pre yt-dlp

COPY main.py .

EXPOSE 8000

CMD ["sh", "-c", "pip install -U --pre yt-dlp >/dev/null 2>&1 || true; exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
