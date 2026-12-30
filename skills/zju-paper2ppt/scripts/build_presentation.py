#!/usr/bin/env python3
"""Build and verify a source-grounded PPTX from a validated deck-plan JSON."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import native_chart
from validate_deck_plan import validate, IMAGE_COUNTS
from audit_presentation import audit_presentation


WRITING_SCRIPTS = Path(__file__).resolve().parents[2] / "zju-scientific-writing" / "scripts"
if str(WRITING_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(WRITING_SCRIPTS))
from build_research_docx import check_figure_source, load_registry, resolve_result_tokens, sha256_file  # noqa: E402


PLACEHOLDER = re.compile(
    r"\b(?:TODO|TBD|SOURCE_REQUIRED|NOT_GENERATED|NOT_INSPECTED|PLACEHOLDER)\b|\{\{|\}\}",
    re.IGNORECASE,
)
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
PML = "http://schemas.openxmlformats.org/presentationml/2006/main"
DML = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU = 914400


def _check_text_fit(texts: list[str], width: float, height: float, size: int, label: str) -> None:
    """Conservative CJK-aware line estimate; this is not a font renderer."""
    font_points = size / 100
    capacity = width * 72 / font_points
    lines = 0
    for text in texts:
        for line in text.split("\n"):
            units = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else 0.56 for c in line)
            lines += max(1, math.ceil(units / capacity))
    if lines * font_points * 1.18 > height * 72:
        raise ValueError(f"{label}: estimated text overflow; shorten text, enlarge the layout, or split the slide")


def _load_figures(slide: dict, base: Path) -> list[dict]:
    figures = slide.get("figures", [])
    if not isinstance(figures, list) or len(figures) > 2:
        raise ValueError("figures must be a list with at most two selected images per slide")
    result, seen = [], set()
    for figure in figures:
        if not isinstance(figure, dict):
            raise ValueError("figure must be an object")
        for key in ("figure_id", "path", "source_anchor", "caption"):
            if not isinstance(figure.get(key), str) or not figure[key].strip():
                raise ValueError(f"figure.{key} must be nonempty text")
        if figure["figure_id"] in seen:
            raise ValueError("duplicate figure_id within a slide")
        seen.add(figure["figure_id"])
        path = (base / figure["path"]).resolve()
        if not path.is_file():
            raise ValueError(f"figure file missing: {figure['path']}")
        from PIL import Image
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            if image.format not in {"PNG", "JPEG"}:
                raise ValueError("figure must be PNG or JPEG; export scientific SVG/PDF to a display image first")
            width, height = image.size
            extension = "png" if image.format == "PNG" else "jpg"
            if image.getexif().get(274, 1) != 1:
                raise ValueError("figure has EXIF orientation; normalize orientation before insertion")
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        result.append({**figure, "resolved_path": path, "content": content,
                       "sha256": digest, "width_px": width, "height_px": height,
                       "media_name": f"{digest}.{extension}"})
    return result


def _picture_xml(figure: dict, rel_id: str, shape_id: int, box: tuple[float, float, float, float]) -> str:
    x, y, w, h = box
    scale = min(w / figure["width_px"], h / figure["height_px"])
    width, height = figure["width_px"] * scale, figure["height_px"] * scale
    left, top = x + (w - width) / 2, y + (h - height) / 2
    figure["placement_inches"] = [left, top, width, height]
    figure["effective_dpi"] = round(figure["width_px"] / width, 2)
    description = figure.get("alt_text") or figure["caption"]
    return (
        '<p:pic><p:nvPicPr>'
        f'<p:cNvPr id="{shape_id}" name={_attr(figure["figure_id"])} descr={_attr(description)}/>'
        '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        '<p:spPr><a:xfrm>'
        f'<a:off x="{round(left*EMU)}" y="{round(top*EMU)}"/>'
        f'<a:ext cx="{round(width*EMU)}" cy="{round(height*EMU)}"/>'
        '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )


def _attr(value: str) -> str:
    return '"' + escape(value, {'"': '&quot;'}) + '"'


def _source_footer(anchors: list[str], *, width: float, size: int) -> str:
    text = "Sources: " + " | ".join(" ".join(anchor.split()) for anchor in anchors)
    if re.search(r"[\u3400-\u9fff]", text):
        text = text.replace("Sources: ", "来源：", 1).replace(" | ", "，")
    capacity = width * 72 / (size / 100) * 0.92
    units = lambda value: sum(1.0 if unicodedata.east_asian_width(c) in "WF" else .56 for c in value)
    if units(text) <= capacity:
        return text
    suffix = "... [full sources in notes]"
    available, used, prefix = capacity - units(suffix), 0.0, []
    for char in text:
        advance = units(char)
        if used + advance > available:
            break
        prefix.append(char)
        used += advance
    return "".join(prefix).rstrip() + suffix


def _figure_slide_xml(slide: dict) -> str:
    layout, figures = slide["layout"], slide["figures"]
    def box(identifier: int, name: str, lines: list[str], rect: tuple, size=1800, bold=False):
        x, y, w, h = rect
        _check_text_fit(lines, w, h, size, f"{slide['slide_id']} {name}")
        return _text_box(identifier, name,
                         [_text_paragraph(t, size=size, color="17365D" if bold else "202020", bold=bold) for t in lines],
                         x=round(x*EMU), y=round(y*EMU), cx=round(w*EMU), cy=round(h*EMU), margin=0)
    pieces = [box(2, "Slide title", [slide["title"]], (.7, .3, 11.9, .95), 2800, True)]
    if layout == "figure-text":
        slots = [(.75, 1.65, 7.5, 4.7)]
        pieces.append(box(3, "Interpretation", slide["body_lines"], (8.6, 1.65, 3.9, 4.7), 2000))
        caption_boxes = [(.75, 6.45, 7.5, .5)]
    else:
        pieces.append(box(3, "Take-home finding", slide["body_lines"], (.75, 1.4, 11.8, .55), 2000))
        if layout == "comparison":
            slots = [(.75, 2.1, 5.65, 3.95), (6.95, 2.1, 5.65, 3.95)]
            caption_boxes = [(.75, 6.15, 5.65, .8), (6.95, 6.15, 5.65, .8)]
        else:
            slots = [(.75, 2.1, 11.8, 3.95)]
            caption_boxes = [(.75, 6.15, 11.8, .8)]
    for index, (figure, slot, caption) in enumerate(zip(figures, slots, caption_boxes)):
        pieces.append(_picture_xml(figure, f"rId{index+3}", 10+index*2, slot))
        pieces.append(box(11+index*2, "Figure caption", [figure["caption"]], caption, 1400))
    footer = _source_footer(slide["source_anchors"], width=11.8, size=1000)
    pieces.append(box(4, "Source anchors", [footer], (.75, 7.08, 11.8, .24), 1000))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}">'
            '<p:cSld><p:spTree>' + _group_shape_tree() + ''.join(pieces) + '</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def _zip_write(archive: zipfile.ZipFile, name: str, body: str | bytes) -> None:
    info = zipfile.ZipInfo(name, FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    archive.writestr(info, body.encode("utf-8") if isinstance(body, str) else body)


def _text_paragraph(text: str, *, size: int, color: str, bold: bool = False, bullet: bool = False, align: str = 'l') -> str:
    bullet_xml = '<a:buChar char="•"/>' if bullet else '<a:buNone/>'
    return (
        f'<a:p><a:pPr algn="{align}" marL="{342900 if bullet else 0}" indent="{-171450 if bullet else 0}">{bullet_xml}</a:pPr>'
        f'<a:r><a:rPr lang="zh-CN" altLang="en-US" sz="{size}" b="{1 if bold else 0}">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="Arial"/>'
        f'<a:ea typeface="Microsoft YaHei"/></a:rPr><a:t>{escape(text)}</a:t></a:r>'
        f'<a:endParaRPr lang="zh-CN" sz="{size}"/></a:p>'
    )


def _text_box(
    shape_id: int,
    name: str,
    paragraphs: list[str],
    *,
    x: int,
    y: int,
    cx: int,
    cy: int,
    margin: int = 91440,
    placeholder_type: str | None = None,
) -> str:
    placeholder = (
        f'<p:nvPr><p:ph type="{escape(placeholder_type)}" idx="1"/></p:nvPr>'
        if placeholder_type
        else '<p:nvPr/>'
    )
    return (
        '<p:sp><p:nvSpPr>'
        f'<p:cNvPr id="{shape_id}" name="{escape(name)}"/>'
        '<p:cNvSpPr txBox="1"/>' + placeholder + '</p:nvSpPr>'
        '<p:spPr><a:xfrm>'
        f'<a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>'
        '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" lIns="{margin}" tIns="{margin}" rIns="{margin}" bIns="{margin}" anchor="t"/>'
        '<a:lstStyle/>' + "".join(paragraphs) + '</p:txBody></p:sp>'
    )


def _group_shape_tree() -> str:
    return (
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
    )


def _cell_units(value: str) -> float:
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else
               .93 if c in "MWmw@" else .59 for c in value)


def _table_xml(table: dict, top: float) -> str:
    """Lay out a small native DrawingML table. Never truncate or rasterize a cell."""
    rows = table["values"]
    width = round(11.8 * EMU)
    size = 2100 if len(rows) <= 5 else 1800
    # Allocate the widest text in each column plus in-cell margins, in points.
    per_column = [max(_cell_units(cell) for cell in col) for col in zip(*rows)]
    for pt in range(size // 100, 16, -1):
        minimum = [max(78, pt * v * 1.07 + 26) for v in per_column]
        spare = 11.8 * 72 - sum(minimum)
        if spare >= 0:
            break
    else:
        raise ValueError("table: estimated text overflow; abbreviate headers or split the table across slides")
    widths = [round((v + spare / len(minimum)) * EMU / 72) for v in minimum]
    widths[-1] += width - sum(widths)
    row_height = round(min(.96, 4.02 / len(rows)) * EMU)
    height = row_height * len(rows)
    grid = "".join(f'<a:gridCol w="{w}"/>' for w in widths)
    xml_rows = []
    for i, row in enumerate(rows):
        cells = []
        for j, value in enumerate(row):
            fill = "123854" if not i else ("F0F6F7" if i % 2 else "FFFFFF")
            accent = table.get("emphasis_column") == j
            color = "FFFFFF" if not i else ("006C68" if accent else "14334B")
            para = _text_paragraph(value, size=pt*100, color=color, bold=not i or accent,
                                   align="l" if not j else "r")
            cells.append(
                '<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>' + para + '</a:txBody>'
                '<a:tcPr marL="127000" marR="127000" marT="38100" marB="38100" anchor="ctr">'
                + ''.join(f'<a:ln{side}><a:noFill/></a:ln{side}>' for side in ('L', 'R', 'T', 'B'))
                + f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>'
            )
        xml_rows.append(f'<a:tr h="{row_height}">' + ''.join(cells) + '</a:tr>')
    return (
        '<p:graphicFrame><p:nvGraphicFramePr>'
        f'<p:cNvPr id="5" name="Evidence table" descr={_attr(table["alt_text"])}/>'
        '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        f'<p:xfrm><a:off x="{round(.75*EMU)}" y="{round(top*EMU)}"/>'
        f'<a:ext cx="{width}" cy="{height}"/></p:xfrm>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f'<a:tbl><a:tblPr firstRow="1"/><a:tblGrid>{grid}</a:tblGrid>'
        + "".join(xml_rows) + '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
    )


def _slide_xml(slide: dict) -> str:
    title, body, anchors = slide["title"], slide["body_lines"], slide["source_anchors"]
    pieces = []

    def block(identifier, name, lines, y, height, size, color, bold=False):
        _check_text_fit(lines, 11.58, height, size, f"{slide['slide_id']} {name.lower()}")
        pieces.append(_text_box(
            identifier, name, [_text_paragraph(t, size=size, color=color, bold=bold) for t in lines],
            x=round(.75*EMU), y=round(y*EMU), cx=round(11.8*EMU), cy=round(height*EMU), margin=0,
        ))

    if slide["layout"] == "title":
        block(2, "Slide title", [title], 1.85, 1.56, 4400, "123854", True)
        block(3, "Scope", body, 3.63, 2.56, 2400, "006C68")
    elif (slide["chart"] and slide["chart"]["type"] == "interval") or (slide["table"] or {}).get("fallback"):
        block(2, "Slide title", [title], .36, .91, 3100, "123854", True)
        block(3, "Evidence-led content", [body[0]], 1.36, .76, 2100, "006C68")
        if slide["chart"]:
            graph = slide["chart"]
            pieces.append(native_chart.frame(graph["alt_text"], interval=True))
            key = "菱形表示均值差，横线表示 " + graph["level_label"] + "，竖线表示零。"
        else:
            pieces.append(_table_xml(slide["table"], 2.46))
            key = "区间端点与均值差在图上过于接近，改用表格列出数值。"
        block(6, "Interval key", [key], 4.75, .38, 1500, "435568")
        if len(body) > 1:
            block(7, "Interpretation", body[1:], 5.27, 1.48, 1800, "263D52")
    elif slide["layout"] in ("chart", "table"):
        block(2, "Slide title", [title], .43, .89, 3200, "123854", True)
        block(3, "Evidence-led content", [body[0]], 1.46, .78, 2100, "006C68")
        if len(body) > 2:
            raise ValueError("chart/table: put additional explanation in notes; one optional caption fits")
        if slide["chart"]:
            pieces.append(native_chart.frame(slide["chart"].get("alt_text", title)))
        else:
            top = 2.42 + max(0, 4 - len(slide["table"]["values"])) * .16
            pieces.append(_table_xml(slide["table"], top))
        if len(body) > 1:
            block(6, "Table caption", body[1:], 6.49, .36, 1600, "435568")
    else:
        block(2, "Slide title", [title], .55, 1.26, 3400, "123854", True)
        block(3, "Evidence-led content", [body[0]], 2.01, 1.32 if len(body) > 1 else 3.95,
              2600, "006C68", True)
        if len(body) > 1:
            block(5, "Interpretation", body[1:], 3.52, 3.16, 2100, "263D52")
    footer = _source_footer(anchors, width=11.8, size=1100)
    block(4, "Source anchors", [footer], 7.00, .31, 1100, "536877")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sld xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}">'
        '<p:cSld><p:spTree>' + _group_shape_tree() + ''.join(pieces) + '</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
    )


def _notes_xml(notes: str, anchors: list[str], result_uses: list[dict[str, Any]]) -> str:
    note_lines = [notes, "[Sources]"] + [f"- {anchor}" for anchor in anchors]
    if result_uses:
        note_lines.append("[Results]")
        note_lines.extend(
            f"- {item['result_id']}:{item['field']} = {item['rendered']}"
            for item in result_uses
        )
    body = _text_box(
        2,
        "Speaker notes",
        [_text_paragraph(line, size=1200, color="202020", bullet=line.startswith("- ")) for line in note_lines],
        x=685800,
        y=685800,
        cx=5486400,
        cy=7772400,
        placeholder_type="body",
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:notes xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}">'
        '<p:cSld><p:spTree>' + _group_shape_tree() + body + '</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
    )


def _theme_xml() -> str:
    # PowerPoint needs at least three entries in each theme style matrix list.
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    lines = ''.join(f'<a:ln w="{w}">{fill}</a:ln>' for w in (6350, 12700, 19050))
    effect = '<a:effectStyle><a:effectLst/></a:effectStyle>'
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="{DML}" name="ZJU Research"><a:themeElements>
<a:clrScheme name="ZJU Research"><a:dk1><a:srgbClr val="202020"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="17365D"/></a:dk2><a:lt2><a:srgbClr val="F2F5F8"/></a:lt2><a:accent1><a:srgbClr val="17365D"/></a:accent1><a:accent2><a:srgbClr val="0072B2"/></a:accent2><a:accent3><a:srgbClr val="009E73"/></a:accent3><a:accent4><a:srgbClr val="D55E00"/></a:accent4><a:accent5><a:srgbClr val="CC79A7"/></a:accent5><a:accent6><a:srgbClr val="E69F00"/></a:accent6><a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink></a:clrScheme>
<a:fontScheme name="ZJU Research"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface="Arial"/></a:majorFont><a:minorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface="Arial"/></a:minorFont></a:fontScheme>
<a:fmtScheme name="ZJU Research"><a:fillStyleLst>{fill*3}</a:fillStyleLst><a:lnStyleLst>{lines}</a:lnStyleLst><a:effectStyleLst>{effect*3}</a:effectStyleLst><a:bgFillStyleLst>{fill*3}</a:bgFillStyleLst></a:fmtScheme>
</a:themeElements></a:theme>'''


def _master_xml() -> str:
    empty_styles = (
        '<a:lvl1pPr marL="0" algn="l"><a:defRPr sz="2400"/></a:lvl1pPr>'
        '<a:lvl2pPr marL="342900" algn="l"><a:defRPr sz="2000"/></a:lvl2pPr>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldMaster xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}">'
        '<p:cSld name="ZJU Research Master"><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        '<p:spTree>' + _group_shape_tree() + '</p:spTree></p:cSld>'
        '<p:clrMap accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" bg1="lt1" bg2="lt2" folHlink="folHlink" hlink="hlink" tx1="dk1" tx2="dk2"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle>' + empty_styles + '</p:titleStyle><p:bodyStyle>' + empty_styles + '</p:bodyStyle><p:otherStyle>' + empty_styles + '</p:otherStyle></p:txStyles>'
        '</p:sldMaster>'
    )


def _layout_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldLayout xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}" type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree>' + _group_shape_tree() + '</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
    )


def _notes_master_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:notesMaster xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}">'
        '<p:cSld name="Notes Master"><p:spTree>' + _group_shape_tree() + '</p:spTree></p:cSld>'
        '<p:clrMap accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" bg1="lt1" bg2="lt2" folHlink="folHlink" hlink="hlink" tx1="dk1" tx2="dk2"/>'
        '<p:hf hdr="0" ftr="0" dt="0" sldNum="0"/><p:notesStyle><a:lvl1pPr marL="0"><a:defRPr sz="1200"/></a:lvl1pPr></p:notesStyle>'
        '</p:notesMaster>'
    )


def _relationships(rows: list[tuple[str, str, str]]) -> str:
    content = "".join(
        f'<Relationship Id="{escape(rel_id)}" Type="{escape(rel_type)}" Target="{escape(target)}"/>'
        for rel_id, rel_type, target in rows
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + content + '</Relationships>'
    )


def build_presentation(
    plan_path: Path,
    output_path: Path,
    *,
    registry_path: Path | None = None,
) -> dict[str, Any]:
    plan_path = plan_path.resolve()
    payload = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("deck plan must be a JSON object")
    validation = validate(payload)
    if not validation["valid"]:
        raise ValueError(f"deck plan is invalid: {validation['findings']}")
    registry, results = load_registry(registry_path.resolve() if registry_path else None)
    rendered_slides: list[dict[str, Any]] = []
    all_result_uses: list[dict[str, Any]] = []
    all_anchors: set[str] = set()
    for index, slide in enumerate(payload["slides"], 1):
        title, title_uses = resolve_result_tokens(str(slide["title"]), results)
        claim, claim_uses = resolve_result_tokens(str(slide["claim"]), results)
        notes, notes_uses = resolve_result_tokens(str(slide["speaker_notes"]), results)
        on_slide = slide.get("on_slide_text", [])
        if isinstance(on_slide, str):
            on_slide = [on_slide]
        if not isinstance(on_slide, list):
            raise ValueError(f"slides[{index}].on_slide_text must be a string or list")
        rendered_lines: list[str] = [claim]
        line_uses: list[dict[str, Any]] = []
        for line_number, line in enumerate(on_slide, 1):
            rendered, uses = resolve_result_tokens(str(line), results)
            rendered_lines.append(rendered)
            line_uses.extend(dict(ref, location=f"body[{line_number}]") for ref in uses)
        if len(rendered_lines) > 7:
            raise ValueError(f"slides[{index}] exceeds the bounded seven-line content budget")
        anchors = [str(item).strip() for item in slide.get("source_anchors", [])]
        if not anchors or any(not item for item in anchors):
            raise ValueError(f"slides[{index}] requires non-empty source anchors")
        figures = _load_figures(slide, plan_path.parent)
        chart = None
        if "chart" in slide:
            chart, chart_refs = native_chart.prepare(slide["chart"], resolve_result_tokens, results)
            line_uses.extend(chart_refs)
            if "alt_text" in chart:
                chart["alt_text"], refs = resolve_result_tokens(chart["alt_text"], results)
                line_uses.extend(dict(ref, location="chart.alt_text") for ref in refs)
                if PLACEHOLDER.search(chart["alt_text"]):
                    raise ValueError(f"slides[{index}].chart.alt_text contains an unresolved placeholder")
            if chart.get("source_anchor") and chart["source_anchor"] not in anchors:
                anchors.append(chart["source_anchor"])
        table = None
        if chart and chart.get("table_fallback"):
            table = {"values": [[chart["level_label"]+"下限", chart["unit_title"], chart["level_label"]+"上限"],
                                [r["rendered"] for r in chart_refs]],
                     "emphasis_column": 1, "alt_text": chart["alt_text"], "fallback": chart["table_fallback"]}
            chart = None
        if "table" in slide:
            config = slide["table"]
            values = []
            for row_no, row in enumerate(config["values"], 1):
                cells = []
                for col_no, cell in enumerate(row, 1):
                    value, uses = resolve_result_tokens(str(cell), results)
                    if PLACEHOLDER.search(value):
                        raise ValueError(f"slides[{index}].table contains an unresolved placeholder")
                    cells.append(value)
                    line_uses.extend(dict(ref, location=f"table.r{row_no}c{col_no}") for ref in uses)
                values.append(cells)
            alt, refs = resolve_result_tokens(config.get("alt_text", title), results)
            line_uses.extend(dict(ref, location="table.alt_text") for ref in refs)
            if PLACEHOLDER.search(alt):
                raise ValueError(f"slides[{index}].table.alt_text contains an unresolved placeholder")
            table = {"values": values, "alt_text": alt,
                     "emphasis_column": config.get("emphasis_column")}
            if config.get("source_anchor") and config["source_anchor"] not in anchors:
                anchors.append(config["source_anchor"])
        layout = slide.get("layout") or ("chart" if chart else "table" if table else "comparison" if len(figures) == 2 else
            ("figure-text" if figures and figures[0]["height_px"] > figures[0]["width_px"] else
             "figure-dominant" if figures else "text"))
        if table and table.get("fallback"):
            layout = "table"
        required_images = IMAGE_COUNTS[layout]
        if len(figures) != required_images:
            raise ValueError(f"{layout} requires {required_images} figures")
        for figure in figures:
            figure["binding_info"] = check_figure_source(figure, plan_path.parent, figure["sha256"], registry_path)
            for field in ("caption", "alt_text"):
                if field in figure:
                    figure[field], refs = resolve_result_tokens(figure[field], results)
                    if PLACEHOLDER.search(figure[field]):
                        raise ValueError("figure text contains an unresolved placeholder")
                    line_uses.extend(dict(ref, location=f"figure[{figure['figure_id']}].{field}") for ref in refs)
            if figure["source_anchor"] not in anchors:
                anchors.append(figure["source_anchor"])
            notes += f"\n[Figure {figure['figure_id']}] {figure['caption']} | {figure['source_anchor']}"
        combined = " ".join([title, *rendered_lines, notes, *anchors])
        if PLACEHOLDER.search(combined):
            raise ValueError(f"slides[{index}] contains an unresolved placeholder")
        for name, entries in (("title",title_uses), ("claim",claim_uses), ("notes",notes_uses)):
            for entry in entries:
                entry["location"] = name
        uses = title_uses + claim_uses + notes_uses + line_uses
        for entry in uses:
            entry["location"] = f"slide[{index}]." + entry["location"]
            entry["slide_id"] = str(slide["slide_id"])
        all_result_uses.extend(uses)
        all_anchors.update(anchors)
        all_anchors.update(slide.get("source_details", []))
        rendered_slides.append({
            "slide_id": str(slide["slide_id"]),
            "title": title,
            "body_lines": rendered_lines,
            "speaker_notes": notes,
            "source_anchors": anchors,
            "source_details": slide.get("source_details", []),
            "result_uses": uses,
            "figures": figures,
            "layout": layout,
            "table": table,
            "chart": chart,
        })

    # Preflight every layout before opening the output file.
    slide_xml = [_figure_slide_xml(slide) if slide["figures"] else
                 _slide_xml(slide)
                 for slide in rendered_slides]
    media = {figure["media_name"]: figure["content"] for slide in rendered_slides for figure in slide["figures"]}
    input_paths = {plan_path} | ({registry_path.resolve()} if registry_path else set())
    input_paths.update(figure["resolved_path"] for slide in rendered_slides for figure in slide["figures"])
    if output_path.resolve() in input_paths:
        raise ValueError("output must not replace the plan, registry, or source figure")

    slide_count = len(rendered_slides)
    presentation_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation xmlns:a="{DML}" xmlns:r="{REL}" xmlns:p="{PML}" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
        '<p:sldIdLst>'
        + "".join(f'<p:sldId id="{256 + index}" r:id="rId{index + 2}"/>' for index in range(1, slide_count + 1))
        + '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>'
        '<p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle><a:defPPr><a:defRPr lang="zh-CN"/></a:defPPr></p:defaultTextStyle></p:presentation>'
    )
    presentation_rels = [
        ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", "slideMasters/slideMaster1.xml"),
        ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster", "notesMasters/notesMaster1.xml"),
    ] + [
        (f"rId{index + 2}", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", f"slides/slide{index}.xml")
        for index in range(1, slide_count + 1)
    ]
    charts = {i: s["chart"] for i, s in enumerate(rendered_slides, 1) if s["chart"]}
    chart_parts = {key: value for i, chart in charts.items() for key, value in native_chart.parts(i, chart).items()}
    content_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/theme/theme2.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ]
    for index in range(1, slide_count + 1):
        content_overrides.extend([
            f'<Override PartName="/ppt/slides/slide{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>',
            f'<Override PartName="/ppt/notesSlides/notesSlide{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>',
        ])
    for index in charts:
        content_overrides.extend([
            f'<Override PartName="/ppt/charts/chart{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>',
            f'<Override PartName="/ppt/embeddings/data{index}.xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>',
        ])
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpg" ContentType="image/jpeg"/>'
        + "".join(content_overrides) + '</Types>'
    )
    root_rels = _relationships([
        ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", "ppt/presentation.xml"),
        ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml"),
        ("rId3", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties", "docProps/app.xml"),
    ])
    master_rels = _relationships([
        ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", "../slideLayouts/slideLayout1.xml"),
        ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", "../theme/theme1.xml"),
    ])
    layout_rels = _relationships([
        ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", "../slideMasters/slideMaster1.xml"),
    ])
    notes_master_rels = _relationships([
        ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", "../theme/theme2.xml"),
    ])
    title = str(payload.get("title") or payload.get("project_id"))
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f'<dc:title>{escape(title)}</dc:title><dc:subject>source-grounded research presentation</dc:subject>'
        '<dc:creator>zju-research-skills</dc:creator><cp:lastModifiedBy>zju-research-skills</cp:lastModifiedBy>'
        '</cp:coreProperties>'
    )
    app_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        f'<Application>zju-research-skills</Application><PresentationFormat>Widescreen</PresentationFormat><Slides>{slide_count}</Slides>'
        f'<Notes>{slide_count}</Notes><HiddenSlides>0</HiddenSlides><MMClips>0</MMClips><ScaleCrop>false</ScaleCrop>'
        '<AppVersion>1.0000</AppVersion></Properties>'
    )

    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w") as archive:
        _zip_write(archive, "[Content_Types].xml", content_types)
        _zip_write(archive, "_rels/.rels", root_rels)
        _zip_write(archive, "docProps/core.xml", core_xml)
        _zip_write(archive, "docProps/app.xml", app_xml)
        _zip_write(archive, "ppt/presentation.xml", presentation_xml)
        _zip_write(archive, "ppt/_rels/presentation.xml.rels", _relationships(presentation_rels))
        _zip_write(archive, "ppt/theme/theme1.xml", _theme_xml())
        # The slide master and notes master need separate theme parts in desktop PowerPoint.
        _zip_write(archive, "ppt/theme/theme2.xml", _theme_xml())
        _zip_write(archive, "ppt/slideMasters/slideMaster1.xml", _master_xml())
        _zip_write(archive, "ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        _zip_write(archive, "ppt/slideLayouts/slideLayout1.xml", _layout_xml())
        _zip_write(archive, "ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels)
        _zip_write(archive, "ppt/notesMasters/notesMaster1.xml", _notes_master_xml())
        _zip_write(archive, "ppt/notesMasters/_rels/notesMaster1.xml.rels", notes_master_rels)
        for name, part in sorted(chart_parts.items()):
            _zip_write(archive, name, part)
        for media_name, content in sorted(media.items()):
            _zip_write(archive, f"ppt/media/{media_name}", content)
        for index, slide in enumerate(rendered_slides, 1):
            _zip_write(
                archive,
                f"ppt/slides/slide{index}.xml",
                slide_xml[index-1],
            )
            _zip_write(
                archive,
                f"ppt/slides/_rels/slide{index}.xml.rels",
                _relationships([
                    ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", "../slideLayouts/slideLayout1.xml"),
                    ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide", f"../notesSlides/notesSlide{index}.xml"),
                ] + [(f"rId{image_index+3}", REL + "/image", "../media/" + figure["media_name"])
                     for image_index, figure in enumerate(slide["figures"])]
                  + ([("rId3", REL + "/chart", f"../charts/chart{index}.xml")] if index in charts else [])),
            )
            _zip_write(
                archive,
                f"ppt/notesSlides/notesSlide{index}.xml",
                _notes_xml(slide["speaker_notes"], slide["source_anchors"] + slide["source_details"], slide["result_uses"]),
            )
            _zip_write(
                archive,
                f"ppt/notesSlides/_rels/notesSlide{index}.xml.rels",
                _relationships([
                    ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster", "../notesMasters/notesMaster1.xml"),
                    ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", f"../slides/slide{index}.xml"),
                ]),
            )

    verification = verify_pptx(
        output_path,
        expected_slide_count=slide_count,
        expected_charts=charts,
        expected_tables={i: row["table"]["values"] for i, row in enumerate(rendered_slides, 1) if row["table"]},
        expected_anchors=all_anchors,
        expected_notes={i: s["source_anchors"] + s["source_details"]
                        for i,s in enumerate(rendered_slides,1)},
        expected_result_ids={item["result_id"] for item in all_result_uses},
    )
    if not verification["valid"]:
        raise ValueError(f"generated PPTX failed OOXML verification: {verification['findings']}")
    layout_qa = audit_presentation(output_path)
    if not layout_qa["valid"]:
        raise ValueError(f"generated PPTX failed geometry/media audit: {layout_qa['findings']}")
    return {
        "schema_version": "1.0",
        "project_id": payload["project_id"],
        "source_id": payload["source_id"],
        "slide_count": slide_count,
        "layout_substitutions": [{"slide_id": s["slide_id"], "reason": s["table"]["fallback"],
                                  "requested":"interval", "delivered":"table"}
                                 for s in rendered_slides if (s["table"] or {}).get("fallback")],
        "native_charts": [{"slide_id": rendered_slides[i-1]["slide_id"], "type": chart["type"],
                           "workbook": f"ppt/embeddings/data{i}.xlsx", "cache_verified_on_reopen": True}
                          for i, chart in charts.items()],
        "native_tables": [{"slide_id": s["slide_id"], "rows": len(s["table"]["values"]),
                           "columns": len(s["table"]["values"][0]), "values_verified_on_reopen": True}
                          for s in rendered_slides if s["table"]],
        "source_anchors": sorted(all_anchors),
        "result_uses": all_result_uses,
        "figure_assets": [{"slide_id": slide["slide_id"], "layout": slide["layout"],
                           **f["binding_info"],
                           **{k: f[k] for k in ("figure_id", "path", "source_anchor", "caption", "sha256", "width_px", "height_px", "placement_inches", "effective_dpi")}}
                          for slide in rendered_slides for f in slide["figures"]],
        "inputs": {
            "deck_plan": {"path": plan_path.name, "sha256": sha256_file(plan_path)},
            "result_registry": (
                {"path": registry_path.resolve().name, "sha256": sha256_file(registry_path.resolve()), "registry_version": registry.get("registry_version")}
                if registry_path and registry is not None
                else None
            ),
        },
        "artifact": {
            "path": output_path.name,
            "format": "pptx",
            "sha256": sha256_file(output_path),
            "bytes": output_path.stat().st_size,
            "aspect_ratio": "16:9",
        },
        "qa": {
            "deck_plan_validation": "passed",
            "ooxml_reopen": "passed",
            "placeholder_scan": "passed",
            "source_resolution": "passed",
            "result_token_resolution": "passed",
            "speaker_notes_present": True,
            "verification": verification,
            "geometry_and_media": layout_qa,
            "render_and_human_visual_review": "required",
        },
    }


def verify_pptx(
    path: Path,
    *,
    expected_slide_count: int,
    expected_charts: dict[int, dict] | None = None,
    expected_tables: dict[int, list[list[str]]] | None = None,
    expected_anchors: set[str] | None = None,
    expected_notes: dict[int,list[str]] | None = None,
    expected_result_ids: set[str] | None = None,
) -> dict[str, Any]:
    findings: list[str] = []
    visible_text = ""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            required = {
                "[Content_Types].xml",
                "_rels/.rels",
                "ppt/presentation.xml",
                "ppt/slideMasters/slideMaster1.xml",
                "ppt/slideLayouts/slideLayout1.xml",
                "ppt/notesMasters/notesMaster1.xml",
            }
            for index in range(1, expected_slide_count + 1):
                required.update({
                    f"ppt/slides/slide{index}.xml",
                    f"ppt/slides/_rels/slide{index}.xml.rels",
                    f"ppt/notesSlides/notesSlide{index}.xml",
                    f"ppt/notesSlides/_rels/notesSlide{index}.xml.rels",
                })
            missing = required - names
            if missing:
                findings.append(f"missing OOXML parts: {sorted(missing)}")
            bad = archive.testzip()
            if bad:
                findings.append(f"corrupt ZIP member: {bad}")
            xml_parts = [
                name for name in sorted(names)
                if (name.startswith("ppt/slides/slide") or name.startswith("ppt/notesSlides/notesSlide"))
                and name.endswith(".xml")
            ]
            text_runs: list[str] = []
            for name in xml_parts:
                root = ET.fromstring(archive.read(name))
                text_runs.extend(node.text or "" for node in root.iter() if node.tag.endswith("}t"))
            for i, expected in (expected_charts or {}).items():
                if not native_chart.verify(archive, i, expected):
                    findings.append(f"slide {i}: chart or embedded workbook differs from plan")
            for i, expected in (expected_notes or {}).items():
                note = ET.fromstring(archive.read(f"ppt/notesSlides/notesSlide{i}.xml"))
                paragraphs = ["".join(t.text or "" for t in p.iter(f"{{{DML}}}t"))
                              for p in note.iter(f"{{{DML}}}p")]
                start = paragraphs.index("[Sources]")+1 if "[Sources]" in paragraphs else None
                if start is None or paragraphs[start:start+len(expected)] != ["- "+s for s in expected]:
                    findings.append(f"slide {i}: source labels or evidence differ from speaker notes")
            for i, expected in (expected_tables or {}).items():
                root = ET.fromstring(archive.read(f"ppt/slides/slide{i}.xml"))
                tables = root.findall(f".//{{{DML}}}tbl")
                if len(tables) != 1:
                    findings.append(f"slide {i}: expected one editable table")
                    continue
                actual = [["".join(t.text or "" for t in c.iter(f"{{{DML}}}t"))
                           for c in r.findall(f"{{{DML}}}tc")] for r in tables[0].findall(f"{{{DML}}}tr")]
                if actual != expected:
                    findings.append(f"slide {i}: native table values differ from plan")
            visible_text = " ".join(text_runs)
            if PLACEHOLDER.search(visible_text):
                findings.append("presentation contains unresolved placeholder text")
            for anchor in sorted(expected_anchors or set()):
                if anchor not in visible_text:
                    findings.append(f"source anchor missing from slides/notes: {anchor}")
            for result_id in sorted(expected_result_ids or set()):
                if result_id not in visible_text:
                    findings.append(f"result ID missing from notes provenance: {result_id}")
            slide_parts = [name for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
            if len(slide_parts) != expected_slide_count:
                findings.append(f"slide count mismatch: expected {expected_slide_count}, found {len(slide_parts)}")
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        findings.append(f"could not reopen PPTX package: {exc}")
    return {"valid": not findings, "visible_characters": len(visible_text), "findings": findings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    try:
        manifest = build_presentation(args.plan, args.output, registry_path=args.registry)
        manifest_path = args.manifest or args.output.with_suffix(".manifest.json")
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({
        "valid": True,
        "slides": manifest["slide_count"],
        "output": str(args.output.resolve()),
        "manifest": str(manifest_path.resolve()),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
