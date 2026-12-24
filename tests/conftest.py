import subprocess
from pathlib import Path

import pytest

from realorai.settings import clear_settings_cache


@pytest.fixture(autouse=True)
def test_env(monkeypatch, tmp_path):
    """Every test gets its own data folder and a dummy key; nothing reads or writes the real .env or data/."""
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    monkeypatch.setenv("REALORAI_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("REALORAI_VIDEO_LOOKS", "3")
    clear_settings_cache()
    yield
    clear_settings_cache()


def make_video(
    path: Path, seconds: float = 4, size: str = "640x360", audio: bool = True, metadata: dict | None = None
) -> Path:
    args = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        args += ["-c:a", "aac", "-shortest"]
    for key, value in (metadata or {}).items():
        args += ["-metadata", f"{key}={value}"]
    subprocess.run([*args, str(path)], check=True)
    return path


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("videos") / "clip.mp4")
