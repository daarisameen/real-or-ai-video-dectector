"""``realorai serve`` starts the web page and API; ``realorai check VIDEO`` checks a video in the terminal."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import time
from pathlib import Path


def _say(text: str = "") -> None:
    print(text, flush=True)


def _clock(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02d}"


def _times(evidence: list[dict]) -> str:
    spans = []
    for item in evidence[:3]:
        start, end = _clock(item["startS"]), _clock(item["endS"])
        spans.append(start if start == end else f"{start}-{end}")
    return ", ".join(dict.fromkeys(spans)) + (" (+more)" if len(evidence) > 3 else "")


def print_result(result: dict) -> None:
    _say()
    _say(
        f"Verdict: {result['label']}"
        + (f"  (AI likelihood {result['score']}/100)" if result.get("score") is not None else "")
    )
    for reason in result.get("reasons", []):
        _say(f"  - {reason}")
    _say()
    marks = {"signs_of_ai": "!", "looks_natural": "✓", "unclear": "?"}
    for check in result.get("checks", []):
        votes = f"{check['signs']} signs / {check['natural']} natural of {check['looks']} looks"
        _say(
            f" {marks[check['status']]} {check['title']:<24} {check['statusLabel']:<14} {votes:<30} {_times(check['evidence'])}"
        )
    for look in result.get("looks", []):
        if look.get("summary"):
            _say(
                f"\n{look['name']}: {look['verdict'].replace('_', ' ')}, {look['aiLikelihood']}/100. {look['summary']}"
            )
        elif look.get("error"):
            _say(f"\n{look['name']}: failed ({look['error'][:160]})")
    context = result.get("signals", {}).get("context", [])
    if context:
        _say("\nAbout the file (context only, not counted):")
        for line in context:
            _say(f"  - {line}")
    for warning in result.get("warnings", []):
        _say(f"Warning: {warning}")


def _report_md(record: dict, result: dict) -> str:
    lines = [
        f"# Real or AI: {record['fileName']}",
        "",
        f"**{result['label']}**"
        + (f", AI likelihood {result['score']}/100" if result.get("score") is not None else ""),
        "",
        *[f"- {r}" for r in result.get("reasons", [])],
        "",
        "| Check | Result | Signs / natural / looks | Times |",
        "| --- | --- | --- | --- |",
    ]
    for c in result.get("checks", []):
        lines.append(
            f"| {c['title']} | {c['statusLabel']} | {c['signs']} / {c['natural']} / {c['looks']} | {_times(c['evidence'])} |"
        )
    lines += ["", f"Model: {result.get('model')} · pipeline {result.get('pipelineVersion')} · check {record['id']}", ""]
    return "\n".join(lines)


async def _check(video: Path, out: Path | None, as_json: bool) -> int:
    from realorai.model import ai_readiness, build_model
    from realorai.pipeline import process_check
    from realorai.settings import get_settings
    from realorai.store import COMPLETED, Store

    settings = get_settings()
    problem = ai_readiness(settings)
    if problem:
        _say(problem)
        return 2
    started = time.monotonic()

    class LoudStore(Store):
        """Prints each stage as the pipeline records it."""

        def update(self, check_id: str, **fields):
            stage = fields.get("stage")
            if stage and not as_json and stage not in {"Starting", "Completed"}:
                _say(f"  [{_clock(time.monotonic() - started)}] {stage}")
            return super().update(check_id, **fields)

    store = LoudStore(settings.data_dir)
    with video.open("rb") as handle:
        record = store.create(video.name, handle)
    check_id = record["id"]
    if not as_json:
        _say(f"Checking {video.name} ({video.stat().st_size / 1e6:.1f} MB) as check {check_id}")
    final = await process_check(store, check_id, settings, build_model(settings))
    result = store.result(check_id)
    if as_json:
        _say(json.dumps(store.get(check_id), indent=2, ensure_ascii=False))
    elif final["status"] == COMPLETED and result:
        print_result(result)
    else:
        _say(f"\n{final['status']}: {final['error']}")
    if out and result:
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(store.folder(check_id) / "result.json", out / "result.json")
        (out / "report.md").write_text(_report_md(record, result))
        if not as_json:
            _say(f"\nWrote result.json and report.md to {out}")
    if not as_json:
        _say(f"Saved as check {check_id}: open http://127.0.0.1:8190/#check-{check_id} while `realorai serve` runs.")
    return 0 if final["status"] == COMPLETED else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="realorai", description="Check whether the person in a video is AI-generated."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="start the web page and the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8190)
    serve.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    check = sub.add_parser("check", help="check one video in the terminal")
    check.add_argument("video", type=Path)
    check.add_argument("--out", type=Path, help="also write result.json and report.md here")
    check.add_argument("--json", action="store_true", help="print the whole check as JSON")
    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        uvicorn.run("realorai.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
        return 0
    if not args.video.is_file():
        _say(f"No such file: {args.video}")
        return 2
    return asyncio.run(_check(args.video, args.out, args.json))


if __name__ == "__main__":
    sys.exit(main())
