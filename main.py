"""
4K Downloader - backend server (FastAPI + yt-dlp)

Routes:
  GET /health                          -> {"status": "ok"}
  GET /info?url=...                    -> title, uploader, duration, thumbnail, formats[]
  GET /download?url=...&format_id=...  -> the video or audio file
"""
import mimetypes
import os
import shutil
import tempfile
from urllib.parse import urlparse

import yt_dlp
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

try:
    import imageio_ffmpeg

    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = shutil.which("ffmpeg")

AUDIO_EXTS = {"mp3", "m4a", "aac", "ogg", "opus", "wav", "flac", "weba"}
DEFAULT_FORMAT = "best[height<=360]/best"

app = FastAPI(title="4K Downloader Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Length", "Content-Range", "Accept-Ranges"],
)


def check_url(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(url) > 2000:
        raise HTTPException(status_code=400, detail="Please send a link that starts with https://")
    return url


def ydl_options(extra: dict | None = None) -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
    }
    if FFMPEG:
        options["ffmpeg_location"] = FFMPEG
    if extra:
        options.update(extra)
    return options


def clean_error(error: Exception) -> str:
    message = str(error).replace("ERROR: ", "").strip()
    return message[:300] or "The video could not be opened."


def read_format(f: dict) -> dict | None:
    format_id = f.get("format_id")
    if format_id is None:
        return None
    ext = f.get("ext")
    vcodec = f.get("vcodec")
    acodec = f.get("acodec")
    if vcodec == "none" and acodec == "none":
        return None  # preview pictures, not a real file
    if vcodec is None:
        has_video = ext not in AUDIO_EXTS
    else:
        has_video = vcodec != "none"
    has_audio = acodec != "none"
    # A video without sound gets the best sound added while downloading.
    if has_video and not has_audio and FFMPEG:
        has_audio = True
    height = f.get("height") if has_video else None
    width = f.get("width") if has_video else None
    if height and width:
        quality = f"{width}x{height}"
    elif height:
        quality = f"{height}p"
    else:
        quality = f.get("format_note") or f.get("resolution") or ("video" if has_video else "audio")
    return {
        "format_id": str(format_id),
        "ext": ext,
        "quality": quality,
        "height": height,
        "filesize": f.get("filesize") or f.get("filesize_approx"),
        "has_video": has_video,
        "has_audio": has_audio,
    }


@app.get("/")
def root():
    return {"name": "4K Downloader Backend", "status": "ok", "routes": ["/health", "/info", "/download"]}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/info")
def info(url: str = Query(..., description="Link of the video")):
    url = check_url(url)
    try:
        with yt_dlp.YoutubeDL(ydl_options()) as ydl:
            data = ydl.extract_info(url, download=False)
    except Exception as error:
        raise HTTPException(status_code=400, detail=clean_error(error))
    if not data:
        raise HTTPException(status_code=400, detail="No video was found at this link.")
    if data.get("entries"):
        first = next((e for e in data["entries"] if e), None)
        if first:
            data = first

    formats = []
    for f in data.get("formats") or []:
        item = read_format(f)
        if item:
            formats.append(item)
    heights = [f["height"] for f in formats if f["height"]]
    return {
        "status": "success",
        "title": data.get("title"),
        "uploader": data.get("uploader") or data.get("channel"),
        "duration": data.get("duration"),
        "thumbnail": data.get("thumbnail"),
        "max_height": max(heights) if heights else None,
        "formats": formats,
    }


@app.get("/download")
def download(
    url: str = Query(..., description="Link of the video"),
    format_id: str = Query(DEFAULT_FORMAT, max_length=100, description="A format_id from /info"),
):
    url = check_url(url)
    chosen = format_id.strip() or DEFAULT_FORMAT
    if chosen.replace("-", "").replace("_", "").isalnum() and FFMPEG:
        # One exact file: keep it if it has sound, otherwise add the best sound to it.
        chosen = f"{chosen}[acodec!=none]/{chosen}+bestaudio/{chosen}"

    folder = tempfile.mkdtemp(prefix="dl-")
    try:
        options = ydl_options({"format": chosen, "outtmpl": os.path.join(folder, "%(id)s.%(ext)s")})
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.extract_info(url, download=True)
        files = [os.path.join(folder, name) for name in os.listdir(folder)]
        files = [p for p in files if os.path.isfile(p) and not p.endswith((".part", ".ytdl"))]
        if not files:
            raise RuntimeError("The file could not be saved on the server.")
        path = max(files, key=os.path.getsize)
    except HTTPException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(status_code=400, detail=clean_error(error))

    media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media_type,
        filename=os.path.basename(path),
        background=BackgroundTask(shutil.rmtree, folder, ignore_errors=True),
    )
