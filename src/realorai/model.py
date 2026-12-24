"""The Gemini calls: a look at the whole video (with its sound) and a look at still frames, each as structured JSON."""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Literal, Protocol

from loguru import logger
from pydantic import BaseModel

from realorai import prompts
from realorai.fusion import CANNOT_TELL, Look, Rating
from realorai.media import VideoInfo
from realorai.settings import Settings

RETRY_ATTEMPTS = 3
RETRY_BASE_DELAY_S = 2.0
VIDEO_LOOK_TEMPERATURE = 0.6  # separate looks should be separate: some randomness, a different seed each
STILLS_LOOK_TEMPERATURE = 0.2
MAX_VIDEO_FRAMES = 300
MAX_VIDEO_FPS = 5.0
MIN_VIDEO_FPS = 0.5
_TRANSIENT = ("429", "resource_exhausted", "rate limit", "503", "unavailable", "deadline", "timeout", "timed out",
              "500", "internal", "connect", "overloaded")  # fmt: skip

RatingValue = Literal["signs_of_ai", "looks_natural", "cannot_tell"]
VerdictValue = Literal["ai_generated", "real", "cannot_tell"]


class VideoCheckAnswer(BaseModel):
    check: str
    rating: RatingValue
    start: str
    end: str
    observation: str


class VideoLookAnswer(BaseModel):
    personPresent: bool
    person: str
    checks: list[VideoCheckAnswer]
    verdict: VerdictValue
    aiLikelihood: int
    summary: str


class StillCheckAnswer(BaseModel):
    check: str
    rating: RatingValue
    frame: int
    observation: str


class StillsLookAnswer(BaseModel):
    personPresent: bool
    person: str
    checks: list[StillCheckAnswer]
    verdict: VerdictValue
    aiLikelihood: int
    summary: str


class ModelError(RuntimeError):
    """A call failed after its retries, or answered with something unusable. ``unavailable``: the model could not be
    reached or used at all (no key, a refused key, an outage, a rate limit)."""

    def __init__(self, message: str, *, unavailable: bool = False) -> None:
        super().__init__(message)
        self.unavailable = unavailable


class Model(Protocol):
    name: str

    async def video_look(self, video: Path, info: VideoInfo, index: int) -> Look: ...

    async def stills_look(self, stills: list[tuple[float, Path]], info: VideoInfo) -> Look: ...


def parse_time(text: str | None, duration_s: float) -> float | None:
    """``MM:SS.s``, ``H:MM:SS`` or seconds, kept inside the video; None when empty or unreadable."""
    if not text or not str(text).strip():
        return None
    parts = str(text).strip().split(":")
    try:
        seconds = 0.0
        for part in parts:
            seconds = seconds * 60 + float(part)
    except ValueError:
        return None
    return round(min(max(seconds, 0.0), max(duration_s, 0.0)), 2)


def video_fps(duration_s: float) -> float:
    """Frames a second the model samples: up to 5, at most 300 frames in all, never under 0.5."""
    return round(max(MIN_VIDEO_FPS, min(MAX_VIDEO_FPS, MAX_VIDEO_FRAMES / max(duration_s, 1.0))), 2)


def _is_transient(error: Exception) -> bool:
    text = f"{type(error).__name__} {error}".lower()
    return any(marker in text for marker in _TRANSIENT)


def _is_unavailable(error: Exception) -> bool:
    text = f"{type(error).__name__} {error}".lower()
    return _is_transient(error) or any(
        m in text for m in ("api key", "api_key", "permission", "401", "403", "unauthenticated")
    )


def look_from_video_answer(answer: VideoLookAnswer, index: int, duration_s: float) -> Look:
    ratings: dict[str, Rating] = {}
    for item in answer.checks:
        if item.check not in prompts.CHECK_BY_KEY or item.check in ratings:
            continue
        start, end = parse_time(item.start, duration_s), parse_time(item.end, duration_s)
        if item.rating == CANNOT_TELL:
            start = end = None
        elif start is not None and (end is None or end < start):
            end = start
        ratings[item.check] = Rating(item.rating, start, end, item.observation.strip())
    return Look(
        kind=prompts.VIDEO,
        index=index,
        person_present=answer.personPresent,
        person=answer.person.strip(),
        verdict=answer.verdict,
        ai_likelihood=min(100, max(0, int(answer.aiLikelihood))),
        summary=answer.summary.strip(),
        ratings=ratings,
    )


def look_from_stills_answer(answer: StillsLookAnswer, times: list[float]) -> Look:
    ratings: dict[str, Rating] = {}
    for item in answer.checks:
        check = prompts.CHECK_BY_KEY.get(item.check)
        if check is None or prompts.STILLS not in check.looks or item.check in ratings:
            continue
        at = times[item.frame - 1] if item.rating != CANNOT_TELL and 1 <= item.frame <= len(times) else None
        observation = item.observation.strip()
        if at is not None:
            observation = f"Frame {item.frame}: {observation}"
        ratings[item.check] = Rating(item.rating, at, at, observation)
    return Look(
        kind=prompts.STILLS,
        index=1,
        person_present=answer.personPresent,
        person=answer.person.strip(),
        verdict=answer.verdict,
        ai_likelihood=min(100, max(0, int(answer.aiLikelihood))),
        summary=answer.summary.strip(),
        ratings=ratings,
    )


class GeminiModel:
    """Gemini through the Gemini API (``GOOGLE_API_KEY``)."""

    def __init__(self, settings: Settings) -> None:
        from google import genai  # imported here so tests and the CLI's help need no SDK set-up

        self.name = f"google:{settings.REALORAI_MODEL}"
        self._model = settings.REALORAI_MODEL
        self._timeout = settings.REALORAI_TIMEOUT_S
        self._client = genai.Client(api_key=settings.GOOGLE_API_KEY)

    async def _call(self, what: str, contents: list, schema: type[BaseModel], temperature: float, seed: int) -> tuple:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=prompts.SYSTEM,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=temperature,
            seed=seed,
        )
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            started = time.perf_counter()
            try:
                response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(model=self._model, contents=contents, config=config),
                    timeout=self._timeout,
                )
            except Exception as error:  # the SDK raises several types; sort them by their text
                if attempt == RETRY_ATTEMPTS or not _is_transient(error):
                    raise ModelError(f"{what}: {error}", unavailable=_is_unavailable(error)) from error
                delay = RETRY_BASE_DELAY_S * 2 ** (attempt - 1)
                logger.warning(f"{what} failed ({error}); retry {attempt}/{RETRY_ATTEMPTS - 1} in {delay:.0f} s")
                await asyncio.sleep(delay)
                continue
            parsed = response.parsed
            if not isinstance(parsed, schema):
                raise ModelError(f"{what}: the answer did not match the expected format")
            meta = response.usage_metadata
            usage = {
                "model": self.name,
                "promptTokens": getattr(meta, "prompt_token_count", None) or 0,
                "outputTokens": getattr(meta, "candidates_token_count", None) or 0,
                "latencyMs": round((time.perf_counter() - started) * 1000),
                "attempts": attempt,
            }
            return parsed, usage
        raise ModelError(f"{what}: no answer")  # not reached

    async def video_look(self, video: Path, info: VideoInfo, index: int) -> Look:
        from google.genai import types

        contents = [
            types.Part(
                inline_data=types.Blob(data=video.read_bytes(), mime_type="video/mp4"),
                video_metadata=types.VideoMetadata(fps=video_fps(info.duration_s)),
            ),
            types.Part(text=prompts.video_prompt(info.duration_s, info.has_audio)),
        ]
        answer, usage = await self._call(
            f"Video look {index}", contents, VideoLookAnswer, VIDEO_LOOK_TEMPERATURE, index
        )
        look = look_from_video_answer(answer, index, info.duration_s)
        look.usage = usage
        return look

    async def stills_look(self, stills: list[tuple[float, Path]], info: VideoInfo) -> Look:
        from google.genai import types

        times = [t for t, _ in stills]
        contents: list = []
        for number, (at, path) in enumerate(stills, start=1):
            contents.append(types.Part(text=f"Frame {number} at {prompts.clock(at)}"))
            contents.append(types.Part.from_bytes(data=path.read_bytes(), mime_type="image/jpeg"))
        contents.append(types.Part(text=prompts.stills_prompt(times)))
        answer, usage = await self._call("Still frames look", contents, StillsLookAnswer, STILLS_LOOK_TEMPERATURE, 101)
        look = look_from_stills_answer(answer, times)
        look.usage = usage
        return look


def ai_readiness(settings: Settings) -> str | None:
    """None when a check can call the model, otherwise what to set."""
    if not settings.GOOGLE_API_KEY.strip():
        return (
            "GOOGLE_API_KEY is not set. Add GOOGLE_API_KEY=<your Gemini API key> to the .env file (no restart needed)."
        )
    if not re.fullmatch(r"[\w.\-]+", settings.REALORAI_MODEL):
        return "REALORAI_MODEL is not a model name."
    return None


def build_model(settings: Settings) -> Model:
    return GeminiModel(settings)
