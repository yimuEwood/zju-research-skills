#!/usr/bin/env python3
"""Reconcile reviewer actions with exact manuscript edits, then assemble separated letters."""
from __future__ import annotations

import argparse
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import sys

from validate_response_tracker import validate


def locate(text, snippet, line=None):
    if not isinstance(snippet, str) or not snippet.strip():
        raise ValueError("provide an exact nonempty quotation")
    if line is not None and (type(line) is not int or line < 1):
        raise ValueError("line numbers must be positive integers")
    matches = []
    start = 0
    while (pos := text.find(snippet, start)) >= 0:
        number = 1 + text.count("\n", 0, pos)
        if line is None or line == number:
            matches.append({"start_line": number, "end_line": number + snippet.count("\n"),
                            "start": pos, "end": pos + len(snippet)})
        start = pos + 1
    return {"status": "unique" if len(matches) == 1 else "ambiguous" if matches else "not_found",
            "matches": matches}


def verify_change(item, original, revised):
    diff = item.get("manuscript_diff", {})
    before, after = diff.get("before"), diff.get("after")
    a = locate(original, before, diff.get("before_line"))
    b = locate(revised, after, diff.get("after_line"))
    issues = []
    if a["status"] != "unique":
        issues.append("original_" + a["status"])
    if b["status"] != "unique":
        issues.append("revision_" + b["status"])
    if original == revised or before == after:
        issues.append("unchanged")
    # Mere existence in each file is not a change: two pre-existing sentences can be paired incorrectly.
    if a["status"] == "unique" and original.count(before) <= revised.count(before) and before not in after:
        issues.append("original_occurrence_not_reduced")
    if b["status"] == "unique" and original.count(after) >= revised.count(after) and after not in before:
        issues.append("revision_occurrence_not_added")
    if not issues:
        left, right = a["matches"][0], b["matches"][0]
        if original[:left["start"]] != revised[:right["start"]] or original[left["end"]:] != revised[right["end"]:]:
            # More edits elsewhere: require the quotes to touch the same hunk or a shared local context.
            old_lines, new_lines = original.splitlines(), revised.splitlines()
            changes = SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes()
            if not any(tag != "equal" and i < left["end_line"] and j >= left["start_line"]
                       and k < right["end_line"] and m >= right["start_line"]
                       for tag, i, j, k, m in changes):
                issues.append("no_shared_edit_region")
    return {"original": a, "revision": b, "issues": issues, "matched": not issues}


def reconcile(packet, original, revised):
    report = validate(packet)
    if not report["valid"] or report["workflow_version"] != "2.0":
        raise ValueError(f"need a valid version 2.0 tracker: {report['findings']}")
    groups, issues = {}, []
    for item in packet["items"]:
        role, uid = item["source_role"], item["comment_id"]
        cid = item.get("source_comment_id", uid)
        for value in (role, uid, cid, item["verbatim_comment"], item["requested_action"]):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("use nonempty identifiers, roles and text")
        group = groups.setdefault(role, {}).setdefault(cid, {
            "source_comment_id": cid, "verbatim_comment": item["verbatim_comment"], "actions": []})
        record = {k: item.get(k) for k in ("comment_id", "action_id", "concern_id", "status", "requested_action")}
        state = item["status"]
        if state == "verified_complete":
            check = verify_change(item, original, revised)
            record["change"] = check
            if not check["matched"]:
                issues.append({"comment_id": uid, "issues": check["issues"]})
            else:
                record.update(response=item["response_text"], location=item["location"],
                              revised_text=item["manuscript_diff"]["after"])
        elif state == "disagreed_with":
            record["response"] = item["response_text"]
        else:
            issues.append({"comment_id": uid, "issues": ["unresolved_action"]})
        group["actions"].append(record)
    roles = {role: list(comments.values()) for role, comments in groups.items()}
    return {"schema_version": "1.0", "by_role": roles, "can_assemble_all": not issues, "issues": issues,
            "original_sha256": hashlib.sha256(original.encode()).hexdigest(),
            "revision_sha256": hashlib.sha256(revised.encode()).hexdigest(),
            "scope": "Checks exact text and line positions, not page layout, scientific truth or adequacy of the response."}


def letter(report, role):
    if role not in report["by_role"]:
        raise ValueError("select one known source_role")
    rows = report["by_role"][role]
    if not all(action.get("response") for row in rows for action in row["actions"]):
        raise ValueError(f"{role}: unresolved actions or manuscript mismatch; use the internal report to finish")
    lines = [f"# Response to {role}"]
    for row in rows:
        lines += ["", f"## {row['source_comment_id']}", "", "> " + row["verbatim_comment"].replace("\n", "\n> ")]
        for action in row["actions"]:
            lines.extend(["", action["response"]])
            if action.get("revised_text"):
                lines.extend(["", f"{action['location']}:", "", "> " + action["revised_text"].replace("\n", "\n> ")])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tracker", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--tracked", type=Path, help="use original and final text from one DOCX")
    parser.add_argument("--role", help="export a checked Markdown letter for only this role instead of the internal JSON report")
    args = parser.parse_args()
    if args.tracked:
        if args.before or args.after or args.tracked.suffix.lower() != ".docx":
            parser.error("use one tracked DOCX or two separate files")
        args.before = args.after = args.tracked
    elif not args.before or not args.after:
        parser.error("supply both versions or --tracked FILE.docx")
    if args.output.resolve() in {p.resolve() for p in (args.tracker, args.before, args.after)}:
        parser.error("use a separate output file")
    try:
        packet = json.loads(args.tracker.read_text(encoding="utf-8-sig"))
        if any(p.suffix.lower() == ".docx" for p in (args.before,args.after)):
            folder = Path(__file__).resolve().parents[2]/"zju-scientific-writing"/"scripts"
            if not (folder/"manuscript_source.py").is_file():
                raise ValueError("DOCX comparison requires sibling zju-scientific-writing")
            sys.path.insert(0, str(folder))
            from manuscript_source import read_manuscript
            a, loc_a, old = read_manuscript(args.before, "original" if args.tracked else "final")
            b, loc_b, new = read_manuscript(args.after)
            if args.tracked and not old["tracked_elements"]:
                raise ValueError("no tracked text; supply two separate versions")
            a, b = (value.replace("\r\n","\n").replace("\r","\n") for value in (a,b))
        else:
            old = None
            a, b = [p.read_text(encoding="utf-8-sig") for p in (args.before, args.after)]
        report = reconcile(packet, a, b)
        if old:
            report["inputs"] = {"before":old,"after":new}
            for groups in report["by_role"].values():
                for group in groups:
                    for action in group["actions"]:
                        if "change" in action:
                            for key, loc in (("original",loc_a),("revision",loc_b)):
                                for match in action["change"][key]["matches"]:
                                    match["locations"] = loc[match["start_line"]-1:match["end_line"]]
        result = letter(report, args.role) if args.role else json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        args.output.write_text(result, encoding="utf-8")
        print(json.dumps({"output": args.output.name, "role": args.role, "can_assemble_all": report["can_assemble_all"]}))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
