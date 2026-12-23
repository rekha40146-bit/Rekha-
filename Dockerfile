FROM python:3.11-slim

# सिस्टम डिपेंडेंसीज़: ffmpeg (ऑडियो/वीडियो मर्जिंग के लिए), curl और nodejs (yt-dlp के सिग्नेचर सॉल्व करने के लिए)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    nodejs \
    && rm -rf /var/lib/apt/lists/*

# वर्किंग डायरेक्टरी सेट करें
WORKDIR /app

# फास्ट डाउनलोड और सर्वर के लिए सभी ज़रूरी पैकेज एक साथ इंस्टॉल करें
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
    fastapi \
    uvicorn \
    yt-dlp \
    aria2 \
    pydantic \
    requests

# प्रोजेक्ट की बाकी सभी फाइलें कॉपी करें (main.py, cookies.txt आदि)
COPY . .

# Render के पोर्ट के लिए एनवायरनमेंट वेरिएबल
ENV PORT=10000
EXPOSE 10000

# सर्वर स्टार्ट करने की कमांड
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
