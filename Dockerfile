FROM python:3.11-slim

WORKDIR/app

RUN apt-get update && apt-get install -y --no-install-recommends

ffmpeg

ca-certificates

&& rm -rf /var/lib/apt/lists/*

COPY requirements.txt.

RUN pip install --no-cache-dir --upgrade pip

&& pip install --no-cache-dir --upgrade

--force-reinstall "yt-dlp[default]" -r

requirements.txt

COPY..

CMD ["uvicorn", "main:app", "--host", "O.0.0.0", "--port", "8000"]
