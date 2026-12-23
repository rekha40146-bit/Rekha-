import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(
    title="Rekha API",
    description="Clean FastAPI service ready for Render deployment and Swagger UI testing.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EchoRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Text to process")
    metadata: Optional[Dict[str, Any]] = None


class ItemCreate(BaseModel):
    name: str = Field(..., min_length=1)
    value: Optional[str] = None


ITEMS_STORE: Dict[int, Dict[str, Any]] = {}
NEXT_ITEM_ID: int = 1


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "Rekha-",
        "docs": "/docs",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health")
def health_check() -> Dict[str, str]:
    return {"status": "healthy"}
def resolve_cookie_file() -> Optional[str]:
    import base64
    import tempfile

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


def get_ydl_opts(cookie_path: Optional[str] = None) -> Dict[str, Any]:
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


@app.get("/info")
def get_info(url: str) -> Dict[str, Any]:
    cookie_path = resolve_cookie_file()
    opts = get_ydl_opts(cookie_path)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=False)
            return {
                "title": data.get("title"),
                "duration": data.get("duration"),
                "filesize_approx": data.get("filesize_approx"),
                "webpage_url": data.get("webpage_url"),
            }
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "YTDLP_FAILED", "message": str(exc)},
        ) from exc


@app.get("/download")
def get_download_url(url: str) -> Dict[str, Any]:
    cookie_path = resolve_cookie_file()
    opts = get_ydl_opts(cookie_path)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=False)
            return {
                "title": data.get("title"),
                "download_url": data.get("url"),
                "ext": data.get("ext"),
            }
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "YTDLP_FAILED", "message": str(exc)},
        ) from exc


@app.post("/echo")
def echo_message(payload: EchoRequest) -> Dict[str, Any]:
    try:
        cleaned = payload.message.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return {
            "received": cleaned,
            "metadata": payload.metadata or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Internal processing error.") from exc


@app.get("/items")
def list_items() -> Dict[str, Any]:
    return {"count": len(ITEMS_STORE), "items": list(ITEMS_STORE.values())}


@app.post("/items", status_code=201)
def create_item(item: ItemCreate) -> Dict[str, Any]:
    global NEXT_ITEM_ID
    record = {
        "id": NEXT_ITEM_ID,
        "name": item.name.strip(),
        "value": item.value,
    }
    ITEMS_STORE[NEXT_ITEM_ID] = record
    NEXT_ITEM_ID += 1
    return record


@app.get("/items/{item_id}")
def get_item(item_id: int) -> Dict[str, Any]:
    if item_id not in ITEMS_STORE:
        raise HTTPException(status_code=404, detail="Item not found.")
    return ITEMS_STORE[item_id]


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
