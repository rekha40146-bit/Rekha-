import base64
import os
import tempfile
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import yt_dlp

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def resolve_cookie_file() -> str | None:
    for path in ("/etc/secrets/cookies.txt", os.getenv("COOKIES_FILE", "")):
        if path and os.path.exists(path) and os.path.getsize(path) > 0:
            return path
    b64 = os.getenv("COOKIES_B64")
    if b64:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
        tmp.write(base64.b64decode(b64))
        tmp.close()
        return tmp.name
    return None

def base_ydl_opts(cookie_path: str | None) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "retries": 3,
        "concurrent_fragment_downloads": 4,
        "http_chunk_size": 10485760,
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
    }
    if cookie_path:
        opts["cookiefile"] = cookie_path
    return opts

@app.get("/health")
def health():
    return {
        "ok": True,
        "yt_dlp_version": yt_dlp.version.__version__,
        "cookies_active": bool(resolve_cookie_file()),
    }

@app.api_route(" /info", methods=["GET", "POST"])
def info(payload: dict):
    url = (payload or {}).get("url")
    if not url:
        raise HTTPException(status_code=400, detail="url is required")
    opts = base_ydl_opts(resolve_cookie_file())
    opts["skip_download"] = True
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=False)
            return {
                "title": data.get("title"),
                "duration": data.get("duration"),
                "filesize_approx": data.get("filesize_approx"),
                "webpage_url": data.get("webpage_url"),
            }
    except Exception as e:
        raise HTTPException(status_code=400, detail={"error_code": "YTDLP_FAILED", "message": str(e)})
