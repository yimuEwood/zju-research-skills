#!/usr/bin/env python3
"""Recheck recorded result uses against the actual Word, PowerPoint and rehearsal files."""
from __future__ import annotations

import argparse
import io
import math
import posixpath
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


def _related_part(archive, member, obj, relationship):
    """Find renamed package parts by relationship, not by the original slide number."""
    parent, name = posixpath.split(member)
    path = posixpath.join(parent, "_rels", name + ".rels")
    if path not in archive.namelist():
        return None
    rid = obj.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") if obj is not None else None
    if obj is not None and not rid:
        return None
    for item in ET.fromstring(archive.read(path)):
        if (not item.get("Type", "").endswith("/"+relationship) or item.get("TargetMode") == "External"
                or (rid is not None and item.get("Id") != rid)):
            continue
        target = posixpath.normpath(posixpath.join(parent, item.get("Target", ""))).lstrip("/")
        if target in archive.namelist():
            return target
    return None


def _workbook_cells(archive, workbook):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        book = load_workbook(io.BytesIO(archive.read(workbook)), read_only=True, data_only=False)
        try:
            rows = book["Data"].iter_rows(min_row=2, min_col=2, max_row=13, max_col=5)
            return {c.coordinate: str(c.value) for row in rows for c in row
                    if c.data_type == "n" and c.value is not None}
        finally:
            book.close()
    except (KeyError, ValueError, TypeError, zipfile.BadZipFile, InvalidFileException, ET.ParseError):
        return {}


def _same_number(observed, expected, *, workbook=False):
    try:
        x, y = float(observed), float(expected)
    except (ValueError, TypeError, OverflowError):
        return False
    return math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=1e-14 if workbook else 0)


def _chart_fields(archive, member, obj, prefix, values):
    chart = _related_part(archive, member, obj, "chart")
    if chart is None:
        return
    graph = ET.fromstring(archive.read(chart))
    external = graph.find("./{*}externalData")
    workbook = _related_part(archive, chart, external, "package") if external is not None else None
    cells = _workbook_cells(archive, workbook) if workbook else {}
    for s, series in enumerate(graph.findall(".//{*}ser"), 1):
        key = prefix + f"chart.series[{s}]."
        node = series.find("./{*}xVal/{*}numRef")
        xy = node is not None
        if not xy:
            node = series.find("./{*}val/{*}numRef")
        if node is None:
            continue
        points = node.findall("./{*}numCache/{*}pt")
        col = chr(65+s)
        ref = (node.findtext("./{*}f") or "").replace("'", "")
        if ref != f"Data!${col}$2:${col}${len(points)+1}":
            continue
        for point in points:
            c = int(point.attrib["idx"])+1
            coord = f"{col}{c+1}"
            values[key+f"value[{c}]"] = point.findtext("./{*}v", "")
            values[key+f"cell[{c}]"] = f"Data!{coord}"
            values[key+f"workbook[{c}]"] = cells.get(coord)
        if xy:
            ordinates = series.find("./{*}yVal/{*}numRef")
            values[key+"aligned"] = False
            if ordinates is None:
                continue
            ys = ordinates.findall("./{*}numCache/{*}pt")
            values[key+"aligned"] = (
                (ordinates.findtext("./{*}f") or "").replace("'", "") == "Data!$C$2:$C$4"
                and len(ys) == 3 and {p.get("idx") for p in ys} == {"0", "1", "2"}
                and all(_same_number(point.findtext("./{*}v"), "1") for point in ys)
                and all(_same_number(cells.get("C"+str(i)), "1") for i in range(2,5)))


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
            for obj in root.findall(".//{*}graphicFrame/{*}graphic/{*}graphicData/{*}chart"):
                _chart_fields(archive, member, obj, prefix, values)
            note_path = _related_part(archive, member, None, "notesSlide")
            if note_path:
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


def _location(use):
    key = use["location"]
    if use["file"] == "report.docx" and not key.endswith(".alt_text"):
        return key.partition(".")[0]
    return key


def _doc_indices(original, current):
    """Exact, unique paragraph matches only. Never search another location for a number."""
    from collections import Counter
    old = {k:v for k,v in original.items() if re.fullmatch(r"paragraph\[\d+\]",k) and v}
    new = {k:v for k,v in current.items() if re.fullmatch(r"paragraph\[\d+\]",k) and v}
    old_count, new_count = Counter(old.values()), Counter(new.values())
    targets = {v:k for k,v in new.items() if new_count[v] == 1}
    result = {k: targets[v] for k,v in old.items() if old_count[v] == 1 and v in targets}
    return result


def _offsets(before, after, a, b, alignment):
    """Map original boundaries to their edited positions, including a changed value."""
    if before == after:
        return a,b
    if len(before) > 10000 or len(after) > 10000:
        return None
    if not alignment:
        from difflib import SequenceMatcher
        alignment.extend(SequenceMatcher(None, before, after, autojunk=False).get_opcodes())
    left = right = None
    for op, i, j, u, v in alignment:
        if i <= a < j:
            if op == "equal":
                left = u + a - i
            elif i == a:
                left = u
        if i < b <= j:
            if op == "equal":
                right = u + b - i
            elif j == b:
                right = v
    return (left,right) if left is not None and right is not None and right >= left else None


NUMBER = re.compile(r"[+−\-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+\-−]?\d+)?")


def _compare_text(before, after, use, expected, alignment):
    """A moved source match is informational; it never certifies an edited file."""
    a, b = use["span"]
    left, right = use["adjacent"]
    if after is None:
        return False, None, None
    if before is not None and before[a:b] != expected:
        raise ValueError("source context in the result ledger does not match its display span")
    shifted = _offsets(before, after, a, b, alignment) if before is not None else (a, b)
    if shifted is None:
        return False, None, None
    u,v = shifted
    # A digit-level diff may align only the common suffix (5.60 -> 6.500).
    # Show the entire containing number, never a nearby or a later match.
    if before is not None and before != after and u < v and NUMBER.fullmatch(expected):
        for token in NUMBER.finditer(after):
            if token.start() <= u and token.end() >= v:
                u,v = token.span()
                break
    # Never treat an added sign, percent, operator, exponent or digit as ordinary prose.
    same = (after[u:v] == expected and (not left or after[u-1:u] == left)
            and (not right or after[v:v+1] == right))
    if before is not None and before != after and expected and re.search(r"\d", expected):
        adjacent = re.compile(r"[\d.%+−\-<>≤≥=‰]")
        if not left and u > 0 and adjacent.fullmatch(after[u-1]):
            same = False
        if not right and adjacent.match(after[v:v+1]):
            same = False
        # The immediate character is often a space. Check the operator preceding it too.
        def operator(prefix):
            sign = re.search(r"[<>≤≥=+−\-]+\s*$", prefix)
            return sign.group(0).rstrip() if sign else None
        if operator(before[:a]) != operator(after[:u]):
            same = False
    elif not right and re.match(r"[\d.%]", after[v:v+1]):
        same = False
    return bool(same), after[u:v], [u,v]


def make_ledger(doc, ppt, talk, *, root=None):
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
    if root is None:
        return {"schema_version": "1.0", "uses": uses}
    contexts = {}
    for filename, (_, extract) in ARTIFACTS.items():
        values = extract(Path(root) / filename)
        fields = {_location(u) for u in uses if u["file"] == filename}
        contexts[filename] = {name: values[name] for name in sorted(fields)}
    return {"schema_version":"1.1", "uses":uses, "display_contexts":contexts}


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
    contexts = ledger.get("display_contexts", {}) if "result-uses.json" not in changed else {}
    for field, ok in values["meeting.pptx"].items():
        if field.endswith(".aligned") and not ok:
            problems.append({"anchor":"meeting.pptx#"+field, "issue":"invalid interval alignment",
                             "reason":"区间图的三个点没有在同一行，请检查横坐标引用和工作簿 C2:C4。"})
    paragraphs = _doc_indices(contexts.get("report.docx", {}), values["report.docx"])
    moved, alignments = [], {}
    for use in uses:
        field, = use["values"]
        expected = use["values"][field]["rendered"]
        filename = use["file"]
        location = _location(use)
        current = paragraphs.get(location, location) if filename == "report.docx" else location
        data = values[filename].get(current)
        before = contexts.get(filename, {}).get(location)
        a, b = use["span"]
        if type(a) is not int or type(b) is not int or a < 0 or b-a != len(expected):
            raise ValueError("invalid display span")
        current_span = use["span"]
        detail = {}
        if ".chart.series[" in location:
            actual = data
            same = _same_number(actual, expected)
            stored = values[filename].get(location.replace(".value[", ".workbook["))
            cell = values[filename].get(location.replace(".value[", ".cell["))
            if cell and not _same_number(stored, expected, workbook=True):
                detail = {"workbook_cell": cell, "workbook_observed":stored, "chart_cache":actual}
                same, actual = False, stored
        else:
            alignment = alignments.setdefault((filename,location), [])
            same, actual, current_span = _compare_text(before, data, use, expected, alignment)
        if current_span is not None:
            a,b = current_span
        if not same:
            problems.append({"anchor":use["anchor"],"field":field,"expected":expected,"observed":actual,
                             "expected_context":use["adjacent"], "current_location":current, "current_span":current_span,
                             "nearby":data[max(0,a-6):b+6] if data is not None else None,
                             "issue":"missing location or changed display; compare with source", **detail})
        else:
            matched += 1
            if current != location or current_span != use["span"]:
                moved.append({"anchor":use["anchor"], "field":field, "old_span":use["span"],
                              "current_location":current, "current_span":current_span})
    return {"valid": not problems and not changed and checked["valid"] and source_status != "changed",
            "external_source": source_status, "changed_files": changed,
            "checked_uses":len(uses), "matched_positions":matched, "display_issues":problems,
            "moved_positions":moved, "registry_check":checked,
            "scope":"Checks bound tokens, not surrounding claims. Edited files still need review, including relocated numbers."}


def render_review(result):
    """List changed displays separately from shifted text, source changes and file edits."""
    def cell(value):
        if value in (None, ""):
            return "未定位"
        return str(value).replace("|", r"\|").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")

    verdict = "登记值与成品一致" if result["valid"] else "需要复核"
    lines = ["# 成品核对：" + verdict, "",
             f'核对了 {result["checked_uses"]} 处，{result["matched_positions"]} 处与记录相符，'
             f'其中 {len(result["moved_positions"])} 处位置有变化。', ""]
    source = {"matched":"与导入时一致", "changed":"与导入时不同，请用新表重新分析。",
              "not_supplied":"本次未提供原始表格。"}
    lines.extend(["原始表格：" + source[result["external_source"]], ""])
    if result["changed_files"]:
        lines.extend(["修改或缺失的文件：" + "、".join(map(cell, result["changed_files"])), ""])
    issues = result["display_issues"]
    if issues:
        lines.extend(["## 在成品中逐处查看", "",
                      "| 生成时的位置 | 字段 | 应显示 | 目前显示 | 附近文字或原因 |",
                      "|---|---|---|---|---|"])
        for row in issues:
            anchor = row["anchor"] + (" 内嵌工作簿 " + row["workbook_cell"] if row.get("workbook_cell") else "")
            fields = (anchor, row.get("field"), row.get("expected"), row.get("observed"),
                      row.get("nearby") or row.get("reason"))
            lines.append("| " + " | ".join(map(cell, fields)) + " |")
        lines.extend(["", "表格行号包含表头。若数字相同，也要查看正负号、百分号、比较符和单位。", ""])
    if result["registry_check"]["issues"]:
        lines.extend(["## 统计登记表", ""])
        for issue in result["registry_check"]["issues"]:
            lines.append("- " + cell(issue.get("path", "")) + "：" + cell(issue.get("message", issue)))
        lines.append("")
    if result["moved_positions"]:
        lines.extend(["## 数值相符，但位置有变", "",
                      "段落从 1 开始。字符区间从 0 开始，不含右端。", ""])
        for row in result["moved_positions"]:
            lines.append(f'- {cell(row["anchor"])}（{cell(row["field"])}）：'
                         f'{row["old_span"]} → {cell(row["current_location"])} {row["current_span"]}')
        lines.append("")
    lines.append("只核对了自动填入的字段。请复读改过的句子，确认比较方向、适用条件和结论仍然成立。")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--source", type=Path, help="also compare the original Excel or delimited file by SHA-256")
    parser.add_argument("--output", type=Path, help="write a new .md review or .json file without overwriting")
    args = parser.parse_args()
    try:
        result = audit(args.directory, source=args.source)
        if args.output:
            suffix = args.output.suffix.lower()
            if suffix not in {".md", ".json"}:
                raise ValueError("--output must be .md or .json")
            payload = render_review(result) if suffix == ".md" else json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(payload)
    except (OSError, KeyError, TypeError, ValueError, ImportError, AttributeError) as exc:
        print(json.dumps({"valid":False, "error":str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
