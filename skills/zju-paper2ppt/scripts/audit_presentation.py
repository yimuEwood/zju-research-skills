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


def audit_presentation(path: Path) -> dict:
    findings, warnings, media_count, notes_count = [], [], 0, 0
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        pres = ET.fromstring(archive.read("ppt/presentation.xml"))
        size = pres.find("p:sldSz", NS)
        width, height = int(size.attrib["cx"]), int(size.attrib["cy"])
        slides = sorted(n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
        for name in slides:
            number = int(re.search(r"slide(\d+)\.xml", name).group(1))
            root = ET.fromstring(archive.read(name))
            rel_path = f"ppt/slides/_rels/slide{number}.xml.rels"
            rels = {r.attrib["Id"]: r.attrib for r in ET.fromstring(archive.read(rel_path))}
            rectangles = []
            for shape in root.findall("p:cSld/p:spTree/*", NS):
                transform = shape.find("p:spPr/a:xfrm", NS)
                if transform is None:
                    continue
                off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
                if off is None or ext is None:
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
                    target = posixpath.normpath(posixpath.join("ppt/slides", relationship.get("Target", "")))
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
            note = f"ppt/notesSlides/notesSlide{number}.xml"
            if note not in names:
                findings.append({"slide": number, "code": "missing_speaker_notes"})
            else:
                note_root = ET.fromstring(archive.read(note))
                if not any((n.text or "").strip() for n in note_root.findall(".//a:t", NS)):
                    findings.append({"slide": number, "code": "empty_speaker_notes"})
                else:
                    notes_count += 1
    return {"valid": not findings, "slides": len(slides), "picture_placements": media_count,
            "notes_count": notes_count, "findings": findings, "warnings": warnings,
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
