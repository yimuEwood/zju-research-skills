#!/usr/bin/env python3
"""Score only the deterministic local command finder on supplied query-to-action pairs."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT/"evals/fixtures/action-discovery-v1.json"


def evaluate(root=ROOT, fixture=FIXTURE):
    target = root/"skills/zju-research-director/scripts/find_actions.py"
    spec = importlib.util.spec_from_file_location("discovery_actions",target)
    actions = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(actions)
    cases = json.loads(fixture.read_text(encoding="utf-8-sig"))["queries"]
    if not cases or len({c["query"] for c in cases}) != len(cases):
        raise ValueError("supply distinct test queries")
    results = []
    for case in cases:
        found = actions.find(case["query"])["actions"]
        keys = [r["key"] for r in found if r["available"]]
        rank = keys.index(case["expected"])+1 if case["expected"] in keys else None
        results.append({**case,"rank":rank, "top_three":keys[:3]})
    return {"scope":"Local 'find' on development examples; not blind and not scientific answer quality.",
            "queries":len(results),"top_1":sum(r["rank"]==1 for r in results),
            "top_3":sum(r["rank"] in (1,2,3) for r in results),
            "no_result":sum(not r["top_three"] for r in results),"results":results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",default=ROOT,type=Path,help="trusted local checkout containing the finder")
    parser.add_argument("--cases",default=FIXTURE,type=Path)
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    data = evaluate(args.root,args.cases)
    if args.output:
        if args.output.resolve()==args.cases.resolve():
            parser.error("output must not replace the queries")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in data.items() if k!="results"}))


if __name__=="__main__":
    main()
