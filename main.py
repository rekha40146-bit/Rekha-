"""
4K Downloader - video server (FastAPI + yt-dlp).

Routes the website uses:
  GET  /health                          -> {"status": "ok"}
  POST /api/info      {"url": "..."}    -> title, uploader, duration, thumbnail, formats[]
  GET  /api/download?url=...&format_id= -> the file

Optional settings (Render -> Environment), all may be left empty:
  YT_COOKIES  the text of a cookies.txt file from a spare YouTube account
  YT_PROXY    a proxy address, e.g. http://user:pass@host:port
"""
import os
import re
import shutil
import tempfile

import yt_dlp
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

app = FastAPI(title="4K Downloader server", version="3.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# YouTube blocks some "disguises" on server computers, so each one is tried in turn.
# None means yt-dlp's own choice.
CLIENT_SETS = [None, ["tv", "web_safari"], ["android_vr"], ["mweb"], ["ios"], ["tv_embedded"]]
FORMAT_ID = re.compile(r"^[\w.+\-\[\]<=>/:*!~,()^$]{1,80}$")
COOKIE_FILE = os.path.join(tempfile.gettempdir(), "yt-cookies.txt")


def cookie_file():
    text = os.environ.get("YT_COOKIES", "").strip()
    if not text:
        return None
    if not os.path.exists(COOKIE_FILE):
        with open(COOKIE_FILE, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return COOKIE_FILE


def base_options(clients):
    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "cachedir": False,
    }
    if clients:
        options["extractor_args"] = {"youtube": {"player_client": clients}}
    cookies = cookie_file()
    if cookies:
        options["cookiefile"] = cookies
    proxy = os.environ.get("YT_PROXY", "").strip()
    if proxy:
        options["proxy"] = proxy
    return options


def check_url(url):
    if not re.match(r"^https?://[^\s]+$", url or "") or len(url) > 2000:
        raise HTTPException(status_code=400, detail="Please send a full link that starts with https://")


def clean_error(error):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).replace("ERROR: ", "").strip()
    return text[:300] or "Unknown error"


def run_with_fallback(url, extra, download):
    """Tries every disguise until one gives real video files."""
    last_error = "Unknown error"
    for clients in CLIENT_SETS:
        options = base_options(clients)
        options.update(extra)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=download)
            if info and (download or info.get("formats") or info.get("url")):
                return info
            last_error = "No downloadable files were found for this link"
        except Exception as error:  # yt-dlp raises many kinds of errors
            last_error = clean_error(error)
        if "youtu" not in url:
            break  # the disguises only matter for YouTube
    raise HTTPException(status_code=400, detail=last_error)


def size_of(fmt):
    return fmt.get("filesize") or fmt.get("filesize_approx")


def has_video(fmt):
    return fmt.get("vcodec") != "none" and "audio only" not in (fmt.get("resolution") or "")


def has_audio(fmt):
    return fmt.get("acodec") != "none"


def height_of(fmt):
    if fmt.get("height"):
        return int(fmt["height"])
    match = re.search(r"x(\d{2,5})", fmt.get("resolution") or "")
    return int(match.group(1)) if match else None


def build_formats(info):
    """One ready-to-play choice per size (video + sound together), plus one audio choice."""
    raw = [f for f in (info.get("formats") or []) if f.get("format_id") and f.get("ext") != "mhtml"]
    raw = [f for f in raw if has_video(f) or has_audio(f)]

    audios = [f for f in raw if has_audio(f) and not has_video(f)]
    audios.sort(key=lambda f: (f.get("ext") == "m4a", f.get("abr") or f.get("tbr") or 0))
    best_audio = audios[-1] if audios else None

    by_height = {}
    for fmt in raw:
        if not has_video(fmt):
            continue
        height = height_of(fmt) or 0
        merged = has_audio(fmt)
        if not merged and best_audio is None:
            continue
        rank = (
            merged,
            fmt.get("ext") == "mp4",
            str(fmt.get("vcodec") or "").startswith("avc1"),
            fmt.get("tbr") or 0,
        )
        if height not in by_height or rank > by_height[height][0]:
            by_height[height] = (rank, fmt, merged)

    result = []
    for height in sorted(by_height):
        _, fmt, merged = by_height[height]
        size = size_of(fmt)
        if merged:
            format_id, ext = str(fmt["format_id"]), fmt.get("ext")
        else:
            format_id = f"{fmt['format_id']}+{best_audio['format_id']}"
            ext = "mp4" if fmt.get("ext") == "mp4" and best_audio.get("ext") == "m4a" else "mkv"
            if fmt.get("ext") == "webm" and best_audio.get("ext") == "webm":
                ext = "webm"
            audio_size = size_of(best_audio)
            size = size + audio_size if size and audio_size else None
        result.append({
            "format_id": format_id,
            "ext": ext,
            "height": height or None,
            "resolution": fmt.get("resolution"),
            "filesize": size,
            "has_video": True,
            "has_audio": True,
        })
    if best_audio:
        result.append({
            "format_id": str(best_audio["format_id"]),
            "ext": best_audio.get("ext"),
            "height": None,
            "resolution": "audio only",
            "filesize": size_of(best_audio),
            "has_video": False,
            "has_audio": True,
        })
    return result


class InfoRequest(BaseModel):
    url: str


@app.get("/")
def home():
    return {"status": "ok", "message": "4K Downloader server is running"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": app.version,
        "yt_dlp": yt_dlp.version.__version__,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "deno": shutil.which("deno") is not None,
        "cookies": cookie_file() is not None,
        "proxy": bool(os.environ.get("YT_PROXY", "").strip()),
    }


@app.post("/api/info")
def api_info(body: InfoRequest):
    check_url(body.url)
    info = run_with_fallback(body.url, {}, download=False)
    return {
        "id": info.get("id"),
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "webpage_url": info.get("webpage_url") or body.url,
        "formats": build_formats(info),
    }


@app.get("/api/download")
def api_download(url: str = Query(...), format_id: str = Query("best")):
    check_url(url)
    if not FORMAT_ID.match(format_id):
        raise HTTPException(status_code=400, detail="Unknown format")
    folder = tempfile.mkdtemp(prefix="dl-")
    try:
        run_with_fallback(
            url,
            {"format": format_id, "outtmpl": os.path.join(folder, "%(title).80B.%(ext)s"), "restrictfilenames": True},
            download=True,
        )
        files = [os.path.join(folder, name) for name in os.listdir(folder)]
        files = [path for path in files if os.path.isfile(path) and not path.endswith(".part")]
        if not files:
            raise HTTPException(status_code=400, detail="The file could not be prepared")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    path = max(files, key=os.path.getsize)
    return FileResponse(
        path,
        filename=os.path.basename(path),
        media_type="application/octet-stream",
        background=BackgroundTask(shutil.rmtree, folder, True),
    )
