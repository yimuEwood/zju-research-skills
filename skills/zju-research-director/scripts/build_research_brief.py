#!/usr/bin/env python3
"""Build an offline, context-specific resume brief from an existing Research Mission.

The JSON retains complete supplied records. The Markdown is a budgeted reading
view, not a replacement for the mission or a judgment of scientific truth.
"""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
from typing import Any


SCIENTIFIC_OUTCOMES = {"positive", "negative", "null", "mixed", "inconclusive"}
COLLECTIONS = {
    "experiments": "run_id", "decisions": "decision_id", "claims": "claim_id",
    "hypotheses": "hypothesis_id", "evidence_records": "evidence_id",
    "open_loops": "loop_id", "route": "step_id",
}


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _ids(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{label} must contain nonempty string IDs")
    return sorted(set(value))


def _text(record: dict, *keys: str) -> str:
    for key in keys:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return "No summary supplied"


def _context(value: Any, label: str) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{label} must be a nonempty object or null")
    canonical_hash(value)  # Reject NaN/Infinity rather than matching unstable contexts.
    return value


def _indexed_mission(mission: dict) -> dict[str, dict[str, dict]]:
    if not isinstance(mission, dict) or mission.get("schema_version") != "1.1":
        raise ValueError("An existing Research Mission with schema_version 1.1 is required")
    for key in ("mission_id", "research_question"):
        if not isinstance(mission.get(key), str) or not mission[key].strip():
            raise ValueError(f"mission.{key} is required")
    result = {}
    for collection, id_field in COLLECTIONS.items():
        records = mission.get(collection, [])
        if not isinstance(records, list):
            raise ValueError(f"mission.{collection} must be a list")
        indexed = {}
        for record in records:
            if not isinstance(record, dict):
                raise ValueError(f"mission.{collection} must contain objects")
            identifier = record.get(id_field)
            if not isinstance(identifier, str) or not identifier.strip() or identifier in indexed:
                raise ValueError(f"Invalid or duplicate {id_field} in {collection}")
            indexed[identifier] = record
        result[collection] = indexed
    return result


def build_brief(mission: dict, context: dict | None = None, *, max_chars: int = 8000) -> dict:
    """Return deterministic JSON plus a bounded Markdown view; never mutate inputs.

    ``context`` is an optional sidecar with ``current_context`` and
    ``record_contexts`` keyed by existing run_id/decision_id. Contexts are entire
    JSON objects: matching is exact, including assumptions and parameter values.
    """
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 512:
        raise ValueError("max_chars must be an integer of at least 512")
    indexed = _indexed_mission(mission)
    sidecar = context if context is not None else {}
    if not isinstance(sidecar, dict):
        raise ValueError("context sidecar must be an object")
    current = _context(sidecar.get("current_context"), "current_context")
    current_hash = canonical_hash(current) if current is not None else None
    record_contexts = sidecar.get("record_contexts", {})
    if not isinstance(record_contexts, dict):
        raise ValueError("record_contexts must be an object")
    records: dict[str, tuple[str, dict]] = {}
    for collection in ("experiments", "decisions"):
        for identifier, record in indexed[collection].items():
            if identifier in records:
                raise ValueError("run_id and decision_id must be distinct in a resume brief")
            records[identifier] = (collection, record)
    if set(record_contexts) - set(records):
        raise ValueError("record_contexts contains IDs absent from mission experiments/decisions")

    superseded_by: dict[str, list[str]] = {}
    for identifier, (collection, record) in records.items():
        for old in _ids(record.get("supersedes"), f"{identifier}.supersedes"):
            if old not in records or old == identifier or records[old][0] != collection:
                raise ValueError(f"{identifier}: supersedes must name a different existing record of the same kind")
            if not isinstance(record.get("supersession_reason"), str) or not record["supersession_reason"].strip():
                raise ValueError(f"{identifier}: supersession_reason is required")
            superseded_by.setdefault(old, []).append(identifier)
    # Each node and edge is visited once, including converging replacement
    # histories. An iterative traversal also supports histories beyond the
    # interpreter's recursion limit.
    indegree = dict.fromkeys(records, 0)
    for replacements in superseded_by.values():
        for replacement in replacements:
            indegree[replacement] += 1
    ready = deque(identifier for identifier, degree in indegree.items() if degree == 0)
    visited = 0
    while ready:
        identifier = ready.popleft()
        visited += 1
        for replacement in superseded_by.get(identifier, []):
            indegree[replacement] -= 1
            if indegree[replacement] == 0:
                ready.append(replacement)
    if visited != len(records):
        raise ValueError("Supersession cycle")

    entries = []
    for identifier, (collection, record) in records.items():
        inline_context = _context(record.get("context"), f"{identifier}.context")
        supplied_context = _context(record_contexts.get(identifier), f"record_contexts.{identifier}")
        if (inline_context is not None and supplied_context is not None
                and canonical_hash(inline_context) != canonical_hash(supplied_context)):
            raise ValueError(f"{identifier}: inline and sidecar contexts disagree")
        record_context = supplied_context if supplied_context is not None else inline_context
        fingerprint = canonical_hash(record_context) if record_context is not None else None
        match = "unknown" if current_hash is None or fingerprint is None else (
            "same" if current_hash == fingerprint else "changed")
        evidence = _ids(record.get("evidence_ids"), f"{identifier}.evidence_ids")
        unknown_evidence = sorted(set(evidence) - set(indexed["evidence_records"]))
        anchors = _ids(record.get("source_anchors", record.get("source_anchor")), f"{identifier}.source_anchors")
        targets = _ids(record.get("claim_ids"), f"{identifier}.claim_ids") + _ids(
            record.get("hypothesis_ids"), f"{identifier}.hypothesis_ids")
        outcome = record.get("outcome", "not_reported")
        if not isinstance(outcome, str):
            outcome = "not_reported"
        status = record.get("status", "not_supplied")
        if not isinstance(status, str):
            raise ValueError(f"{identifier}.status must be a string")
        scientific = collection == "experiments" and status == "completed" and outcome in SCIENTIFIC_OUTCOMES
        anchored = bool(anchors or (evidence and not unknown_evidence))
        replacement_ids = sorted(superseded_by.get(identifier, []))
        reusable = match == "same" and not replacement_ids and anchored and (
            scientific or (collection == "decisions" and status == "approved"))
        if status in {"running", "partial"}:
            action = "inspect_existing_outputs_before_resume"
        elif status == "failed" or outcome == "operational_failure":
            action = "resolve_execution_failure_before_retry"
        elif reusable and outcome == "negative":
            action = "review_negative_evidence_before_repeating_same_design"
        elif reusable and outcome in {"null", "inconclusive", "mixed"}:
            action = "retain_uncertainty_and_plan_a_discriminating_test"
        elif replacement_ids:
            action = "read_replacement_and_preserve_original"
        elif match != "same":
            action = "reassess_applicability_in_current_context"
        else:
            action = "read_linked_evidence_before_reuse"
        entries.append({
            "record_id": identifier, "kind": "experiment" if collection == "experiments" else "decision",
            "status": status, "outcome": outcome,
            "summary": _text(record, "summary", "statement", "result_summary", "reason", "rationale"),
            "context_fingerprint": fingerprint, "context_match": match,
            "context_changes": sorted(key for key in set(current or {}) | set(record_context or {})
                                      if key not in (current or {}) or key not in (record_context or {})
                                      or canonical_hash(current[key]) != canonical_hash(record_context[key]))
                if match == "changed" else [],
            "evidence_ids": evidence, "source_anchors": anchors,
            "unresolved_evidence_ids": unknown_evidence, "target_ids": sorted(set(targets)),
            "superseded_by": replacement_ids, "reusable_in_current_context": reusable,
            "next_action": action, "supplied_next_action": record.get("next_action"),
        })
    entries.sort(key=lambda item: item["record_id"])

    conflicts = []
    for index, left in enumerate(entries):
        for right in entries[index + 1:]:
            shared = sorted(set(left["target_ids"]) & set(right["target_ids"]))
            if (shared and left["kind"] == right["kind"] == "experiment"
                    and left["status"] == right["status"] == "completed"
                    and not left["superseded_by"] and not right["superseded_by"]
                    and left["context_fingerprint"] is not None
                    and left["context_fingerprint"] == right["context_fingerprint"]
                    and {left["outcome"], right["outcome"]} == {"positive", "negative"}):
                conflicts.append({"record_ids": [left["record_id"], right["record_id"]],
                                  "target_ids": shared, "status": "needs_scientific_reconciliation"})
    conflict_ids = {identifier for conflict in conflicts for identifier in conflict["record_ids"]}
    for item in entries:
        if item["record_id"] in conflict_ids:
            item["reusable_in_current_context"] = False
            item["next_action"] = "reconcile_conflicting_results_before_reuse"

    unresolved = [record for record in indexed["open_loops"].values() if record.get("status") != "resolved"]
    completed_steps = {identifier for identifier, step in indexed["route"].items()
                       if step.get("status") == "completed"}
    next_step = next((step for step in indexed["route"].values()
                      if step.get("status") == "ready"
                      and set(_ids(step.get("prerequisites"), "route.prerequisites")) <= completed_steps), None)
    payload = {
        "schema_version": "1.0", "mission_id": mission["mission_id"],
        "mission_sha256": canonical_hash(mission), "context_sidecar_sha256": canonical_hash(sidecar),
        "current_context_fingerprint": current_hash, "research_question": mission["research_question"],
        "entries": entries, "conflicts": conflicts, "open_loops": unresolved,
        "next_ready_step": next_step, "history": {
            key: mission.get(key, []) for key in ("experiments", "decisions", "evidence_records", "claims", "hypotheses")
        },
        "interpretation": "Recorded outcomes and context matches support resumption; they do not establish scientific truth or authorize execution.",
    }
    payload.update(_render(payload, max_chars))
    return payload


def _render(brief: dict, max_chars: int) -> dict:
    header = f"# Research brief: {brief['mission_id']}\n\n"
    candidates: list[tuple[int, str, str, bool]] = []
    candidates.append((0, "research_question", "Question: " + brief["research_question"], True))
    for conflict in brief["conflicts"]:
        identifiers = ", ".join(conflict["record_ids"])
        candidates.append((1, "conflict:" + identifiers,
                           f"Conflicting outcomes: {identifiers}; targets {', '.join(conflict['target_ids'])}.", True))
    for loop in brief["open_loops"]:
        candidates.append((2, loop["loop_id"], f"Open {loop['loop_id']}: " +
                           _text(loop, "question", "description", "statement") +
                           f" [{loop.get('status', 'not_supplied')}]", True))
    next_step = brief["next_ready_step"]
    if next_step:
        candidates.append((2, next_step["step_id"], f"Next ready step {next_step['step_id']}: " +
                           _text(next_step, "purpose", "description", "skill", "objective"), True))
    for item in brief["entries"]:
        essential = (item["outcome"] in {"negative", "null", "mixed", "inconclusive"}
                     or item["status"] in {"failed", "partial", "running"}
                     or item["context_match"] == "changed")
        line = (f"{item['record_id']} [{item['status']}/{item['outcome']}; context {item['context_match']}]: "
                f"{item['summary']} Action: {item['next_action']}.")
        if item["evidence_ids"] or item["source_anchors"]:
            line += " Evidence: " + ", ".join(item["evidence_ids"] + item["source_anchors"]) + "."
        if item["superseded_by"]:
            line += " Replaced by: " + ", ".join(item["superseded_by"]) + "."
        candidates.append((3 if essential else 4, item["record_id"], line, essential))
    footer = "\nFull records, omitted IDs, and source links remain in the JSON brief. Read omitted essential records before continuing.\n"
    if len(header) + len(footer) > max_chars:
        raise ValueError("max_chars cannot fit the mission identifier and reading notice")
    text = header
    omitted, omitted_essential, included = [], [], []
    for _, identifier, line, essential in sorted(candidates, key=lambda item: (item[0], item[1])):
        rendered = "- " + line + "\n"
        if len(text) + len(rendered) + len(footer) <= max_chars:
            text += rendered
            included.append(identifier)
        else:
            omitted.append(identifier)
            if essential:
                omitted_essential.append(identifier)
    text += footer
    return {"markdown": text, "reading_status": "needs_full_context" if omitted_essential else "brief_ready",
            "budget": {"unit": "characters", "limit": max_chars, "used": len(text),
                       "included_ids": included, "omitted_ids": omitted,
                       "omitted_essential_ids": omitted_essential}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", type=Path, required=True)
    parser.add_argument("--context", type=Path, help="Optional current_context/record_contexts sidecar")
    parser.add_argument("--max-chars", type=int, default=8000)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    try:
        mission = json.loads(args.mission.read_text(encoding="utf-8"))
        context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else None
        report = build_brief(mission, context, max_chars=args.max_chars)
        targets = [args.output] + ([args.markdown] if args.markdown else [])
        inputs = {args.mission.resolve()} | ({args.context.resolve()} if args.context else set())
        if any(path.resolve() in inputs for path in targets) or len({path.resolve() for path in targets}) != len(targets):
            raise ValueError("Output paths must differ from inputs and from each other")
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if args.markdown:
            args.markdown.write_text(report["markdown"], encoding="utf-8")
    except (ValueError, TypeError, OSError) as error:
        print(json.dumps({"valid": False, "error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps({"valid": True, "reading_status": report["reading_status"],
                      "records": len(report["entries"]), "conflicts": len(report["conflicts"]),
                      "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
