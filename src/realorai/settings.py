"""Settings, read from the process environment and then from the repository's ``.env`` file.

Environment variables win over ``<repo>/.env``. The file is read again whenever it changes, so a key added there works
without a restart.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    GOOGLE_API_KEY: str = Field(default="", description="Gemini API key")
    REALORAI_MODEL: str = Field(default="gemini-3.5-flash", description="Gemini model for every look")
    REALORAI_VIDEO_LOOKS: int = Field(default=3, ge=1, le=5, description="Separate looks at the whole video")
    REALORAI_DATA_DIR: str = Field(default="data", description="Checks and videos; relative to the repository")
    REALORAI_TIMEOUT_S: float = Field(default=180.0, gt=0, description="Time limit for one model call")

    @property
    def data_dir(self) -> Path:
        path = Path(self.REALORAI_DATA_DIR)
        return path if path.is_absolute() else REPO_DIR / path


_CACHE: dict[str, tuple[float | None, Settings]] = {}


def _env_file_stamp() -> float | None:
    try:
        return (REPO_DIR / ".env").stat().st_mtime
    except OSError:
        return None


def get_settings() -> Settings:
    """The settings, read again whenever ``<repo>/.env`` changes."""
    stamp = _env_file_stamp()
    cached = _CACHE.get("settings")
    if cached is None or cached[0] != stamp:
        cached = (stamp, Settings())
        _CACHE["settings"] = cached
    return cached[1]


def clear_settings_cache() -> None:
    _CACHE.clear()
