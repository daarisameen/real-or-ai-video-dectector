"""The HTTP service: the API, the videos and still frames, and the web page. No login: keep it on 127.0.0.1."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from realorai import media
from realorai.model import Model, ai_readiness, build_model
from realorai.pipeline import process_check
from realorai.settings import Settings, get_settings
from realorai.store import FINISHED, PROCESSING, QUEUED, Store, StoreError

WEB_DIR = Path(__file__).parent / "web"


def readiness(settings: Settings) -> dict[str, Any]:
    reason = ai_readiness(settings)
    if reason is None and not media.tools_available():
        reason = "ffmpeg and ffprobe are not installed: install ffmpeg (for example `brew install ffmpeg`)."
    return {"ready": reason is None, "reason": reason, "model": f"google:{settings.REALORAI_MODEL}"}


def create_app(model_factory: Callable[[Settings], Model] = build_model, data_dir: Path | None = None) -> FastAPI:
    store = Store(data_dir or get_settings().data_dir)
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.mark_interrupted()
        yield
        for task in tasks:
            task.cancel()

    app = FastAPI(title="Real or AI", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def revalidate_page(request, call_next):
        """The page and its scripts are small: have the browser revalidate them, so an update shows at once."""
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def start(check_id: str) -> None:
        settings = get_settings()
        task = asyncio.create_task(process_check(store, check_id, settings, model_factory(settings)))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def require_ready() -> None:
        state = readiness(get_settings())
        if not state["ready"]:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, state["reason"])

    def http(error: StoreError) -> HTTPException:
        return HTTPException(error.status, str(error))

    @app.get("/health", summary="Whether a video can be checked, and what to set if not")
    def health() -> dict[str, Any]:
        return {"status": "ok", "ai": readiness(get_settings())}

    @app.get("/api/checks", summary="Checks, newest first")
    def list_checks() -> list[dict[str, Any]]:
        return store.list()

    @app.post("/api/checks", status_code=status.HTTP_202_ACCEPTED, summary="Check a video")
    async def create_check(
        video: Annotated[UploadFile, File(description="MP4, MOV, WebM, MKV, M4V or AVI, at most 300 MB")],
    ):
        require_ready()
        try:
            record = await asyncio.to_thread(store.create, video.filename or "video.mp4", video.file)
        except StoreError as error:
            raise http(error) from error
        start(record["id"])
        return record

    @app.get("/api/checks/{check_id}", summary="One check, with its result once completed")
    def get_check(check_id: str) -> dict[str, Any]:
        try:
            return store.get(check_id)
        except StoreError as error:
            raise http(error) from error

    @app.post(
        "/api/checks/{check_id}/retry", status_code=status.HTTP_202_ACCEPTED, summary="Check the same video again"
    )
    async def retry_check(check_id: str) -> dict[str, Any]:
        require_ready()
        try:
            record = store.record(check_id)
            if record["status"] not in FINISHED:
                raise HTTPException(status.HTTP_409_CONFLICT, "This check is still running.")
            (store.folder(check_id) / "result.json").unlink(missing_ok=True)
            record = store.update(check_id, status=QUEUED, stage="Queued", error=None, errorCode=None)
        except StoreError as error:
            raise http(error) from error
        start(check_id)
        return record

    @app.delete(
        "/api/checks/{check_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a check and its files"
    )
    def delete_check(check_id: str) -> None:
        try:
            if store.record(check_id)["status"] in {QUEUED, PROCESSING}:
                raise HTTPException(status.HTTP_409_CONFLICT, "Wait for the check to finish, then delete it.")
            store.delete(check_id)
        except StoreError as error:
            raise http(error) from error

    @app.get("/media/{check_id}", summary="The video (supports range requests)")
    def video(check_id: str) -> FileResponse:
        try:
            path = store.video_path(check_id)
        except StoreError as error:
            raise http(error) from error
        if not path.exists():
            raise HTTPException(404, "No video.")
        return FileResponse(path)

    @app.get("/media/{check_id}/still/{number}", summary="A still frame the model looked at")
    def still(check_id: str, number: int) -> FileResponse:
        try:
            path = store.folder(check_id) / "frames" / f"still-{number}.jpg"
        except StoreError as error:
            raise http(error) from error
        if not path.exists():
            raise HTTPException(404, "No such frame.")
        return FileResponse(path, media_type="image/jpeg")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    return app
