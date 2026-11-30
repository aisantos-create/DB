"""Local-first dragon boat technique review app. Run: python server.py."""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MODELS = ROOT / "models"
UPLOADS = DATA / "uploads"
MAX_BYTES = 200 * 1024 * 1024
MAX_JOBS = 3
JOB_TTL = 60 * 60
INCLUDE_LIBRARY = os.environ.get("INCLUDE_REFERENCE_MEDIA", "1") == "1"
ALLOWED_EXTENSIONS = {".mov", ".mp4", ".m4v", ".webm"}
jobs: dict[str, dict] = {}
lock = threading.Lock()
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pose-analysis")
logger = logging.getLogger("stroke")


def clean_expired() -> None:
    cutoff = time.time() - JOB_TTL
    with lock:
        expired = [key for key, job in jobs.items()
                   if job["updated"] < cutoff and job["status"] not in {"queued", "processing"}]
        for key in expired:
            jobs.pop(key, None)
            shutil.rmtree(UPLOADS / key, ignore_errors=True)


@asynccontextmanager
async def lifespan(_app):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    # Uploads have no durable history; remove abandoned files from earlier runs.
    for path in UPLOADS.iterdir():
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    async def reaper():
        while True:
            await asyncio.sleep(60)
            clean_expired()
    task = asyncio.create_task(reaper())
    yield
    task.cancel()
    executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="FORM · Dragon boat technique", lifespan=lifespan,
              docs_url=None, redoc_url=None)


class RequestSizeLimit:
    """Bound multipart parsing even when a client omits Content-Length."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        consumed = 0
        async def limited_receive():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > MAX_BYTES + 1024 * 1024:
                    raise HTTPException(413, "Choose a video under 200 MB.")
            return message
        await self.app(scope, limited_receive, send)


app.add_middleware(RequestSizeLimit)


@app.middleware("http")
async def session_and_headers(request: Request, call_next):
    # A public app must not expose one visitor's uploads to another visitor.
    token = request.cookies.get("stroke_session")
    new_session = not token or len(token) != 43
    request.state.session = secrets.token_urlsafe(32) if new_session else token
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "This request must come from the app."}, status_code=403)
        length = request.headers.get("content-length")
        if length:
            try:
                if int(length) > MAX_BYTES + 1024 * 1024:
                    return JSONResponse({"detail": "Choose a video under 200 MB."}, status_code=413)
            except ValueError:
                return JSONResponse({"detail": "Invalid upload length."}, status_code=400)
    response = await call_next(request)
    if new_session:
        response.set_cookie("stroke_session", request.state.session, httponly=True,
                            samesite="lax", secure=os.environ.get("SECURE_COOKIES") == "1")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith(("/api/", "/uploads/")):
        response.headers["Cache-Control"] = "no-store"
    return response


def read_manifest() -> list[dict]:
    path = DATA / "manifest.json"
    if not path.exists():
        return []
    content = json.loads(path.read_text())
    return content if isinstance(content, list) else content.get("clips", [])


def model_report() -> dict:
    report = MODELS / "training_report.json"
    if report.exists():
        data = json.loads(report.read_text())
        data["status"] = "ready"
        return data
    return {"status": "not_trained", "training_clips": 0, "validation": None,
            "limitations": ["Train the model on the labeled reference clips before analyzing videos."]}


@app.get("/api/health")
def health():
    return {"ok": True, "model_status": model_report()["status"]}


@app.get("/api/dataset")
def dataset():
    clips = read_manifest() if INCLUDE_LIBRARY else []
    public_clips = [{k: v for k, v in clip.items() if k not in {"source", "path", "sha256"}}
                    for clip in clips]
    return {"clips": public_clips, "model": model_report(),
            "reference_library_available": INCLUDE_LIBRARY,
            "upload_limit_mb": 200, "upload_retention_minutes": 60}


def require_model():
    if model_report()["status"] != "ready":
        raise HTTPException(503, "The reference model is still being prepared. Try again shortly.")


def reserve_job(session: str) -> str:
    clean_expired()
    with lock:
        active = [j for j in jobs.values() if j["status"] in {"queued", "processing"}]
        if len(active) >= MAX_JOBS:
            raise HTTPException(429, "The analyzer is busy. Please try again in a moment.")
        if any(j["owner"] == session for j in active):
            raise HTTPException(429, "Your current analysis is still running.")
        key = secrets.token_urlsafe(24)
        jobs[key] = {"id": key, "owner": session, "status": "queued", "progress": 0,
                     "message": "Waiting for the analyzer", "updated": time.time()}
    return key


def set_job(key: str, **updates):
    with lock:
        if key in jobs:
            jobs[key].update(updates, updated=time.time())


def browser_preview(path: Path, target: Path):
    """Convert uploaded HEVC/MOV clips for predictable playback on browsers."""
    import imageio_ffmpeg
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y",
               "-i", str(path), "-map", "0:v:0", "-an", "-vf",
               "scale=960:960:force_original_aspect_ratio=decrease:force_divisible_by=2,fps=24",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "25",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-threads", "2", str(target)]
    subprocess.run(command, check=True, capture_output=True, timeout=150)


def run_analysis(key: str, path: Path, reference: dict | None = None):
    try:
        from technique.engine import analyze
        set_job(key, status="processing", progress=2, message="Reading video")
        def progress(percent, message):
            set_job(key, progress=min(90, max(2, int(percent * .9))), message=message)
        result = analyze(path, MODELS, progress=progress)
        library = {clip["id"]: clip for clip in read_manifest()}
        result["references"] = [
            {**item, **{k: v for k, v in library.get(item["id"], {}).items()
                       if k in {"thumbnail_url", "video_url"}}}
            for item in result.get("references", [])
        ] if INCLUDE_LIBRARY else []
        if reference:
            result["video_url"] = reference["video_url"]
            result["source_name"] = reference["name"]
        else:
            set_job(key, progress=92, message="Preparing video playback")
            target = path.parent / "playback.mp4"
            try:
                browser_preview(path, target)
                result["video_url"] = f"/uploads/{key}/playback.mp4"
            except (subprocess.SubprocessError, OSError):
                result["video_url"] = f"/uploads/{key}/{path.name}"
                result.setdefault("limitations", []).append(
                    "Your browser may not support this video's codec; the analysis is still available.")
        result["retention_minutes"] = 60
        set_job(key, status="complete", progress=100, message="Analysis ready", result=result)
    except ValueError as exc:
        set_job(key, status="failed", error=str(exc), message="Video could not be analyzed")
    except Exception:
        logger.exception("Analysis failed for %s", key)
        set_job(key, status="failed", error="The video could not be analyzed. Try a clear MP4 or MOV showing one paddler's shoulders, elbows, wrists, and hips.",
                message="Analysis failed")


@app.post("/api/analyze", status_code=202)
async def analyze_upload(request: Request, file: UploadFile = File(...)):
    require_model()
    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Choose an MP4, MOV, M4V, or WebM video.")
    key = reserve_job(request.state.session)
    folder = UPLOADS / key
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"source{extension}"
    count = 0
    try:
        with path.open("wb") as dest:
            while chunk := await file.read(1024 * 1024):
                count += len(chunk)
                if count > MAX_BYTES:
                    raise HTTPException(413, "Choose a video under 200 MB.")
                dest.write(chunk)
        if count == 0:
            raise HTTPException(400, "The selected video is empty.")
    except BaseException:
        with lock:
            jobs.pop(key, None)
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        await file.close()
    executor.submit(run_analysis, key, path)
    return {"id": key}


class ReferenceRequest(BaseModel):
    clip_id: str


@app.post("/api/analyze-reference", status_code=202)
def analyze_reference(body: ReferenceRequest, request: Request):
    require_model()
    if not INCLUDE_LIBRARY:
        raise HTTPException(404, "Reference videos are available in the local edition.")
    reference = next((clip for clip in read_manifest() if clip["id"] == body.clip_id), None)
    if reference is None:
        raise HTTPException(404, "Reference clip not found.")
    source = DATA / "videos" / reference["source"]
    if not source.is_file() or source.resolve().parent != (DATA / "videos").resolve():
        raise HTTPException(404, "Reference video is not installed.")
    key = reserve_job(request.state.session)
    executor.submit(run_analysis, key, source, reference)
    return {"id": key}


def owned_job(key: str, session: str) -> dict:
    with lock:
        job = jobs.get(key)
        if not job or not secrets.compare_digest(job["owner"], session):
            raise HTTPException(404, "Analysis not found or expired. Upload the video again.")
        return dict(job)


@app.get("/api/jobs/{key}")
def get_job(key: str, request: Request):
    job = owned_job(key, request.state.session)
    return {k: v for k, v in job.items() if k not in {"owner", "updated"}}


@app.get("/uploads/{key}/{filename}")
def get_upload(key: str, filename: str, request: Request):
    owned_job(key, request.state.session)
    if filename not in {"playback.mp4", *(f"source{ext}" for ext in ALLOWED_EXTENSIONS)}:
        raise HTTPException(404)
    path = UPLOADS / key / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@app.get("/media/{kind}/{filename}")
def get_reference_media(kind: str, filename: str):
    if not INCLUDE_LIBRARY or kind not in {"thumbnails", "previews"}:
        raise HTTPException(404)
    path = DATA / kind / filename
    if path.resolve().parent != (DATA / kind).resolve() or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")), proxy_headers=True)
