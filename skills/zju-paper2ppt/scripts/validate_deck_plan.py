#!/usr/bin/env python3
"""Check a research talk's sources, layouts and time budget without rendering."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


IMAGE_COUNTS = {"text": 0, "title": 0, "table": 0, "chart": 0, "figure-dominant": 1, "figure-text": 1, "comparison": 2}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: Any) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def table_error(table: Any) -> str | None:
    if not isinstance(table, dict):
        return "supply table.values with a header row"
    if set(table) - {"values", "source_anchor", "alt_text", "emphasis_column"}:
        return "supported table fields: values, source_anchor, alt_text, emphasis_column"
    for key in ("source_anchor", "alt_text"):
        if key in table and not _text(table[key]):
            return f"table.{key} must be nonempty text"
    rows = table.get("values")
    if not isinstance(rows, list) or not 2 <= len(rows) <= 7 or not all(isinstance(r, list) for r in rows):
        return "table.values must contain one header and 1–6 data rows; split larger tables"
    if not 2 <= len(rows[0]) <= 6 or any(len(r) != len(rows[0]) for r in rows):
        return "all table rows need the same 2–6 columns"
    if "emphasis_column" in table:
        col = table["emphasis_column"]
        if type(col) is not int or not 0 <= col < len(rows[0]):
            return "emphasis_column must be a zero-based index in the table"
    if not all(_text(c) and len(c.splitlines()) == 1 for c in rows[0]):
        return "each table header needs a label"
    if any(not (_text(c) or _number(c)) or "\n" in str(c) or "\r" in str(c) for r in rows[1:] for c in r):
        return "cells need single-line text or finite numbers; label missing values explicitly"
    return None


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, str]] = []

    def error(field, message="required field missing"):
        findings.append({"severity": "error", "field": field, "message": message})

    if not isinstance(payload, dict):
        error("plan", "expected a JSON object")
        payload = {}
    for field in ("project_id", "source_id", "paper_type", "audience"):
        if not _text(payload.get(field)):
            error(field)
    if payload.get("aspect_ratio", "16:9") != "16:9":
        error("aspect_ratio", "the executor supports only 16:9")
    ledger = payload.get("terminology_ledger")
    if not isinstance(ledger, (dict, list)) or (isinstance(ledger, list) and not all(isinstance(x, dict) for x in ledger)):
        error("terminology_ledger", "expected a mapping or list of term records")
    slides = payload.get("slides")
    if not isinstance(slides, list) or not slides:
        error("slides", "expected a nonempty list of slides")
        slides = []
    ids: set[str] = set()
    seconds = 0.0
    for index, slide in enumerate(slides, 1):
        path = f"slides[{index}]"
        if not isinstance(slide, dict):
            error(path, "expected an object")
            continue
        slide_id = slide.get("slide_id")
        if not _text(slide_id) or slide_id.strip() in ids:
            error(f"{path}.slide_id", "missing or duplicate slide ID")
        else:
            ids.add(slide_id.strip())
        for field in ("title", "claim", "speaker_notes"):
            if not _text(slide.get(field)):
                error(f"{path}.{field}")
        anchors = slide.get("source_anchors")
        if not isinstance(anchors, list) or not anchors or not all(_text(a) for a in anchors):
            error(f"{path}.source_anchors", "supply a list of nonempty source labels")
        details = slide.get("source_details", [])
        if not isinstance(details, list) or not all(_text(a) for a in details):
            error(f"{path}.source_details", "supply a list of attribution or locator notes")
        lines = slide.get("on_slide_text", [])
        if not _text(lines) and not (isinstance(lines, list) and all(_text(x) for x in lines)):
            error(f"{path}.on_slide_text", "supply text or a list of strings")
        layout = slide.get("layout")
        figures = slide.get("figures", [])
        if not isinstance(figures, list) or len(figures) > 2:
            error(f"{path}.figures", "expected zero to two figures")
            figures = []
        for figure in figures:
            if not isinstance(figure, dict) or not all(
                _text(figure.get(k)) for k in ("path", "caption", "source_anchor", "figure_id")
            ):
                error(f"{path}.figures", "each figure requires id (figure_id), path, caption and source_anchor")
        if "layout" in slide:
            if not _text(layout) or layout not in IMAGE_COUNTS:
                error(f"{path}.layout", "unsupported layout")
            elif IMAGE_COUNTS[layout] != len(figures):
                error(f"{path}.layout", f"{layout} requires {IMAGE_COUNTS[layout]} figures")
        if "table" in slide or layout == "table":
            message = table_error(slide.get("table"))
            if message:
                error(f"{path}.table", message)
            if figures or layout not in (None, "table"):
                error(f"{path}.layout", "give a native table its own slide without figures")
        if "chart" in slide or layout == "chart":
            from native_chart import check_config
            try:
                check_config(slide.get("chart"))
            except ValueError as exc:
                error(f"{path}.chart", str(exc))
            if figures or "table" in slide or layout not in (None, "chart"):
                error(f"{path}.layout", "give the chart its own slide")
        for key in ("tables", "charts"):
            if key in slide:
                error(f"{path}.{key}", "use one table.values or chart per slide")
        time = slide.get("estimated_seconds")
        if not _number(time) or time <= 0:
            error(f"{path}.estimated_seconds", "must be positive and finite")
        else:
            seconds += time
    duration, discussion = payload.get("duration_minutes"), payload.get("discussion_seconds", 0)
    if not _number(duration) or duration <= 0:
        error("duration_minutes", "must be positive and finite")
    elif not _number(discussion) or discussion < 0:
        error("discussion_seconds", "must be nonnegative and finite")
    elif seconds + discussion > duration * 60 + 1e-8:
        error("slides", "estimated speaking time plus discussion exceeds duration")
    return {"valid": not findings, "estimated_seconds": seconds, "findings": findings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    result = validate(json.loads(args.input.read_text(encoding="utf-8-sig")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
