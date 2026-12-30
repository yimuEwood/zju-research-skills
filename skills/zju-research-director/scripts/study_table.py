"""Read one declared measurement table, keeping identities, units and original row numbers."""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import re
import sys
from pathlib import Path

_STATISTICS = Path(__file__).resolve().parents[2] / "zju-statistics-audit" / "scripts"
if str(_STATISTICS) not in sys.path:
    sys.path.insert(0, str(_STATISTICS))
from measurement_io import raw_rows


def sha(data):
    return hashlib.sha256(data).hexdigest()


def text(value, field, max_length=80):
    if not isinstance(value, str) or not value.strip() or value.strip() != value or len(value) > max_length:
        raise ValueError(f"{field}: provide a non-empty label up to {max_length} characters, without outer spaces")
    if re.search(r"[\x00-\x1f{}\[\]]", value):
        raise ValueError(f"{field}: use plain, single-line text")
    return value


def settings(spec):
    required = {"study_id", "outcome", "unit", "experimental_unit", "condition", "method", "reference",
                "comparison", "columns", "readings", "assignment"}
    optional = {"sheet", "value_scale", "expected_constants", "ignore_columns", "plot_labels",
                "aggregation", "decimals", "provenance", "data_kind"}
    if not isinstance(spec, dict):
        raise ValueError("spec must be a JSON object")
    if extra := set(spec) - required - optional:
        raise ValueError(f"unsupported fields: {sorted(extra)}")
    if missing := required - spec.keys():
        raise ValueError(f"missing fields: {sorted(missing)}")
    for key in ("outcome", "experimental_unit", "condition", "reference", "comparison", "unit", "assignment"):
        text(spec[key], key)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", str(spec["study_id"])) or not isinstance(spec["study_id"], str):
        raise ValueError("use a short study_id with letters, digits, _ or -")
    if spec["method"] not in ("welch_ttest", "paired_ttest"):
        raise ValueError("choose welch_ttest for independent units or paired_ttest for two measurements of the same units")
    if spec["comparison"] == spec["reference"]:
        raise ValueError("the two groups must be distinct")
    if spec["assignment"] == "randomized":
        raise ValueError("use the full contract for randomized designs and identify the randomization unit")
    if spec.get("data_kind", "observations") not in ("observations", "simulated"):
        raise ValueError("data_kind must be observations or simulated")
    if spec.get("aggregation", "mean") not in ("mean", "median"):
        raise ValueError("aggregation must be mean or median")
    n, decimals = spec["readings"], spec.get("decimals", 2)
    if type(n) is not int or n < 1 or type(decimals) is not int or not 0 <= decimals <= 8:
        raise ValueError("readings must be a positive integer and decimals an integer from 0 to 8")
    if "provenance" in spec:
        text(spec["provenance"], "provenance", 200)
    if "sheet" in spec:
        text(spec["sheet"], "sheet", 31)
    labels = spec.get("plot_labels", {})
    if not isinstance(labels, dict) or (labels and set(labels) != {"reference", "comparison", "y_axis"}):
        raise ValueError("plot_labels needs reference, comparison and y_axis")
    if labels:
        for key, label in labels.items():
            text(label, key, 42)
        if labels["reference"] == labels["comparison"]:
            raise ValueError("give each group its own plot label")
    if spec["unit"] == "%":
        if spec.get("value_scale") not in ("percent", "fraction"):
            raise ValueError("for % specify value_scale percent (89.1) or fraction (0.891)")
    elif spec["unit"].casefold() in {"％", "percent", "percentage", "百分比"} or "value_scale" in spec:
        raise ValueError("use % and value_scale for percentage measurements only")
    columns, constants, ignore = spec["columns"], spec.get("expected_constants", {}), spec.get("ignore_columns", [])
    if not isinstance(columns, dict) or not isinstance(constants, dict) or not isinstance(ignore, list):
        raise ValueError("columns and expected_constants must be objects; ignore_columns must be a list")
    roles = {"id", "group", "reading", "value"}
    if set(columns) != roles and not (n == 1 and set(columns) == roles - {"reading"}):
        raise ValueError("columns must map id, group, reading and value (reading optional only for one reading)")
    used = [text(k, "column") for k in (*columns.values(), *constants, *ignore)]
    if len(set(used)) != len(used):
        raise ValueError("each source column needs a distinct role")
    for k, v in constants.items():
        if not isinstance(v, (str, float, int)) or isinstance(v, bool):
            raise ValueError(f"unexpected constant: {k}")
        text(str(v), k)
    return spec


def identifier(value, where):
    if value is None or str(value).strip().casefold() in {"", "na", "n/a", "nan", "none", "null", "."}:
        raise ValueError(f"{where}: missing identifier or reading")
    return text(str(value), where, 240)

def measurement(value, where, scale, excel_percent):
    raw = identifier(value, where)
    try:
        if "_" in raw or raw.endswith("%"):
            raise ValueError("expected a plain number")
        number = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{where}: enter a number without percent or thousands separators") from exc
    if not number.is_finite():
        raise ValueError(f"{where}: value must be finite")
    if excel_percent and scale != "fraction":
        raise ValueError(f"{where}: Excel percentage format stores a fraction; confirm value_scale and unit")
    if scale:
        if scale == "fraction":
            number *= 100
        if not 0 <= number <= 100:
            raise ValueError(f"{where}: outside the declared 0–100% range")
    return str(number)


def normalize(payload, extension, spec):
    settings(spec)
    identifiers = [value for key, value in spec["columns"].items() if key != "value"]
    source = raw_rows(payload, extension, dict(spec, identity_columns=identifiers))
    try:
        return _convert(source, spec)
    finally:
        source.close()


def _convert(rows, spec):
    columns = spec["columns"]
    ref, comp = spec["reference"], spec["comparison"]
    codes = {ref: "A", comp: "B"}
    expected = {k: str(v) for k, v in spec.get("expected_constants", {}).items()}
    ignore = spec.get("ignore_columns", [])
    used = set(columns.values()) | set(expected)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["sample", "group", "reading", "value"])
    source_rows, gaps, formatted = [], [], []
    header = None
    for i, row, percent in rows:
        if not row or all(v in (None, "") for v in row):
            gaps.append(i)
            continue
        if header is None:
            header = [text(v, f"header at row {i}") for v in row]
            if len(header) != len(set(header)):
                raise ValueError(f"duplicate column names on row {i}")
            if (missing := (used | set(ignore)) - set(header)):
                raise ValueError(f"columns not found: {sorted(missing)}")
            if (unknown := set(header) - used - set(ignore)):
                raise ValueError(f"check for multiple outcomes or conditions before listing unused columns in ignore_columns: {sorted(unknown)}")
            header_line = i
            continue
        if len(row) != len(header):
            raise ValueError(f"row {i}: expected {len(header)} columns but got {len(row)}")
        data = dict(zip(header, row))
        names = {header[j] for j in percent} & used
        if names - {columns["value"]}:
            raise ValueError(f"row {i}: percentage format outside the measurement column")
        if names:
            formatted.append(i)
        for k, required in expected.items():
            if identifier(data[k], f"row {i}, {k}") != required:
                raise ValueError(f"row {i}: {k} must equal {required}; split conditions before analysis")
        sample = identifier(data[columns["id"]], f"row {i}, id")
        arm = identifier(data[columns["group"]], f"row {i}, group")
        if arm not in codes:
            raise ValueError(f"row {i}: group {arm!r} is neither {ref!r} nor {comp!r}")
        read = identifier(data[columns["reading"]], f"row {i}, reading") if "reading" in columns else "1"
        value = measurement(data[columns["value"]], f"row {i}, {columns['value']}", spec.get("value_scale"), bool(names))
        writer.writerow([sample, codes[arm], read, value])
        source_rows.append(i)
    if not source_rows:
        raise ValueError("table has no observations")
    if formatted and len(formatted) != len(source_rows):
        raise ValueError(f"mixed Excel percentage and plain number formats; percentage rows include {formatted[:5]}")
    data = buffer.getvalue().encode("utf-8")
    return data, {"header_row": header_line, "source_rows": source_rows, "blank_rows": gaps,
                  "source_columns": header, "group_codes": {"A": ref, "B": comp},
                  "expected_constants": expected, "ignored_columns": ignore, "excel_percent": bool(formatted),
                  "multiplier": 100 if spec.get("value_scale") == "fraction" else 1, "raw_sha256": sha(data)}
