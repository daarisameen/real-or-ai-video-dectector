"""ffprobe and ffmpeg: read a video's facts, make the copy the model watches, and take still frames."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROXY_MAX_WIDTH = 960
PROXY_MAX_BYTES = 18 * 1024 * 1024  # inline request limit is about 20 MB
PROXY_MAX_VIDEO_KBPS = 2500
PROXY_AUDIO_KBPS = 64
STILL_MAX_WIDTH = 1280
TOOL_TIMEOUT_S = 300


class MediaError(RuntimeError):
    """The video could not be read or converted."""


def tools_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _run(args: list[str], timeout: float = TOOL_TIMEOUT_S) -> subprocess.CompletedProcess[bytes]:
    try:
        done = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as error:
        raise MediaError(f"{args[0]} is not installed") from error
    except subprocess.TimeoutExpired as error:
        raise MediaError(f"{args[0]} took longer than {timeout:.0f} s") from error
    if done.returncode != 0:
        tail = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["unknown error"]
        raise MediaError(tail[0][:300])
    return done


@dataclass
class VideoInfo:
    duration_s: float
    width: int
    height: int
    fps: float
    has_audio: bool
    video_codec: str = ""
    audio_codec: str = ""
    container: str = ""
    size_bytes: int = 0
    tags: dict[str, str] = field(default_factory=dict)  # container and stream tags, lower-case keys

    def to_dict(self) -> dict:
        return asdict(self)


def _rate(text: str | None) -> float:
    if not text or text in {"0/0", "0"}:
        return 0.0
    if "/" in text:
        num, den = text.split("/", 1)
        return float(num) / float(den) if float(den) else 0.0
    return float(text)


def probe(path: Path) -> VideoInfo:
    out = _run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=60
    )
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError as error:
        raise MediaError("ffprobe gave no readable answer") from error
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError("the file has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    duration = float(fmt.get("duration") or video.get("duration") or 0.0)
    tags: dict[str, str] = {}
    for source in (fmt, video, audio or {}):
        for key, value in (source.get("tags") or {}).items():
            tags.setdefault(str(key).lower(), str(value))
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    rotation = str(tags.get("rotate", "0"))
    if rotation in {"90", "-90", "270"}:
        width, height = height, width
    return VideoInfo(
        duration_s=duration,
        width=width,
        height=height,
        fps=round(_rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate")), 3),
        has_audio=audio is not None,
        video_codec=str(video.get("codec_name", "")),
        audio_codec=str((audio or {}).get("codec_name", "")),
        container=str(fmt.get("format_name", "")),
        size_bytes=int(fmt.get("size") or path.stat().st_size),
        tags=tags,
    )


def make_proxy(source: Path, target: Path, info: VideoInfo) -> Path:
    """The copy the model watches: H.264/AAC MP4, at most 960 px wide, small enough to send in one request, with
    the metadata tags left out."""
    audio_kbps = PROXY_AUDIO_KBPS if info.has_audio else 0
    budget_kbps = int(PROXY_MAX_BYTES * 8 / 1024 / max(info.duration_s, 1.0)) - audio_kbps - 32
    video_kbps = max(200, min(PROXY_MAX_VIDEO_KBPS, budget_kbps))
    args = ["ffmpeg", "-y", "-v", "error", "-i", str(source), "-map", "0:v:0"]
    if info.has_audio:
        args += ["-map", "0:a:0"]
    args += [
        "-vf", f"scale='min({PROXY_MAX_WIDTH},iw)':-2",
        "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{video_kbps}k",
        "-maxrate", f"{video_kbps}k", "-bufsize", f"{video_kbps * 2}k", "-pix_fmt", "yuv420p",
    ]  # fmt: skip
    args += ["-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ac", "1"] if info.has_audio else ["-an"]
    args += ["-map_metadata", "-1", "-map_chapters", "-1"]  # the model judges the pictures and sound, not the tags
    args += ["-movflags", "+faststart", str(target)]
    _run(args)
    return target


def still_times(duration_s: float, count: int) -> list[float]:
    """Evenly spread moments, keeping off the first and last 5% (fades and title cards)."""
    if duration_s <= 0 or count <= 0:
        return []
    start, end = duration_s * 0.05, duration_s * 0.95
    if count == 1:
        return [round((start + end) / 2, 2)]
    step = (end - start) / (count - 1)
    return [round(start + i * step, 2) for i in range(count)]


def extract_still(source: Path, target: Path, time_s: float) -> Path:
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{time_s:.2f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            f"scale='min({STILL_MAX_WIDTH},iw)':-2",
            "-q:v",
            "3",
            str(target),
        ],
        timeout=60,
    )
    if not target.exists() or target.stat().st_size == 0:
        raise MediaError(f"no frame at {time_s:.1f} s")
    return target


def read_head_and_tail(path: Path, chunk: int = 4 * 1024 * 1024) -> bytes:
    """The first and last few MB of a file, where metadata boxes and Content Credentials usually sit."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(chunk)
        if size <= chunk:
            return head
        handle.seek(max(chunk, size - chunk))
        return head + handle.read(chunk)
