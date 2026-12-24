import os
import tempfile
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl
from starlette.background import BackgroundTask
import yt_dlp

app = FastAPI(title="Media Downloader API", version="1.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ExtractRequest(BaseModel):
    url: HttpUrl
    include_formats: bool = True


def _ydl_opts(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
    }
    if extra:
        opts.update(extra)
    return opts


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/info")
def extract_info(payload: ExtractRequest) -> Dict[str, Any]:
    url = str(payload.url)
    try:
        with yt_dlp.YoutubeDL(_ydl_opts({"skip_download": True})) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise HTTPException(status_code=400, detail=f"Extraction failed: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc

    formats: List[Dict[str, Any]] = []
    if payload.include_formats:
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
                }
            )

    return {
        "id": info.get("id"),
        "title": info.get("title"),
        "uploader": info.get("uploader"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "webpage_url": info.get("webpage_url") or url,
        "formats": formats,
    }


@app.get("/api/download")
def download_media(
    url: HttpUrl = Query(...),
    format_id: Optional[str] = Query(default=None),
) -> FileResponse:
    target_url = str(url)
    tmp_dir = tempfile.mkdtemp(prefix="ytdlp_")
    out_template = os.path.join(tmp_dir, "%(title).80s.%(ext)s")

    try:
        with yt_dlp.YoutubeDL(
            _ydl_opts({"outtmpl": out_template, "format": format_id or "best[ext=mp4]/best"})
        ) as ydl:
            info = ydl.extract_info(target_url, download=True)
            filepath = ydl.prepare_filename(info)
    except yt_dlp.utils.DownloadError as exc:
        raise HTTPException(status_code=400, detail=f"Download failed: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc

    if not os.path.exists(filepath):
        raise HTTPException(status_code=500, detail="Downloaded file not found")

    def _cleanup() -> None:
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
            if os.path.isdir(tmp_dir):
                os.rmdir(tmp_dir)
        except OSError:
            pass

    return FileResponse(
        path=filepath,
        filename=os.path.basename(filepath),
        media_type="application/octet-stream",
        background=BackgroundTask(_cleanup),
    )
