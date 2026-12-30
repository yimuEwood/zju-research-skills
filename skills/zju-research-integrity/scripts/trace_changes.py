#!/usr/bin/env python3
"""Trace changed source files to dependent outputs, claims and results across two inventories."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re


HASH = re.compile("[0-9a-fA-F]{64}")
FORWARD = {"feeds", "supports", "produces", "used_by", "rendered_as", "cited_by"}
REVERSE = {"derived_from", "uses", "cites", "depends_on"}
FIELDS = ("derived_from", "supports_results", "supports_claims")


def _list(values):
    if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
        raise ValueError("dependency and claim IDs must be arrays of nonempty strings")
    return sorted(set(values))


def snapshot(payload):
    if not isinstance(payload, dict):
        raise ValueError("need a manifest object")
    items = payload.get("artifacts", payload.get("files"))
    if not isinstance(items, list) or not items:
        raise ValueError("need an artifact list")
    records, edges, uncertain = {}, set(), []
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("expected an artifact object")
        if "artifact_id" not in row and row.get("path") in ("README.md", "data-dictionary.csv") and "files" in payload:
            continue
        key = row.get("artifact_id")
        if not isinstance(key, str) or not key.strip() or key in records:
            raise ValueError("use unique stable artifact IDs")
        digest = str(row.get("sha256") or "")
        if not HASH.fullmatch(digest):
            uncertain.append(key)
        records[key] = {"sha256": digest.lower(), "role": row.get("role", row.get("artifact_class")),
                        "version": row.get("version"), **{field: _list(row.get(field, [])) for field in FIELDS}}
        for parent in records[key]["derived_from"]:
            edges.add((parent, key))
    for link in payload.get("links", []):
        if not isinstance(link, dict):
            raise ValueError("invalid link")
        a, b, rel = link.get("from_id"), link.get("to_id"), link.get("relation")
        if rel in FORWARD:
            edges.add((a, b))
        elif rel in REVERSE:
            edges.add((b, a))
        else:
            raise ValueError(f"declare direction for relation: {rel}")
    if any(a not in records or b not in records for a, b in edges):
        raise ValueError("unresolved artifact dependency")
    if not records:
        raise ValueError("empty manifest")
    return records, edges, uncertain


def trace(previous, current):
    old, edges_a, uncertain_a = snapshot(previous)
    new, edges_b, uncertain_b = snapshot(current)
    reasons = defaultdict(list)
    for key in sorted(set(old) | set(new)):
        if key not in old:
            reasons[key].append("added")
        elif key not in new:
            reasons[key].append("removed")
        else:
            if key in uncertain_a or key in uncertain_b:
                reasons[key].append("unverified_digest")
            if old[key]["sha256"] != new[key]["sha256"]:
                reasons[key].append("bytes_changed")
            if any(old[key][field] != new[key][field] for field in (*FIELDS, "version", "role")):
                reasons[key].append("mapping_or_version_changed")
    for child in sorted({b for _, b in edges_a ^ edges_b}):
        reasons[child].append("input_link_changed")
    downstream = defaultdict(set)
    for a, b in edges_a | edges_b:
        downstream[a].add(b)
    paths = defaultdict(list)
    for key in sorted(reasons):
        visited, queue = {key}, deque([[key]])
        while queue:
            path = queue.popleft()
            node = path[-1]
            paths[node].append(path)
            for child in sorted(downstream[node] - visited):
                visited.add(child)
                queue.append(path+[child])
    rows = []
    for key in sorted(paths, key=lambda k: (min(map(len, paths[k])), k)):
        ids = {field: sorted(set(old.get(key, {}).get(field, [])) | set(new.get(key, {}).get(field, [])))
               for field in ("supports_claims", "supports_results")}
        rows.append({"artifact_id": key, "role": (new.get(key) or old[key])["role"],
                     "reasons": reasons.get(key, ["upstream_changed"]), "paths": paths[key],
                     "currently_present": key in new, **ids})
    return {"schema_version": "1.0", "changed_artifact_ids": sorted(reasons), "inspect": rows,
            "result_ids_to_recheck": sorted({rid for r in rows for rid in r["supports_results"]}),
            "claim_ids_to_recheck": sorted({cid for r in rows for cid in r["supports_claims"]}),
            "unaffected_by_declared_links": sorted(set(new) - set(paths)),
            "scope": "Supplied manifests and links only. A dependency prompts rechecking; it does not prove an error or misconduct."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in {args.previous.resolve(), args.current.resolve()}:
        parser.error("use a separate report path")
    try:
        result = trace(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.previous, args.current)))
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps({"changed": len(result["changed_artifact_ids"]), "inspect": len(result["inspect"])}))
    except (TypeError, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
