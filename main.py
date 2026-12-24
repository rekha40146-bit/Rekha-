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
