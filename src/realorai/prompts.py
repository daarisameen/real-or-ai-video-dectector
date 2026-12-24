"""The checks the model is asked about, and the prompts, versioned: every result records the versions it used."""

from __future__ import annotations

from dataclasses import dataclass

VIDEO_LOOK_VERSION = "video-look/v1"
STILLS_LOOK_VERSION = "stills-look/v1"

VIDEO = "video"
STILLS = "stills"


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    look_for: str
    looks: frozenset[str]


CHECKS: list[Check] = [
    Check(
        "face_consistency",
        "Face stays the same",
        "The face keeps the same shape, features and identity from frame to frame: no morphing, melting, "
        "warping or flicker at its edges, especially when the head turns or something passes in front of it.",
        frozenset({VIDEO}),
    ),
    Check(
        "eyes_and_blinking",
        "Eyes and blinking",
        "Natural blinking at a normal rate, both eyes moving together, matching reflections (catchlights) in both "
        "eyes, pupils that are round and the same size, a gaze that makes sense.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "mouth_and_lip_sync",
        "Mouth and lip sync",
        "Lip movements match the words heard, in time; teeth and tongue look solid, the right number and shape, "
        "and keep their shape while the person talks.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "skin_and_hair",
        "Skin and hair",
        "Skin has pores, fine lines and natural unevenness rather than a waxy, plastic or airbrushed smoothness; "
        "hair has separate strands, and its edges against the background are clean, not smeared or merging.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "hands_and_body",
        "Hands and body",
        "Five fingers of the right shape on each visible hand; hands, arms, jewellery and clothing keep their shape; "
        "body proportions are plausible.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "motion_and_physics",
        "Motion and physics",
        "People and things move with weight and momentum: no gliding or sliding feet, no objects passing through each "
        "other, nothing appearing, vanishing or changing into something else.",
        frozenset({VIDEO}),
    ),
    Check(
        "background_and_objects",
        "Background and objects",
        "The background stays stable and solid; objects keep their shape and count; any text, signs or logos are "
        "readable, real words rather than gibberish.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "lighting_and_shadows",
        "Lighting and shadows",
        "Light on the person matches the scene; shadows and reflections fall the same way and stay consistent.",
        frozenset({VIDEO, STILLS}),
    ),
    Check(
        "voice_and_sound",
        "Voice and sound",
        "The voice sounds recorded in that place: natural breathing and pauses, room sound that fits the scene, "
        "no robotic, metallic or unnaturally clean speech, no sound that ignores what is seen.",
        frozenset({VIDEO}),
    ),
]
CHECK_BY_KEY = {check.key: check for check in CHECKS}

SYSTEM = (
    "You are a careful media forensics analyst. You look for visual and audio signs that a video of a person was "
    "generated or altered by AI: text-to-video models, AI avatars and talking heads, or face swaps. You report only "
    "what you can actually see or hear, with the time it happens. When the video does not show enough, you say "
    "cannot_tell. Low quality, compression, motion blur, beauty filters and ordinary editing are common in real videos "
    "and are not by themselves signs of AI."
)

RATINGS = (
    "signs_of_ai (you saw or heard a specific artefact), looks_natural (you checked it and it looks natural), "
    "or cannot_tell (it is not shown, or not clearly enough)"
)


def clock(seconds: float) -> str:
    minutes, rest = divmod(max(0.0, seconds), 60)
    return f"{int(minutes):02d}:{rest:04.1f}"


def _check_lines(kind: str) -> str:
    return "\n".join(f"- {c.key}: {c.title}. {c.look_for}" for c in CHECKS if kind in c.looks)


def video_prompt(duration_s: float, has_audio: bool) -> str:
    sound = (
        "Watch the whole video and listen to its sound."
        if has_audio
        else "Watch the whole video. It has no sound: judge the mouth by sight alone, and rate voice_and_sound cannot_tell."
    )
    return (
        f"{sound} It is {clock(duration_s)} long (MM:SS.s).\n"
        "First say whether a person (a face or a body) appears at all: personPresent, and person, a few words on who "
        "is seen (for example 'a man talking to the camera').\n"
        f"Then answer every check below, using its key as check. rating is {RATINGS}. start and end are the "
        "times (MM:SS.s) of the clearest moment behind your rating; leave both empty for cannot_tell. observation is "
        "one or two sentences on exactly what you saw or heard there.\n"
        f"{_check_lines(VIDEO)}\n"
        "Finally give verdict: ai_generated, real or cannot_tell, for the person in the video; aiLikelihood: how "
        "likely, from 0 to 100, that the person was generated or altered by AI; and summary: two sentences on why."
    )


def stills_prompt(times: list[float]) -> str:
    frames = ", ".join(f"Frame {i} at {clock(t)}" for i, t in enumerate(times, start=1))
    return (
        f"These are {len(times)} still frames from one video, at full resolution, in order: {frames}. Look closely at "
        "the fine detail a moving video hides.\n"
        "First say whether a person appears in any frame: personPresent, and person, a few words on who is seen.\n"
        f"Then answer every check below, using its key as check. rating is {RATINGS}. frame is the number of the "
        "clearest frame behind your rating (0 for cannot_tell). observation is one or two sentences on exactly what you "
        "saw there.\n"
        f"{_check_lines(STILLS)}\n"
        "Finally give verdict: ai_generated, real or cannot_tell, for the person in these frames; aiLikelihood from 0 "
        "to 100; and summary: two sentences on why."
    )
