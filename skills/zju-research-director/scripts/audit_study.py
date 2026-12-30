#!/usr/bin/env python3
"""Recheck recorded result uses against the actual Word, PowerPoint and rehearsal files."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def words(node):
    return "".join(t.text or "" for t in node.iterfind(".//{*}t"))


def word_values(path):
    """Paragraph numbers include inline images, matching the OOXML tree."""
    values = {}
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    for n, paragraph in enumerate(root.findall("./{*}body/{*}p"), 1):
        key = f"paragraph[{n}]"
        values[key] = words(paragraph)
        picture = paragraph.find(".//{*}docPr")
        if picture is not None:
            values[key+".figure.alt_text"] = picture.get("descr", "")
    if "paragraph[1]" in values:
        values["title"] = values["paragraph[1]"]
    return values


def slide_values(path):
    """Read visible shapes and presenter notes separately, never the result ledger in the notes."""
    values = {}
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            number = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", member)
            if not number:
                continue
            i = number[1]
            root = ET.fromstring(archive.read(member))
            prefix = f"slide[{i}]."
            figures = [x.attrib["name"] for x in root.findall(".//{*}pic/{*}nvPicPr/{*}cNvPr")]
            for obj in root.findall(".//{*}pic/{*}nvPicPr/{*}cNvPr"):
                values[prefix+f"figure[{obj.get('name')}].alt_text"] = obj.get("descr", "")
            body, captions = [], []
            for shape in root.findall(".//{*}sp"):
                meta = shape.find("./{*}nvSpPr/{*}cNvPr")
                name = meta.get("name", "") if meta is not None else ""
                lines = [words(item) for item in shape.findall("./{*}txBody/{*}p")]
                if name == "Slide title":
                    values[prefix+"title"] = "\n".join(lines)
                elif name == "Figure caption":
                    captions.append("\n".join(lines))
                elif name in {"Scope", "Interpretation", "Evidence-led content", "Take-home finding", "Table caption"}:
                    body.extend(lines)
            for name, caption in zip(figures, captions):
                values[prefix+f"figure[{name}].caption"] = caption
            for line_index, text in enumerate(body):
                values[prefix+("claim" if not line_index else f"body[{line_index}]")] = text
            for r, row in enumerate(root.findall(".//{*}tbl/{*}tr"), 1):
                for c, cell in enumerate(row.findall("./{*}tc"), 1):
                    values[prefix+f"table.r{r}c{c}"] = words(cell)
            for obj in root.findall(".//{*}graphicFrame/{*}nvGraphicFramePr/{*}cNvPr"):
                kind = "chart" if obj.get("name") == "Data chart" else "table"
                values[prefix+kind+".alt_text"] = obj.get("descr", "")
            chart = f"ppt/charts/chart{i}.xml"
            if chart in archive.namelist():
                graph = ET.fromstring(archive.read(chart))
                for s, series in enumerate(graph.findall(".//{*}ser"), 1):
                    for point in series.findall("./{*}val/{*}numRef/{*}numCache/{*}pt"):
                        c = int(point.attrib["idx"])+1
                        values[prefix+f"chart.series[{s}].value[{c}]"] = point.findtext("./{*}v", "")
            note_path = f"ppt/notesSlides/notesSlide{i}.xml"
            if note_path in archive.namelist():
                notes = ET.fromstring(archive.read(note_path))
                for shape in notes.findall(".//{*}sp"):
                    meta = shape.find("./{*}nvSpPr/{*}cNvPr")
                    if meta is not None and meta.get("name") == "Speaker notes":
                        lines = [words(item) for item in shape.findall("./{*}txBody/{*}p")]
                        values[prefix+"notes"] = "\n".join(lines).split("\n[Sources]")[0]
    return values


def rehearsal_values(path):
    body = path.read_text(encoding="utf-8-sig")
    values = {}
    for i, block in enumerate(re.split(r"(?m)^## \d+:\d+–\d+:\d+  ", body)[1:], 1):
        title, _, speaker = block.partition("\n\n")
        prefix = f"slide[{i}]."
        values[prefix+"title"] = title
        values[prefix+"speaker_notes"] = re.split(r"\n\n(?:转场：|预计超时 |出处：)", speaker)[0].strip()
        transition = re.search(r"(?m)^转场：(.*)$", speaker)
        if transition:
            values[prefix+"transition"] = transition[1]
    return values

ARTIFACTS = {"report.docx": ("results", word_values),
             "meeting.pptx": ("presentation", slide_values),
             "rehearsal.md": ("speaker_notes", rehearsal_values)}


def make_ledger(doc, ppt, talk):
    uses = []
    for name, manifest in zip(ARTIFACTS, (doc, ppt, talk), strict=True):
        for entry in manifest["result_uses"]:
            kind = ARTIFACTS[name][0]
            if name == "meeting.pptx" and entry["location"].endswith(".notes"):
                kind = "speaker_notes"
            uses.append({"use_id": f"USE-{len(uses)+1:04d}", "result_id": entry["result_id"],
                         "consumer_type": kind, "file": name, "location": entry["location"],
                         "anchor": name+"#"+entry["location"], "span": entry["span"],
                         "adjacent": entry["adjacent"],
                         "values": {entry["field"]: {"rendered":entry["rendered"], "format":entry["format"]}}})
    return {"schema_version": "1.0", "uses": uses}


def reconciliation(root, uses):
    path = Path(__file__).resolve().parents[2]/"zju-statistics-audit/scripts/reconcile_result_registry.py"
    spec = importlib.util.spec_from_file_location("study_reconciliation", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    registry = read(root/"result-registry.json")
    return module.validate({**registry,"uses":uses}, read(root/"analysis-contract.json"))

def audit(root, *, building=False, source=None):
    root = Path(root).resolve()
    ledger = read(root/"result-uses.json")
    uses = ledger["uses"]
    if not uses or {row["file"] for row in uses} != set(ARTIFACTS):
        raise ValueError("missing binding evidence for one or more outputs")
    problems, changed, values = [], [], {}
    source_status = "not_supplied"
    if source is not None:
        if not (root/"import.json").is_file():
            raise ValueError("--source applies only to a study imported from a table")
        trace = read(root/"import.json")
        source_status = "matched" if sha(Path(source)) == trace["source_sha256"] else "changed"
    if not building:
        manifest = read(root/"study-manifest.json")
        files = manifest["files"]
        required = set(ARTIFACTS) | {"raw.csv","result-uses.json","result-registry.json","analysis-contract.json",
                                     "units.json","figure-manifest.json","deck.json","report.json","intake.json",
                                     "figure-spec.json","meeting.manifest.json","report.manifest.json"}
        if "table_import" in manifest:
            required.update({"import.json", "study-spec.json"})
        if not required <= set(files):
            raise ValueError("incomplete study manifest")
        for name, expected in files.items():
            path = root/name
            if path.resolve().parent != root or not path.is_file() or sha(path) != expected:
                changed.append(name)
    for name, (_, read_values) in ARTIFACTS.items():
        try:
            values[name] = read_values(root/name)
        except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
            problems.append({"anchor":name, "issue": "unreadable artifact", "reason":str(exc)})
            values[name] = {}
    checked = reconciliation(root, uses)
    matched = 0
    for use in uses:
        field, = use["values"]
        expected = use["values"][field]["rendered"]
        location = use["location"]
        if use["file"] == "report.docx" and not location.endswith(".alt_text"):
            location = location.partition(".")[0]
        data = values[use["file"]].get(location)
        a, b = use["span"]
        if type(a) is not int or type(b) is not int or a < 0 or b-a != len(expected):
            raise ValueError("invalid display span")
        if ".chart.series[" in location:
            actual = data
            try:
                same = actual is not None and Decimal(actual) == Decimal(expected)
            except InvalidOperation:
                same = False
        else:
            actual = data[a:b] if data is not None else None
            # Also catch a missing percent sign, extra digit or altered inequality.
            left, right = use["adjacent"]
            same = (actual == expected and (not left or data[a-1:a] == left)
                    and (not right or data[b:b+1] == right)
                    and (right or not re.match(r"[\d.%]", data[b:b+1])))
        if not same:
            problems.append({"anchor":use["anchor"],"field":field,"expected":expected,"observed":actual,
                             "expected_context":use["adjacent"],
                             "nearby":data[max(0,a-6):b+6] if data is not None else None,
                             "issue":"missing location or changed display; compare with source"})
        else:
            matched += 1
    return {"valid": not problems and not changed and checked["valid"] and source_status != "changed",
            "external_source": source_status, "changed_files": changed,
            "checked_uses":len(uses), "matched_positions":matched, "display_issues":problems,
            "registry_check":checked,
            "scope":"Generated result tokens and recorded file bytes only; manual edits can shift text positions."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--source", type=Path, help="also compare the original Excel or delimited file by SHA-256")
    args = parser.parse_args()
    try:
        result = audit(args.directory, source=args.source)
    except (OSError, KeyError, TypeError, ValueError, ImportError, AttributeError) as exc:
        print(json.dumps({"valid":False, "error":str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
