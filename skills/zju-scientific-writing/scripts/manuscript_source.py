"""Read manuscript text with stable main-body anchors, without modifying Office files."""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile


def local(element):
    return element.tag.rsplit("}", 1)[-1]


def metadata(raw, kind, view):
    return {"format":kind,"view":view,"file_sha256":hashlib.sha256(raw).hexdigest()}


def read_manuscript(path, view="final"):
    """Return text, one locator per line, and a record of extraction limits."""
    path = Path(path)
    raw = path.read_bytes()
    if view not in ("final", "original"):
        raise ValueError("view must be final or original")
    if path.suffix.lower() != ".docx":
        if path.suffix.lower() in {".doc", ".pdf", ".pptx", ".xlsx", ".docm", ".rtf"} or b"\x00" in raw:
            raise ValueError("export DOCX or utf-8 text first; this file is not supported")
        value = raw.decode("utf-8-sig")
        return value, [f"line[{i}]" for i in range(1, len(value.splitlines())+1)], metadata(raw, "text", "as_written")
    from io import BytesIO
    try:
        with zipfile.ZipFile(BytesIO(raw)) as package:
            document = ET.fromstring(package.read("word/document.xml"))
            parts = set(package.namelist())
    except (zipfile.BadZipFile, ET.ParseError, KeyError, RuntimeError) as exc:
        raise ValueError(f"unreadable DOCX main document: {path.name}") from exc
    body = document.find("./{*}body")
    if body is None:
        raise ValueError("missing main body")
    tags = Counter(local(node) for node in body.iter())
    exclusions = ("del", "moveFrom") if view == "final" else ("ins", "moveTo")
    skip = set(exclusions) | {"txbxContent", "instrText", "delInstrText", "fldData", "object", "drawing",
                              "pPr", "rPr", "oMath", "oMathPara", "tblPr", "trPr", "tcPr", "pict", "sdtPr"}
    def content(element):
        key = local(element)
        if key in skip:
            return ""
        if key in {"t", "delText"}:
            return (element.text or "") if key == "t" or view == "original" else ""
        if key in {"tab", "br", "cr", "ptab"}:
            return "\t" if key in {"tab","ptab"} else " "
        if key == "noBreakHyphen":
            return "\u2011"
        if key == "AlternateContent":
            choices = list(element)
            return content(choices[0]) if choices else ""
        return "".join(content(item) for item in element)

    lines, locations, warnings = [], [], []
    def walk(container, prefix=""):
        counters = Counter()
        def visit(item):
            key = local(item)
            if key in skip:
                return
            counters[key] += 1
            if key == "p":
                # Explicit line breaks inside a Word paragraph do not create a new paragraph.
                line = content(item).replace("\r", " ").replace("\n", " ").strip()
                if line:
                    lines.append(line)
                    locations.append(prefix+f"paragraph[{counters[key]}]")
            elif key == "tbl":
                walk(item, prefix+f"table[{counters[key]}].")
            elif key == "tr":
                flags = item.find("./{*}trPr")
                if flags is not None and any(local(change) in exclusions for change in flags):
                    return
                walk(item, prefix+f"row[{counters[key]}].")
            elif key == "tc":
                walk(item, prefix+f"cell[{counters[key]}].")
            elif key == "AlternateContent":
                children = list(item)
                if children:
                    visit(children[0])
            else:
                for child in item:
                    visit(child)
        for child in container:
            visit(child)
    walk(body)
    if not lines:
        raise ValueError(f"no readable main-body paragraphs in the {view} view")
    revisions = {k:tags[k] for k in ("ins","del","moveFrom","moveTo") if tags[k]}
    outside = ("word/footnotes.xml","word/endnotes.xml","word/comments.xml","word/header","word/footer")
    if revisions:
        warnings.append("只比较文字修订。段落标记、合并单元格和格式修订需在 Word 中查看。")
    if any(p.startswith(outside) for p in parts):
        warnings.append("未包含批注、脚注、尾注、页眉和页脚。")
    if tags["fldChar"] or tags["fldSimple"] or tags["instrText"]:
        warnings.append("域只读取已保存的显示文字，不读取指令或刷新文献。")
    if any(tags[k] for k in ("drawing","pict","txbxContent","oMath","oMathPara","object","altChunk","sym")):
        warnings.append("图形、文本框、公式、特殊符号及嵌入对象请在 Word 中核对。")
    return "\n".join(lines), locations, {
        **metadata(raw,"docx",view), "tracked_elements":revisions, "warnings":warnings,
        "text_scope":"Main-body paragraphs and table cells in XML order, not visual lines or pages.",
        "line_locators":locations,
    }


def add_locations(result, before_locations, after_locations):
    for change in result["changes"]:
        for name, anchors in (("before", before_locations), ("after", after_locations)):
            where = change[name]
            if where["line_start"] is not None:
                where["locations"] = anchors[where["line_start"]-1:where["line_end"]]
