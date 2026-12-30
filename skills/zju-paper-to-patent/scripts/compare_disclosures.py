#!/usr/bin/env python3
"""Compare technical features against one dated source at a time, without legal inference."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from audit_claim_map import audit
from separate_prior_art import separate
from validate_feature_ledger import EXACT_ANCHOR


def compare(claim_map, sources):
    if not isinstance(claim_map, dict) or not isinstance(sources, dict):
        raise ValueError("supply a claim map and a dated source inventory")
    structure = audit(claim_map)
    dates = separate(sources)
    if not structure["valid"] or not dates["valid"]:
        raise ValueError(str(structure["findings"] + dates["findings"]))
    for row in claim_map["claims"]:
        parents = row.get("parent_claim_ids", [])
        if not isinstance(parents, list) or len(parents) > 1:
            raise ValueError("expand alternative parent branches into separate technical variants before comparison")
    features = {f["feature_id"]: f for f in claim_map["features"]}
    lanes = {key: lane for lane, records in dates["lanes"].items() for key in records}
    rows = []
    for candidate in sources["candidate_records"]:
        rid = candidate["record_id"]
        lane = lanes[rid]
        if not candidate.get("source_id"):
            raise ValueError("candidate needs a stable source_id")
        annotations = candidate.get("feature_evidence", {})
        matches = candidate.get("matched_feature_ids", [])
        if (not isinstance(annotations, dict) or not isinstance(matches, list)
                or not all(isinstance(v, str) and v.strip() for v in matches)
                or (set(annotations) | set(matches)) - set(features)):
            raise ValueError(f"{rid}: unknown or malformed feature references")
        if set(annotations) - set(matches):
            raise ValueError(f"{rid}: attach source locations only to the matching features")
        located = {}
        for fid in matches:
            entry = annotations.get(fid)
            if entry is None:
                continue
            if not isinstance(entry, dict) or not isinstance(entry.get("anchor"), str):
                raise ValueError(f"{rid}/{fid}: require an anchor and supporting excerpt")
            if not EXACT_ANCHOR.search(entry["anchor"]) or not str(entry.get("excerpt") or "").strip():
                raise ValueError(f"{rid}/{fid}: require a precise anchor and excerpt")
            located[fid] = entry
        for cid in structure["claim_order"]:
            required = structure["feature_closure"][cid]
            found = [key for key in required if key in located]
            rows.append({"claim_id": cid, "source_id": candidate["source_id"], "record_id": rid,
                         "lane": lane, "publication_date": candidate.get("publication_date"),
                         "required_feature_ids": required,
                         "located": {fid: located[fid] for fid in found},
                         "unlocated_matches": [key for key in required if key in matches and key not in found],
                         "not_mapped": [key for key in required if key not in matches],
                         "all_locations_supplied": len(found) == len(required),
                         "same_day_review": candidate.get("publication_date") == dates["critical_date"]})
    review = [dict(claim_id=r["claim_id"], record_id=r["record_id"]) for r in rows
              if r["lane"] == "prior_art_candidate" and r["all_locations_supplied"] and not r["same_day_review"]]
    return {"schema_version": "1.0", "critical_date": dates["critical_date"], "comparisons": rows,
            "single_record_review_queue": review,
            "scope": "Compares supplied mappings only. No merging sources, interpreting disclosures, or assessing legal effect."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claims", type=Path, required=True)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in {args.claims.resolve(), args.sources.resolve()}:
        parser.error("use a separate output path")
    try:
        result = compare(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.claims, args.sources)))
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"comparisons": len(result["comparisons"]), "review_queue": result["single_record_review_queue"]}))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
