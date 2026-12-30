#!/usr/bin/env python3
"""Developer checks of statistical triage. These are public, designed examples, not blind evidence."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evals" / "fixtures"


def numerical_cases():
    """Closed-form special cases, not calls to the same SciPy functions being tested."""
    for i in range(12):
        x = 0.4 + i * .19
        c = .15 + i * .058
        sign = -1 if i % 2 else 1
        for name, value, p in (
            ("t(1)", sign*x, 1 - 2 * math.atan(x) / math.pi),
            ("F(2, 2)", x, 1 / (1+x)),
            ("χ²(2)", x, math.exp(-x/2)),
            ("r(2)", sign*c, 1-c),
            ("z", sign*x, math.erfc(x/math.sqrt(2))),
        ):
            for changed in (False, True):
                shown = p if not changed else p + (.25 if p < .5 else -.25)
                tail = "双侧 " if name[0] in "trz" else ""
                text = f"{tail}{name} = {value:.4f}，P = {shown:.4f}"
                yield {"id":f"{name}/{i:02}/{int(changed)}", "text":text, "changed":changed}


def evaluate(root=ROOT):
    path = root/"skills/zju-statistics-audit/scripts/scan_reporting.py"
    spec = importlib.util.spec_from_file_location("statistics_triage", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = []
    for basename in ["statistics-defects-20", "statistics-report-controls"]:
        cases = json.loads((DATA/(basename+".json")).read_text(encoding="utf-8-sig"))["cases"]
        for case in cases:
            report = module.scan(case["text"])
            # Absence-of-keyword warnings never count as a detected reporting defect.
            located = [w for w in report["warnings"] if w.get("kind") == "review" and w.get("location")]
            found = sorted({c for w in located for c in w.get("concerns", [w["check"]])})
            expected = case.get("expected_checks", [])
            rows.append({"case":case["id"], "expected":expected, "found":found,
                         "all_expected":set(expected) <= set(found), "exact":set(expected) == set(found)})
    positive = [r for r in rows if r["expected"]]
    controls = [r for r in rows if not r["expected"]]
    numeric = []
    for case in numerical_cases():
        pairs = module.scan(case["text"]).get("test_pairs", [])
        actual = pairs[0]["status"] if len(pairs)==1 else "no_single_pair"
        expected = "review_mismatch" if case["changed"] else "compatible_at_displayed_precision"
        numeric.append({**case, "status":actual, "ok":actual == expected})
    clean = [r for r in numeric if not r["changed"]]
    changed = [r for r in numeric if r["changed"]]
    return {
        "scope":"Public development checks of localized text warnings and formula pairs only. Not blind, not scientific quality.",
        "defect_cases":len(positive), "all_expected":sum(r["all_expected"] for r in positive),
        "exact_label_sets":sum(r["exact"] for r in positive),
        "expected_labels":sum(len(r["expected"]) for r in positive),
        "found_expected_labels":sum(len(set(r["found"]) & set(r["expected"])) for r in positive),
        "control_cases":len(controls), "controls_flagged":sum(bool(r["found"]) for r in controls),
        "unchanged_pairs":len(clean), "compatible_pairs":sum(r["ok"] for r in clean),
        "changed_pairs":len(changed), "detected_changes":sum(r["ok"] for r in changed),
        "triage":rows, "numerical":numeric,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="trusted local checkout with scanner to evaluate")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = evaluate(args.root)
    if args.output:
        if args.output.resolve().is_relative_to(DATA.resolve()):
            parser.error("output belongs outside the fixtures directory")
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in results.items() if k not in {"triage","numerical"}}))


if __name__ == "__main__":
    main()
