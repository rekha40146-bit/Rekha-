import asyncio
import os
import tempfile
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import yt_dlp

app = FastAPI(title="Video Downloader API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

TEMP_DIR = os.path.join(tempfile.gettempdir(), "video_downloads")
os.makedirs(TEMP_DIR, exist_ok=True)


@app.get("/")
@app.get("/Home")
async def home():
  return {"status": "ok", "service": "Video Downloader API"}


@app.get("/health")
async def health():
  return {"status": "healthy"}


@app.get("/info", tags=["Video"])
async def get_video_info(url: str):
  def _extract():
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
      return ydl.extract_info(url, download=False)

  try:
    info = await asyncio.to_thread(_extract)
    formats = [
        {
            "format_id": f.get("format_id"),
            "ext": f.get("ext"),
            "quality": f.get("resolution") or f.get("format_note"),
            "filesize": f.get("filesize"),
            "has_video": f.get("vcodec") != "none",
            "has_audio": f.get("acodec") != "none",
        }
        for f in (info.get("formats") or [])
    ]
    return {
        "status": "success",
        "title": info.get("title", "Unknown Title"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "uploader": info.get("uploader"),
        "formats": formats,
    }
  except Exception as e:
    raise HTTPException(
        status_code=400, detail=f"Could not fetch video info: {str(e)}"
    )


@app.get("/download", tags=["Video"])
async def download_video(url: str, format_id: str = "best"):
  filename = f"{os.urandom(8).hex()}.mp4"
  filepath = os.path.join(TEMP_DIR, filename)

  ydl_opts = {
      "format": format_id,
      "outtmpl": filepath,
      "quiet": True,
      "no_warnings": True,
      "merge_output_format": "mp4",
  }

  def _download():
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
      info = ydl.extract_info(url, download=True)
      actual_path = ydl.prepare_filename(info)
    return actual_path if os.path.exists(actual_path) else filepath

  try:
    actual_path = await asyncio.to_thread(_download)
  except Exception as e:
    raise HTTPException(status_code=500, detail=f"Download failed: {str(e)}")

  def cleanup():
    try:
      if os.path.exists(actual_path):
        os.remove(actual_path)
    except Exception:
      pass

  async def streamer():
    try:
      with open(actual_path, "rb") as f:
        while chunk := f.read(1024 * 1024):
          yield chunk
    finally:
      cleanup()

  return StreamingResponse(
      streamer(),
      media_type="video/mp4",
      headers={"Content-Disposition": f'attachment; filename="{filename}"'},
  )


if __name__ == "__main__":
  import uvicorn

  port = int(os.environ.get("PORT", 8000))
  uvicorn.run(app, host="0.0.0.0", port=port)
