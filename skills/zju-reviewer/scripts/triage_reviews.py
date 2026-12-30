#!/usr/bin/env python3
"""Turn already written review reports into a prioritized, reviewer-separated revision queue."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from validate_review_report import validate


def _text(s):
    return isinstance(s, str) and bool(s.strip())


def triage(packet):
    """Cluster only explicitly linked concerns; never pool reviewer-facing letters."""
    reports = packet.get("reports") if isinstance(packet, dict) else None
    if not isinstance(reports, list) or not reports:
        raise ValueError("supply a nonempty reports array")
    items, groups, seen = [], defaultdict(list), set()
    for report in reports:
        if not isinstance(report, dict) or report.get("workflow_version") != "2.0":
            raise ValueError("use workflow_version 2.0 for each report")
        role = report.get("source_role")
        if not _text(role) or role in seen:
            raise ValueError("use one unique source_role per reviewer or editor")
        seen.add(role)
        validated = validate(report)
        if not validated["valid"]:
            raise ValueError(f"{role}: {validated['findings']}")
        for row in report.get("concerns", []):
            for key in ("claim_ids", "evidence_ids", "result_ids", "action_options", "requested_evidence"):
                if not all(_text(x) for x in row[key]):
                    raise ValueError(f"{key} entries must be nonempty strings")
            cid = row["concern_id"]
            if not _text(cid) or not _text(row["concern"]):
                raise ValueError("missing concern text or ID")
            stable_id = json.dumps([role, cid], ensure_ascii=False).encode()
            uid = "REV-" + hashlib.sha256(stable_id).hexdigest()[:16]
            priority = "blocking" if row.get("blocking") else row["severity"]
            # A thematic link warrants side-by-side inspection, not automatic deduplication.
            links = sorted(set(row["claim_ids"]))
            for claim in links:
                groups[(claim, str(row["axis"]))].append(uid)
            verbatim = row.get("verbatim_comment", row["concern"])
            source_comment = row.get("source_comment_id", cid)
            if not _text(verbatim) or not _text(source_comment):
                raise ValueError("need original comment text and identity")
            items.append({
                "comment_id": uid, "source_role": role, "concern_id": cid, "action_id": "A-" + uid,
                "source_comment_id": source_comment, "verbatim_comment": verbatim,
                "origin": "supplied_comment" if "verbatim_comment" in row else "review_report",
                "priority": priority, "claim_ids": links, "result_ids": row["result_ids"],
                "evidence_ids": row["evidence_ids"], "claim_pointer": row["claim_pointer"],
                "evidence_pointer": row["evidence_pointer"], "assessment_boundary": report["assessment_boundary"],
                "requested_action": row["concern"], "action_options": row["action_options"],
                "requested_evidence": row["requested_evidence"], "why_it_matters": row["why_it_matters"],
                "resolution_test": row["resolution_test"], "action_type": "author_input",
                "status": "open", "evidence_status": "pending",
            })
    items.sort(key=lambda r: (("blocking", "major", "minor").index(r["priority"]),
                              r["source_role"], r["concern_id"]))
    return {"workflow_version": "2.0", "items": items,
            "priority_counts": {k: sum(i["priority"] == k for i in items) for k in ("blocking", "major", "minor")},
            "review_together": [{"claim_id": key[0], "axis": key[1], "comment_ids": ids}
                                for key, ids in sorted(groups.items()) if len(ids) > 1],
            "scope": "Internal prioritization only. Group links do not imply reviewer agreement or independent review."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.reviews.resolve() == args.output.resolve():
        parser.error("use a separate tracker file")
    try:
        result = triage(json.loads(args.reviews.read_text(encoding="utf-8-sig")))
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(result["priority_counts"]))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
