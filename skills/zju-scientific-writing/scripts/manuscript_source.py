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


def _attribute(node, name="val"):
    if node is not None:
        return next((v for k,v in node.attrib.items() if k.rsplit("}",1)[-1]==name),None)
    return None


def _word_numbering(styles, definitions):
    """Resolve top-level decimal lists, direct or style-based. Never invent a missing ordinal."""
    style_map = {_attribute(s,"styleId"):s for s in styles.findall("./{*}style")} if styles is not None else {}
    formats, counters = {},{}
    if definitions is not None:
        abstracts = {_attribute(a,"abstractNumId"):a for a in definitions.findall("./{*}abstractNum")}
        for instance in definitions.findall("./{*}num"):
            num_id = _attribute(instance,"numId")
            abstract = abstracts.get(_attribute(instance.find("./{*}abstractNumId")))
            if abstract is None:
                continue
            level = next((l for l in abstract.findall("./{*}lvl") if _attribute(l,"ilvl")=="0"),None)
            override = next((l for l in instance.findall("./{*}lvlOverride") if _attribute(l,"ilvl")=="0"),None)
            start = None
            if override is not None:
                start = _attribute(override.find("./{*}startOverride"))
                if override.find("./{*}lvl") is not None:
                    level = override.find("./{*}lvl")
            if level is None:
                continue
            fmt = _attribute(level.find("./{*}numFmt"))
            pattern = _attribute(level.find("./{*}lvlText")) or ""
            start = start or _attribute(level.find("./{*}start"))
            if (fmt=="decimal" and start and start.isdecimal() and len(start)<=5
                    and pattern.strip() in {"%1", "%1.", "%1)", "[%1]", "(%1)", "（%1）", "【%1】","%1、"}):
                formats[num_id] = int(start)
    def ordinal(para):
        ppr = para.find("./{*}pPr")
        number, depth = None,None
        seen = set()
        parent = None
        while ppr is not None or parent is not None:
            if ppr is not None:
                number = number or _attribute(ppr.find("./{*}numPr/{*}numId"))
                depth = depth or _attribute(ppr.find("./{*}numPr/{*}ilvl"))
                parent = parent or _attribute(ppr.find("./{*}pStyle"))
            if number is not None or not parent or parent in seen or parent not in style_map:
                break
            seen.add(parent)
            style = style_map[parent]
            parent = _attribute(style.find("./{*}basedOn"))
            ppr = style.find("./{*}pPr")
        if not number or number == "0":
            return None
        if depth not in {None,"0"} or number not in formats:
            return {"num_id":number,"status":"unsupported"}
        value = counters.get(number,formats[number])
        counters[number] = value+1
        return {"num_id":number,"status":"decimal_inferred","number":value}
    return ordinal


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
            def optional_xml(name):
                return ET.fromstring(package.read(name)) if name in parts else None
            ordinal = _word_numbering(optional_xml("word/styles.xml"),optional_xml("word/numbering.xml"))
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
    list_labels = {}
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
                number = ordinal(item)
                if line:
                    lines.append(line)
                    locations.append(prefix+f"paragraph[{counters[key]}]")
                    if number:
                        list_labels[locations[-1]] = number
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
        "line_locators":locations, "list_labels":list_labels,
    }


def add_locations(result, before_locations, after_locations):
    for change in result["changes"]:
        for name, anchors in (("before", before_locations), ("after", after_locations)):
            where = change[name]
            if where["line_start"] is not None:
                where["locations"] = anchors[where["line_start"]-1:where["line_end"]]
