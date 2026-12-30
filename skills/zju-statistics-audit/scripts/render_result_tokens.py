#!/usr/bin/env python3
"""Render manuscript, legend, or table tokens from a canonical result registry."""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any


TOKEN = re.compile(r"\{\{result:([^:{}|]+):([^{}|]+?)(?:\|([^{}]+))?\}\}")
CONSUMER_TYPES = {"abstract", "results", "figure", "table", "supplement", "review_response", "data_availability",
                  "presentation", "speaker_notes"}


def _get_path(value: Any, dotted: str) -> tuple[bool, Any]:
    current = value
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def contrast_format(field: str, value: Any, spec: str | None, row=None) -> str | None:
    """Preserve the sign and separate distinguishable endpoints in a narrow interval."""
    if (field not in {"estimate", "ci.lower", "ci.upper", "standard_error", "pair_difference_sd"}
            and not field.endswith(".sd")) or not spec or type(value) not in (float, int):
        return spec
    fixed = re.fullmatch(r"([+ -]?)\.(\d{1,2})[fF]", spec)
    if not fixed:
        return spec
    if field in {"estimate", "ci.lower", "ci.upper"} and row and isinstance(row.get("ci"), dict):
        bounds = [row["ci"].get("lower"), row.get("estimate"), row["ci"].get("upper")]
        if all(type(v) in (int, float) and math.isfinite(v) for v in bounds):
            distinct = sorted(set(bounds))
            if len({float(format(v, spec)) for v in distinct}) < len(distinct):
                tolerance = min(b-a for a,b in zip(distinct, distinct[1:])) / 20
                for digits in range(int(fixed[2]) + 1, 11):
                    precise = f"{fixed[1]}.{digits}f"
                    if all(abs(float(format(v, precise)) - v) <= tolerance
                           and (v == 0 or float(format(v, precise)) != 0) for v in distinct):
                        return precise
                for digits in range(3, 18):
                    precise = f"{fixed[1]}.{digits}g"
                    if all(abs(float(format(v, precise)) - v) <= tolerance for v in distinct):
                        return precise
    if value == 0 or float(format(value, spec)) != 0:
        return spec
    for digits in range(int(fixed[2]) + 1, 7):
        precise = f"{fixed[1]}.{digits}f"
        if float(format(value, precise)) != 0:
            return precise
    return fixed[1] + ".2e"


def _display(value: Any, format_spec: str | None) -> str:
    if isinstance(value, dict) and set(value) >= {"operator", "value"}:
        rendered = _display(value["value"], format_spec)
        return f"{value['operator']}{rendered}"
    if format_spec:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("A numeric format specifier can only be applied to a number.")
        return format(value, format_spec)
    if value is None:
        return "not_applicable"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render(
    template: str,
    registry: dict[str, Any],
    consumer_type: str = "results",
    anchor: str = "template",
    use_id_prefix: str = "USE",
) -> dict[str, Any]:
    results = registry.get("results", [])
    result_by_id = {
        str(item.get("result_id")): item
        for item in results
        if isinstance(item, dict) and item.get("result_id")
    }
    issues: list[dict[str, str]] = []
    uses: list[dict[str, Any]] = []
    if len(result_by_id) != len(results):
        issues.append({"token": "results", "message": "Each result needs a unique non-empty ID."})
    if consumer_type not in CONSUMER_TYPES:
        issues.append({"token": "consumer_type", "message": f"Unsupported consumer type: {consumer_type}"})
    if not str(anchor).strip():
        issues.append({"token": "anchor", "message": "A consumer anchor is required."})

    def replace(match: re.Match[str]) -> str:
        result_id, field, format_spec = (part.strip() if part else None for part in match.groups())
        result = result_by_id.get(str(result_id))
        token = match.group(0)
        if result is None:
            issues.append({"token": token, "message": f"Unknown result ID: {result_id}"})
            return token
        if result.get("status") == "superseded":
            issues.append({"token": token, "message": f"Result is superseded: {result_id}"})
            return token
        exists, value = _get_path(result, str(field))
        if not exists:
            issues.append({"token": token, "message": f"Unknown result field: {field}"})
            return token
        try:
            if str(field).split(".")[-1] in {"p_value", "adjusted_p_value", "raw_p_value", "q_value"}:
                bound = isinstance(value, dict)
                if bound:
                    if value.get("operator") not in {"<", "<=", ">", ">="}:
                        raise ValueError("Invalid probability bound.")
                    if re.search(r"[=<>≤≥]\s*$", template[:match.start()]):
                        raise ValueError("Bounded probability already includes an operator.")
                probability = value.get("value") if bound else value
                if type(probability) not in (int, float) or not 0 <= probability <= 1:
                    raise ValueError("Invalid probability.")
                if format_spec and not re.fullmatch(r"\.\d{1,2}[eEfFgG]", format_spec):
                    raise ValueError("Use decimal or scientific probability formatting.")
                shown = float(_display(probability, format_spec))
                if (bound and shown != probability) or (0 < probability < 1 and shown == 1):
                    format_spec = None
                elif 0 < probability and shown == 0:
                    format_spec = ".2e"
            format_spec = contrast_format(str(field), value, format_spec, result)
            rendered = _display(value, format_spec)
        except (ValueError, TypeError) as exc:
            issues.append({"token": token, "message": str(exc)})
            return token
        reported: Any = value if format_spec is None else {"rendered": rendered, "format": format_spec}
        uses.append({
            "use_id": f"{use_id_prefix}-{len(uses) + 1:03d}",
            "consumer_type": consumer_type,
            "anchor": anchor,
            "result_id": result_id,
            "values": {field: reported},
        })
        return rendered

    text = TOKEN.sub(replace, template)
    unresolved = TOKEN.findall(text)
    return {
        "valid": not issues and not unresolved,
        "text": text,
        "registry_version": registry.get("registry_version"),
        "uses": uses,
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--uses-output", type=Path)
    parser.add_argument("--consumer-type", choices=sorted(CONSUMER_TYPES), default="results")
    parser.add_argument("--anchor", help="Section, panel, table, supplement, or response anchor; defaults to the template path.")
    parser.add_argument("--use-id-prefix", default="USE")
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8-sig"))
    result = render(
        args.template.read_text(encoding="utf-8-sig"),
        registry,
        consumer_type=args.consumer_type,
        anchor=args.anchor or str(args.template),
        use_id_prefix=args.use_id_prefix,
    )
    if result["valid"]:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result["text"], encoding="utf-8")
    if args.uses_output:
        args.uses_output.parent.mkdir(parents=True, exist_ok=True)
        args.uses_output.write_text(json.dumps({key: value for key, value in result.items() if key != "text"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not result["valid"]:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
