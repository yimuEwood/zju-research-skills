#!/usr/bin/env python3
"""Apply an existing discrimination plan to observed outcomes. Never fit the rule to the data."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("finite JSON numbers are required")
    return value


def _id(item, field):
    key = item.get(field)
    if not isinstance(key, str) or not key.strip():
        raise ValueError(f"missing {field}")
    return key


def _intersects(region, lower, upper):
    left, right = region.get("lower"), region.get("upper")
    return (left is None or upper > left or (upper == left and region.get("include_lower", True))) and (
        right is None or lower < right or (lower == right and region.get("include_upper", True)))


def _contains(region, lower, upper):
    return _intersects(region, lower, lower) and _intersects(region, upper, upper)


def _validate(rule, hypotheses):
    kind = rule["kind"]
    if kind not in ("interval", "categorical"):
        raise ValueError("use interval or categorical")
    for field in ("rule_id", "outcome_id"):
        _id(rule, field)
    if kind == "interval":
        _id(rule, "unit")
        if not 0 < _number(rule["confidence_level"]) < 1:
            raise ValueError("invalid confidence level")
    regions = rule["regions"]
    if not isinstance(regions, list) or not regions:
        raise ValueError("supply at least one decision region")
    names, codes = set(), set()
    for region in regions:
        key = _id(region, "region_id")
        if key in names:
            raise ValueError("duplicate region_id")
        names.add(key)
        _id(region, "next_action")
        states = region["hypotheses"]
        if set(states) != hypotheses or set(states.values()) - {"consistent", "weakened", "unresolved"}:
            raise ValueError("each region must address every competing hypothesis")
        if kind == "categorical":
            code = _id(region, "code")
            if code in codes:
                raise ValueError("duplicate outcome code")
            codes.add(code)
            continue
        for edge in ("lower","upper"):
            if region.get(edge) is not None:
                _number(region[edge])
            if type(region.get("include_" + edge, True)) is not bool:
                raise ValueError("endpoint inclusion must be boolean")
        if region.get("lower") is not None and region.get("upper") is not None:
            if region["upper"] < region["lower"] or not _contains(region, region["lower"], region["lower"]) and region["lower"] == region["upper"]:
                raise ValueError("empty or reversed interval")
    if kind == "interval":
        ordered = sorted(regions, key=lambda r: r["lower"] if r.get("lower") is not None else -math.inf)
        for left, right in zip(ordered, ordered[1:]):
            if left.get("upper") is None or right.get("lower") is None or left["upper"] > right["lower"] or (
                left["upper"] == right["lower"] and left.get("include_upper", True) and right.get("include_lower", True)
            ):
                raise ValueError("overlapping decision regions, including a shared closed endpoint")
    return regions


def evaluate(plan, observation, registry=None):
    eid = _id(observation, "experiment_id")
    matches = [e for e in plan["experiments"] if e["experiment_id"] == eid]
    if len(matches) != 1:
        raise ValueError("experiment_id must identify one planned experiment")
    experiment = matches[0]
    hypothesis_ids = experiment["hypothesis_ids"]
    if not isinstance(hypothesis_ids, list) or len(set(hypothesis_ids)) < 2 or len(set(hypothesis_ids)) != len(hypothesis_ids):
        raise ValueError("need at least two distinct hypothesis_ids")
    rule = experiment["decision_table"]
    regions = _validate(rule, set(hypothesis_ids))
    if observation["rule_id"] != rule["rule_id"]:
        raise ValueError("observation refers to a different rule")
    base = {"schema_version":"1.0","experiment_id":eid,"rule_id":rule["rule_id"],
            "outcome_id":rule["outcome_id"],"source_anchor":_id(observation,"source_anchor"),
            "rule_sha256":hashlib.sha256(json.dumps(rule, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest(),
            "hypotheses":{h:"unresolved" for h in hypothesis_ids}, "region_id":None,
            "planning_status":plan.get("design_stage","not_documented"),
            "interpretation":"Application of supplied rules only. Neither a probability nor independent verification of prespecification."}
    check = observation.get("manipulation_check")
    if check not in ("passed","failed","unknown","not_applicable"):
        raise ValueError("manipulation_check must be explicit")
    if check in ("failed","unknown"):
        return {**base,"status":"measurement_unresolved","next_action":"Check manipulation or instrument validity first."}
    if registry is not None:
        if any(k in observation for k in ("estimate","unit","ci","code")):
            raise ValueError("do not mix registry and copied measurements")
        if _id(plan,"study_id") != registry["study_id"]:
            raise ValueError("wrong study")
        rid = _id(observation,"result_id")
        rows = [r for r in registry["results"] if r.get("result_id") == rid]
        if len(rows) != 1 or rows[0].get("status") != "verified":
            raise ValueError("one verified result is required")
        row = rows[0]
        if _id(rule,"analysis_id") != row.get("analysis_id"):
            raise ValueError("wrong analysis")
        for key in ("reference_group","comparison_group"):
            if key in rule and rule[key] != row.get("execution_binding",{}).get(key):
                raise ValueError("comparison direction mismatch")
        base.update(result_id=rid, registry_version=_id(registry,"registry_version"))
    else:
        row = observation
    if row.get("outcome_id") != rule["outcome_id"]:
        raise ValueError("outcome_id mismatch")
    if rule["kind"] == "interval":
        ci = row["ci"]
        if ci["level"] != rule["confidence_level"] or row["unit"] != rule["unit"]:
            raise ValueError("unit or interval level differs from the rule")
        lo, hi = _number(ci["lower"]), _number(ci["upper"])
        if not lo <= _number(row["estimate"]) <= hi:
            raise ValueError("point estimate must lie inside the interval")
        candidates = [r for r in regions if _intersects(r, lo, hi)]
        selected = [r for r in candidates if _contains(r, lo, hi)]
        base.update(estimate=row["estimate"], ci=ci, unit=row["unit"])
    else:
        base["code"] = _id(row,"code")
        candidates = selected = [r for r in regions if r["code"] == row["code"]]
    base["candidate_region_ids"] = [r["region_id"] for r in candidates]
    if len(selected) != 1:
        return {**base,"status":"inconclusive","next_action":rule.get("inconclusive_action","Review uncertainty and uncovered outcomes.")}
    region = selected[0]
    return {**base,"status":"classified" if set(region["hypotheses"].values()) != {"unresolved"} else "inconclusive",
            "region_id":region["region_id"],"hypotheses":region["hypotheses"],"next_action":region["next_action"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--observation", type=Path, required=True)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        paths = (args.plan, args.observation, args.registry)
        if args.output.resolve() in {p.resolve() for p in paths if p}:
            raise ValueError("output must differ from inputs")
        report = evaluate(*(json.loads(p.read_text(encoding="utf-8-sig")) if p else None for p in paths))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        return 0
    except (KeyError, ValueError, TypeError, OSError, AttributeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
