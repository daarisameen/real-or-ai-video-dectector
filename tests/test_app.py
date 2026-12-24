import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from realorai.app import create_app
from realorai.fusion import Look, Rating
from realorai.model import ModelError
from tests.conftest import make_video


class FakeModel:
    """Answers like Gemini would for a generated clip: two checks with signs of AI in every look."""

    name = "fake"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = []

    async def video_look(self, video, info, index):
        self.calls.append(("video", index, video.name))
        await asyncio.sleep(0)
        if self.fail:
            raise ModelError("API key not valid", unavailable=True)
        ratings = {
            "eyes_and_blinking": Rating("signs_of_ai", 1.0, 2.0, "no blinking for the whole clip"),
            "mouth_and_lip_sync": Rating("signs_of_ai", 0.5, 1.5, "teeth merge into one band"),
            "lighting_and_shadows": Rating("looks_natural", None, None, "consistent"),
        }
        return Look(
            "video",
            index,
            True,
            "a presenter",
            "ai_generated",
            80,
            "Looks generated.",
            ratings,
            usage={"promptTokens": 1000},
        )

    async def stills_look(self, stills, info):
        self.calls.append(("stills", len(stills), None))
        if self.fail:
            raise ModelError("API key not valid", unavailable=True)
        return Look("stills", 1, True, "a presenter", "cannot_tell", 50, "Hard to say.", {})


def wait_done(client, check_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/checks/{check_id}").json()
        if body["status"] in {"completed", "quality_failed", "failed"}:
            return body
        time.sleep(0.1)
    raise AssertionError("check did not finish")


@pytest.fixture
def make_client(tmp_path):
    def build(model):
        return TestClient(create_app(model_factory=lambda _: model, data_dir=tmp_path / "data"))

    return build


def test_health_and_page(make_client):
    with make_client(FakeModel()) as client:
        assert client.get("/health").json()["ai"]["ready"] is True
        assert "Real or AI" in client.get("/").text
        script = client.get("/static/app.js")
        assert script.status_code == 200 and script.headers["cache-control"] == "no-cache"


def test_upload_to_verdict(make_client, sample_video):
    model = FakeModel()
    with make_client(model) as client:
        with sample_video.open("rb") as f:
            created = client.post("/api/checks", files={"video": ("clip.mp4", f, "video/mp4")})
        assert created.status_code == 202
        check = wait_done(client, created.json()["id"])
        assert check["status"] == "completed", check
        r = check["result"]
        assert r["verdict"] == "likely_ai" and r["score"] == 72
        assert len(r["stills"]) == 6 and len(r["looks"]) == 4
        assert sorted(c[0] for c in model.calls) == ["stills", "video", "video", "video"]
        assert all(c[2] == "proxy.mp4" for c in model.calls if c[0] == "video")
        eyes = next(c for c in r["checks"] if c["key"] == "eyes_and_blinking")
        assert eyes["status"] == "signs_of_ai" and eyes["signs"] == 3 and eyes["looks"] == 4
        assert client.get(r["stills"][0]["url"]).headers["content-type"] == "image/jpeg"
        video = client.get(check["videoUrl"], headers={"Range": "bytes=0-99"})
        assert video.status_code == 206
        listed = client.get("/api/checks").json()
        assert listed[0]["label"] == "Likely AI-generated"
        assert client.post(f"/api/checks/{check['id']}/retry").status_code == 202
        assert wait_done(client, check["id"])["status"] == "completed"
        assert client.delete(f"/api/checks/{check['id']}").status_code == 204
        assert client.get(f"/api/checks/{check['id']}").status_code == 404


def test_model_failure_is_reported(make_client, sample_video):
    with make_client(FakeModel(fail=True)) as client:
        created = client.post("/api/checks", files={"video": ("clip.mp4", sample_video.read_bytes(), "video/mp4")})
        check = wait_done(client, created.json()["id"])
        assert check["status"] == "failed" and check["errorCode"] == "model_unavailable"


def test_too_small_video_fails_the_quality_gate(make_client, tmp_path):
    small = make_video(tmp_path / "tiny.mp4", seconds=2, size="160x120", audio=False)
    with make_client(FakeModel()) as client:
        created = client.post("/api/checks", files={"video": ("tiny.mp4", small.read_bytes(), "video/mp4")})
        check = wait_done(client, created.json()["id"])
        assert check["status"] == "quality_failed"
        assert "240 px" in check["result"]["problems"][0]


def test_rejects_non_video_and_missing_key(make_client, monkeypatch):
    with make_client(FakeModel()) as client:
        assert client.post("/api/checks", files={"video": ("notes.txt", b"hi", "text/plain")}).status_code == 415
        assert client.get("/api/checks/zzz").status_code == 404
        monkeypatch.setenv("GOOGLE_API_KEY", "")
        from realorai.settings import clear_settings_cache

        clear_settings_cache()
        assert client.get("/health").json()["ai"]["ready"] is False
        assert client.post("/api/checks", files={"video": ("a.mp4", b"x", "video/mp4")}).status_code == 503
