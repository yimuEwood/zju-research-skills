#!/usr/bin/env python3
"""Create a deterministic bounded EDA profile for a supported local table."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from execute_analysis import read_table, profile_rows, sha256_file


def profile(path: Path, *, sheet=None, excel_percent_scale=None) -> dict[str, object]:
    source = path.resolve()
    if not source.is_file():
        raise ValueError(f"data file does not exist: {source}")
    rows, options = read_table(source, sheet=sheet, excel_percent_scale=excel_percent_scale)
    result = profile_rows(rows)
    return {
        "schema_version": "1.0",
        "source": {
            "path": source.name,
            "format": source.suffix.casefold().lstrip("."),
            "sha256": sha256_file(source),
            **({"worksheet": options} if options else {}),
        },
        **result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--sheet", help="exact worksheet name; required for multiple sheets")
    parser.add_argument("--excel-percent-scale", choices=["percent", "fraction"],
                        help="read percentage-formatted Excel cells as 89.1 or 0.891 respectively")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.resolve() == args.data.resolve():
            raise ValueError("choose a separate path for the profile")
        payload = profile(args.data, sheet=args.sheet, excel_percent_scale=args.excel_percent_scale)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({
        "valid": True,
        "rows": payload["rows"],
        "columns": payload["columns"],
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
