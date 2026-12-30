#!/usr/bin/env python3
"""Build or check a deterministic, local-only research archive from a selected inventory."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import tempfile
import zipfile

from build_release_manifest import build, sha256_file


PUBLIC_ROUTES = {"public_repository", "discipline_repository", "within_article", "reused_public"}
INDEX = "MANIFEST.json"
EXTRAS = {"README.md", "data-dictionary.csv"}


def _strings(values):
    return isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values)


def _member(path):
    if not isinstance(path, str) or not path or "\\" in path or ":" in path or PureWindowsPath(path).drive:
        raise ValueError(f"use relative portable paths: {path}")
    if PurePosixPath(path).is_absolute() or any(p in {"", ".", ".."} for p in path.split("/")):
        raise ValueError(f"unsafe package member: {path}")
    return path


def _put(archive, member, source):
    info = zipfile.ZipInfo(_member(member), (1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    if isinstance(source, bytes):
        archive.writestr(info, source)
        return
    info.file_size = source.stat().st_size
    with source.open("rb") as inp, archive.open(info, "w", force_zip64=info.file_size >= 2**31) as out:
        for block in iter(lambda: inp.read(1024*1024), b""):
            out.write(block)


def verify(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(set(n.casefold() for n in names)) or INDEX not in names:
            raise ValueError("duplicate members or missing manifest")
        manifest = json.loads(z.read(INDEX))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != "1.0" or not manifest.get("files"):
            raise ValueError("unknown or empty manifest")
        members = set()
        for entry in manifest["files"]:
            name = _member(entry["path"])
            if name in members or name == INDEX or not (name.startswith("files/") or name in EXTRAS):
                raise ValueError(f"invalid manifest member: {name}")
            members.add(name)
            digest, size = hashlib.sha256(), 0
            with z.open(name) as stream:
                for block in iter(lambda: stream.read(1024*1024), b""):
                    digest.update(block)
                    size += len(block)
            if digest.hexdigest() != entry["sha256"] or size != entry["bytes"]:
                raise ValueError(f"content mismatch: {name}")
        if set(names) != members | {INDEX} or not EXTRAS <= members or not members - EXTRAS:
            raise ValueError("incomplete manifest or unlisted files")
    return {"valid": True, "archive_sha256": sha256_file(path), "file_count": len(members),
            "artifact_count": len(members - EXTRAS), "uploaded": False,
            "scope": "Local byte identity only; publication, permissions and computational reproducibility not established."}


def _dictionary(selected, inputs):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["artifact_id", "column", "description", "unit", "missing_value"])
    for item in selected:
        aid, path = item["artifact_id"], inputs[item["artifact_id"]]
        columns = item.get("columns", {})
        if path.suffix.lower() not in {".csv", ".tsv"}:
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter="\t" if path.suffix.lower() == ".tsv" else ",")
            headers = next(reader, [])
            if not headers or len(set(headers)) != len(headers) or not all(h.strip() for h in headers):
                raise ValueError(f"{aid}: need unique, nonempty column headers")
            if not isinstance(columns, dict) or set(columns) != set(headers):
                raise ValueError(f"{aid}: dictionary fields must exactly cover {headers!r}")
            for index, row in enumerate(reader, 2):
                if len(row) != len(headers):
                    raise ValueError(f"{aid}: wrong field count on record {index}")
        for header in headers:
            meta = columns[header]
            if not isinstance(meta, dict) or not str(meta.get("description") or "").strip():
                raise ValueError(f"{aid}: describe column {header!r}")
            writer.writerow([aid, header, meta["description"], meta.get("unit", ""), meta.get("missing_value", "")])
    return buffer.getvalue().encode("utf-8-sig")


def package(inventory_path, output):
    payload = json.loads(inventory_path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or str(payload.get("workflow_version")) != "2.0":
        raise ValueError("use a 2.0 inventory with an explicit archive selection")
    chosen = payload.get("include_artifact_ids")
    if not _strings(chosen) or not chosen or len(chosen) != len(set(chosen)):
        raise ValueError("supply a nonempty list of distinct include_artifact_ids")
    items = payload.get("artifacts")
    if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("artifact_id"), str) for x in items):
        raise ValueError("artifacts must be a list of identified records")
    indexed = {row["artifact_id"]: row for row in items}
    if len(indexed) != len(items) or set(chosen) - set(indexed):
        raise ValueError("unknown selection or duplicate inventory IDs")
    selected = [indexed[k] for k in sorted(chosen)]
    root = inventory_path.resolve().parent
    inputs, names = {}, set()
    for row in selected:
        aid = row["artifact_id"]
        if row.get("access_route") not in PUBLIC_ROUTES:
            raise ValueError(f"{aid}: restricted or unavailable artifacts cannot be bundled")
        if not all(_strings(row.get(key, [])) for key in ("derived_from", "supports_results", "supports_claims")):
            raise ValueError(f"{aid}: IDs must be lists of strings")
        location = _member(row.get("current_location") or row.get("location"))
        path = (root / location).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path == inventory_path.resolve():
            raise ValueError(f"{aid}: missing or non-local source")
        if path in inputs.values() or location.casefold() in names:
            raise ValueError("two artifacts point to the same local file")
        if set(row.get("derived_from", [])) - set(chosen):
            raise ValueError(f"{aid}: selected package lacks a declared parent; resolve access and provenance first")
        inputs[aid] = path
        names.add(location.casefold())
    if output.suffix.lower() != ".zip" or output.exists() or output.resolve() in inputs.values():
        raise ValueError("choose a new .zip path")
    # Do not open files outside the selected subset. Preserve declared reproducibility bundles as units.
    packages = []
    for package in payload.get("reproducibility_packages", []):
        if not isinstance(package, dict) or not _strings(package.get("artifact_ids")):
            raise ValueError("invalid reproducibility package")
        needed = set(package["artifact_ids"]) | {package.get("environment_artifact_id")}
        if needed & set(chosen):
            if needed - set(chosen):
                raise ValueError("the selected files split a reproducibility package")
            packages.append(package)
    from graphlib import TopologicalSorter, CycleError
    try:
        tuple(TopologicalSorter({i["artifact_id"]: i.get("derived_from", []) for i in selected}).static_order())
    except CycleError as exc:
        raise ValueError("artifact lineage contains a cycle") from exc
    report = build({**payload, "artifacts": selected, "reproducibility_packages": packages}, inventory_path)
    if not report["local_package_ready"]:
        raise ValueError("selected bytes do not match the inventory")
    records, content = [], {}
    lines = ["# " + str(payload.get("title") or "Research data"), "",
             "Local review copy. No upload, publication or reproduction run is implied.", "",
             "See data-dictionary.csv for delimited columns and MANIFEST.json for lineage and SHA-256 values.", ""]
    for item in report["artifacts"]:
        aid = item["artifact_id"]
        name = "files/" + item["current_location"]
        content[name] = inputs[aid]
        records.append({k: item[k] for k in ("artifact_id", "artifact_class", "version", "format", "access_route",
                                             "derived_from", "supports_claims", "supports_results", "license",
                                             "identifier", "bytes", "sha256")} | {"path": name})
        lines.append(f"- {aid} ({name}): {indexed[aid]['description']}")
    for row in packages:
        lines += ["", f"## {row['package_id']}", "", f"From files/: {row['entrypoint']}",
                  f"Environment artifact: {row['environment_artifact_id']}",
                  f"Expected outputs: {row['expected_outputs']}", f"Declared test: {row['verification']['status']}"]
    content["README.md"] = ("\n".join(lines) + "\n").encode()
    content["data-dictionary.csv"] = _dictionary(selected, inputs)
    for name in sorted(EXTRAS):
        value = content[name]
        records.append({"path": name, "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()})
    manifest = {"schema_version": "1.0", "files": records,
                "selected_input_ids": sorted(chosen), "uploaded": False,
                "declared_package_count": len(packages)}
    content[INDEX] = (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False)+"\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        candidate = Path(temp) / "review.zip"
        with zipfile.ZipFile(candidate, "w") as z:
            for name, data in sorted(content.items()):
                _put(z, name, data)
        result = verify(candidate)
        if output.exists():
            raise ValueError("choose a new output path")
        os.replace(candidate, output)
    return {**result, "identifier_and_license_checks_passed": report["publication_release_ready"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inventory", type=Path)
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.inventory) != bool(args.output):
        parser.error("--output is required only with --inventory")
    try:
        result = package(args.inventory, args.output) if args.inventory else verify(args.verify)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
