#!/usr/bin/env python3
"""Render explicitly selected PDF page rectangles into traceable PNG assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from locate_figures import crop_risks


def extract_assets(pdf_path: Path, selections: list[dict], output_dir: Path, *, dpi: int = 200) -> dict:
    import fitz
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not 72 <= dpi <= 600:
        raise ValueError("dpi must be an integer between 72 and 600")
    if not isinstance(selections, list) or not selections:
        raise ValueError("selections must be a nonempty array")
    pdf_path = pdf_path.resolve()
    source_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    staged, seen = [], set()
    with fitz.open(pdf_path) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("an accessible PDF is required")
        for item in selections:
            if not isinstance(item, dict):
                raise ValueError("each selection must be an object")
            identifier, page_number = item.get("figure_id"), item.get("page")
            if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", identifier) or identifier.casefold() in seen:
                raise ValueError("figure_id must be unique and filename-safe")
            seen.add(identifier.casefold())
            if item.get("crop_confirmed", True) is not True:
                raise ValueError("inspect the preview, revise the rect and caption, then set crop_confirmed to true")
            if item.get("source_sha256", source_hash) != source_hash:
                raise ValueError("figure selection is from another PDF; check source_sha256")
            if isinstance(page_number, bool) or not isinstance(page_number, int) or not 1 <= page_number <= len(document):
                raise ValueError("page must be a valid one-based PDF page number")
            for field in ("source_anchor", "caption"):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    raise ValueError(f"{field} is required")
            page = document[page_number-1]
            rect = item.get("rect")
            if not isinstance(rect, list) or len(rect) != 4 or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in rect):
                raise ValueError("rect must contain four finite PDF-point coordinates")
            region = fitz.Rect(rect)
            if region.is_empty or not page.rect.contains(region):
                raise ValueError("crop rect must be nonempty and wholly within the displayed page")
            padding = item.get("padding_points", 6)
            if isinstance(padding, bool) or not isinstance(padding, (int, float)) or not math.isfinite(padding) or padding < 0:
                raise ValueError("padding_points must be finite and nonnegative")
            expanded = fitz.Rect(region.x0-padding, region.y0-padding, region.x1+padding, region.y1+padding) & page.rect
            if expanded.width * dpi / 72 * expanded.height * dpi / 72 > 40_000_000:
                raise ValueError("selected render exceeds 40 megapixels; lower dpi or select a smaller region")
            pixmap = page.get_pixmap(matrix=fitz.Matrix(dpi/72, dpi/72), clip=expanded, alpha=False, annots=False)
            content = pixmap.tobytes("png")
            staged.append(({"figure_id": identifier, "path": f"{identifier}.png",
                            "source_anchor": item["source_anchor"], "caption": item["caption"],
                            "source_pdf": pdf_path.name, "source_sha256": source_hash,
                            "page": page_number, "page_rotation": page.rotation,
                            "coordinate_system": "displayed_page_points_top_left",
                            "requested_rect": rect, "rendered_rect": list(expanded),
                            "padding_points": padding, "dpi": dpi,
                            "width_px": pixmap.width, "height_px": pixmap.height,
                            "sha256": hashlib.sha256(content).hexdigest(),
                            "edge_check": crop_risks(page, expanded),
                            "reader_caption_anchors": item.get("reader_caption_anchors", []),
                            "caption_excerpt": item.get("caption_excerpt"),
                            "crop_context_review": "required"}, content))
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for item, content in staged:
        (output_dir / item["path"]).write_bytes(content)
    return {"schema_version": "1.0", "bundle_type":"pdf-figure-assets", "source_sha256": source_hash,
            "assets": [item for item, _ in staged],
            "scope": "Selected rectangle rendering only; inspect axes, scale bars, legends and panel labels before use."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--selections", type=Path, required=True, help="JSON array of explicit page/rect selections")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=200)
    args = parser.parse_args()
    try:
        result = extract_assets(args.pdf, json.loads(args.selections.read_text(encoding="utf-8-sig")), args.output_dir, dpi=args.dpi)
        (args.output_dir / "figure-assets.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 1
    print(json.dumps({"valid": True, "assets": len(result["assets"]), "output_dir": str(args.output_dir),
                      "possible_cuts": {r["figure_id"]: r["edge_check"]["possible_cuts"]
                                        for r in result["assets"] if r["edge_check"]["possible_cuts"]}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
