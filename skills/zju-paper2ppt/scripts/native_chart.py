"""Generate and reconcile native PowerPoint category charts and editable workbooks."""
from __future__ import annotations

import io
import math
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
LABELS = ("123854", "007871", "AF5A1B", "684499")
FORMATS = {"0", "0.0", "0.00", "0.000", "0%", "0.0%", "0.00%"}
TOKEN = re.compile(r"\{\{result:[^:}|]+:[^|}]+\}\}")


def _label(s, maximum=22):
    return isinstance(s, str) and 0 < len(s.strip()) <= maximum and "\n" not in s and s.strip() == s


def _numeric_cell(x):
    return type(x) in (int, float) and math.isfinite(x)


def check_config(chart: dict) -> None:
    if not isinstance(chart, dict) or chart.get("type") not in ("column", "line"):
        raise ValueError("chart.type must be column or line")
    extra = set(chart) - {"type", "categories", "series", "y_title", "format", "source_anchor",
                           "equally_spaced", "alt_text"}
    if extra:
        raise ValueError(f"unsupported chart options: {sorted(extra)}")
    if chart["type"] == "line" and chart.get("equally_spaced") is not True:
        raise ValueError("line requires ordered equally_spaced categories; use an XY figure for irregular times")
    if not _label(chart.get("y_title"), 35):
        raise ValueError("chart.y_title must identify the measured variable and its units")
    for key in ("source_anchor", "alt_text"):
        if key in chart and not _label(chart[key], 600):
            raise ValueError(f"invalid chart.{key}")
    if not isinstance(chart.get("format"), str) or chart["format"] not in FORMATS:
        raise ValueError("chart.format must specify display precision, e.g. 0.0 or 0.0%")
    cats = chart.get("categories")
    if (not isinstance(cats, list) or not 2 <= len(cats) <= 12
            or not all(_label(x, 18 if len(cats) <= 6 else 9) for x in cats) or len(set(cats)) != len(cats)):
        raise ValueError("provide 2–12 distinct short category labels")
    rows = chart.get("series")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4:
        raise ValueError("provide 1–4 series on one common scale")
    names = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"name", "values"} or not _label(row.get("name")):
            raise ValueError("series requires just name and values")
        if row["name"] in names:
            raise ValueError("duplicate series name")
        names.add(row["name"])
        vals = row["values"]
        if not isinstance(vals, list) or len(vals) != len(cats):
            raise ValueError("one chart value is required for each category")
        for value in vals:
            if isinstance(value, str) and TOKEN.fullmatch(value):
                continue
            if not _numeric_cell(value):
                raise ValueError("use finite numbers or unformatted result tokens for chart data")
            if chart["format"].endswith("%") and abs(value) > 1:
                raise ValueError("for percentage proportions use 0.31 for 31%; for >100% use point values and a unit title")


def prepare(chart, resolve, results):
    check_config(chart)
    prepared, uses = {**chart, "series": []}, []
    for series, row in enumerate(chart["series"], 1):
        values = []
        for category, cell in enumerate(row["values"], 1):
            if isinstance(cell, str):
                rendered, refs = resolve(cell, results)
                cell = float(rendered)
                uses.extend(dict(ref, location=f"chart.series[{series}].value[{category}]") for ref in refs)
            if not _numeric_cell(cell):
                raise ValueError("chart data must be numeric")
            values.append(cell)
        prepared["series"].append({"name": row["name"], "values": values})
    check_config(prepared)
    return prepared, uses


def _workbook(chart):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.column_dimensions["A"].width = 28
    labels = [chart["y_title"]] + [r["name"] for r in chart["series"]]
    for c, name in enumerate(labels, 1):
        header = ws.cell(1, c, name)
        header.data_type = "s"
    for i, cat in enumerate(chart["categories"], 2):
        ws.cell(i, 1, cat).data_type = "s"
        for j, row in enumerate(chart["series"], 2):
            cell = ws.cell(i, j, row["values"][i-2])
            cell.number_format = chart["format"]
            ws.column_dimensions[cell.column_letter].width = 22
    content, output = io.BytesIO(), io.BytesIO()
    wb.save(content)
    wb.close()
    # Avoid build dates in the embedded ZIP and do not attribute authorship to openpyxl.
    with zipfile.ZipFile(content) as src, zipfile.ZipFile(output, "w") as dst:
        for name in sorted(src.namelist()):
            blob = src.read(name)
            if name == "docProps/core.xml":
                blob = b'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"/>'
            dst.writestr(zipfile.ZipInfo(name), blob, compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()


def _ref(formula, values, fmt=None):
    kind = "num" if fmt else "str"
    points = "".join(f'<c:pt idx="{i}"><c:v>{escape(str(x))}</c:v></c:pt>' for i, x in enumerate(values))
    code = f"<c:formatCode>{fmt}</c:formatCode>" if fmt else ""
    return (f"<c:{kind}Ref><c:f>Data!{formula}</c:f><c:{kind}Cache>{code}"
            f'<c:ptCount val="{len(values)}"/>{points}</c:{kind}Cache></c:{kind}Ref>')


def _font(size=1500, color="203A50"):
    return (f'<a:defRPr sz="{size}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            '<a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/></a:defRPr>')


def _tx(size=1500):
    return ('<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr>' + _font(size) +
            '</a:pPr><a:endParaRPr lang="zh-CN"/></a:p></c:txPr>')


def _graph(chart):
    cats = chart["categories"]
    fmt, kind = chart["format"], chart["type"]
    column = kind == "column"
    plot = ['<c:barChart><c:barDir val="col"/><c:grouping val="clustered"/>' if column
            else '<c:lineChart><c:grouping val="standard"/>']
    rows = chart["series"]
    for i, row in enumerate(rows):
        x = chr(ord("B") + i)
        fill = f'<a:solidFill><a:srgbClr val="{LABELS[i]}"/></a:solidFill>'
        color = (f'<c:spPr>{fill}<a:ln><a:noFill/></a:ln></c:spPr>' if column else
                 f'<c:spPr><a:ln w="33020">{fill}</a:ln></c:spPr><c:marker>'
                 f'<c:symbol val="{("circle","diamond","square","triangle")[i]}"/>'
                 f'<c:size val="7"/><c:spPr>{fill}<a:ln>{fill}</a:ln></c:spPr></c:marker>')
        plot.append(f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx>'
                    + _ref(f'${x}$1', [row["name"]]) + '</c:tx>' + color
                    + '<c:cat>' + _ref(f'$A$2:$A${len(cats)+1}', cats) + '</c:cat>'
                    + '<c:val>' + _ref(f'${x}$2:${x}${len(cats)+1}', row["values"], fmt) + '</c:val>'
                    + ('' if column else '<c:smooth val="0"/>') + '</c:ser>')
    if len(rows) * len(cats) <= 10 and column:
        plot.append(f'<c:dLbls><c:numFmt formatCode="{fmt}" sourceLinked="0"/>{_tx(1400)}'
                    '<c:dLblPos val="outEnd"/><c:showLegendKey val="0"/><c:showVal val="1"/>'
                    '<c:showCatName val="0"/><c:showSerName val="0"/></c:dLbls>')
    plot.append('<c:gapWidth val="75"/>' if column else '<c:marker val="1"/><c:smooth val="0"/>')
    plot.append('<c:axId val="10"/><c:axId val="20"/>' + ('</c:barChart>' if column else '</c:lineChart>'))
    values = [v for row in rows for v in row["values"]]
    limits = ""
    if column:
        if min(values) >= 0:
            limits = '<c:min val="0"/>'
        elif max(values) <= 0:
            limits = '<c:max val="0"/>'
    legend = ('<c:legend><c:legendPos val="b"/><c:overlay val="0"/>' + _tx() + '</c:legend>') if len(rows) > 1 else ''
    axis = ('<c:title><c:tx><c:rich><a:bodyPr rot="-5400000"/><a:lstStyle/><a:p><a:pPr>'
            + _font(1500) + '</a:pPr><a:r><a:t>' + escape(chart["y_title"]) +
            '</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{R}"><c:lang val="zh-CN"/>'
        '<c:chart><c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>' + ''.join(plot) +
        '<c:catAx><c:axId val="10"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        '<c:delete val="0"/><c:axPos val="b"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
        '<c:tickLblPos val="low"/>' + _tx() +
        '<c:crossAx val="20"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/></c:catAx>'
        '<c:valAx><c:axId val="20"/><c:scaling><c:orientation val="minMax"/>' + limits + '</c:scaling>'
        '<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines><c:spPr><a:ln w="8000">'
        '<a:solidFill><a:srgbClr val="E1E9EC"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
        + axis + f'<c:numFmt formatCode="{fmt}" sourceLinked="0"/>'
        '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        + _tx() + '<c:crossAx val="10"/><c:crosses val="autoZero"/><c:crossBetween val="between"/>'
        '</c:valAx></c:plotArea>' + legend + '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>' + _tx() +
        '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>'
    )


def frame(alt_text):
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="5" name="Data chart" descr="'
        + escape(alt_text, {'"': '&quot;'}) + '"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="685800" y="2103120"/><a:ext cx="10789920" cy="3794760"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" r:id="rId3"/>'
        '</a:graphicData></a:graphic></p:graphicFrame>'
    )


def parts(index, chart):
    return {
        f"ppt/charts/chart{index}.xml": _graph(chart),
        f"ppt/charts/_rels/chart{index}.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{R}/package" Target="../embeddings/data{index}.xlsx"/>'
            '</Relationships>'),
        f"ppt/embeddings/data{index}.xlsx": _workbook(chart),
    }


def verify(archive, index, expected):
    """Compare each requested source cell with the workbook AND chart cache."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        root = ET.fromstring(archive.read(f"ppt/charts/chart{index}.xml"))
        wb = load_workbook(io.BytesIO(archive.read(f"ppt/embeddings/data{index}.xlsx")), read_only=True)
        try:
            cells = list(wb["Data"].values)
        finally:
            wb.close()
        cats, series = expected["categories"], expected["series"]
        found = root.findall(f".//{{{C}}}ser")
        if len(found) != len(series) or len(cells) != len(cats) + 1:
            return False
        if cells[0] != tuple([expected["y_title"]] + [r["name"] for r in series]):
            return False
        if [row[0] for row in cells[1:]] != cats:
            return False
        for i, (s, row) in enumerate(zip(found, series), 1):
            def points(tag):
                return [x.text for x in s.findall(f"c:{tag}//c:pt/c:v", {"c": C})]
            if points("tx") != [row["name"]] or points("cat") != cats:
                return False
            cached = points("val")
            if len(cached) != len(cats):
                return False
            for j, value in enumerate(row["values"]):
                if float(cached[j]) != value or not math.isclose(cells[j+1][i], value, rel_tol=1e-14):
                    return False
        return True
    except (OSError, KeyError, IndexError, TypeError, ValueError, zipfile.BadZipFile, ET.ParseError, InvalidFileException):
        return False
