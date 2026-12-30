"""Generate and reconcile native PowerPoint category and interval charts and editable workbooks."""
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


def _check_interval(chart):
    if set(chart) - {"type", "result_id", "source_anchor", "alt_text"}:
        raise ValueError("interval uses one result_id, not manual values, limits or units")
    if not _label(chart.get("result_id"), 120) or re.search(r"[|:{}]", chart["result_id"]):
        raise ValueError("interval requires one result_id")
    for key in ("source_anchor", "alt_text"):
        if key in chart and not _label(chart[key], 600):
            raise ValueError(f"invalid interval {key}")


INTERVAL_FIELDS = ("ci.lower", "estimate", "ci.upper")


def _interval_data(chart, resolve, results):
    key = chart["result_id"]
    row = results.get(key, {})
    if row.get("status") != "verified" or row.get("effect_measure") != "mean_difference":
        raise ValueError("interval requires a verified mean_difference, not a ratio, slope or group mean")
    unit = row.get("effect_unit", row.get("unit"))
    if (not _label(unit, 20) or unit in ("not_specified", "%", "％")
            or (row.get("unit") and unit != row.get("unit"))):
        raise ValueError("interval needs the unit of the contrast, e.g. percentage points")
    ci = row.get("ci")
    if not isinstance(ci, dict) or not _numeric_cell(ci.get("level")) or not 0 < ci["level"] < 1:
        raise ValueError("interval requires a confidence level between 0 and 1")
    values, uses = [], []
    for index, field in enumerate(INTERVAL_FIELDS, 1):
        value = row.get("estimate") if field == "estimate" else ci.get(field.split(".")[-1])
        if not _numeric_cell(value):
            raise ValueError(f"interval requires finite {field}")
        _, refs = resolve("{{result:" + key + ":" + field + "}}", results)
        uses.extend(dict(ref, location=f"chart.series[1].value[{index}]") for ref in refs)
        values.append(value)
    low, center, high = values
    if not low <= center <= high or low == high:
        raise ValueError("interval must contain the estimate and have positive width")
    # One neutral, additive scale with an explicit zero. Never truncate a point.
    largest = max(abs(low), abs(high))
    if not 1e-280 <= largest <= 1e280:
        raise ValueError("rescale the interval before plotting")
    step = 10.0 ** math.floor(math.log10(largest))
    step *= next(s for s in (.2, .25, .5, 1, 2, 2.5) if largest <= 5*s*step)
    limit = max(2, math.ceil(largest / step + .20)) * step
    narrow = min(center-low, high-center) / (2*limit) < .015
    digits = max(0, -math.floor(math.log10(step)))
    if abs(step * 10**min(digits, 12) % 1) > 1e-8:
        digits += 1
    fmt = "0.00E+00" if digits > 4 or step >= 10000 else ("0." + "0"*digits if digits else "0")
    title = "均值差（" + unit + "）"
    title_level = f"{ci['level']:.8%}".rstrip("%").rstrip("0").rstrip(".") + "%"
    level = title_level + " 置信区间"
    if title_level in {"0%", "100%"}:
        raise ValueError("confidence level is too extreme to display")
    data = {**chart, "values": values, "unit_title": title, "level_label": level, "tick": step,
            "limit":limit, "format": fmt, "categories":[level+"下限", "均值差", level+"上限"],
            "y_title":"统计量", "series":[{"name":title,"values":values},{"name":"定位行（固定为 1）","values":[1,1,1]}]}
    data.setdefault("source_anchor", "result-registry.json · " + key)
    if narrow:
        # Close points merge at projector resolution. Switch to a native table, not a truncated axis.
        data["table_fallback"] = "interval_points_too_close"
        data["alt_text"] = f"{title}和{level}，列出下限、点估计和上限。"
        gaps = [b-a for a,b in zip(values, values[1:]) if a != b]
        for decimals in range(4, 18):
            fmt = f".{decimals}g"
            if all(abs(float(format(v, fmt))-v) <= min(gaps)/20 for v in values):
                break
        refs = []
        for col, field in enumerate(INTERVAL_FIELDS, 1):
            _, tokens = resolve("{{result:" + key + ":" + field + "|" + fmt + "}}", results)
            refs.extend(dict(ref, location=f"table.r2c{col}") for ref in tokens)
        return data, refs
    data.setdefault("alt_text", f"{title}，菱形表示均值差，横线是{level}，竖线表示零。")
    return data, uses


def check_config(chart: dict) -> None:
    if isinstance(chart, dict) and chart.get("type") == "interval":
        return _check_interval(chart)
    if not isinstance(chart, dict) or chart.get("type") not in ("column", "line"):
        raise ValueError("chart.type must be column, line or interval")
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
    if chart["type"] == "interval":
        return _interval_data(chart, resolve, results)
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
            cell.number_format = "General" if chart["type"] == "interval" else chart["format"]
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


def _interval_graph(chart):
    """One editable XY series: CI endpoints and point estimate on the same row."""
    fill = '<a:solidFill><a:srgbClr val="007871"/></a:solidFill>'
    pen = '<c:spPr><a:ln w="38000">' + fill + '</a:ln></c:spPr>'
    def marker(symbol, size):
        return (f'<c:marker><c:symbol val="{symbol}"/><c:size val="{size}"/>'
                '<c:spPr>' + fill + '<a:ln>' + fill + '</a:ln></c:spPr></c:marker>')
    unit = escape(chart["unit_title"])
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{R}"><c:lang val="zh-CN"/>'
        '<c:chart><c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>'
        '<c:scatterChart><c:scatterStyle val="lineMarker"/><c:varyColors val="0"/>'
        '<c:ser><c:idx val="0"/><c:order val="0"/><c:tx>'
        + _ref("$B$1", [chart["unit_title"]]) + '</c:tx>' + pen + marker("circle", 8) +
        '<c:dPt><c:idx val="1"/>' + marker("diamond", 17) + '</c:dPt>'
        '<c:xVal>' + _ref("$B$2:$B$4", chart["values"], "General") + '</c:xVal>'
        '<c:yVal>' + _ref("$C$2:$C$4", [1, 1, 1], "0") + '</c:yVal><c:smooth val="0"/></c:ser>'
        '<c:axId val="10"/><c:axId val="20"/></c:scatterChart>'
        '<c:valAx><c:axId val="10"/><c:scaling><c:orientation val="minMax"/>'
        f'<c:max val="{chart["limit"]:.14g}"/><c:min val="{-chart["limit"]:.14g}"/></c:scaling>'
        '<c:delete val="0"/><c:axPos val="b"/>'
        '<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:pPr>' + _font(1500) +
        f'</a:pPr><a:r><a:t>{unit}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
        f'<c:numFmt formatCode="{chart["format"]}" sourceLinked="0"/>'
        '<c:majorTickMark val="out"/><c:minorTickMark val="none"/><c:tickLblPos val="low"/>'
        '<c:spPr><a:ln w="10000"><a:solidFill><a:srgbClr val="78919D"/></a:solidFill></a:ln></c:spPr>'
        + _tx(1400) + '<c:crossAx val="20"/><c:crosses val="min"/>'
        f'<c:majorUnit val="{chart["tick"]:.14g}"/></c:valAx>'
        '<c:valAx><c:axId val="20"/><c:scaling><c:orientation val="minMax"/>'
        '<c:max val="2"/><c:min val="0"/></c:scaling><c:delete val="0"/><c:axPos val="l"/>'
        '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="none"/>'
        '<c:spPr><a:ln w="20000"><a:solidFill><a:srgbClr val="627D8A"/></a:solidFill>'
        '<a:prstDash val="dash"/></a:ln></c:spPr><c:crossAx val="10"/><c:crossesAt val="0"/>'
        '</c:valAx></c:plotArea><c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>' + _tx() +
        '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>'
    )


def _graph(chart):
    if chart["type"] == "interval":
        return _interval_graph(chart)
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


def frame(alt_text, *, interval=False):
    geometry = ('<a:off x="685800" y="1992888"/><a:ext cx="10789920" cy="2286000"/>' if interval else
                '<a:off x="685800" y="2103120"/><a:ext cx="10789920" cy="3794760"/>')
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="5" name="Data chart" descr="'
        + escape(alt_text, {'"': '&quot;'}) + '"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        f'<p:xfrm>{geometry}</p:xfrm>'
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


def _verify_interval(root, cells, expected):
    ns = {"c": C}
    series = root.findall(".//c:scatterChart/c:ser", ns)
    if len(series) != 1 or len(cells) != 4:
        return False
    if cells[0] != (expected["y_title"], expected["unit_title"], expected["series"][1]["name"]):
        return False
    if [row[0] for row in cells[1:]] != expected["categories"]:
        return False
    if series[0].findtext("c:tx/c:strRef/c:f", None, ns) != "Data!$B$1":
        return False
    for column, tag, ref, values in ((1, "xVal", "Data!$B$2:$B$4", expected["values"]),
                                      (2, "yVal", "Data!$C$2:$C$4", [1, 1, 1])):
        node = series[0].find("c:" + tag + "/c:numRef", ns)
        if node is None or node.findtext("c:f", None, ns) != ref:
            return False
        cached = node.findall("c:numCache/c:pt", ns)
        if len(cached) != 3 or [child.get("idx") for child in cached] != ["0", "1", "2"]:
            return False
        for i, pt in enumerate(cached):
            if (float(pt.findtext("c:v", None, ns)) != values[i]
                    or not _numeric_cell(cells[i+1][column])
                    or not math.isclose(cells[i+1][column], values[i], rel_tol=1e-14)):
                return False
    axes = root.findall(".//c:plotArea/c:valAx", ns)
    if len(axes) != 2:
        return False
    def measure(ax, key):
        val = ax.find(key, ns)
        return float(val.get("val")) if val is not None else math.nan
    return (math.isclose(measure(axes[0],"c:scaling/c:min"), -expected["limit"], rel_tol=1e-12)
            and math.isclose(measure(axes[0],"c:scaling/c:max"), expected["limit"], rel_tol=1e-12)
            and measure(axes[1],"c:crossesAt") == 0
            and measure(series[0],"c:dPt/c:idx") == 1
            and root.find(".//c:dPt/c:marker/c:symbol[@val='diamond']", ns) is not None)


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
        if expected["type"] == "interval":
            return _verify_interval(root, cells, expected)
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
