#!/usr/bin/env python3
"""Trace an observed literature update to affected watch targets without changing their status."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict, deque
from pathlib import Path

PRIORITY = ("critical", "high", "important", "routine")
NEXT = {"claim": "zju-reference-audit", "hypothesis": "zju-hypothesis-design",
        "gap": "zju-evidence-synthesis", "seed_record": "zju-fulltext-access",
        "dataset_or_code": "zju-data-availability", "trial_or_protocol": "zju-paper-reader",
        "query": "zju-literature-search"}


def _ids(values):
    if not isinstance(values, list) or any(not isinstance(k, str) or not k.strip() for k in values):
        raise ValueError("target IDs must be a list of nonempty strings")
    return set(values)


def build_digest(update: dict, targets: list[dict]) -> dict:
    if not isinstance(update.get("records"), list) or not isinstance(targets, list):
        raise ValueError("supply the update_monitor_state output and watch_targets")
    index, links = {}, defaultdict(set)
    for target in targets:
        key = target["target_id"]
        if not isinstance(key, str) or not key.strip() or key in index or target.get("target_type") not in NEXT:
            raise ValueError("each watch target requires a unique target_id and a known target_type")
        index[key] = target
        for upstream in _ids(target.get("depends_on", [])):
            links[upstream].add(key)
    if set(links) - set(index):
        raise ValueError(f"unknown upstream targets: {sorted(set(links) - set(index))}")
    queues, unresolved, actions = {}, [], []
    for position, record in enumerate(update["records"], 1):
        handoff = record["downstream_handoff"]
        identity = record.get("identity")
        if not identity or record.get("identity_provisional"):
            unresolved.append({"row": position, "identity": identity, "reason": "verify_identity"})
        if not handoff["actions"]:
            continue
        urgency = handoff["urgency"]
        if urgency not in PRIORITY:
            raise ValueError("unknown handoff urgency")
        direct = _ids(record.get("watch_target_ids", []))
        for group, values in handoff["linked_ids"].items():
            kind = group.removesuffix("_ids")
            for key in _ids(values):
                if key in index and index[key]["target_type"] != kind:
                    raise ValueError(f"{key}: linked ID type does not match watch target")
                direct.add(key)
        for key, target in index.items():
            if identity and target.get("source_identity") == identity:
                direct.add(key)
        for key in sorted(direct - set(index)):
            unresolved.append({"row": position, "identity": identity, "target_id": key, "reason": "unknown_target"})
        direct.intersection_update(index)
        if not direct and urgency in {"critical", "high"}:
            unresolved.append({"row": position, "identity": identity, "reason": "locate_affected_work"})
        queue = deque(sorted(direct))
        paths = {k: [k] for k in queue}
        while queue:
            key = queue.popleft()
            target = index[key]
            kind = target["target_type"]
            row = queues.setdefault(key, {"target_id": key, "target_type": kind, "urgency": urgency,
                                         "review_with": NEXT[kind], "decision_changed_if": target.get("decision_changed_if"),
                                         "triggers": []})
            row["urgency"] = min(row["urgency"], urgency, key=PRIORITY.index)
            row["triggers"].append({"row": position, "identity": identity, "notice_id": record.get("notice_id"),
                                    "path": paths[key], "direct": key in direct})
            for downstream in sorted(links[key]):
                if downstream not in paths:
                    paths[downstream] = paths[key] + [downstream]
                    queue.append(downstream)
        actions.append({"row": position, "identity": identity, "urgency": urgency, "actions": handoff["actions"],
                        "review_target_ids": sorted(paths), "change_class": record["change_class"]})
    ordered = sorted(queues.values(), key=lambda r: (PRIORITY.index(r["urgency"]), r["target_id"]))
    return {"schema_version": "1.0", "profile_id": update.get("profile_id"), "observed_at": update.get("observed_at"),
            "counts": update.get("counts"), "source_status": update.get("source_status"),
            "record_actions": sorted(actions, key=lambda r: PRIORITY.index(r["urgency"])),
            "review_queue": ordered, "unresolved": unresolved,
            "interpretation": "Candidate impacts via declared links. Recheck the notice, source and context before revising any claim."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("update", type=Path)
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.resolve() in {args.update.resolve(), args.profile.resolve()}:
            raise ValueError("output must differ from inputs")
        update = json.loads(args.update.read_text(encoding="utf-8-sig"))
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
        if profile.get("profile_id") != update.get("profile_id"):
            raise ValueError("profile_id mismatch")
        result = build_digest(update, profile["watch_targets"])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0
    except (KeyError, AttributeError, ValueError, TypeError, OSError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
