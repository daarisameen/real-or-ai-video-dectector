from realorai.fusion import Look, Rating, fuse, fuse_check
from realorai.prompts import CHECK_BY_KEY, CHECKS
from realorai.signals import FileSignals


def video_look(index, verdict, likelihood, signs=(), natural=(), person=True):
    ratings = {}
    for key in signs:
        ratings[key] = Rating("signs_of_ai", 2.0 + index, 3.0 + index, f"{key} looks off")
    for key in natural:
        ratings[key] = Rating("looks_natural", None, None, "fine")
    return Look(
        kind="video", index=index, person_present=person, verdict=verdict, ai_likelihood=likelihood, ratings=ratings
    )


def test_file_that_declares_ai_wins_over_the_looks():
    signals = FileSignals(declared_ai=True, declared_by=['Metadata tag "encoder" names sora: "Sora"'])
    result = fuse([video_look(1, "real", 5), video_look(2, "real", 5)], signals)
    assert result["verdict"] == "ai_declared"
    assert result["reasons"][0].startswith("Metadata tag")


def test_most_looks_say_ai_with_a_high_score_is_likely_ai():
    looks = [video_look(1, "ai_generated", 80), video_look(2, "ai_generated", 70), video_look(3, "real", 40)]
    result = fuse(looks, FileSignals())
    assert result["verdict"] == "likely_ai"
    assert result["score"] == 63
    assert result["votes"] == {"looks": 3, "aiGenerated": 2, "real": 1, "cannotTell": 0}
    assert result["uncertain"] is True  # not unanimous


def test_two_agreed_checks_with_a_middling_score_is_likely_ai():
    signs = ("eyes_and_blinking", "mouth_and_lip_sync")
    looks = [
        video_look(1, "cannot_tell", 55, signs),
        video_look(2, "cannot_tell", 50, signs),
        video_look(3, "real", 45),
    ]
    result = fuse(looks, FileSignals())
    assert result["verdict"] == "likely_ai"
    agreed = [c["key"] for c in result["checks"] if c["status"] == "signs_of_ai"]
    assert agreed == list(signs)


def test_real_votes_with_a_low_score_and_no_agreed_checks_is_no_signs():
    looks = [video_look(i, "real", 10, natural=("face_consistency",)) for i in (1, 2, 3)]
    result = fuse(looks, FileSignals())
    assert result["verdict"] == "no_signs"
    assert result["label"] == "No signs of AI found"
    assert result["unanimous"] is True


def test_one_agreed_check_blocks_no_signs():
    looks = [
        video_look(1, "real", 20, ("skin_and_hair",)),
        video_look(2, "real", 20, ("skin_and_hair",)),
        video_look(3, "real", 20),
    ]
    assert fuse(looks, FileSignals())["verdict"] == "unsure"


def test_split_looks_are_unsure():
    looks = [video_look(1, "ai_generated", 70), video_look(2, "real", 30), video_look(3, "cannot_tell", 50)]
    assert fuse(looks, FileSignals())["verdict"] == "unsure"


def test_no_person_when_most_video_looks_see_none():
    looks = [
        video_look(1, "cannot_tell", 50, person=False),
        video_look(2, "cannot_tell", 50, person=False),
        video_look(3, "real", 20),
    ]
    assert fuse(looks, FileSignals())["verdict"] == "no_person"


def test_failed_looks_are_left_out_and_no_answers_is_unsure():
    failed = Look(kind="video", index=1, error="timeout")
    assert fuse([failed], FileSignals())["verdict"] == "unsure"
    looks = [failed, video_look(2, "real", 10), video_look(3, "real", 10)]
    result = fuse(looks, FileSignals())
    assert result["votes"]["looks"] == 2
    assert result["verdict"] == "no_signs"


def test_check_needs_two_agreeing_looks_and_a_majority():
    check = CHECK_BY_KEY["eyes_and_blinking"]
    one = fuse_check(check, [video_look(1, "x", 50, ("eyes_and_blinking",)), video_look(2, "x", 50)])
    assert one["status"] == "unclear"
    tie = fuse_check(
        check,
        [video_look(i, "x", 50, ("eyes_and_blinking",)) for i in (1, 2)]
        + [video_look(i, "x", 50, natural=("eyes_and_blinking",)) for i in (3, 4)],
    )
    assert tie["status"] == "unclear" and tie["uncertain"]
    agreed = fuse_check(check, [video_look(i, "x", 50, ("eyes_and_blinking",)) for i in (1, 2)])
    assert agreed["status"] == "signs_of_ai"
    assert [e["startS"] for e in agreed["evidence"]] == [3.0, 4.0]


def test_video_only_checks_ignore_the_stills_look():
    stills = Look(
        kind="stills", index=1, person_present=True, ratings={"voice_and_sound": Rating("signs_of_ai", 1, 1, "")}
    )
    result = fuse_check(CHECK_BY_KEY["voice_and_sound"], [stills])
    assert result["looks"] == 0 and result["signs"] == 0


def test_every_check_appears_in_the_result():
    result = fuse([video_look(1, "real", 10)], FileSignals())
    assert [c["key"] for c in result["checks"]] == [c.key for c in CHECKS]
