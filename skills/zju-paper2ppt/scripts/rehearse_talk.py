#!/usr/bin/env python3
"""Make a talk run sheet: timing, slide transitions, overlong notes and discussion."""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

from validate_deck_plan import validate


def timing(plan, *, cpm=220, wpm=130, pause=2, registry_path=None):
    report = validate(plan)
    if not report["valid"]:
        raise ValueError(f"invalid plan: {report['findings']}")
    if not all(math.isfinite(v) for v in (cpm, wpm, pause)) or min(cpm, wpm) <= 0 or pause < 0:
        raise ValueError("use positive speaking rates and a nonnegative pause")
    cursor = 0
    rows, result_uses = [], []
    if registry_path is not None:
        from build_presentation import load_registry, resolve_result_tokens
        _, results = load_registry(registry_path)
    for index, original in enumerate(plan["slides"], 1):
        slide = original.copy()
        for key in ("title", "speaker_notes", "transition"):
            if key in slide:
                if key == "speaker_notes":
                    slide[key] = slide[key].split("[Sources]")[0].strip()
                if registry_path is not None:
                    slide[key], refs = resolve_result_tokens(slide[key], results)
                    result_uses.extend(dict(ref, location=f"slide[{index}].{key}", slide_id=slide["slide_id"])
                                       for ref in refs)
                if "{{" in slide[key] or "}}" in slide[key]:
                    raise ValueError("resolve result tokens before estimating speaking time or supply --registry")
        text = slide["speaker_notes"].split("[Sources]")[0]
        spoken = text + " " + slide.get("transition", "")
        cjk = len(re.findall(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", spoken))
        words = len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?%?", spoken))
        approx = math.ceil(60 * (cjk / cpm + words / wpm) + pause)
        seconds = slide["estimated_seconds"]
        rows.append({"slide_id": slide["slide_id"], "title": slide["title"], "start": cursor,
                     "end": cursor + seconds, "allocated_seconds": seconds,
                     "speech_estimate_seconds": approx, "over_by_seconds": max(0, approx - seconds),
                     "transition": slide.get("transition", ""), "speaker_notes": text.strip(),
                     "sources": slide["source_anchors"]})
        cursor += seconds
    discussion = plan.get("discussion_seconds", 0)
    budget = plan["duration_minutes"] * 60
    return {"schema_version": "1.0", "project_id": plan["project_id"],
            "speech_model": {"cjk_chars_per_minute": cpm, "words_per_minute": wpm,
                             "pause_seconds_per_slide": pause, "actual_rehearsal": False},
            "slides": rows, "discussion_seconds": discussion, "result_uses": result_uses,
            "planned_slack_seconds": budget - cursor - discussion,
            "overlong_slides": [r["slide_id"] for r in rows if r["over_by_seconds"]],
            "estimated_slack_seconds": budget - discussion - sum(r["speech_estimate_seconds"] for r in rows)}


def as_text(result):
    def clock(seconds):
        m, s = divmod(round(seconds), 60)
        return f"{m}:{s:02d}"
    lines = ["# 讲稿排练单", "", "按讲稿长度估算，不代替计时试讲。"
             f"另留 {result['discussion_seconds']:g} 秒讨论，按讲稿估计剩余 {result['estimated_slack_seconds']:g} 秒。"]
    for row in result["slides"]:
        lines.extend(["", f"## {clock(row['start'])}–{clock(row['end'])}  {row['title']}", "",
                      row["speaker_notes"], ""])
        if row["transition"]:
            lines.append("转场：" + str(row["transition"]))
        if row["over_by_seconds"] > 0:
            lines.append(f"预计超时 {row['over_by_seconds']:g} 秒。先删重复的读数和背景，保留影响判断的条件。")
        lines.append("出处：" + "；".join(row["sources"]))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--registry", type=Path, help="same result registry used to build the presentation")
    parser.add_argument("--output", type=Path, required=True, help="Markdown (.md) or JSON (.json)")
    parser.add_argument("--cpm", type=float, default=220)
    parser.add_argument("--wpm", type=float, default=130)
    parser.add_argument("--pause", type=float, default=2)
    args = parser.parse_args()
    if args.output.resolve() in {p.resolve() for p in (args.plan, args.registry) if p} or args.output.suffix not in {".md", ".json"}:
        parser.error("use a separate .md or .json output")
    try:
        result = timing(json.loads(args.plan.read_text(encoding="utf-8-sig")), cpm=args.cpm, wpm=args.wpm,
                        pause=args.pause, registry_path=args.registry)
        args.output.write_text(as_text(result) if args.output.suffix == ".md" else
                               json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"overlong_slides": result["overlong_slides"],
                          "estimated_slack_seconds": result["estimated_slack_seconds"]}, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
