#!/usr/bin/env python3
"""Make a talk run sheet: timing, slide transitions, overlong notes and discussion."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from xml.etree import ElementTree as ET
import math
import re
from pathlib import Path

from validate_deck_plan import validate


def speaking_seconds(text, cpm, wpm, pause):
    if not all(math.isfinite(v) for v in (cpm, wpm, pause)) or min(cpm,wpm) <= 0 or pause < 0:
        raise ValueError("use positive speaking rates and a nonnegative pause")
    cjk = len(re.findall(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text))
    words = len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?%?", text))
    return math.ceil(60 * (cjk / cpm + words / wpm) + pause)


def deck_notes(path):
    """Extract only intended speaker text, not fields, the slide's body, or a bibliographic appendix."""
    from audit_presentation import ordered_slides, part_rels, linked_notes, slide_text
    pages = []
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for i, name in enumerate(ordered_slides(archive),1):
            root = ET.fromstring(archive.read(name))
            note = linked_notes(name, part_rels(archive,name))
            full = slide_text(ET.fromstring(archive.read(note)),notes=True) if note in names else ""
            title = slide_text(root)
            spoken = re.split(r"(?m)^\s*\[(?:Sources|Results)\]\s*$", full, maxsplit=1)[0].strip()
            marker = re.search(r"(?m)^\s*\[Sources\]\s*$",full)
            # Our exported slides append accessibility/source metadata before the source block.
            # Keep it available for lookup without treating captions as spoken twice.
            figure_notes = [s for s in spoken.splitlines() if re.match(r"^\[Figure [^\]]+\] .+ \| .+", s)]
            spoken = "\n".join(s for s in spoken.splitlines() if s not in figure_notes).strip()
            sources = []
            if marker:
                section = re.split(r"(?m)^\s*\[Results\]\s*$", full[marker.end():], maxsplit=1)[0]
                sources = [line.strip().removeprefix("- ").strip() for line in section.splitlines() if line.strip()]
            pages.append({"slide_id":f"p{i}", "number":i, "part":name, "notes_part":note, "title":title or f"第 {i} 页（未识别标题）",
                          "speaker_notes":spoken, "sources":sources, "figure_notes":figure_notes, "transition":"",
                          "hidden":root.get("show","1").lower() in {"false","0","off"}})
    return pages


def timed_walk(result, observed, budget):
    """Associate measured durations by slide ID. Do not present mixed estimates as a timed run."""
    if not isinstance(observed, dict) or not observed:
        raise ValueError("provide a JSON object mapping slide IDs to positive rehearsal seconds")
    rows = result["slides"]
    if set(observed) - {r["slide_id"] for r in rows}:
        raise ValueError("unknown or hidden slide in rehearsal times; recheck the active deck order")
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in observed.values()):
        raise ValueError("each rehearsal time must be a positive finite number of seconds")
    clock = 0
    complete = len(observed) == len(rows)
    for row in rows:
        duration = observed.get(row["slide_id"])
        row["observed_seconds"] = duration
        row["timing_source"] = "measured" if duration is not None else (
            "estimated" if row["speech_estimate_seconds"] is not None else "unknown")
        seconds = duration if duration is not None else row["speech_estimate_seconds"]
        row["walk_start"] = clock
        clock = clock + seconds if clock is not None and seconds is not None else None
        row["walk_end"] = clock
        row["cut_seconds"] = max(0,seconds-row["allocated_seconds"]) if seconds is not None else None
    result["speech_model"]["actual_rehearsal"] = complete
    slack = budget - result["discussion_seconds"] - clock if clock is not None else None
    result["rehearsal"] = {"coverage":"complete" if complete else "partial", "timed_count":len(observed),
                           "seconds":clock, "slack_seconds":slack,
                           "overlong_slides":[r["slide_id"] for r in rows if r["cut_seconds"]]}


def from_deck(path, minutes, discussion=0, cpm=220, wpm=130, pause=2, include_hidden=False):
    """Divide the speaking budget across nonhidden slides. Missing notes make the total unknown."""
    if minutes is None or not math.isfinite(minutes) or not math.isfinite(discussion):
        raise ValueError("supply a finite --minutes budget with --pptx")
    budget = minutes * 60 - discussion
    if discussion < 0 or not math.isfinite(budget) or budget <= 0:
        raise ValueError("discussion time must be nonnegative and shorter than the presentation")
    pages = deck_notes(path)
    speaking_seconds("", cpm, wpm, pause)
    rows = [s for s in pages if not s["hidden"] or include_hidden]
    if not rows or budget < len(rows):
        raise ValueError("need at least one visible slide and one second per included slide")
    for row in rows:
        text = row["speaker_notes"]
        row["speech_estimate_seconds"] = speaking_seconds(text,cpm,wpm,pause) if text else None
    known = [r["speech_estimate_seconds"] for r in rows if r["speech_estimate_seconds"] is not None]
    missing = [r["slide_id"] for r in rows if r["speech_estimate_seconds"] is None]
    # Every page gets a second, then share remaining whole seconds in proportion to the known script.
    # Reserve a typical share for each missing page without assigning it a speech estimate.
    neutral = max(1, sum(known) / len(known)) if known else 1
    weights = [max(0, (neutral if r["speech_estimate_seconds"] is None else r["speech_estimate_seconds"])-1) for r in rows]
    if not sum(weights):
        weights = [1]*len(rows)
    total, running, cursor = sum(weights), 0, 0
    for i,(row,weight) in enumerate(zip(rows,weights,strict=True),1):
        running += weight
        end = i + round((math.floor(budget)-len(rows)) * running / total)
        value = row["speech_estimate_seconds"]
        row.update(start=cursor,end=end,allocated_seconds=end-cursor,
                   over_by_seconds=max(0,value-(end-cursor)) if value is not None else None)
        cursor = end
    return {"schema_version":"1.0", "project_id":path.stem,"pptx_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "speech_model":{"cjk_chars_per_minute":cpm,"words_per_minute":wpm,
                            "pause_seconds_per_slide":pause,"actual_rehearsal":False},
            "slides":rows, "discussion_seconds":discussion, "result_uses":[],
            "excluded_hidden":[s["slide_id"] for s in pages if s["hidden"] and not include_hidden],
            "missing_notes":missing, "planned_slack_seconds":budget-cursor,
            "overlong_slides":[r["slide_id"] for r in rows if r["over_by_seconds"]],
            "estimated_slack_seconds":None if missing else budget-sum(known)}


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
        approx = speaking_seconds(spoken, cpm, wpm, pause)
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


def note_schedule(result):
    def clock(seconds):
        if seconds is None:
            return "待测"
        m, s = divmod(round(seconds),60)
        return f"{m}:{s:02d}"

    def balance(remaining):
        if remaining is None:
            return "有页面缺讲稿或计时，暂不判断总时长。"
        if remaining < 0:
            return f"超出 {-remaining:g} 秒，优先缩短下面超时的页。"
        return f"余下 {remaining:g} 秒。"

    walk = result.get("rehearsal")
    deck = "pptx_sha256" in result
    lines = ["# 讲稿排练单", ""]
    if deck:
        lines += ["按文件中的放映顺序列页。扣除讨论时间后，按讲稿长度建议分配时间；缺备注页先预留平均份额。"
                  "自定义放映、视频、动画和现场互动请另计。", ""]
        if result["excluded_hidden"]:
            lines += ["未计入隐藏页："+"、".join(result["excluded_hidden"])+"。", ""]
        if result["missing_notes"]:
            lines += ["下列页没有识别到演讲备注："+"、".join(result["missing_notes"])+"。", ""]
    lines += [f"预留讨论 {result['discussion_seconds']:g} 秒。按讲稿估算："+balance(result["estimated_slack_seconds"])]
    if walk:
        mode = "按本次逐页计时" if walk["coverage"] == "complete" else f"已计时 {walk['timed_count']} 页，其余按讲稿估算"
        lines += ["", mode + "：" + balance(walk["slack_seconds"])]
    for row in result["slides"]:
        lines += ["",f"## {clock(row['start'])}–{clock(row['end'])}  {row['title']}",""]
        measured = row.get("observed_seconds")
        label = row["slide_id"] + ("（隐藏页）" if row.get("hidden") else "")
        target = f"{label} · 建议 {row['allocated_seconds']:g} 秒"
        if walk:
            target += f" · 试讲进度 {clock(row['walk_start'])}–{clock(row['walk_end'])}"
        if measured is not None:
            target += f" · 计时 {measured:g} 秒"
        elif row["speech_estimate_seconds"] is not None:
            target += f" · 预计 {row['speech_estimate_seconds']:g} 秒"
        lines += [target, "", row["speaker_notes"] or "未读到讲稿。先补这一页要讲的发现和证据。",""]
        if row.get("transition"):
            lines.append("转场：" + row["transition"])
        cut = row.get("cut_seconds", row["over_by_seconds"])
        if cut:
            lines.append(("本页超时 " if measured is not None else "预计超时 ") +
                         f"{cut:g} 秒。先删重复背景和读表，保留比较条件与结论依据。")
        if row.get("figure_notes"):
            lines.append("图注（不计时）：" + "；".join(row["figure_notes"]))
        if row["sources"]:
            lines.append("出处：" + "；".join(row["sources"]))
    return "\n".join(lines).rstrip()+"\n"


def as_text(result):
    if "pptx_sha256" in result or "rehearsal" in result:
        return note_schedule(result)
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
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--plan", type=Path)
    inputs.add_argument("--pptx", type=Path, help="read a finished PowerPoint's slide order, titles and presenter notes")
    parser.add_argument("--minutes", type=float, help="full talk length including discussion (required with --pptx)")
    parser.add_argument("--discussion", type=float, help="seconds reserved for questions when reading --pptx")
    parser.add_argument("--include-hidden", action="store_true", help="include hidden slides in --pptx mode")
    parser.add_argument("--times", type=Path, help="JSON of measured seconds by slide ID; partial runs are marked")
    parser.add_argument("--registry", type=Path, help="same result registry used to build the presentation")
    parser.add_argument("--output", type=Path, required=True, help="Markdown (.md) or JSON (.json)")
    parser.add_argument("--cpm", type=float, default=220)
    parser.add_argument("--wpm", type=float, default=130)
    parser.add_argument("--pause", type=float, default=2)
    args = parser.parse_args()
    if args.pptx and args.registry:
        parser.error("a PPTX is read as displayed; --registry is only used to resolve a plan")
    if args.plan and (args.minutes is not None or args.discussion is not None or args.include_hidden):
        parser.error("a plan already specifies its time budget and slides")
    if args.output.resolve() in {p.resolve() for p in (args.plan, args.pptx, args.registry, args.times) if p} or args.output.suffix not in {".md", ".json"}:
        parser.error("use a separate .md or .json output")
    try:
        if args.pptx:
            result = from_deck(args.pptx, args.minutes, args.discussion or 0, args.cpm, args.wpm,
                               args.pause, args.include_hidden)
            budget = args.minutes * 60
        else:
            plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            result = timing(plan, cpm=args.cpm,wpm=args.wpm,pause=args.pause,registry_path=args.registry)
            budget = plan["duration_minutes"] * 60
        if args.times:
            timed_walk(result, json.loads(args.times.read_text(encoding="utf-8-sig")), budget)
        args.output.write_text(as_text(result) if args.output.suffix == ".md" else
                               json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"overlong_slides": result["overlong_slides"],
                          "rehearsal":result.get("rehearsal"), "missing_notes":result.get("missing_notes",[]),
                          "estimated_slack_seconds": result["estimated_slack_seconds"]}, ensure_ascii=False))
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
