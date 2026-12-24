"""Checks on disk: ``data/checks/<id>/`` holds ``check.json`` (status), the upload, the copy the model watched,
the still frames and ``result.json``."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

MAX_UPLOAD_BYTES = 300 * 1024 * 1024
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}
_ID_RE = re.compile(r"^[0-9a-f]{16}$")

QUEUED = "queued"
PROCESSING = "processing"
COMPLETED = "completed"
QUALITY_FAILED = "quality_failed"
FAILED = "failed"
FINISHED = {COMPLETED, QUALITY_FAILED, FAILED}


class StoreError(ValueError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "checks"
        self.root.mkdir(parents=True, exist_ok=True)

    def folder(self, check_id: str) -> Path:
        if not _ID_RE.match(check_id):
            raise StoreError("No such check.", 404)
        return self.root / check_id

    def create(self, file_name: str, source: BinaryIO) -> dict[str, Any]:
        suffix = Path(file_name).suffix.lower()
        if suffix not in VIDEO_SUFFIXES:
            raise StoreError("Upload a video: MP4, MOV, WebM, MKV, M4V or AVI.", 415)
        check_id = uuid.uuid4().hex[:16]
        folder = self.root / check_id
        folder.mkdir(parents=True)
        target = folder / f"original{suffix}"
        written = 0
        with target.open("wb") as out:
            while chunk := source.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    out.close()
                    shutil.rmtree(folder, ignore_errors=True)
                    raise StoreError(f"The video is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", 413)
                out.write(chunk)
        if written == 0:
            shutil.rmtree(folder, ignore_errors=True)
            raise StoreError("The video file is empty.")
        record = {
            "id": check_id,
            "fileName": Path(file_name).name[:200],
            "sizeBytes": written,
            "original": target.name,
            "createdAt": now(),
            "updatedAt": now(),
            "status": QUEUED,
            "stage": "Queued",
            "error": None,
            "errorCode": None,
        }
        self._write(folder / "check.json", record)
        return record

    @staticmethod
    def _write(path: Path, data: dict[str, Any]) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        tmp.replace(path)

    def record(self, check_id: str) -> dict[str, Any]:
        path = self.folder(check_id) / "check.json"
        if not path.exists():
            raise StoreError("No such check.", 404)
        return json.loads(path.read_text())

    def update(self, check_id: str, **fields: Any) -> dict[str, Any]:
        record = self.record(check_id) | fields | {"updatedAt": now()}
        self._write(self.folder(check_id) / "check.json", record)
        return record

    def save_result(self, check_id: str, result: dict[str, Any]) -> None:
        self._write(self.folder(check_id) / "result.json", result)

    def result(self, check_id: str) -> dict[str, Any] | None:
        path = self.folder(check_id) / "result.json"
        return json.loads(path.read_text()) if path.exists() else None

    def get(self, check_id: str) -> dict[str, Any]:
        record = self.record(check_id)
        return record | {"result": self.result(check_id), "videoUrl": f"/media/{check_id}"}

    def summary(self, check_id: str) -> dict[str, Any]:
        record = self.record(check_id)
        result = self.result(check_id) or {}
        return record | {
            "verdict": result.get("verdict"),
            "label": result.get("label"),
            "score": result.get("score"),
            "videoUrl": f"/media/{check_id}",
        }

    def list(self) -> list[dict[str, Any]]:
        items = []
        for folder in self.root.iterdir():
            if folder.is_dir() and _ID_RE.match(folder.name) and (folder / "check.json").exists():
                try:
                    items.append(self.summary(folder.name))
                except (OSError, json.JSONDecodeError):
                    continue
        return sorted(items, key=lambda item: item["createdAt"], reverse=True)

    def delete(self, check_id: str) -> None:
        folder = self.folder(check_id)
        if not folder.exists():
            raise StoreError("No such check.", 404)
        shutil.rmtree(folder)

    def original_path(self, check_id: str) -> Path:
        return self.folder(check_id) / self.record(check_id)["original"]

    def video_path(self, check_id: str) -> Path:
        """What the page plays: the copy the model watched when there is one (browsers play it), else the upload."""
        proxy = self.folder(check_id) / "proxy.mp4"
        return proxy if proxy.exists() else self.original_path(check_id)

    def mark_interrupted(self) -> int:
        """Checks left unfinished by a stopped process: mark them failed so they can be retried."""
        count = 0
        for item in self.list():
            if item["status"] not in FINISHED:
                message = "The service stopped during this check. Press Check again."
                self.update(item["id"], status=FAILED, stage="Stopped", error=message, errorCode="interrupted")
                count += 1
        return count
