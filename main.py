import base64
import os
import tempfile
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
import yt_dlp

app = FastAPI(title="yt-dlp Proxy API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ExtractRequest(BaseModel):
    url: HttpUrl
    proxy: Optional[str] = None


def resolve_cookies_path() -> Optional[str]:
    env_path = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    if env_path and os.path.exists(env_path):
        return env_path

    b64_data = os.getenv("YTDLP_COOKIES_B64", "").strip()
    if b64_data:
        raw = base64.b64decode(b64_data)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
        tmp.write(raw)
        tmp.flush()
        tmp.close()
        return tmp.name

    return None


def build_ydl_opts(proxy_override: Optional[str] = None) -> dict:
    proxy = (proxy_override or os.getenv("PROXY_URL", "")).strip()
    cookiefile = resolve_cookies_path()

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "geo_bypass": True,
        "socket_timeout": 20,
        "retries": 3,
        "extractor_args": {
            "youtube": {
                "player_client": ["android_vr", "web_safari", "tv", "web"],
            }
        },
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Mobile Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }

    if proxy:
        opts["proxy"] = proxy
    if cookiefile:
        opts["cookiefile"] = cookiefile

    return opts


def extract_video_info(url: str, proxy_override: Optional[str] = None) -> dict:
    ydl_opts = build_ydl_opts(proxy_override)
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Extraction failed: {exc}") from exc

    formats = []
    for fmt in info.get("formats") or []:
        if not fmt.get("url"):
            continue
        formats.append(
            {
                "format_id": fmt.get("format_id"),
                "ext": fmt.get("ext"),
                "resolution": fmt.get("resolution") or fmt.get("format_note"),
                "vcodec": fmt.get("vcodec"),
                "acodec": fmt.get("acodec"),
                "filesize": fmt.get("filesize") or fmt.get("filesize_approx"),
                "url": fmt.get("url"),
            }
        )

    return {
        "id": info.get("id"),
        "title": info.get("title"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "uploader": info.get("uploader"),
        "formats": formats,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "proxy_configured": bool(os.getenv("PROXY_URL", "").strip())}


@app.get("/extract")
def extract_get(
    url: str = Query(..., min_length=5),
    proxy: Optional[str] = Query(default=None),
) -> dict:
    return extract_video_info(url, proxy)


@app.post("/extract")
def extract_post(payload: ExtractRequest) -> dict:
    return extract_video_info(str(payload.url), payload.proxy)
