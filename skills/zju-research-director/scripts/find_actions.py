#!/usr/bin/env python3
"""Find local research actions by Chinese or English keywords and check their input contracts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
REFS = Path(__file__).resolve().parents[1] / "references"


def catalog():
    actions = json.loads((REFS / "local-actions.json").read_text(encoding="utf-8"))["actions"]
    skills = json.loads((REFS / "capability-registry.yaml").read_text(encoding="utf-8"))["skills"]
    keys = set()
    for action in actions:
        name, filename = action["skill"], action["script"]
        if (not re.fullmatch(r"zju-[a-z0-9-]+", name) or not re.fullmatch(r"[a-z0-9_]+\.py", filename)
                or action["key"] in keys):
            raise ValueError("invalid entry or duplicate key in local-actions.json")
        keys.add(action["key"])
        path = (ROOT / name / "scripts" / filename).resolve()
        record = skills.get(name, {})
        if name != "zju-research-director" and action["output"] not in record.get("produces", []):
            raise ValueError(f"unregistered output: {action['output']}")
        action["path"] = str(path)
        action["available"] = path.is_relative_to(ROOT) and path.is_file()
        action["required_input_groups"] = record.get("fast_required_input_groups_by_output", {}).get(action["output"], [])
        action["human_gates"] = record.get("required_human_gates", [])
    return actions


def find(query, available_inputs=None):
    """Exact key beats fuzzy hints. Never guess a multi-stage plan from text alone."""
    q = query.strip().casefold()
    rows = []
    for item in catalog():
        exact = q in {item[f].casefold() for f in ("key", "label", "output", "script")}
        terms = [item["label"], item["key"], item["output"], item["skill"], *item["tags"].split()]
        words = set(t.casefold() for t in terms)
        score = sum(min(len(t), 10) for t in words if t in q)
        if exact:
            score = 10000
        elif q and any(q in x for x in words):
            score += len(q)
        if q and not score:
            continue
        if available_inputs is not None:
            item["missing_input_groups"] = [g for g in item["required_input_groups"]
                                            if not set(g).intersection(available_inputs)]
        rows.append((score, item))
    rows.sort(key=lambda pair: -pair[0])
    if rows and rows[0][0] == 10000:
        rows = [r for r in rows if r[0] == 10000]
    return {"query": query, "actions": [x for _, x in rows], "execution_claim": "not_executed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--have", action="append", help="available input type; repeat for multiple types")
    args = parser.parse_args()
    print(json.dumps(find(args.query, args.have), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
