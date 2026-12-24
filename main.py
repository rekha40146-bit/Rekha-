import logging
import os
import re
import shutil
import tempfile

from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import yt_dlp

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from pydantic import BaseModel, HttpUrl
from starlette.background import BackgroundTask


# =====================================
# LOGGING
# =====================================

logging.basicConfig(level=logging.INFO)

log = logging.getLogger("media_api")


# =====================================
# FASTAPI APPLICATION
# =====================================

app = FastAPI(
    title="Media Downloader API",
    version="2.0.0"
)


# =====================================
# CORS CONFIGURATION
# =====================================

origins = [
    x.strip().rstrip("/")
    for x in os.getenv(
        "ALLOWED_ORIGINS", ""
    ).split(",")
    if x.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)


# =====================================
# REQUEST MODEL
# =====================================

class ExtractRequest(BaseModel):

    url: HttpUrl

    include_formats: bool = True


# =====================================
# URL VALIDATION
# =====================================

def checked_url(value: str) -> str:

    parsed = urlparse(value)

    host = (parsed.hostname or "").lower()

    allowed_hosts = {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be"
    }

    if (
        parsed.scheme != "https"
        or host not in allowed_hosts
        or parsed.port
        or parsed.username
        or parsed.password
    ):

        raise HTTPException(
            status_code=400,
            detail=(
                "Use a valid HTTPS YouTube "
                "video or Shorts URL"
            )
        )

    return value


# =====================================
# YT-DLP CONFIGURATION
# =====================================

def options(**kwargs):

    result = dict(

        quiet=True,

        no_warnings=False,

        noplaylist=True,

        socket_timeout=25,

        retries=3,

        fragment_retries=3,

        skip_unavailable_fragments=False

    )

    result.update(kwargs)

    return result


# =====================================
# HEALTH CHECK
# =====================================

@app.get("/health")
def health():

    return {

        "status": "ok",

        "version": "2.0.0",

        "ffmpeg": bool(
            shutil.which("ffmpeg")
        ),

        "deno": bool(
            shutil.which("deno")
        ),

        "yt_dlp": yt_dlp.version.__version__

    }


# =====================================
# VIDEO INFORMATION API
# =====================================

@app.post("/api/info")
def info_endpoint(payload: ExtractRequest):

    url = checked_url(str(payload.url))

    try:

        with yt_dlp.YoutubeDL(
            options(skip_download=True)
        ) as ydl:

            info = ydl.extract_info(
                url,
                download=False
            )

        if (
            not isinstance(info, dict)
            or info.get("_type") == "playlist"
        ):

            raise HTTPException(
                status_code=400,
                detail="A single video link is required"
            )

    except yt_dlp.utils.DownloadError as exc:

        log.warning(
            "Extraction failed: %s",
            exc
        )

        raise HTTPException(
            status_code=422,
            detail=(
                "Could not extract video information. "
                "Check server logs and source availability."
            )
        ) from exc

    formats = []

    if payload.include_formats:

        for f in info.get("formats") or []:

            if f.get("format_id"):

                formats.append({

                    "format_id": f.get("format_id"),

                    "ext": f.get("ext"),

                    "resolution": (
                        f.get("resolution")
                        or f.get("format_note")
                    ),

                    "height": f.get("height"),

                    "fps": f.get("fps"),

                    "vcodec": f.get("vcodec"),

                    "acodec": f.get("acodec"),

                    "filesize": (
                        f.get("filesize")
                        or f.get("filesize_approx")
                    )

                })

    return {

        "id": info.get("id"),

        "title": info.get("title"),

        "uploader": info.get("uploader"),

        "duration": info.get("duration"),

        "thumbnail": info.get("thumbnail"),

        "webpage_url": (
            info.get("webpage_url")
            or url
        ),

        "formats": formats

    }


# =====================================
# VIDEO DOWNLOAD API
# =====================================

@app.get("/api/download")
def download_endpoint(

    url: HttpUrl = Query(...),

    format_id: Optional[str] = None,

    quality: Optional[int] = Query(
        None,
        ge=144,
        le=4320
    )

):

    url = checked_url(str(url))

    if format_id and quality:

        raise HTTPException(
            status_code=400,
            detail=(
                "Use format_id or quality, "
                "not both"
            )
        )

    if format_id and not re.fullmatch(
        r"[a-zA-Z0-9_.-]{1,80}",
        format_id
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid format_id"
        )

    if not shutil.which("ffmpeg"):

        raise HTTPException(
            status_code=503,
            detail="FFmpeg missing from server"
        )

    directory = tempfile.mkdtemp(
        prefix="media_"
    )

    try:

        # =================================
        # FORMAT SELECTION
        # =================================

        if quality:

            selector = (
                f"bv*[height<={quality}]"
                f"+ba/b[height<={quality}]"
            )

        elif format_id:

            selector = (
                f"{format_id}+ba/{format_id}"
            )

        else:

            selector = "bv*+ba/b"

        # =================================
        # DOWNLOAD CONFIGURATION
        # =================================

        download_options = options(

            outtmpl=os.path.join(
                directory,
                "%(id)s.%(ext)s"
            ),

            format=selector,

            merge_output_format="mkv"

        )

        # =================================
        # START DOWNLOAD
        # =================================

        with yt_dlp.YoutubeDL(
            download_options
        ) as ydl:

            ydl.extract_info(
                url,
                download=True
            )

        # =================================
        # FIND DOWNLOADED FILE
        # =================================

        files = [

            p for p in Path(directory).iterdir()

            if p.is_file()

            and not p.name.endswith(
                (".part", ".ytdl")
            )

        ]

        if len(files) != 1:

            raise HTTPException(
                status_code=500,
                detail=(
                    "Final downloaded file not found"
                )
            )

        final = files[0]

        # =================================
        # SEND FILE TO USER
        # =================================

        return FileResponse(

            final,

            filename=(
                "video" + final.suffix
            ),

            media_type="application/octet-stream",

            background=BackgroundTask(
                shutil.rmtree,
                directory,
                ignore_errors=True
            )

        )

    except yt_dlp.utils.DownloadError as exc:

        log.warning(
            "Download failed: %s",
            exc
        )

        raise HTTPException(
            status_code=422,
            detail=(
                "Video download failed. "
                "Check format availability "
                "and server logs."
            )
        ) from exc

    finally:

        # Keep successful downloads until
        # the file has been sent.

        if "final" not in locals():

            shutil.rmtree(
                directory,
                ignore_errors=True
            )
