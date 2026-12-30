"""Consistent tabular inputs for profiles, fitted analyses, direct figures and study imports."""
from __future__ import annotations

import csv
from decimal import Decimal
import io
import json
from pathlib import Path
import re
import zipfile


def raw_rows(payload, extension, spec, *, metadata=None):
    """Yield (physical source row, values, percentage-formatted column indices)."""
    if extension in {".csv", ".tsv"}:
        if spec.get("sheet") is not None or spec.get("excel_percent_scale") is not None:
            raise ValueError("sheet applies to XLSX only")
        stream = io.StringIO(payload.decode("utf-8-sig"), newline="")
        reader = csv.reader(stream, delimiter="\t" if extension == ".tsv" else ",", strict=True)
        try:
            for row in reader:
                yield reader.line_num, row, set()
        except csv.Error as exc:
            raise ValueError(f"malformed delimited text near row {reader.line_num}: {exc}") from exc
        return
    if extension != ".xlsx":
        raise ValueError("choose .xlsx, UTF-8 .csv or .tsv")
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("XLSX input requires openpyxl") from exc
    try:
        book = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=False, keep_links=False)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("cannot read the XLSX file; check format and encryption") from exc
    try:
        names = [sheet.title for sheet in book.worksheets]
        chosen = spec.get("sheet")
        if chosen is None and metadata is not None and len(names) == 1:
            chosen = names[0]
        if chosen not in names:
            raise ValueError(f"set sheet to an exact worksheet name: {names}")
        if metadata is not None:
            metadata["sheet"] = chosen
        sheet = book[chosen]
        if sheet.sheet_state != "visible":
            raise ValueError("select a visible worksheet")
        sheet.reset_dimensions()  # don't truncate a sheet with stale used-range metadata
        skip = set()
        id_columns = set()
        header_seen = False
        for i, row in enumerate(sheet.iter_rows(), 1):
            percent, values = set(), []
            for j, cell in enumerate(row):
                value = cell.value
                if not header_seen:
                    if value in spec.get("ignore_columns", []):
                        skip.add(j)
                    if value is not None and value in spec["identity_columns"]:
                        id_columns.add(j)
                if value is not None and j not in skip:
                    address = f"{sheet.title}!{cell.coordinate}"
                    if cell.data_type in {"f", "e", "b", "d"} or cell.is_date:
                        raise ValueError(f"{address}: use original identifiers and numeric readings, not formulas, errors, booleans or dates")
                    numeric = isinstance(value, (float, int))
                    fmt = cell.number_format or "General"
                    if numeric and j in id_columns:
                        if fmt not in ("General", "0", "@") or not float(value).is_integer() or abs(value) >= 10**15:
                            raise ValueError(f"{address}: store identifiers as text to preserve precision or leading zeros")
                        value = str(int(value))
                    if numeric and "%" in re.sub(r'"[^"]*"|\\.', "", fmt):
                        percent.add(j)
                values.append(value)
            if any(v not in (None, "") for v in values):
                header_seen = True
            yield i, values, percent
    finally:
        book.close()


def read_table(path: Path, *, sheet=None, excel_percent_scale=None, identity_columns=()):
    """Return rows plus the parsing decisions a later figure must use."""
    extension = path.suffix.casefold()
    if extension not in {".csv", ".tsv", ".xlsx", ".json", ".jsonl"}:
        raise ValueError("Supported data formats are CSV, TSV, JSON, JSONL, and XLSX")
    if extension != ".xlsx" and (sheet is not None or excel_percent_scale is not None):
        raise ValueError("sheet and excel_percent_scale apply only to XLSX data")
    if excel_percent_scale not in (None, "percent", "fraction"):
        raise ValueError("excel_percent_scale must be percent or fraction")
    if extension in {".json", ".jsonl"}:
        content = path.read_text(encoding="utf-8-sig")
        if extension == ".jsonl":
            rows = [json.loads(line) for line in content.splitlines() if line.strip()]
        else:
            payload = json.loads(content)
            rows = payload.get("rows") if isinstance(payload, dict) else payload
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("JSON input must be a list of row objects or an object with a rows list")
        return rows, {}

    spec = {"sheet": sheet, "identity_columns": set(identity_columns), "excel_percent_scale": excel_percent_scale}
    metadata = {}
    stream = raw_rows(path.read_bytes(), extension, spec, metadata=metadata)
    header, rows, formats = None, [], {}
    try:
        for i, values, percent in stream:
            if not values or all(v in ("", None) for v in values):
                # Indexing and exclusion locators refer to spreadsheet row
                # numbers, so no internal record may be silently skipped.
                raise ValueError(f"row {i}: remove empty rows or use the study importer to retain row locations")
            if header is None:
                if i != 1 or any(not isinstance(v, str) or not v or v != v.strip() for v in values):
                    raise ValueError("use one header row with explicit column labels and no surrounding spaces")
                if len(values) != len(set(values)):
                    raise ValueError("duplicate column name")
                header = values
                continue
            if len(values) != len(header) or i != len(rows) + 2:
                raise ValueError(f"row {i}: expected one record per physical row with {len(header)} columns")
            for j, name in enumerate(header):
                if values[j] in (None, ""):
                    continue
                if formats.setdefault(name, j in percent) != (j in percent):
                    raise ValueError(f"row {i}: mixed Excel percentage formats in {name}")
                if j in percent:
                    if excel_percent_scale is None:
                        raise ValueError(f"{name}: set excel_percent_scale to percent (89.1) or fraction (0.891)")
                    if excel_percent_scale == "percent":
                        values[j] = float(Decimal(str(values[j])) * 100)
            rows.append(dict(zip(header, values)))
    finally:
        stream.close()
    if extension == ".xlsx":
        metadata.update(excel_percent_scale=excel_percent_scale,
                        percent_columns=sorted(name for name, formatted in formats.items() if formatted),
                        identity_columns=sorted(set(identity_columns)))
    return rows, metadata


def load_rows(path: Path, **kwargs):
    return read_table(path, **kwargs)[0]
