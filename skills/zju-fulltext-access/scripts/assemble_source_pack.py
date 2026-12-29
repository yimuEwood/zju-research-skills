#!/usr/bin/env python3
"""Select and inventory a local source family for a declared reading task."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROLES = {"full_text", "supplement", "protocol", "registration", "data", "code", "correction", "retraction"}


def _inspect(path: Path) -> tuple[str, int, bool]:
    checksum = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        header = stream.read(1024)
        checksum.update(header)
        size = len(header)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
            size += len(block)
    looks_valid = size > 0 and (path.suffix.lower() != ".pdf" or b"%PDF-" in header)
    return checksum.hexdigest(), size, looks_valid


def assemble(payload: dict, base: Path) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("record_id"), str) or not payload["record_id"].strip():
        raise ValueError("record_id is required")
    version = payload.get("version_requested")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version_requested must be explicit")
    requirements = payload.get("required_components", [{"role": "full_text"}])
    if not isinstance(requirements, list) or not requirements:
        raise ValueError("required_components must be a nonempty list")
    components = payload.get("components", [])
    if not isinstance(components, list):
        raise ValueError("components must be a list")
    rows, seen = [], set()
    for component in components:
        if not isinstance(component, dict) or not isinstance(component.get("component_id"), str) or not component["component_id"] or component["component_id"] in seen:
            raise ValueError("component_id must be unique and nonempty")
        seen.add(component["component_id"])
        if component.get("role") not in ROLES:
            raise ValueError("unsupported component role")
        local = component.get("local_path")
        if local is not None and not isinstance(local, str):
            raise ValueError("local_path must be text")
        path = (base / local).resolve() if local else None
        present = bool(path and path.is_file())
        digest, size, usable = _inspect(path) if present else (None, None, False)
        identity = component.get("record_id") == payload["record_id"]
        version_match = component.get("version") == version
        status = ("available" if usable else "empty_or_wrong_format") if present else "not_local"
        if present and component.get("sha256") and str(component["sha256"]).lower() != digest:
            status = "hash_mismatch"
        if not identity:
            status = "identity_unresolved"
        elif component["role"] in {"full_text", "supplement"} and not version_match:
            status = "version_mismatch"
        rows.append({**component, "status": status, "observed_sha256": digest,
                     "bytes": size, "version_matches_requested": version_match})
    missing, selected = [], []
    for requirement in requirements:
        if not isinstance(requirement, dict) or requirement.get("role") not in ROLES:
            raise ValueError("each requirement needs a supported role")
        matches = [row for row in rows if row["role"] == requirement["role"] and row["status"] == "available"
                   and (not requirement.get("component_id") or row["component_id"] == requirement["component_id"])
                   and (not requirement.get("version") or row.get("version") == requirement["version"])]
        if not matches:
            missing.append(requirement)
        else:
            selected.extend(row["component_id"] for row in matches)
    notices = [row for row in rows if row["role"] in {"correction", "retraction"}]
    unresolved_notices = [row["component_id"] for row in notices if row["status"] != "available" or row.get("review_status") != "reviewed"]
    exact_primary = {r["component_id"] for r in requirements if r["role"] == "full_text" and r.get("component_id")}
    primary = [row for row in rows if row["role"] == "full_text" and row["status"] == "available"
               and (not exact_primary or row["component_id"] in exact_primary)]
    selected.extend(r["component_id"] for r in primary)
    ambiguous_primary = len({row["observed_sha256"] for row in primary}) > 1
    return {"schema_version": "1.0", "record_id": payload["record_id"], "version_requested": version,
            "components": rows, "selected_component_ids": sorted(set(selected)), "missing_components": missing,
            "notice_review_pending": unresolved_notices, "primary_content_conflict": ambiguous_primary,
            "reader_handoff": {"record_id": payload["record_id"], "ready": bool(primary) and not missing and not unresolved_notices and not ambiguous_primary,
                               "primary_candidates": [r["component_id"] for r in primary],
                               "sources": [{"component_id": r["component_id"], "path": str((base / r["local_path"]).resolve()),
                                            "source_sha256": r["observed_sha256"]} for r in primary]},
            "scope": "Local availability, supplied identity/version and file hashes. This does not establish publisher authenticity, license, notice completeness or scientific validity."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.output.resolve():
            raise ValueError("output must differ from input")
        result = assemble(json.loads(args.input.read_text(encoding="utf-8-sig")), args.input.resolve().parent)
        if any(c.get("local_path") and (args.input.resolve().parent / c["local_path"]).resolve() == args.output.resolve()
               for c in result["components"]):
            raise ValueError("output must differ from every source component")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"ready": result["reader_handoff"]["ready"], "components": len(result["components"])}))
        return 0 if result["reader_handoff"]["ready"] else 3
    except (ValueError, TypeError, OSError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
