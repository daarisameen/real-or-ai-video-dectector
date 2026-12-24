"""What the file itself says, read in code: metadata tags and Content Credentials (C2PA) markers.

These are cheap and, when present, strong: some generators write their name into the metadata, and C2PA manifests can
declare a video as made by a trained model (IPTC digital source type ``trainedAlgorithmicMedia``). Their absence proves
nothing: metadata is stripped by most re-encoding, uploads and screen recordings. A few facts about the file are also
listed as context; they are never counted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from realorai.media import VideoInfo, read_head_and_tail

# Names of video generators and AI avatar tools, matched as whole words in metadata tag values.
GENERATOR_NAMES = [
    "sora",
    "openai",
    "veo",
    "runway",
    "gen-2",
    "gen-3",
    "pika",
    "kling",
    "dream machine",
    "luma ai",
    "hailuo",
    "minimax",
    "synthesia",
    "heygen",
    "d-id",
    "stable video diffusion",
    "invideo ai",
    "haiper",
    "vidu",
    "hunyuanvideo",
    "pixverse",
    "grok imagine",
]
_GENERATOR_RE = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in GENERATOR_NAMES) + r")(?![a-z0-9])")
# IPTC digital source types that C2PA manifests use for media made (or partly made) by a trained model.
_AI_SOURCE_TYPES = (b"compositeWithTrainedAlgorithmicMedia", b"trainedAlgorithmicMedia")
_C2PA_RE = re.compile(rb"c2pa\.(?:claim|actions|hash|assertions|signature|ingredient)")
SHORT_CLIP_S = 12.0


@dataclass
class FileSignals:
    declared_ai: bool = False
    declared_by: list[str] = field(default_factory=list)  # why the file declares itself AI-made
    content_credentials: bool = False  # a C2PA manifest is present (its signature is not verified here)
    generator_tags: list[dict[str, str]] = field(default_factory=list)
    context: list[str] = field(default_factory=list)  # facts shown for context, never counted

    def to_dict(self) -> dict:
        return {
            "declaredAi": self.declared_ai,
            "declaredBy": self.declared_by,
            "contentCredentials": self.content_credentials,
            "generatorTags": self.generator_tags,
            "context": self.context,
        }


def generator_tags(tags: dict[str, str]) -> list[dict[str, str]]:
    found = []
    for key, value in tags.items():
        match = _GENERATOR_RE.search(value.lower())
        if match:
            found.append({"tag": key, "value": value[:200], "name": match.group(1)})
    return found


def scan_bytes(data: bytes) -> tuple[bool, list[str]]:
    """Whether a C2PA manifest is present, and the AI source types it names."""
    credentials = bool(_C2PA_RE.search(data))
    named = []
    for source_type in _AI_SOURCE_TYPES:
        if source_type in data:
            named.append(source_type.decode())
            break  # the composite type contains the plain one; report the first that matches
    return credentials, named


def read_signals(path: Path, info: VideoInfo) -> FileSignals:
    signals = FileSignals()
    signals.generator_tags = generator_tags(info.tags)
    signals.content_credentials, source_types = scan_bytes(read_head_and_tail(path))
    for tag in signals.generator_tags:
        signals.declared_by.append(f'Metadata tag "{tag["tag"]}" names {tag["name"]}: "{tag["value"]}"')
    for source_type in source_types:
        signals.declared_by.append(f"Content Credentials declare the digital source type {source_type}")
    signals.declared_ai = bool(signals.declared_by)
    if not info.has_audio:
        signals.context.append("The file has no sound track.")
    if 0 < info.duration_s < SHORT_CLIP_S:
        signals.context.append(f"It is a short clip ({info.duration_s:.1f} s), as many generated clips are.")
    if signals.content_credentials and not source_types:
        signals.context.append(
            "It carries Content Credentials (C2PA) that do not declare AI; the signature is not verified."
        )
    if not signals.declared_ai:
        signals.context.append(
            "The file does not declare itself AI-made. Most videos carry no such marks, so this proves nothing."
        )
    return signals
