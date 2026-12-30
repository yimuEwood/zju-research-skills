#!/usr/bin/env python3
"""Locate editorial candidates in UTF-8 prose without rewriting scientific claims.

Offsets are zero-based Python Unicode character offsets, end exclusive. Findings
are prompts for editorial review, not errors, quality scores, or scientific QA.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


RULES = (
    (
        "buried_action",
        re.compile(r"希望能够(?:初步)?尝试(?:进行)?(?:一定程度上)?(?:的)?|对.{1,12}?进行了一定程度的(?:探究|研究|分析)"),
        "读者要先读完一串意图，才能找到实际动作。",
        "做过比较就直写比较对象和条件。若还在立项，用将来时，不能写成已有结果。",
    ),
    (
        "unsupported_praise",
        re.compile(r"(?:具有(?:十分|极其|非常)?重要的(?:理论|实践|现实)?意义|展现出(?:了)?巨大的应用潜力)|\b(?:remarkable potential|groundbreaking advancement|unprecedented superiority)\b", re.I),
        "笼统的评价没有交代比较对象或适用场合。",
        "若已有数据，改写成相同条件下的对比和代价；没有数据就保留为待检验的设想。",
    ),
    (
        "empty_preamble",
        re.compile(r"\b(?:it is important to note that|it must be emphasized that|as can be clearly seen[, ]+)\b|(?:众所周知|不难发现|显而易见的是)", re.I),
        "引导语没有说明证据在哪里。",
        "直接交代发现。若引导语后是与预期相反的现象，保留这个反差。",
    ),
    (
        "stacked_hedge",
        re.compile(r"\b(may|might|could)\s+(?:(?:potentially|possibly|perhaps)\s+)*(?:potentially|possibly|perhaps)\b", re.I),
        "Several qualifiers may express the same uncertainty.",
        "Consider one qualifier if it preserves the original proposition and uncertainty.",
    ),
    (
        "stacked_hedge",
        re.compile(r"(?:或许\s*可能|可能\s*或许|也许\s*可能|可能\s*也许)"),
        "相邻保留词可能表达同一层不确定性。",
        "根据证据保留一层必要限定；不要把推测改成定论。",
    ),
    (
        "empty_preamble",
        re.compile(r"\b(?:it is worth noting that|it should be noted that|to be clear)\b", re.I),
        "This preamble may delay the substantive point.",
        "Remove only the preamble if the remaining statement is complete and accurate.",
    ),
    (
        "empty_preamble",
        re.compile(r"(?:值得注意的是|需要特别指出的是|有必要强调的是)"),
        "这段引导语可能没有增加实质信息。",
        "直接呈现后面的发现或论点；保留确实需要强调的比较。",
    ),
    (
        "ritual_modesty",
        re.compile(r"\b(?:merely attempts? to|only a modest (?:attempt|contribution)|offers? only limited insights?)\b", re.I),
        "Vague self-assessment can obscure the actual contribution.",
        "State the supplied action, finding, and scope; retain a genuine exploratory status.",
    ),
    (
        "ritual_modesty",
        re.compile(r"(?:仅仅做了初步尝试|只能提供(?:一些)?有限参考|仍有很大提升空间)"),
        "笼统的自我评价没有说明研究做了什么。",
        "用原稿已有的工作和发现替代；确为初步结果时保留其探索性质。",
    ),
    (
        "scope_framing",
        re.compile(r"\b(?:we do not claim|this (?:study|paper) does not claim|this (?:study|paper) is not intended to)\b", re.I),
        "Negative framing may be clearer as an explicit study scope.",
        "Check the whole claim. Keep real exclusions and use positive scope only if the draft supplies it.",
    ),
    (
        "scope_framing",
        re.compile(r"(?:本文并不声称|我们并不声称|本文并非旨在|本文无意)"),
        "先说明实际研究范围可能更直接。",
        "保留真实排除条件；没有提供正面范围时不要自行补造。",
    ),
)


def _protected_spans(text: str) -> list[tuple[int, int, str]]:
    """Protect Markdown fences/quotes, inline code, and explicit quotations."""
    spans: list[tuple[int, int, str]] = []
    offset = 0
    fence: tuple[str, int, int] | None = None
    for line in text.splitlines(keepends=True):
        opening = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            char, length, start = fence
            if re.match(rf"^ {{0,3}}{re.escape(char)}{{{length},}}\s*$", line.rstrip("\r\n")):
                spans.append((start, offset + len(line), "fenced_code"))
                fence = None
        elif opening:
            marker = opening.group(1)
            fence = (marker[0], len(marker), offset)
        elif re.match(r"^\s*>", line):
            spans.append((offset, offset + len(line), "blockquote"))
        offset += len(line)
    if fence:
        spans.append((fence[2], len(text), "fenced_code"))
    for pattern, kind in (
        (r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)", "inline_code"),
        (r'''"[^"\n]*"|“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|‘[^’\n]*’|(?<!\w)'[^'\n]+'(?!\w)''', "quotation"),
    ):
        for match in re.finditer(pattern, text):
            spans.append((match.start(), match.end(), kind))
    return sorted(set(spans))


def diagnose(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        raise ValueError("input must be Unicode text")
    protected = _protected_spans(text)
    findings: list[dict[str, Any]] = []
    for rule_id, pattern, reason, hint in RULES:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < right and end > left for left, right, _ in protected):
                continue
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", end)
            if line_end < 0:
                line_end = len(text)
            candidate: str | None = None
            if rule_id == "stacked_hedge":
                candidate = match.group(1) if match.lastindex else match.group(0)[:2]
            elif rule_id == "empty_preamble":
                candidate = ""
            findings.append({
                "rule_id": rule_id,
                "start": start,
                "end": end,
                "text": match.group(0),
                "line": text.count("\n", 0, start) + 1,
                "column": start - line_start + 1,
                "context": text[line_start:line_end],
                "reason": reason,
                "revision_hint": hint,
                "candidate_phrase": candidate,
                "action": "review_in_context",
            })
    findings.sort(key=lambda item: (item["start"], item["end"], item["rule_id"]))
    return {
        "schema_version": "1.0",
        "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "offset_unit": "unicode_code_point",
        "offset_convention": "zero_based_end_exclusive",
        "findings": findings,
        "protected_spans": [{"start": a, "end": b, "kind": c} for a, b, c in protected],
        "scope": "Phrase triage only; no rewrite, quality score, or claim-validity assessment.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 plain text, Markdown or DOCX")
    parser.add_argument("--view", default="final", choices=("original","final"))
    parser.add_argument("--output", type=Path, help="JSON report; defaults to stdout")
    args = parser.parse_args()
    if args.output and args.output.resolve() == args.input.resolve():
        parser.error("output must differ from input; this tool does not rewrite the source")
    try:
        # Preserve original newline characters so offsets point into the file as read.
        from manuscript_source import read_manuscript
        text, locations, source = read_manuscript(args.input, args.view)
        report = diagnose(text)
        report["input"] = source
        for item in report["findings"]:
            item["location"] = locations[item["line"]-1]
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(payload, encoding="utf-8")
        else:
            print(payload, end="")
    except (OSError, UnicodeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
