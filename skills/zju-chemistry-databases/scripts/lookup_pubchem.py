#!/usr/bin/env python3
"""Look up a public name, CID, or full InChIKey in PubChem or replay a captured response."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import time

import httpx


BASE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/"
PROPERTIES = ("Title,IUPACName,MolecularFormula,MolecularWeight,InChIKey,SMILES,ConnectivitySMILES,"
              "Charge,CovalentUnitCount,IsotopeAtomCount,DefinedAtomStereoCount,UndefinedAtomStereoCount,"
              "DefinedBondStereoCount,UndefinedBondStereoCount")
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")
COUNTS = {"CovalentUnitCount", "IsotopeAtomCount", "DefinedAtomStereoCount", "UndefinedAtomStereoCount",
          "DefinedBondStereoCount", "UndefinedBondStereoCount"}


def query(namespace, term):
    if not isinstance(term, str) or not term.strip() or len(term) > 180:
        raise ValueError("need one public identifier or name of at most 180 characters")
    term = term.strip()
    if namespace == "cid":
        if not re.fullmatch(r"[1-9][0-9]{0,11}", term):
            raise ValueError("use a positive numeric PubChem CID")
    elif namespace == "inchikey":
        term = term.upper()
        if not KEY.fullmatch(term):
            raise ValueError("use the full standard InChIKey, not just the connectivity block")
    elif namespace == "name":
        if term in {".", ".."} or any(ord(c) < 32 or c in "/\\?#%" for c in term):
            raise ValueError("use a public name without URL path separators, or supply the CID")
    else:
        raise ValueError("namespace must be name, cid, or inchikey")
    return {"namespace": namespace, "term": term}


def _get(client, path, **params):
    response = client.get(BASE + path, params=params)
    if response.status_code == 404:
        try:
            fault = response.json().get("Fault", {})
        except (ValueError, AttributeError):
            fault = {}
        if isinstance(fault, dict) and "notfound" in str(fault.get("Code", "")).lower():
            return None
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError(f"PubChem returned HTTP {response.status_code}; retry later, not a zero-result search")
    obj = response.json()
    if not isinstance(obj, dict) or "Fault" in obj:
        raise ValueError("unexpected PubChem response, not a zero-result search")
    return obj


def _ids(values):
    if not isinstance(values, list) or any(type(v) is not int or v <= 0 for v in values):
        raise ValueError("invalid PubChem CID list")
    return list(dict.fromkeys(values))


def retrieve(request, client, *, limit=8):
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("choose 1 to 10 candidates")
    q = query(**request)
    term, namespace = q["term"], q["namespace"]
    if namespace == "cid":
        hits = [int(term)]
    else:
        params = {"name_type": "complete"} if namespace == "name" else {}
        result = _get(client, f"{namespace}/{term}/cids/JSON", **params)
        hits = [] if result is None else _ids(result.get("IdentifierList", {}).get("CID"))
        if hits:
            time.sleep(.26)
    selected = hits[:limit]
    props = []
    if selected:
        result = _get(client, f"cid/{','.join(str(v) for v in selected)}/property/{PROPERTIES}/JSON")
        if result is not None:
            props = result.get("PropertyTable", {}).get("Properties")
            if not isinstance(props, list):
                raise ValueError("missing PubChem property table")
    return {"schema_version": "1.0", "query": q, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "candidate_cids": hits, "requested_cids": selected, "properties": props}


def normalize(capture, expected=None, *, expected_key=None):
    if not isinstance(capture, dict) or not isinstance(capture.get("query"), dict):
        raise ValueError("capture must contain the original query")
    q = query(capture["query"].get("namespace"), capture["query"].get("term"))
    if expected and expected != q:
        raise ValueError("captured query differs from the requested one")
    if expected_key is not None:
        expected_key = query("inchikey", expected_key)["term"]
        if q["namespace"] == "inchikey" and expected_key != q["term"]:
            raise ValueError("expected key conflicts with query")
    elif q["namespace"] == "inchikey":
        expected_key = q["term"]
    hits, requested = _ids(capture.get("candidate_cids")), _ids(capture.get("requested_cids"))
    if requested != hits[:len(requested)] or len(requested) > 10 or (hits and not requested):
        raise ValueError("requested IDs must be a bounded prefix of search candidates")
    if q["namespace"] == "cid" and hits != [int(q["term"])]:
        raise ValueError("bad capture for CID query")
    props = capture.get("properties")
    if not isinstance(props, list) or not capture.get("retrieved_at"):
        raise ValueError("capture lacks properties or retrieval time")
    entities, records, seen, matches = [], [], set(), []
    for row in props:
        if not isinstance(row, dict):
            raise ValueError("expected a PubChem property row")
        cid = row.get("CID")
        if type(cid) is not int or cid not in requested or cid in seen:
            raise ValueError("unexpected or duplicate CID in property table")
        seen.add(cid)
        key = row.get("InChIKey")
        if key and (not isinstance(key, str) or not KEY.fullmatch(key)):
            raise ValueError(f"invalid InChIKey in CID {cid}")
        for field in COUNTS | {"Charge"}:
            n = row.get(field)
            if n is not None and (type(n) is not int or (field in COUNTS and n < 0)):
                raise ValueError(f"invalid {field} in CID {cid}")
        eid = f"PUBCHEM-{cid}"
        source = f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}"
        flags = []
        for field, reason in (("CovalentUnitCount", "multiple_components_check_salt_or_solvate"),
                              ("UndefinedAtomStereoCount", "undefined_atomic_stereo"),
                              ("UndefinedBondStereoCount", "undefined_bond_stereo"),
                              ("IsotopeAtomCount", "isotopic_label"), ("Charge", "nonzero_net_charge")):
            n = row.get(field)
            if n is None:
                flags.append("missing_" + field)
            elif (n > 1 if field == "CovalentUnitCount" else n != 0):
                flags.append(reason)
        if not key:
            flags.append("missing_InChIKey")
        if expected_key and key == expected_key:
            matches.append(cid)
        consistency = ("not_verified" if not (expected_key and key) else
                       "match" if expected_key == key else "conflict")
        entities.append({"entity_id": eid, "database_ids": {"pubchem_cid": cid}, "title": row.get("Title"),
                         "iupac_name": row.get("IUPACName"), "molecular_formula": row.get("MolecularFormula"),
                         "inchi_key": key, "isomeric_smiles": row.get("SMILES", row.get("IsomericSMILES")),
                         "connectivity_smiles": row.get("ConnectivitySMILES", row.get("CanonicalSMILES")),
                         "identity_status": "ambiguous" if len(hits) > 1 else "provisional",
                         "identifier_consistency": consistency, "source_anchor": source,
                         "identity_fields": {k: row.get(k) for k in sorted(COUNTS | {"Charge"})},
                         "review_flags": flags})
        if row.get("MolecularWeight") is not None:
            weight = float(row["MolecularWeight"])
            if not math.isfinite(weight) or weight <= 0:
                raise ValueError("invalid molecular weight")
            records.append({"record_id": f"{eid}-MW", "entity_id": eid, "property_or_endpoint": "molecular_weight",
                            "value": weight, "source_display": str(row["MolecularWeight"]), "unit": "g/mol",
                            "evidence_type": "computed", "source_database": "PubChem", "source_anchor": source,
                            "basis": "PubChem standardized compound", "method": "PUG REST MolecularWeight"})
    omitted = [v for v in hits if v not in seen]
    status = "not_verified"
    if expected_key and len(matches) == 1:
        status = "match"
    elif expected_key and not matches and entities and not omitted and all(r["inchi_key"] for r in entities):
        status = "conflict"
    return {"schema_version": "1.0", "source_database": "PubChem", "query": q,
            "retrieved_at": capture["retrieved_at"], "candidate_count": len(hits) if q["namespace"] != "cid" else len(entities),
            "lookup_status": "no_match" if not hits or (not entities and q["namespace"] == "cid") else
                             "partial" if omitted else "returned",
            "omitted_or_missing_cids": omitted, "expected_inchi_key": expected_key,
            "identifier_consistency": status, "matching_cids": matches,
            "entities": entities, "records": records,
            "scope": "Identifier comparison against retrieved PubChem records, not confirmation of a physical sample, salt form or purity."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="send one public name or ID to PubChem")
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--namespace", choices=("name", "inchikey", "cid"))
    parser.add_argument("--term")
    parser.add_argument("--expect-key")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--save-capture", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    paths = [p.resolve() for p in (args.replay, args.save_capture, args.output) if p]
    if len(paths) != len(set(paths)):
        parser.error("use distinct paths for input, capture and report")
    if args.replay and args.save_capture:
        parser.error("--save-capture is for a live request")
    try:
        requested = query(args.namespace, args.term) if args.term or args.namespace or args.live else None
        if args.live:
            with httpx.Client(timeout=15, headers={"User-Agent": "zju-research-skills/pubchem-lookup"}) as client:
                capture = retrieve(requested, client, limit=args.limit)
        else:
            capture = json.loads(args.replay.read_text(encoding="utf-8-sig"))
        report = normalize(capture, requested, expected_key=args.expect_key)
        raw = json.dumps(capture, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        report["capture_canonical_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        report["mode"] = "live" if args.live else "replay"
        if args.save_capture:
            args.save_capture.write_bytes(raw.encode())
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("lookup_status", "candidate_count", "identifier_consistency", "mode")}))
    except (ValueError, TypeError, OSError, httpx.HTTPError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
