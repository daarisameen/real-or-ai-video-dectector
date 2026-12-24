"""Scoring rules in code: from the file's own signals and the model's looks to one verdict.

The model only describes what it sees and hears, look by look. These rules turn those descriptions into the verdict,
so the same looks always give the same verdict:

1. The file declares itself AI-made (a generator's name in its metadata, or Content Credentials that say so):
   **AI-generated: the file says so**.
2. Most looks at the video see no person: **No person found**.
3. More than half the looks say AI-generated and the average AI likelihood is at least 60, or at least two checks agree
   on signs of AI and the average is at least 50: **Likely AI-generated**.
4. More than half the looks say real, the average is at most 40 and no check agrees on signs of AI:
   **No signs of AI found** (never "real": the absence of signs proves nothing).
5. Anything else: **Unsure: check it yourself**.

A check agrees on signs of AI when at least two looks rate it so and more looks say so than say it looks natural.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean

from realorai.prompts import CHECKS, Check
from realorai.signals import FileSignals

SIGNS = "signs_of_ai"
NATURAL = "looks_natural"
CANNOT_TELL = "cannot_tell"
AI_GENERATED = "ai_generated"
REAL = "real"

VERDICT_DECLARED = "ai_declared"
VERDICT_LIKELY_AI = "likely_ai"
VERDICT_UNSURE = "unsure"
VERDICT_NO_SIGNS = "no_signs"
VERDICT_NO_PERSON = "no_person"
LABELS = {
    VERDICT_DECLARED: "AI-generated: the file says so",
    VERDICT_LIKELY_AI: "Likely AI-generated",
    VERDICT_UNSURE: "Unsure: check it yourself",
    VERDICT_NO_SIGNS: "No signs of AI found",
    VERDICT_NO_PERSON: "No person found",
}
LIKELY_AI_MIN_SCORE = 60
SIGNS_MIN_SCORE = 50
NO_SIGNS_MAX_SCORE = 40
MIN_AGREEING_LOOKS = 2
CHECK_STATUS = {SIGNS: "Signs of AI", NATURAL: "Looks natural", "unclear": "Unclear"}


@dataclass
class Rating:
    rating: str = CANNOT_TELL
    start_s: float | None = None
    end_s: float | None = None
    observation: str = ""

    def to_dict(self) -> dict:
        return {"rating": self.rating, "startS": self.start_s, "endS": self.end_s, "observation": self.observation}


@dataclass
class Look:
    """One look by the model: at the whole video (``video``) or at the still frames (``stills``)."""

    kind: str
    index: int
    person_present: bool = False
    person: str = ""
    verdict: str = CANNOT_TELL
    ai_likelihood: int = 50
    summary: str = ""
    ratings: dict[str, Rating] = field(default_factory=dict)
    error: str | None = None
    usage: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"Video look {self.index}" if self.kind == "video" else "Still frames"

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "index": self.index,
            "name": self.name,
            "personPresent": self.person_present,
            "person": self.person,
            "verdict": self.verdict,
            "aiLikelihood": self.ai_likelihood,
            "summary": self.summary,
            "ratings": {key: rating.to_dict() for key, rating in self.ratings.items()},
            "error": self.error,
            "usage": self.usage,
        }


def fuse_check(check: Check, looks: list[Look]) -> dict:
    """One check across the looks that cover it."""
    covering = [look for look in looks if look.kind in check.looks]
    answers = [(look, look.ratings.get(check.key, Rating())) for look in covering]
    signs = sum(1 for _, r in answers if r.rating == SIGNS)
    natural = sum(1 for _, r in answers if r.rating == NATURAL)
    if signs >= MIN_AGREEING_LOOKS and signs > natural:
        status = SIGNS
    elif natural >= MIN_AGREEING_LOOKS and natural > signs:
        status = NATURAL
    else:
        status = "unclear"
    evidence = [
        {"startS": r.start_s, "endS": r.end_s if r.end_s is not None else r.start_s, "look": look.name}
        for look, r in answers
        if r.rating == (status if status != "unclear" else SIGNS) and r.start_s is not None
    ]
    evidence.sort(key=lambda e: e["startS"])
    return {
        "key": check.key,
        "title": check.title,
        "status": status,
        "statusLabel": CHECK_STATUS[status],
        "signs": signs,
        "natural": natural,
        "looks": len(covering),
        "uncertain": status == "unclear" or (signs > 0 and natural > 0),
        "evidence": evidence,
        "answers": [{"look": look.name, **r.to_dict()} for look, r in answers],
    }


def fuse(looks: list[Look], signals: FileSignals) -> dict:
    """The verdict, the score and the reasons, from the looks that answered and the file's signals."""
    answered = [look for look in looks if look.error is None]
    checks = [fuse_check(check, answered) for check in CHECKS]
    agreed = [c for c in checks if c["status"] == SIGNS]
    n = len(answered)
    ai_votes = sum(1 for look in answered if look.verdict == AI_GENERATED)
    real_votes = sum(1 for look in answered if look.verdict == REAL)
    score = round(mean(look.ai_likelihood for look in answered)) if answered else None
    video_looks = [look for look in answered if look.kind == "video"] or answered
    person_votes = sum(1 for look in video_looks if look.person_present)

    reasons: list[str] = []
    if signals.declared_ai:
        verdict = VERDICT_DECLARED
        reasons.extend(signals.declared_by)
    elif n and person_votes * 2 < len(video_looks):
        verdict = VERDICT_NO_PERSON
        reasons.append(f"{len(video_looks) - person_votes} of {len(video_looks)} looks at the video saw no person.")
    elif not n:
        verdict = VERDICT_UNSURE
        reasons.append("No look at the video answered, so there is nothing to score.")
    elif (ai_votes * 2 > n and score >= LIKELY_AI_MIN_SCORE) or (
        len(agreed) >= MIN_AGREEING_LOOKS and score >= SIGNS_MIN_SCORE
    ):
        verdict = VERDICT_LIKELY_AI
    elif real_votes * 2 > n and score <= NO_SIGNS_MAX_SCORE and not agreed:
        verdict = VERDICT_NO_SIGNS
    else:
        verdict = VERDICT_UNSURE

    if n and verdict != VERDICT_NO_PERSON:
        reasons.append(
            f"{ai_votes} of {n} looks said AI-generated, {real_votes} said real, {n - ai_votes - real_votes} could not tell."
        )
        reasons.append(f"The average AI likelihood across the looks was {score} out of 100.")
        if agreed:
            reasons.append(
                f"Looks agreed on signs of AI in {len(agreed)} checks: {', '.join(c['title'] for c in agreed)}."
            )
        else:
            reasons.append("No check had two or more looks agreeing on signs of AI.")
    unanimous = n > 0 and (ai_votes == n or real_votes == n)
    return {
        "verdict": verdict,
        "label": LABELS[verdict],
        "score": score,
        "votes": {"looks": n, "aiGenerated": ai_votes, "real": real_votes, "cannotTell": n - ai_votes - real_votes},
        "unanimous": unanimous,
        "uncertain": verdict == VERDICT_UNSURE or (verdict == VERDICT_LIKELY_AI and not unanimous),
        "reasons": reasons,
        "checks": checks,
    }
