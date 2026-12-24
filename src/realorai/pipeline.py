"""One check, from the upload to ``result.json``.

Stages, each reported through ``progress``:

1. Waiting for a free worker: one check runs at a time.
2. Reading the video: ffprobe facts, the file's own signals (metadata, Content Credentials) and the quality gate.
3. Preparing the copy the AI watches: H.264/AAC MP4, at most 960 px wide, small enough for one request.
4. Taking still frames: 6 frames at full resolution (up to 1280 px), spread over the video.
5. Looking at the video: the model's looks, side by side: N looks at the whole video with its sound (3 by default),
   and one at the still frames.
6. Scoring: the rules in ``fusion.py``.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from loguru import logger

from realorai import media, prompts
from realorai.fusion import Look, fuse
from realorai.model import Model, ModelError, video_fps
from realorai.settings import Settings
from realorai.signals import read_signals
from realorai.store import COMPLETED, FAILED, PROCESSING, QUALITY_FAILED, Store

PIPELINE_VERSION = "real-or-ai/1.0"
RESULT_SCHEMA_VERSION = 1
STILL_COUNT = 6
MIN_DURATION_S = 1.0
MAX_DURATION_S = 300.0
MIN_SHORT_SIDE_PX = 240
WAITING = "Waiting for a free worker"

Progress = Callable[[str], Awaitable[None]]
_slots: dict[int, asyncio.Semaphore] = {}


def _slot() -> asyncio.Semaphore:
    loop_id = id(asyncio.get_running_loop())
    return _slots.setdefault(loop_id, asyncio.Semaphore(1))


class QualityFailed(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def quality_problems(info: media.VideoInfo) -> list[str]:
    problems = []
    if info.duration_s < MIN_DURATION_S:
        problems.append(f"The video is {info.duration_s:.1f} s long; it needs at least {MIN_DURATION_S:.0f} s.")
    if info.duration_s > MAX_DURATION_S:
        problems.append(
            f"The video is {info.duration_s / 60:.1f} minutes long; trim it to at most {MAX_DURATION_S / 60:.0f} minutes."
        )
    if min(info.width, info.height) < MIN_SHORT_SIDE_PX:
        problems.append(
            f"The video is {info.width}x{info.height}; it needs at least {MIN_SHORT_SIDE_PX} px on the short side."
        )
    return problems


def _save_quality_failed(store: Store, check_id: str, result: dict[str, Any], problems: list[str]) -> None:
    store.save_result(check_id, result | {"outcome": "quality_failed", "problems": problems})
    raise QualityFailed(problems)


async def process_check(store: Store, check_id: str, settings: Settings, model: Model) -> dict[str, Any]:
    """Run a check and keep its status in ``check.json``: completed, quality_failed or failed (with the reason)."""

    async def progress(stage: str) -> None:
        store.update(check_id, stage=stage)

    store.update(check_id, status=PROCESSING, stage="Starting", error=None, errorCode=None)
    try:
        result = await run_check(store, check_id, model, settings, progress)
    except QualityFailed as error:
        return store.update(
            check_id, status=QUALITY_FAILED, stage="Recording not usable", error=str(error), errorCode="quality_failed"
        )
    except ModelError as error:
        code = "model_unavailable" if error.unavailable else "model_failed"
        return store.update(check_id, status=FAILED, stage="Failed", error=str(error)[:500], errorCode=code)
    except media.MediaError as error:
        return store.update(
            check_id,
            status=FAILED,
            stage="Failed",
            error=f"The video could not be converted ({error}).",
            errorCode="media_failed",
        )
    except Exception as error:
        logger.exception(f"Check {check_id} failed")
        return store.update(
            check_id,
            status=FAILED,
            stage="Failed",
            error=f"{type(error).__name__}: {error}"[:500],
            errorCode="internal",
        )
    return store.update(check_id, status=COMPLETED, stage="Completed") | {"result": result}


async def run_check(
    store: Store, check_id: str, model: Model, settings: Settings, progress: Progress
) -> dict[str, Any]:
    """Run the pipeline and save ``result.json``; raises ``ModelError`` when no look could be made."""
    started = time.perf_counter()
    folder = store.folder(check_id)
    result: dict[str, Any] = {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "pipelineVersion": PIPELINE_VERSION,
        "model": model.name,
        "prompts": {"videoLook": prompts.VIDEO_LOOK_VERSION, "stillsLook": prompts.STILLS_LOOK_VERSION},
        "settings": {"videoLooks": settings.REALORAI_VIDEO_LOOKS, "stills": STILL_COUNT},
    }
    warnings: list[str] = []
    await progress(WAITING)
    async with _slot():
        await progress("Reading the video")
        original = store.original_path(check_id)
        try:
            info = await asyncio.to_thread(media.probe, original)
        except media.MediaError as error:
            _save_quality_failed(store, check_id, result, [f"The file could not be read as a video ({error})."])
        signals = await asyncio.to_thread(read_signals, original, info)
        result["video"] = info.to_dict() | {"tags": dict(list(info.tags.items())[:30])}
        result["signals"] = signals.to_dict()
        problems = quality_problems(info)
        if problems:
            _save_quality_failed(store, check_id, result, problems)

        await progress("Preparing the copy the AI watches")
        proxy = await asyncio.to_thread(media.make_proxy, original, folder / "proxy.mp4", info)
        result["proxy"] = {"file": proxy.name, "sizeBytes": proxy.stat().st_size, "fps": video_fps(info.duration_s)}

        await progress("Taking still frames")
        (folder / "frames").mkdir(exist_ok=True)
        stills: list[tuple[float, Any]] = []
        for number, at in enumerate(media.still_times(info.duration_s, STILL_COUNT), start=1):
            try:
                path = await asyncio.to_thread(
                    media.extract_still, original, folder / "frames" / f"still-{number}.jpg", at
                )
                stills.append((at, path))
            except media.MediaError as error:
                warnings.append(f"Still frame {number} could not be taken ({error}).")
        result["stills"] = [
            {"number": i, "timeS": at, "url": f"/media/{check_id}/still/{i}"} for i, (at, _) in enumerate(stills, 1)
        ]

        looks_total = settings.REALORAI_VIDEO_LOOKS + (1 if stills else 0)
        done = 0
        await progress(f"Looking at the video: 0 of {looks_total} looks done")

        async def counted(coro: Awaitable[Look]) -> Look:
            nonlocal done
            look = await coro
            done += 1
            await progress(f"Looking at the video: {done} of {looks_total} looks done")
            return look

        calls: list[tuple[str, int, Awaitable[Look]]] = [
            (prompts.VIDEO, i, counted(model.video_look(proxy, info, i)))
            for i in range(1, settings.REALORAI_VIDEO_LOOKS + 1)
        ]
        if stills:
            calls.append((prompts.STILLS, 1, counted(model.stills_look(stills, info))))
        outcomes = await asyncio.gather(*(call for _, _, call in calls), return_exceptions=True)
        looks: list[Look] = []
        errors: list[ModelError] = []
        for (kind, index, _), outcome in zip(calls, outcomes, strict=True):
            if isinstance(outcome, ModelError):
                logger.warning(f"Check {check_id}: {outcome}")
                errors.append(outcome)
                looks.append(Look(kind=kind, index=index, error=str(outcome)))
            elif isinstance(outcome, BaseException):
                raise outcome
            else:
                looks.append(outcome)
        if errors:
            warnings.append(f"{len(errors)} of {len(calls)} looks failed; the verdict uses the others.")
        if len(errors) == len(calls):
            raise ModelError(str(errors[0]), unavailable=any(e.unavailable for e in errors))

        await progress("Scoring")
        result["outcome"] = "checked"
        result |= fuse(looks, signals)
        result["looks"] = [look.to_dict() for look in looks]
        result["usage"] = [look.usage for look in looks if look.usage]
        result["warnings"] = warnings
        result["timings"] = {"totalMs": round((time.perf_counter() - started) * 1000)}
        store.save_result(check_id, result)
        return result
