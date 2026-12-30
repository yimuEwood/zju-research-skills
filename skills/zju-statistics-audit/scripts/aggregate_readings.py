"""Reduce declared technical readings to analysis units. Called before model fitting."""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from decimal import Decimal, InvalidOperation

MISSING = {"", "na", "n/a", "nan", "none", "null", "."}


def _id(value, context):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)) or str(value).strip().casefold() in MISSING:
        raise ValueError(f"{context}: missing identifier")
    return str(value).strip()


def aggregate(rows, handoff, data_hash):
    """Use one explicitly defined outcome at a time and retain every contributing row."""
    plan = handoff["technical_readings"]
    if plan["data_sha256"] != data_hash:
        raise ValueError("raw data hash does not match the experiment handoff")
    outcome = plan["outcome_id"]
    if outcome not in handoff["outcome_ids"]:
        raise ValueError("unknown outcome_id")
    aggregation = handoff["repeats"]["technical_replicate_aggregation"]
    if aggregation not in {"mean", "median"}:
        raise ValueError("explicit technical_replicate_aggregation mean or median required")
    paired = handoff["repeated_measures"]
    if type(paired) is not bool or (paired and plan.get("design") != "paired") or (not paired and plan.get("design") != "independent"):
        raise ValueError("only explicit independent or two-condition paired designs are supported")
    if str(handoff["hierarchy"]["blocking_or_nesting"]).casefold() not in {"none", "not_applicable"}:
        raise ValueError("resolve clustering, nesting and blocking before choosing an analysis unit")
    unit, group, read, value = [_id(plan[k], k) for k in
                                ("experimental_unit_column", "group_column", "reading_id_column", "value_column")]
    if len({unit, group, read, value}) != 4:
        raise ValueError("each column must have a distinct role")
    conditions = plan["groups"]
    if not isinstance(conditions, list) or len(conditions) != 2:
        raise ValueError("declare two ordered groups: reference and comparison")
    ref, comp = [_id(v, "group") for v in conditions]
    if ref == comp:
        raise ValueError("reference and comparison must differ")
    expected, minimum = plan["expected_readings"], plan.get("minimum_readings", plan["expected_readings"])
    if any(type(v) is not int or v < 1 for v in (expected, minimum)) or minimum > expected:
        raise ValueError("expected_readings and minimum_readings must be positive ordered integers")
    constants = plan.get("constant_columns", [])
    if not isinstance(constants, list) or any(not isinstance(v, str) or not v for v in constants):
        raise ValueError("constant_columns must be column names")
    expected_constants = plan.get("expected_constants", {})
    if not isinstance(expected_constants, dict) or set(expected_constants) - set(constants):
        raise ValueError("expected_constants must bind declared constant_columns")
    constants_seen, by_cell, units = {}, defaultdict(dict), defaultdict(set)
    for row_no, row in enumerate(rows, 1):
        sample, condition, reading = [_id(row.get(k), f"record {row_no}: {k}") for k in (unit, group, read)]
        if condition not in (ref, comp):
            raise ValueError(f"record {row_no}: unexpected group {condition}")
        units[sample].add(condition)
        if not paired and len(units[sample]) != 1:
            raise ValueError(f"independent sample {sample} appears in multiple groups")
        for column in constants:
            observed = _id(row.get(column), column)
            if column in expected_constants and observed != _id(expected_constants[column], column):
                raise ValueError(f"record {row_no}: {column} differs from the expected endpoint or scale")
            if constants_seen.setdefault(column, observed) != observed:
                raise ValueError(f"{column} varies; split endpoints, time points or units explicitly")
        cell = by_cell[sample, condition]
        if reading in cell:
            raise ValueError(f"duplicate reading {reading} for {sample} in {condition}")
        if value not in row or isinstance(row[value], bool):
            raise ValueError(f"record {row_no}: missing or invalid {value} column")
        raw = row[value]
        text = "" if raw is None else str(raw).strip()
        try:
            number = None if text.casefold() in MISSING else Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"record {row_no}: invalid reading") from exc
        if number is not None and (not number.is_finite() or not math.isfinite(float(number))
                                   or (number and float(number) == 0)):
            raise ValueError(f"record {row_no}: nonfinite value or outside numeric range")
        cell[reading] = {"record": row_no, "reading_id": reading, "value": number}

    if not units or {k[1] for k in by_cell} != {ref, comp}:
        raise ValueError("observations from both groups are required")
    if paired and any(len(values) != 2 for values in units.values()):
        raise ValueError("incomplete pair; review missingness before aggregation")
    table, lineage = [], []
    for (sample, condition), readings in sorted(by_cell.items()):
        valid = [r["value"] for r in readings.values() if r["value"] is not None]
        if len(readings) > expected or len(valid) < minimum:
            raise ValueError(f"{sample}/{condition}: {len(valid)} usable of {len(readings)} rows, expected {minimum}..{expected}")
        # Convert once per unit. Summing binary floats first can split equal decimal
        # means into different ranks, changing tie corrections in sensitivity tests.
        center = statistics.mean(valid) if aggregation == "mean" else statistics.median(valid)
        result = float(center)
        if center and not result:
            raise ValueError(f"{sample}/{condition}: summary outside numeric range")
        table.append({unit: sample, group: condition, value: result})
        source = [dict(r, value=None if r["value"] is None else float(r["value"])) for r in readings.values()]
        lineage.append({"output_record": len(table), "unit_id": sample, "group": condition,
                        "readings": source, "valid": len(valid),
                        "missing": expected-len(valid), "sd": float(statistics.stdev(valid)) if len(valid) > 1 else None})
    return {"schema_version": "1.0", "bundle_type": "experimental-unit-table",
            "study_id": handoff["study_id"], "experiment_id": handoff["experiment_id"],
            "outcome_id": outcome, "data_sha256": data_hash, "aggregation": aggregation,
            "analysis_contract": handoff["analysis_contract"], "design": plan["design"],
            "effect_order": {"reference": ref, "comparison": comp},
            "mapping": {"experimental_unit_column": unit, "group_column": group, "value_column": value},
            "unit": _id(plan["unit"], "unit"), "constants": constants_seen,
            "counts": {"raw_rows": len(rows), "experimental_units": len(units), "analysis_rows": len(table),
                       "missing_readings": sum(r["missing"] for r in lineage)},
            "rows": table, "lineage": lineage}

def main() -> int:
    import argparse
    import json
    from pathlib import Path
    from execute_analysis import load_rows, sha256_file

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() != ".json" or args.output.resolve() in {args.data.resolve(), args.handoff.resolve()}:
            raise ValueError("choose a new JSON path for the unit table")
        handoff = json.loads(args.handoff.read_text(encoding="utf-8-sig"))
        packet = aggregate(load_rows(args.data), handoff, sha256_file(args.data))
        packet["handoff_sha256"] = sha256_file(args.handoff)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(packet, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        print(json.dumps(packet["counts"]))
        return 0
    except (ValueError, TypeError, OSError, KeyError, AttributeError, ArithmeticError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
