#!/usr/bin/env python3
"""Audit PPTX geometry and embedded media; does not substitute for visual review."""
from __future__ import annotations

import argparse
import io
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def part_rels(archive, member):
    folder, name = posixpath.split(member)
    relpath = posixpath.join(folder, "_rels", name + ".rels")
    if relpath not in archive.namelist():
        return {}
    return {r.attrib["Id"]:r.attrib for r in ET.fromstring(archive.read(relpath))}


def target_part(member, rel):
    if rel.get("TargetMode") == "External" or not rel.get("Target"):
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(member), rel["Target"])).lstrip("/")


def ordered_slides(archive):
    """Presentation order is independent of slide file suffixes and notes filenames."""
    owner = "ppt/presentation.xml"
    main = ET.fromstring(archive.read(owner))
    rels = part_rels(archive, owner)
    seen, names = set(), set(archive.namelist())
    for number, entry in enumerate(main.findall("p:sldIdLst/p:sldId", NS), 1):
        rel = rels.get(entry.get("{"+NS["r"]+"}id"), {})
        path = target_part(owner, rel)
        if not rel.get("Type","").endswith("/slide") or path not in names or path in seen:
            raise ValueError(f"broken or duplicate slide reference at position {number}")
        seen.add(path)
        yield path


def linked_notes(member, rels):
    targets = [target_part(member, row) for row in rels.values() if row.get("Type","").endswith("/notesSlide")]
    return targets[0] if len(targets) == 1 else None


def shape_text(shape):
    return "\n".join("".join((node.text or "") if node.tag.endswith("}t") else "\n"
                             for node in p.iter() if node.tag.endswith(("}t","}br")))
                     for p in shape.findall("p:txBody/a:p",NS)).strip()


def slide_text(root, *, notes=False):
    candidates = []
    for shape in root.findall("p:cSld/p:spTree/p:sp",NS):
        name = shape.find("./p:nvSpPr/p:cNvPr", NS)
        placeholder = shape.find("./p:nvSpPr/p:nvPr/p:ph", NS)
        kind = placeholder.get("type","") if placeholder is not None else ""
        if kind in {"dt","sldNum","hdr","ftr","sldImg"}:
            continue
        text = shape_text(shape)
        if not text:
            continue
        role = name.get("name", "") if name is not None else ""
        if notes:
            if kind == "body" or role == "Speaker notes":
                candidates.append(text)
            continue
        if kind in {"title","ctrTitle"} or role == "Slide title":
            return text
    return "\n".join(candidates)


def audit_presentation(path: Path) -> dict:
    findings, warnings, media_count, notes_count = [], [], 0, 0
    table_slides, chart_slides = [], []
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        pres = ET.fromstring(archive.read("ppt/presentation.xml"))
        # Some minimal packages pass XML parsing but fail to open in PowerPoint.
        theme_targets = set()
        for master, prefix in (("slideMasters", "slideMaster"), ("notesMasters", "notesMaster")):
            filename = f"ppt/{master}/_rels/{prefix}1.xml.rels"
            if filename in names:
                for rel in ET.fromstring(archive.read(filename)):
                    if rel.get("Type", "").endswith("/theme"):
                        target = posixpath.normpath(posixpath.join("ppt", master, rel.get("Target", ""))).lstrip("/")
                        if target in theme_targets:
                            findings.append({"code": "shared_master_theme", "target": target})
                        theme_targets.add(target)
        for name in theme_targets:
            if name not in names:
                findings.append({"code": "missing_master_theme", "target": name})
                continue
            theme = ET.fromstring(archive.read(name))
            for part in ("fillStyleLst", "lnStyleLst", "effectStyleLst", "bgFillStyleLst"):
                if len(theme.findall(f".//a:fmtScheme/a:{part}/*", NS)) < 3:
                    findings.append({"code": "incomplete_theme_style_matrix", "part": part})
        if "ppt/slideMasters/slideMaster1.xml" in names:
            master_xml = ET.fromstring(archive.read("ppt/slideMasters/slideMaster1.xml"))
            for layout in master_xml.findall(".//p:sldLayoutId", NS):
                if int(layout.get("id", 0)) < 2147483648:
                    findings.append({"code": "invalid_layout_id"})
        size = pres.find("p:sldSz", NS)
        width, height = int(size.attrib["cx"]), int(size.attrib["cy"])
        slides = list(ordered_slides(archive))
        if not slides:
            findings.append({"code": "no_slides"})
        hidden = []
        for number,name in enumerate(slides,1):
            root = ET.fromstring(archive.read(name))
            if root.get("show","1").lower() in {"false","0","off"}:
                hidden.append(number)
            rels = part_rels(archive, name)
            rectangles = []
            for shape in root.findall("p:cSld/p:spTree/*", NS):
                frame = shape.tag == "{" + NS["p"] + "}graphicFrame"
                transform = shape.find("p:xfrm" if frame else "p:spPr/a:xfrm", NS)
                table = shape.find("a:graphic/a:graphicData/a:tbl", NS)
                data = shape.find("a:graphic/a:graphicData", NS)
                if data is not None:
                    chart = data.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")
                    if chart is not None:
                        chart_slides.append(number)
                        rel = rels.get(chart.get("{" + NS["r"] + "}id"), {})
                        target = target_part(name, rel)
                        if (data.get("uri") != "http://schemas.openxmlformats.org/drawingml/2006/chart"
                                or not rel.get("Type", "").endswith("/chart") or target not in names):
                            findings.append({"slide": number, "code": "missing_chart_part"})
                if table is not None:
                    if data.get("uri") != "http://schemas.openxmlformats.org/drawingml/2006/table":
                        findings.append({"slide": number, "code": "invalid_native_table_uri"})
                    table_slides.append(number)
                    rows = table.findall("a:tr", NS)
                    columns = table.findall("a:tblGrid/a:gridCol", NS)
                    if not rows or not columns or any(len(row.findall("a:tc", NS)) != len(columns) for row in rows):
                        findings.append({"slide": number, "code": "invalid_table_grid"})
                    if not any((n.text or "").strip() for n in table.findall(".//a:t", NS)):
                        findings.append({"slide": number, "code": "empty_native_table"})
                if transform is None:
                    if frame:
                        findings.append({"slide": number, "code": "missing_graphic_frame_bounds"})
                    continue
                off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
                if off is None or ext is None:
                    findings.append({"slide": number, "code": "incomplete_bounds"})
                    continue
                x, y, w, h = (int(off.attrib["x"]), int(off.attrib["y"]),
                               int(ext.attrib["cx"]), int(ext.attrib["cy"]))
                if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > width+2 or y+h > height+2:
                    findings.append({"slide": number, "code": "out_of_bounds"})
                if w <= 0 or h <= 0:
                    continue
                rectangles.append((x, y, w, h))
                picture = shape.tag == "{" + NS["p"] + "}pic"
                if picture:
                    media_count += 1
                    blip = shape.find("p:blipFill/a:blip", NS)
                    rel_id = blip.get("{" + NS["r"] + "}embed") if blip is not None else None
                    relationship = rels.get(rel_id, {})
                    target = target_part(name, relationship)
                    if relationship.get("TargetMode") == "External" or target not in names:
                        findings.append({"slide": number, "code": "missing_embedded_image", "target": target})
                        continue
                    from PIL import Image
                    try:
                        with Image.open(io.BytesIO(archive.read(target))) as image:
                            iw, ih = image.size
                            image.verify()
                        if abs((w / h) / (iw / ih) - 1) > .002:
                            findings.append({"slide": number, "code": "distorted_image"})
                        if iw / (w / 914400) < 100:
                            warnings.append({"slide": number, "code": "low_display_resolution"})
                    except (OSError, ValueError) as exc:
                        findings.append({"slide": number, "code": "invalid_image", "detail": str(exc)})
                    crop = shape.find("p:blipFill/a:srcRect", NS)
                    if crop is not None and any(int(v) != 0 for v in crop.attrib.values()):
                        warnings.append({"slide": number, "code": "picture_crop_requires_context_review"})
            for i, a in enumerate(rectangles):
                for b in rectangles[i+1:]:
                    overlap_w = min(a[0]+a[2], b[0]+b[2]) - max(a[0], b[0])
                    overlap_h = min(a[1]+a[3], b[1]+b[3]) - max(a[1], b[1])
                    if overlap_w > 10 and overlap_h > 10:
                        findings.append({"slide": number, "code": "overlapping_shapes"})
            note = linked_notes(name, rels)
            if note not in names:
                findings.append({"slide": number, "code": "missing_speaker_notes"})
            else:
                note_root = ET.fromstring(archive.read(note))
                if not slide_text(note_root, notes=True).split("[Sources]")[0].strip():
                    findings.append({"slide": number, "code": "empty_speaker_notes"})
                else:
                    notes_count += 1
    return {"valid": not findings, "slides": len(slides), "picture_placements": media_count,
            "notes_count": notes_count, "hidden_slides":hidden, "native_tables": len(table_slides), "table_slides": table_slides,
            "native_charts": len(chart_slides), "chart_slides": chart_slides,
            "findings": findings, "warnings": warnings,
            "render_inspected": False,
            "scope": "OOXML bounds, overlaps, embedded images/aspect ratio and notes. Crop completeness, font rendering and scientific interpretation require visual review."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output and args.output.resolve() == args.input.resolve():
        parser.error("output must differ from the input presentation")
    try:
        result = audit_presentation(args.input)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        result = {"valid": False, "error": str(exc)}
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
