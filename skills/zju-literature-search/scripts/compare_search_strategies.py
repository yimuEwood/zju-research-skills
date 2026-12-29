#!/usr/bin/env python3
"""Compare executed search portfolios against an explicitly frozen seed set."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be nonempty text")
    return value.strip()


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def canonical_identifier(value: str) -> str:
    value = _text(value, "identifier")
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "doi:", value, flags=re.I)
    if value.startswith("10."):
        value = "doi:" + value
    if ":" not in value:
        raise ValueError("identifiers must carry a namespace such as doi:, pmid:, arxiv:, s2: or record:")
    namespace, body = value.split(":", 1)
    namespace = namespace.casefold()
    body = body.strip()
    if not body:
        raise ValueError("identifier body is empty")
    if namespace == "doi":
        body = body.casefold().rstrip(".,;")
        while body.endswith(")") and body.count(")") > body.count("("):
            body = body[:-1].rstrip(".,;")
        if not re.fullmatch(r"10\.\d{4,9}/\S+", body):
            raise ValueError("invalid DOI identifier")
    elif namespace in {"pmid", "pmcid", "arxiv", "s2", "openalex"}:
        body = body.casefold()
        if namespace == "openalex":
            body = re.sub(r"^https?://openalex\.org/", "", body)
        if (namespace == "pmid" and not re.fullmatch(r"\d+", body)) or not body or re.search(r"\s", body):
            raise ValueError(f"invalid {namespace} identifier")
    elif namespace != "record":
        raise ValueError(f"unsupported identifier namespace: {namespace}")
    return namespace + ":" + body


def identifiers(row: dict) -> set[str]:
    raw = row.get("identifiers", [])
    if not isinstance(raw, list):
        raise ValueError("identifiers must be a list")
    values = [canonical_identifier(item) for item in raw]
    for field, namespace in (("doi", "doi"), ("pmid", "pmid"), ("pmcid", "pmcid"),
                             ("arxiv_id", "arxiv"), ("semantic_scholar_id", "s2"),
                             ("openalex_id", "openalex"), ("record_id", "record")):
        value = row.get(field)
        if value not in (None, ""):
            value = _text(str(value) if field == "pmid" and type(value) is int else value, field)
            if field == "record_id" and re.match(r"^(?:doi|pmid|pmcid|arxiv|s2|openalex):", value, re.I):
                values.append(canonical_identifier(value))
            else:
                qualified = value.casefold().startswith(namespace + ":")
                values.append(canonical_identifier(value if namespace == "doi" or qualified else namespace + ":" + value))
    return set(values)


def compare(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("input must be an object")
    benchmark_id = _text(payload.get("benchmark_id"), "benchmark_id")
    scope = payload.get("frozen_scope")
    if not isinstance(scope, dict) or not scope:
        raise ValueError("frozen_scope must be a nonempty object")
    scope_hash = _hash(scope)
    seeds = payload.get("seeds")
    if not isinstance(seeds, list) or not seeds:
        raise ValueError("seeds must be a nonempty list")
    seed_rows, alias_owner, excluded, seed_names = {}, {}, [], set()
    for seed in seeds:
        if not isinstance(seed, dict):
            raise ValueError("seeds must contain objects")
        seed_id = _text(seed.get("seed_id"), "seed_id")
        if seed_id in seed_names:
            raise ValueError("duplicate seed_id")
        seed_names.add(seed_id)
        if not isinstance(seed.get("in_scope"), bool):
            raise ValueError(f"{seed_id}: declare in_scope true or false")
        aliases = identifiers(seed)
        if not aliases:
            raise ValueError(f"{seed_id}: at least one stable identifier is required")
        for alias in aliases:
            if alias in alias_owner:
                raise ValueError("two benchmark seeds share an identifier; resolve duplicate seeds first")
            alias_owner[alias] = seed_id
        if not seed["in_scope"]:
            excluded.append(seed_id)
            continue
        seed_rows[seed_id] = {"identifiers": sorted(aliases), "stratum": _text(seed.get("stratum", "general"), "stratum")}
    if not seed_rows:
        raise ValueError("benchmark must have at least one in-scope seed")

    runs = payload.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError("runs must be a nonempty list")
    prepared, all_records, parents = {}, [], {}

    def find(identifier):
        parents.setdefault(identifier, identifier)
        root = identifier
        while parents[root] != root:
            root = parents[root]
        while identifier != root:
            previous = parents[identifier]
            parents[identifier] = root
            identifier = previous
        return root

    # A seed with both PMID and DOI already establishes equivalence, even
    # when no individual retrieved row contains both.
    for seed in seeds:
        aliases = sorted(identifiers(seed))
        for alias in aliases:
            parents[alias] = aliases[0]

    for run in runs:
        if not isinstance(run, dict):
            raise ValueError("runs must contain objects")
        run_id = _text(run.get("run_id"), "run_id")
        if run_id in prepared:
            raise ValueError("duplicate run_id")
        for field in ("source", "query", "retrieved_at"):
            _text(run.get(field), field)
        if run.get("status") not in {"completed", "partial", "failed"}:
            raise ValueError(f"{run_id}: status must be completed, partial, or failed")
        if not isinstance(run.get("scope"), dict) or not run["scope"]:
            raise ValueError(f"{run_id}: executed scope is required")
        records = run.get("records")
        if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
            raise ValueError(f"{run_id}: records must be an array of objects")
        if run["status"] == "failed" and records:
            raise ValueError(f"{run_id}: a run with retained records must be partial, not failed")
        prepared[run_id] = {"run": run, "rows": [], "hits": set(), "identity_missing": 0}
        for position, record in enumerate(records):
            aliases = identifiers(record)
            if not aliases:
                prepared[run_id]["identity_missing"] += 1
                key = f"unresolved:{run_id}:{position}"
                aliases = {key}
            ordered = sorted(aliases)
            representative = find(ordered[0])
            for alias in ordered[1:]:
                other = find(alias)
                if other != representative:
                    lower, upper = sorted((representative, other))
                    parents[upper] = lower
                    representative = lower
            prepared[run_id]["rows"].append(ordered[0])
            all_records.append((run_id, aliases))

    # Merge aliases before assigning seed hits: a later DOI/PMID bridge must count
    # for every run that retrieved the same work, without matching by title.
    component_seed_ids: dict[str, set[str]] = {}
    for alias, seed_id in alias_owner.items():
        if alias in parents:
            component_seed_ids.setdefault(find(alias), set()).add(seed_id)
    if any(len(values) > 1 for values in component_seed_ids.values()):
        raise ValueError("retrieved identity links collapse different benchmark seeds")
    for run_id, aliases in all_records:
        for identifier in aliases:
            prepared[run_id]["hits"].update(component_seed_ids.get(find(identifier), set()) & set(seed_rows))
    for item in prepared.values():
        item["works"] = {find(identifier) for identifier in item["rows"]}

    portfolios = payload.get("portfolios")
    if not isinstance(portfolios, list) or not portfolios:
        raise ValueError("portfolios must be a nonempty list")
    reports, portfolio_names, portfolio_sets = [], set(), {}
    denominator = len(seed_rows)
    for portfolio in portfolios:
        if not isinstance(portfolio, dict):
            raise ValueError("portfolios must contain objects")
        pid = _text(portfolio.get("portfolio_id"), "portfolio_id")
        run_ids = portfolio.get("run_ids")
        if pid in portfolio_names:
            raise ValueError("duplicate portfolio_id")
        portfolio_names.add(pid)
        if not isinstance(run_ids, list) or not run_ids or any(not isinstance(x, str) for x in run_ids) or len(set(run_ids)) != len(run_ids) or any(x not in prepared for x in run_ids):
            raise ValueError(f"{pid}: run_ids must be unique existing run IDs")
        hits = set().union(*(prepared[r]["hits"] for r in run_ids))
        works = set().union(*(prepared[r]["works"] for r in run_ids))
        incomplete = sorted(r for r in run_ids if prepared[r]["run"]["status"] != "completed")
        mismatched = sorted(r for r in run_ids if _hash(prepared[r]["run"]["scope"]) != scope_hash)
        contributions = []
        for run_id in sorted(run_ids):
            item = prepared[run_id]
            other_hits = set().union(*(prepared[r]["hits"] for r in run_ids if r != run_id))
            other_works = set().union(*(prepared[r]["works"] for r in run_ids if r != run_id))
            contributions.append({"run_id": run_id, "source": item["run"]["source"],
                "status": item["run"]["status"], "retrieved_rows": len(item["rows"]),
                "unique_records": len(item["works"]), "identity_missing_rows": item["identity_missing"],
                "matched_seed_ids": sorted(item["hits"]),
                "unique_seed_ids_lost_if_removed": sorted(item["hits"] - other_hits),
                "unique_record_count_lost_if_removed": len(item["works"] - other_works)})
        strata = []
        for stratum in sorted({row["stratum"] for row in seed_rows.values()}):
            members = {seed_id for seed_id, row in seed_rows.items() if row["stratum"] == stratum}
            strata.append({"stratum": stratum, "matched": len(members & hits), "total": len(members),
                           "missed_seed_ids": sorted(members - hits)})
        reports.append({"portfolio_id": pid, "run_ids": sorted(run_ids), "unique_records": len(works),
            "matched_seed_ids": sorted(hits), "missed_seed_ids": sorted(set(seed_rows) - hits),
            "observed_seed_recall": len(hits) / denominator, "seed_denominator": denominator,
            "incomplete_run_ids": incomplete, "scope_mismatch_run_ids": mismatched,
            "comparison_ready": not incomplete and not mismatched, "strata": strata,
            "leave_one_run_out": contributions})
        portfolio_sets[pid] = (hits, works)
    baseline = payload.get("baseline_portfolio_id")
    if baseline is not None and baseline not in portfolio_names:
        raise ValueError("baseline_portfolio_id must reference a declared portfolio")
    comparisons = []
    if baseline:
        base_hits, base_works = portfolio_sets[baseline]
        base_ready = next(row["comparison_ready"] for row in reports if row["portfolio_id"] == baseline)
        for row in reports:
            pid = row["portfolio_id"]
            if pid == baseline:
                continue
            hits, works = portfolio_sets[pid]
            comparisons.append({"baseline": baseline, "candidate": pid,
                "comparison_ready": base_ready and row["comparison_ready"],
                "seed_ids_gained": sorted(hits - base_hits), "seed_ids_lost": sorted(base_hits - hits),
                "observed_seed_recall_difference": (len(hits) - len(base_hits)) / denominator,
                "shared_record_count": len(works & base_works),
                "candidate_only_record_count": len(works - base_works),
                "baseline_only_record_count": len(base_works - works)})
    return {"schema_version": "1.0", "benchmark_id": benchmark_id, "input_sha256": _hash(payload),
            "benchmark_sha256": _hash({"scope": scope, "seeds": seeds}),
            "frozen_scope_sha256": scope_hash, "seed_denominator": denominator,
            "excluded_seed_ids": sorted(excluded), "portfolios": sorted(reports, key=lambda x: x["portfolio_id"]),
            "comparisons": sorted(comparisons, key=lambda x: x["candidate"]),
            "interpretation": "Coverage of the supplied benchmark seeds, not total literature recall or scientific quality. Off-scope/partial runs cannot establish a completed comparison; unmatched records are not false positives."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.output and args.output.resolve() == args.input.resolve():
            raise ValueError("output must differ from input")
        result = compare(json.loads(args.input.read_text(encoding="utf-8-sig")))
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    except (ValueError, TypeError, OSError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
