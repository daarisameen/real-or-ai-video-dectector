import pytest

from realorai.model import (
    StillCheckAnswer,
    StillsLookAnswer,
    VideoCheckAnswer,
    VideoLookAnswer,
    ai_readiness,
    look_from_stills_answer,
    look_from_video_answer,
    parse_time,
    video_fps,
)
from realorai.settings import Settings


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0:05", 5.0),
        ("1:02.5", 62.5),
        ("0:01:10", 70.0),
        ("12", 12.0),
        ("", None),
        ("soon", None),
        ("9:00", 100.0),
        ("-3", 0.0),
    ],
)
def test_parse_time(text, expected):
    assert parse_time(text, 100.0) == expected


def test_video_fps_caps_frames_and_rate():
    assert video_fps(10) == 5.0
    assert video_fps(120) == 2.5
    assert video_fps(300) == 1.0
    assert video_fps(3000) == 0.5


def test_video_answer_drops_unknown_and_duplicate_checks_and_clears_times_for_cannot_tell():
    answer = VideoLookAnswer(
        personPresent=True,
        person="a woman talking",
        checks=[
            VideoCheckAnswer(
                check="eyes_and_blinking", rating="signs_of_ai", start="0:04", end="0:02", observation=" no blinks "
            ),
            VideoCheckAnswer(check="eyes_and_blinking", rating="looks_natural", start="", end="", observation="dup"),
            VideoCheckAnswer(check="made_up", rating="signs_of_ai", start="0:01", end="0:02", observation=""),
            VideoCheckAnswer(
                check="voice_and_sound", rating="cannot_tell", start="0:01", end="0:03", observation="quiet"
            ),
        ],
        verdict="ai_generated",
        aiLikelihood=140,
        summary="Looks generated.",
    )
    look = look_from_video_answer(answer, 2, 20.0)
    assert set(look.ratings) == {"eyes_and_blinking", "voice_and_sound"}
    eyes = look.ratings["eyes_and_blinking"]
    assert (eyes.start_s, eyes.end_s, eyes.observation) == (4.0, 4.0, "no blinks")
    assert look.ratings["voice_and_sound"].start_s is None
    assert look.ai_likelihood == 100 and look.index == 2


def test_stills_answer_maps_frames_to_times_and_skips_video_only_checks():
    answer = StillsLookAnswer(
        personPresent=True,
        person="a man",
        checks=[
            StillCheckAnswer(check="hands_and_body", rating="signs_of_ai", frame=2, observation="six fingers"),
            StillCheckAnswer(check="voice_and_sound", rating="signs_of_ai", frame=1, observation="n/a"),
            StillCheckAnswer(check="skin_and_hair", rating="signs_of_ai", frame=9, observation="waxy"),
        ],
        verdict="ai_generated",
        aiLikelihood=70,
        summary="",
    )
    look = look_from_stills_answer(answer, [1.0, 2.5, 4.0])
    assert look.ratings["hands_and_body"].start_s == 2.5
    assert look.ratings["hands_and_body"].observation == "Frame 2: six fingers"
    assert "voice_and_sound" not in look.ratings
    assert look.ratings["skin_and_hair"].start_s is None  # no such frame


def test_readiness_names_what_to_set():
    assert "GOOGLE_API_KEY" in ai_readiness(Settings(GOOGLE_API_KEY=""))
    assert ai_readiness(Settings(GOOGLE_API_KEY="k")) is None
    assert ai_readiness(Settings(GOOGLE_API_KEY="k", REALORAI_MODEL="bad model; rm")) is not None
