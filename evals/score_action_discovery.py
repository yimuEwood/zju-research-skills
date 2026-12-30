#!/usr/bin/env python3
"""Score only the deterministic local command finder on supplied query-to-action pairs."""
from __future__ import annotations

import argparse
from collections import defaultdict
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT/"evals/fixtures/action-discovery-v1.json"


def evaluate(root=ROOT, fixture=FIXTURE, *, legacy=False, specialists=False):
    target = root/"skills/zju-research-director/scripts/find_actions.py"
    spec = importlib.util.spec_from_file_location("discovery_actions",target)
    actions = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(actions)
    if legacy:
        cases = [{"id":row["id"], "expected":row["skill"], "query":row["prompt"]}
                 for filename in ("cases.json","expansion-cases.json")
                 for row in json.loads((ROOT/"evals"/filename).read_text(encoding="utf-8-sig"))["cases"]]
    else:
        cases = json.loads(fixture.read_text(encoding="utf-8-sig"))["queries"]
    if not cases or len({c["query"] for c in cases}) != len(cases):
        raise ValueError("supply distinct test queries")
    results = []
    for case in cases:
        response = actions.find(case["query"])
        found = response.get("skills", response["actions"]) if specialists else response["actions"]
        field = "skill" if legacy else "key"
        keys = list(dict.fromkeys(r[field] for r in found if r["available"]))
        rank = keys.index(case["expected"])+1 if case["expected"] in keys else None
        results.append({**case,"rank":rank, "top_three":keys[:3]})
    breakdown = defaultdict(list)
    for row in results:
        breakdown[row["expected"]].append(row["rank"])
    return {"scope":"Local 'find' on public examples; not blind and not scientific answer quality.",
            "target":("specialist suggestion (fallback: action owner)" if specialists else
                      "first distinct action owner" if legacy else "action key"),
            "queries":len(results),"top_1":sum(r["rank"]==1 for r in results),
            "top_3":sum(r["rank"] in (1,2,3) for r in results),
            "by_target":{k:{"cases":len(rs),"top_1":rs.count(1),"top_3":sum(v in (1,2,3) for v in rs)}
                         for k,rs in sorted(breakdown.items())},
            "no_result":sum(not r["top_three"] for r in results),"results":results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",default=ROOT,type=Path,help="trusted local checkout containing the finder")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--cases",default=FIXTURE,type=Path)
    which.add_argument("--legacy",action="store_true",help="test selection of the intended skill on the 190 older single-skill prompts")
    parser.add_argument("--specialists",action="store_true",help="score skill hints; use action owners on older versions")
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    if args.specialists and not args.legacy:
        parser.error("--specialists requires --legacy")
    data = evaluate(args.root,args.cases,legacy=args.legacy,specialists=args.specialists)
    if args.output:
        if args.output.resolve()==args.cases.resolve():
            parser.error("output must not replace the queries")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in data.items() if k not in {"results","by_target"}}))


if __name__=="__main__":
    main()
