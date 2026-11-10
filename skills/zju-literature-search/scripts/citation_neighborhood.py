#!/usr/bin/env python3
"""Search Semantic Scholar, resolve seeds, and export a bounded citation graph.

Original implementation informed by K-Dense paper-lookup 2.4 and the official
Academic Graph API. Uses the existing bounded transport; recorded mode is offline.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx


_spec = importlib.util.spec_from_file_location("zju_citation_transport", Path(__file__).with_name("query_providers.py"))
assert _spec and _spec.loader
_transport = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_transport)
ProviderError = _transport.ProviderError
BASE = "https://api.semanticscholar.org/graph/v1/paper"
FIELDS = "paperId,externalIds,title,authors,year,venue,abstract,url,citationCount,referenceCount"
EDGE_FIELDS = FIELDS + ",contexts,intents,isInfluential"
PROVIDER = "semanticscholar"
MAX_SEEDS = 5


def _error(code: str, message: str, exit_code: int = 3) -> ProviderError:
    return ProviderError(code, message, provider=PROVIDER, exit_code=exit_code)


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def normalize_seed(value: str) -> str:
    """Accept explicit identifiers, never guess identity from a title."""
    if not isinstance(value, str):
        raise _error("invalid_seed", "seed must be a string", 2)
    seed = value.strip()
    seed = re.sub(r"^https?://(?:dx\.)?doi\.org/", "DOI:", seed, flags=re.I)
    if seed.startswith("10."):
        seed = "DOI:" + seed
    if re.fullmatch(r"[0-9a-fA-F]{40}", seed):
        return seed.lower()
    if re.fullmatch(r"DOI:10\.\d{4,9}/\S+", seed, re.I):
        return "DOI:" + seed[4:].lower()
    if re.fullmatch(r"(?:PMID|CorpusId):\d+", seed, re.I):
        prefix, identifier = seed.split(":", 1)
        return ("PMID" if prefix.casefold() == "pmid" else "CorpusId") + ":" + identifier
    if re.fullmatch(r"ARXIV:(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", seed, re.I):
        return "ARXIV:" + seed[6:]
    raise _error("invalid_seed", "use a DOI, PMID:, ARXIV:, CorpusId:, or a 40-character Semantic Scholar paper ID", 2)


def _path_id(identifier: str) -> str:
    safe = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~:"
    return "".join(chr(byte) if byte in safe else f"%{byte:02X}" for byte in identifier.encode("utf-8"))


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse_paper(item: Any) -> dict[str, Any] | None:
    if item is None or (isinstance(item, dict) and item.get("paperId") is None):
        return None
    if not isinstance(item, dict) or not re.fullmatch(r"[a-fA-F0-9]{40}", str(item.get("paperId", ""))):
        raise _error("invalid_paper", "paperId must be a Semantic Scholar identifier or null")
    external = item.get("externalIds") or {}
    authors = item.get("authors") or []
    if not isinstance(external, dict) or not isinstance(authors, list):
        raise _error("invalid_paper", "externalIds/authors have an unexpected shape")
    paper_id = item["paperId"].lower()
    record = _transport._record(
        PROVIDER, raw_id=paper_id, title=item.get("title"),
        authors=[author["name"] for author in authors if isinstance(author, dict) and isinstance(author.get("name"), str)],
        year=_count(item.get("year")), venue=item.get("venue"), abstract=item.get("abstract"),
        doi=external.get("DOI"), pmid=external.get("PubMed"), pmcid=external.get("PubMedCentral"),
        landing_url=item.get("url") or f"https://www.semanticscholar.org/paper/{paper_id}",
        cited_by_count=_count(item.get("citationCount")),
    )
    record.update(record_id=f"S2:{paper_id}", semantic_scholar_id=paper_id,
                  arxiv_id=external.get("ArXiv"), reference_count=_count(item.get("referenceCount")))
    # Parentheses can be part of a DOI; do not trim DOI suffix punctuation.
    if isinstance(external.get("DOI"), str):
        record["doi"] = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", external["DOI"].strip(), flags=re.I).lower()
    return record


def _check_seed_identity(identifier: str, paper: dict[str, Any]) -> None:
    if re.fullmatch(r"[0-9a-f]{40}", identifier):
        matches = identifier == paper["semantic_scholar_id"]
    elif identifier.startswith("DOI:"):
        matches = identifier[4:] == paper["doi"]
    elif identifier.startswith("PMID:"):
        matches = identifier[5:] == paper["pmid"]
    elif identifier.startswith("ARXIV:"):
        # The Graph API resolves a work, not a precise arXiv revision.
        matches = re.sub(r"v\d+$", "", identifier[6:]) == re.sub(r"v\d+$", "", str(paper["arxiv_id"] or ""))
    else:
        # corpusId is a supported server-side alias and is not requested as a field.
        return
    if not matches:
        raise _error("seed_identity_mismatch", "returned identifiers do not verify the requested seed")


class Source:
    def __init__(self, *, live: bool, snapshot: Path | None, transport: httpx.BaseTransport | None):
        self.live, self.requests = live, []
        self.recorded_at: str | None = None
        self.entries: list[dict[str, Any]] = []
        if not live:
            if snapshot is None:
                raise _error("offline_source_required", "pass --snapshot or enable --live", 2)
            wrapper = json.loads(snapshot.read_text(encoding="utf-8"))
            if not isinstance(wrapper, dict) or wrapper.get("provider") != PROVIDER or not isinstance(wrapper.get("requests"), list):
                raise _error("invalid_snapshot", "snapshot must contain provider=semanticscholar and requests", 2)
            self.entries = wrapper["requests"]
            self.recorded_at = wrapper.get("recorded_at")
        else:
            self.recorded_at = datetime.now(timezone.utc).isoformat()
        self.client = _transport.BoundedHttpClient(transport=transport) if live else None
        if self.client and os.environ.get("S2_API_KEY"):
            self.client.client.headers["x-api-key"] = os.environ["S2_API_KEY"]
        self.delay = live and transport is None
        self.last_request: float | None = None

    def close(self) -> None:
        if self.client:
            self.client.close()

    def fetch(self, endpoint: str, parameters: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.live:
            if self.delay and self.last_request is not None:
                time.sleep(max(0.0, 1.0 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            assert self.client is not None
            payload = self.client.get_json(PROVIDER, endpoint, parameters)
        else:
            matches = [entry for entry in self.entries if isinstance(entry, dict)
                       and entry.get("endpoint") == endpoint and entry.get("parameters") == parameters]
            if len(matches) != 1:
                raise _error("snapshot_request_missing_or_duplicate", "snapshot requires exactly one matching endpoint and parameter set", 2)
            payload = matches[0].get("response")
        if not isinstance(payload, dict) or "error" in payload or ("message" in payload and "paperId" not in payload and "data" not in payload):
            raise _error("invalid_provider_payload", "HTTP 200 response contains an error or lacks structured paper data")
        request = {"endpoint": endpoint, "parameters": parameters, "response": payload}
        self.requests.append(request)
        provenance = {"endpoint": endpoint, "parameters": parameters,
                      "response_sha256": _hash(payload), "retrieved_at": self.recorded_at}
        return payload, provenance

    def write_snapshot(self, path: Path) -> None:
        # Request identity is unique even when multiple aliases resolve to one seed.
        requests = {_hash([item["endpoint"], item["parameters"]]): item for item in self.requests}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema_version": "1.0", "provider": PROVIDER,
                                   "recorded_at": self.recorded_at, "requests": list(requests.values())},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _page(payload: dict[str, Any], offset: int, page_size: int) -> tuple[list[Any], int | None]:
    data, returned = payload.get("data"), payload.get("offset")
    if not isinstance(data, list) or _count(returned) is None or returned != offset or len(data) > page_size:
        raise _error("invalid_page", "page data, offset, or size does not match the request")
    next_offset = payload.get("next")
    if next_offset is not None and (_count(next_offset) is None or next_offset <= offset or not data):
        raise _error("invalid_pagination", "next offset must advance and cannot accompany an empty page")
    return data, next_offset


def run(*, seeds: list[str] | None = None, query: str | None = None, mode: str = "neighborhood",
        direction: str = "both", pages: int = 1, page_size: int = 20, live: bool = False,
        snapshot: Path | None = None, record_snapshot: Path | None = None,
        transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    if mode not in {"search", "lookup", "neighborhood"} or direction not in {"both", "forward", "backward"}:
        raise _error("invalid_mode", "choose search/lookup/neighborhood and forward/backward/both", 2)
    if isinstance(pages, bool) or not isinstance(pages, int) or not 1 <= pages <= 3:
        raise _error("invalid_pages", "pages must be 1..3 per seed and direction", 2)
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 50:
        raise _error("invalid_page_size", "page_size must be 1..50", 2)
    if live and os.environ.get(_transport.LIVE_ENV) != "1":
        raise _error("live_opt_in_required", f"set {_transport.LIVE_ENV}=1 as well as --live", 2)
    if record_snapshot and not live:
        raise _error("invalid_snapshot_recording", "recording requires live mode", 2)
    if mode == "search":
        if not isinstance(query, str) or not query.strip() or seeds:
            raise _error("invalid_query", "search needs --query and no seeds", 2)
        query = query.strip()
    elif query is not None or not seeds or len(seeds) > MAX_SEEDS:
        raise _error("invalid_seeds", "lookup/neighborhood require 1..5 seeds and no query", 2)
    normalized = list(dict.fromkeys(normalize_seed(seed) for seed in seeds or []))
    source = Source(live=live, snapshot=snapshot, transport=transport)
    records: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str], dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    resolved: list[dict[str, str]] = []
    visited: set[str] = set()
    field_observations: dict[str, dict[str, list[dict[str, Any]]]] = {}
    bibliographic_fields = (
        "title", "authors", "year", "venue", "abstract", "doi", "pmid", "pmcid",
        "arxiv_id", "cited_by_count", "reference_count",
    )

    def remember(record: dict[str, Any], provenance: dict[str, Any]) -> None:
        key = record["record_id"]
        if key not in records:
            records[key] = {**record, "provenance": [], "metadata_conflicts": []}
            field_observations[key] = {}
        stored = records[key]
        observations = field_observations[key]
        for field in bibliographic_fields:
            value = record.get(field)
            # Zero counts are actual observations; only absent/empty metadata is missing.
            if value is None or value == "" or value == []:
                continue
            if stored.get(field) is None or stored.get(field) == "" or stored.get(field) == []:
                stored[field] = value
            variants = observations.setdefault(field, [])
            observed = next((item for item in variants if item["value"] == value), None)
            if observed is None:
                observed = {"value": value, "provenance": []}
                variants.append(observed)
            if provenance not in observed["provenance"]:
                observed["provenance"].append(provenance)
        # Keep conflicting observations with their own sources instead of picking the
        # apparently richer response as truth. Repeated equal values only add evidence.
        stored["metadata_conflicts"] = [
            {"field": field, "retained_value": stored[field], "observations": observations[field],
             "resolution": "unresolved_first_observation_retained"}
            for field in bibliographic_fields if len(observations.get(field, [])) > 1
        ]
        if provenance not in stored["provenance"]:
            stored["provenance"].append(provenance)

    def walk(endpoint: str, kind: str, seed: dict[str, Any] | None, total: int | None) -> None:
        offset = 0
        row = {"seed_record_id": seed["record_id"] if seed else None, "direction": kind,
               "reported_total": total, "count_basis": "seed_metadata" if seed else "search_approximate",
               "rows_retrieved": 0, "unique_records": 0, "duplicate_rows": 0, "unresolved_rows": 0,
               "pages_retrieved": 0, "next_offset": 0, "status": "not_started"}
        coverage.append(row)
        seen: set[str] = set()
        for _ in range(pages):
            params: dict[str, Any] = {"fields": FIELDS if kind == "search" else EDGE_FIELDS,
                                      "offset": offset, "limit": page_size}
            if kind == "search":
                params["query"] = query
            try:
                payload, provenance = source.fetch(endpoint, params)
                data, next_offset = _page(payload, offset, page_size)
                if kind == "search":
                    row["reported_total"] = _count(payload.get("total"))
                parsed = []
                for index, item in enumerate(data):
                    if kind != "search" and (not isinstance(item, dict) or ("citingPaper" if kind == "forward" else "citedPaper") not in item):
                        raise _error("invalid_edge", "citation row lacks its paper field")
                    paper = item if kind == "search" else item.get("citingPaper" if kind == "forward" else "citedPaper") if isinstance(item, dict) else False
                    record = parse_paper(paper)
                    if kind != "search" and isinstance(item, dict):
                        for field in ("contexts", "intents"):
                            if item.get(field) is not None and (not isinstance(item[field], list) or not all(isinstance(v, str) for v in item[field])):
                                raise _error("invalid_edge", f"{field} must be a string array")
                    parsed.append((index, item, record))
                # Only commit a page after its complete shape has been checked.
                for index, item, record in parsed:
                    if record is None:
                        unresolved.append({"seed_record_id": row["seed_record_id"], "direction": kind,
                                           "offset": offset + index, "reason": "unresolved_paper_id",
                                           "provider_item": item, "provenance": provenance})
                        row["unresolved_rows"] += 1
                        continue
                    remember(record, provenance)
                    key = record["record_id"]
                    row["duplicate_rows"] += int(key in seen)
                    seen.add(key)
                    if seed is not None:
                        pair = (key, seed["record_id"]) if kind == "forward" else (seed["record_id"], key)
                        if pair not in edges:
                            edges[pair] = {"from_record_id": pair[0], "to_record_id": pair[1], "relation": "cites",
                                           "contexts": [], "intents": [], "observed_from": [], "provenance": []}
                        edge = edges[pair]
                        for field in ("contexts", "intents"):
                            edge[field] = sorted(set(edge[field] + (item.get(field) or [])))
                        origin = {"seed_record_id": seed["record_id"], "direction": kind}
                        if origin not in edge["observed_from"]:
                            edge["observed_from"].append(origin)
                        if provenance not in edge["provenance"]:
                            edge["provenance"].append(provenance)
                row.update(rows_retrieved=row["rows_retrieved"] + len(data), unique_records=len(seen),
                           pages_retrieved=row["pages_retrieved"] + 1, next_offset=next_offset)
                if next_offset is None:
                    row["status"] = "exhausted"
                    if row["unresolved_rows"]:
                        row["status"] = "unresolved_records"
                    elif kind != "search" and total is not None and len(seen) != total:
                        row["status"] = "count_mismatch"
                    break
                row["status"] = "bounded"
                offset = next_offset
            except ProviderError as exc:
                row["status"] = "failed"
                failures.append({**exc.as_dict(), "seed_record_id": row["seed_record_id"], "direction": kind, "offset": offset})
                break

    try:
        if mode == "search":
            walk(BASE + "/search", "search", None, None)
        else:
            for identifier in normalized:
                try:
                    payload, provenance = source.fetch(BASE + "/" + _path_id(identifier), {"fields": FIELDS})
                    seed = parse_paper(payload)
                    if seed is None:
                        raise _error("unresolved_seed", "seed lookup did not resolve a paper ID")
                    _check_seed_identity(identifier, seed)
                    resolved.append({"requested_id": identifier, "record_id": seed["record_id"]})
                    remember(seed, provenance)
                except ProviderError as exc:
                    failures.append({**exc.as_dict(), "requested_id": identifier})
                    continue
                if mode == "lookup" or seed["record_id"] in visited:
                    continue
                visited.add(seed["record_id"])
                if direction in {"backward", "both"}:
                    walk(BASE + "/" + seed["semantic_scholar_id"] + "/references", "backward", seed, seed["reference_count"])
                if direction in {"forward", "both"}:
                    walk(BASE + "/" + seed["semantic_scholar_id"] + "/citations", "forward", seed, seed["cited_by_count"])
    finally:
        try:
            if record_snapshot is not None:
                source.write_snapshot(record_snapshot)
        finally:
            source.close()
    conflict_count = sum(len(record["metadata_conflicts"]) for record in records.values())
    partial = bool(failures or unresolved or conflict_count or any(row["status"] != "exhausted" for row in coverage))
    return {"schema_version": "1.0", "provider": PROVIDER, "mode": mode, "query": query,
            "seeds": resolved, "records": [records[key] for key in sorted(records)],
            "edges": [edges[key] for key in sorted(edges)], "unresolved_records": unresolved,
            "coverage": coverage, "failures": failures,
            "execution": {"mode": "live" if live else "recorded_snapshot", "network_enabled": live,
                          "page_size": page_size, "pages_per_direction": pages,
                          "requests_succeeded": len(source.requests), "partial": partial,
                          "metadata_conflict_count": conflict_count},
            "metadata_merge_policy": "Fill missing fields; retain and report conflicting nonempty observations with their provenance.",
            "interpretation": "Edges mean citing paper -> cited paper. Citation context and intent are provider metadata, not a verdict that a paper supports a scientific claim."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("search", "lookup", "neighborhood"), default="neighborhood")
    parser.add_argument("--seed", action="append", default=[])
    parser.add_argument("--query")
    parser.add_argument("--direction", choices=("both", "forward", "backward"), default="both")
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--page-size", type=int, default=20)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--record-snapshot", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = run(seeds=args.seed, query=args.query, mode=args.mode, direction=args.direction,
                     pages=args.pages, page_size=args.page_size, live=args.live, snapshot=args.snapshot,
                     record_snapshot=args.record_snapshot)
        body = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(body, encoding="utf-8")
        else:
            print(body, end="")
        return 5 if result["execution"]["partial"] else 0
    except ProviderError as exc:
        print(json.dumps({"error": exc.as_dict()}, ensure_ascii=False), file=sys.stderr)
        return exc.exit_code
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": {"code": "local_input_error", "message": str(exc)}}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
