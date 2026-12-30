#!/usr/bin/env python3
"""Retrieve source passages from existing PDF/JATS bundles with exact locators."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def normalized_quote(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _label(value: str) -> str:
    return re.sub(r"^(?:fig(?:ure)?\.?|table|eq(?:uation)?\.?|图|表|公式)\s*", "",
                  value.strip().casefold()).strip("()（）. :：")


# An isolated locator is an identifier, not a bag of words.  Restrict this to
# explicit requests so topic queries ("coverage in Table 1") keep fuzzy recall.
LOCATOR_NAMES = {
    "figure": r"fig(?:ure)?\.?|图", "table": r"table|表",
    "equation": r"eq(?:uation)?\.?|公式", "algorithm": r"algorithm|算法",
}
LOCATOR_NUMBER = r"(?:[a-z]\.?)?\d+(?:[.-]\d+)*[a-z]?"


def numbered_locator(query: str):
    for kind, names in LOCATOR_NAMES.items():
        number = r"(?P<number>" + LOCATOR_NUMBER + ")"
        if kind == "equation":
            number = r"(?P<open>[(（])?\s*" + number + r"(?(open)\s*[)）])"
        pattern = rf"(?:{names})\s*{number}"
        match = re.fullmatch(pattern, query.strip(), re.I)
        if match:
            # Compare complete labels, excluding prefixes such as 1 in 10/1a/1.2.
            tail = None
            if kind == "equation":
                tail = re.compile(rf"\s+[(（]{re.escape(match['number'])}[)）]\s*$", re.I)
            return kind, match["number"].casefold(), re.compile(
                rf"(?<![a-z0-9_]){pattern}(?![a-z0-9_]|[.-]\d)", re.I
            ), tail
    return None


def locate_number(text: str, locator):
    """Return the first matching span for an excerpt, preserving the source."""
    _, label, pattern, tail = locator
    explicit = next((m for m in pattern.finditer(text) if m["number"].casefold() == label), None)
    if explicit or not tail:
        return explicit
    marker = tail.search(text)
    if marker:
        formula = text[:marker.start()]
        if (re.search(r"[=≈±≤≥∫∑∈∼√×÷]|[α-ω].*[+\-−/]|[+\-−/].*[α-ω]", formula, re.I)
                and len(re.findall(r"[A-Za-z]{3,}", formula)) < 5):
            return marker
    return None


def _search(units: list[dict], query: str, limit: int):
    if type(limit) is not int or limit < 1:
        raise ValueError("query limit must be a positive integer")
    folded = normalized_quote(query).casefold()
    locator = numbered_locator(folded)
    terms = set(re.findall(r"\w+", folded))
    ranked = []
    for unit in units:
        if unit["kind"] not in {"paragraph", "block", "table", "equation", "figure"}:
            continue
        text = normalized_quote(unit["text"]).casefold()
        if locator:
            kind, label, _, _ = locator
            structured = unit["kind"] == kind and _label(unit.get("label") or "") == label
            match = locate_number(text, locator)
            if not (match or structured):
                continue
            heading = bool(match and match.start() == 0 and
                           re.match(r"^[.:：|、。．–—]|^$", text[match.end():].lstrip()))
            starts = bool(match and match.start() == 0)
            display_tag = kind == "equation" and match and not match.groupdict()
            priority = 3 if structured else 2 if heading or display_tag or (starts and unit.get("object_heading")) else 1
            if display_tag:
                unit = {**unit, "visual_review_required": True}
            ranked.append((priority, int(bool(match and match.start() == 0)), unit))
            continue
        tokens = set(re.findall(r"\w+", text))
        hits = sum(term in tokens or (bool(re.search(r"[\u3400-\u9fff]", term)) and term in text)
                   for term in terms)
        if folded in ("conclusion", "conclusions") and tokens.intersection({"conclusion", "conclusions"}):
            hits = 1
        if hits:
            ranked.append((folded in text, hits, unit))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [r[2] for r in ranked[:limit]], len(ranked)


def index_bundle(bundle: dict) -> tuple[list[dict], list[dict], str]:
    if not isinstance(bundle, dict) or not re.fullmatch(r"[a-fA-F0-9]{64}", str(bundle.get("source", {}).get("sha256", ""))):
        raise ValueError("bundle requires the source SHA-256")
    units, sections = [], []
    kind = bundle.get("bundle_type")
    if kind == "jats-reader-bundle":
        mode = "structure-grounded"
        sections = [{"section_id": s["section_id"], "title": s.get("title", ""), "anchor": s["anchor"]} for s in bundle.get("sections", [])]
        titles = {s["section_id"]: s["title"] for s in sections}
        for p in bundle.get("paragraphs", []):
            units.append({"anchor": p["anchor"], "kind": "paragraph", "text": p["text"],
                          "section_id": p.get("section_id"), "section": titles.get(p.get("section_id"), "body"),
                          "visual_review_required": p.get("visual_review_required", False),
                          "graphic_hrefs": p.get("formula_graphics", [])})
        for collection, unit_kind in (("figures", "figure"), ("tables", "table"), ("formulas", "equation"), ("references", "reference")):
            for item in bundle.get("inventories", {}).get(collection, []):
                content = item.get("text") or item.get("caption") or ""
                if unit_kind == "table":
                    content += "\n" + "\n".join(" | ".join(row) for row in item.get("rows", []))
                units.append({"anchor": item["anchor"], "kind": unit_kind, "label": item.get("label", ""),
                              "text": content.strip(), "section_id": item.get("section_id"),
                              "section": titles.get(item.get("section_id"), "body"),
                              "visual_review_required": unit_kind == "figure" or item.get("visual_review_required", False),
                              "graphic_hrefs": item.get("graphic_hrefs", []),
                              "caption_formula_graphics": item.get("caption_formula_graphics", []),
                              **({"representation": item.get("representation"), "mathml": item.get("mathml")}
                                 if unit_kind == "equation" else {})})
    elif kind == "reader-source-bundle":
        is_pdf = bundle["source"].get("format") == "pdf"
        mode = "page-grounded" if is_pdf else "structure-grounded"
        sections = [{"section_id": s["section_id"], "title": s.get("heading", ""), "anchor": s["anchor"]} for s in bundle.get("detected_sections", [])]
        labels = {s["section_id"]:s["title"] for s in sections}
        section_starts = {}
        for s in sections:
            match = re.fullmatch(r"\[p\. (\d+), line (\d+)\]", s["anchor"])
            if match:
                section_starts[(int(match[1]), int(match[2]))] = s
        current_section = None
        for page in bundle.get("pages", []):
            number = page["page_number"]
            page_info = {"page_number": number if is_pdf else None, "synthetic_text_page": None if is_pdf else number}
            units.append({"anchor": page["anchor"], "kind": "page", "text": page.get("text", ""), **page_info,
                          "visual_review_required": False})
            for line_index, line in enumerate(page.get("text", "").splitlines(), 1):
                current_section = section_starts.get((number, line_index), current_section)
                units.append({"anchor": f"[p. {number}, line {line_index}]", "kind": "line", "text": line,
                              **page_info, "section_id": current_section["section_id"] if current_section else None,
                              "section": current_section["title"] if current_section else "unclassified",
                              "visual_review_required": False})
            for block in sorted(page.get("layout_blocks", []), key=lambda b:b.get("reading_order",0)):
                image = block.get("type") == "image"
                info = {"section_id":block.get("section_id"), "section":labels.get(block.get("section_id"), "unclassified")}
                units.append({"anchor": block["anchor"], "kind": "image" if image else "block",
                              "text": block.get("text", ""), "bbox_points": block.get("bbox_points"),
                              **({"object_heading": True} if block.get("text_role_candidate") == "possible_float" else {}),
                              **info, **page_info, "visual_review_required": image})
                for line_index, line in enumerate(block.get("text", "").splitlines(), 1):
                    units.append({"anchor": f"[p. {number}, block {block['block_id']}, line {line_index}]",
                                  "kind": "block_line", "text": line, **info, **page_info,
                                  "visual_review_required": False})
        by_anchor = {unit["anchor"]: unit for unit in units}
        for collection, unit_kind in (("figures", "figure"), ("tables", "table"), ("equations", "equation"), ("formula_candidates", "equation")):
            for item in bundle.get("inventories", {}).get(collection, []):
                unit = by_anchor.get(item["anchor"])
                if unit is not None:
                    unit.setdefault("objects", []).append({"kind": unit_kind, "label": item.get("label", ""), "role": item.get("role", "candidate")})
                    unit["visual_review_required"] = True
    else:
        raise ValueError("expected reader-source-bundle or jats-reader-bundle")
    anchors = [u["anchor"] for u in units]
    if len(anchors) != len(set(anchors)):
        raise ValueError("bundle contains duplicate source anchors")
    return units, sections, mode


def build_packet(bundle: dict, plan: dict) -> dict:
    units, sections, mode = index_bundle(bundle)
    section_kinds = ({"block"} if bundle.get("extraction", {}).get("section_units") == "block"
                     else {"line", "paragraph"})
    if not isinstance(plan, dict) or not isinstance(plan.get("requests"), list) or not plan["requests"]:
        raise ValueError("plan.requests must be a nonempty list")
    source_hash = bundle["source"]["sha256"].lower()
    if str(plan.get("source_sha256", source_hash)).lower() != source_hash:
        raise ValueError("requested source SHA-256 does not match this bundle")
    pmcid = bundle.get("source", {}).get("target", {}).get("pmcid")
    source_id = plan.get("source_id", "pmcid:" + pmcid if pmcid else "sha256:" + source_hash)
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source_id must be a nonempty string")
    if pmcid and source_id.casefold().startswith("pmcid:") and source_id.split(":",1)[1].upper() != pmcid.upper():
        raise ValueError("requested PMCID does not match the source package")
    ocr = {p["page_number"] for p in bundle.get("ocr_required_pages", [])}
    for u in units:
        u["ocr_review_required"] = u.get("page_number") in ocr
    max_chars = plan.get("max_chars", 20000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")
    by_anchor = {u["anchor"]: u for u in units}
    inspected = plan.get("inspected_anchors", [])
    if not isinstance(inspected, list) or any(not isinstance(a, str) or a not in by_anchor for a in inspected):
        raise ValueError("inspected_anchors must resolve in this source bundle")
    returned, request_rows, used, seen_ids = {}, [], 0, set()
    for request in plan["requests"]:
        if not isinstance(request, dict):
            raise ValueError("each request must be an object")
        identifier = request.get("request_id")
        if not isinstance(identifier, str) or not identifier or identifier in seen_ids:
            raise ValueError("request_id must be nonempty and unique")
        seen_ids.add(identifier)
        selectors = [name for name in ("anchor", "section", "object", "query") if name in request]
        if len(selectors) != 1:
            raise ValueError("each request requires exactly one anchor, section, object or query")
        selector = selectors[0]
        value = request[selector]
        total = None
        if selector == "anchor":
            hits = [by_anchor[value]] if isinstance(value, str) and value in by_anchor else []
        elif selector == "section":
            if not isinstance(value, str) or not value.strip():
                raise ValueError("section must be a nonempty title or section ID")
            ids = {s["section_id"] for s in sections if value.strip().casefold() in
                   {s["title"].casefold(), s["section_id"].casefold(),
                    re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", s["title"].casefold())}}
            hits = [u for u in units if u.get("section_id") in ids and u["kind"] in section_kinds | {"table","equation","figure"}]
        elif selector == "object":
            if not isinstance(value, dict) or value.get("kind") not in {"figure", "table", "equation"} or not isinstance(value.get("label"), str):
                raise ValueError("object requires kind and label")
            wanted = (value["kind"], _label(value["label"]))
            if not wanted[1]:
                raise ValueError("object label is empty")
            hits = [u for u in units if (u["kind"], _label(u.get("label", ""))) == wanted or
                    any((o["kind"], _label(o["label"])) == wanted for o in u.get("objects", []))]
        else:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("query must be nonempty text")
            hits, total = _search(units, value, request.get("limit", 5))
        quote = request.get("quotation")
        if quote is not None and (not isinstance(quote, str) or not normalized_quote(quote)):
            raise ValueError("quotation must be nonempty text")
        anchors, omitted = [], []
        for hit in hits:
            anchor = hit["anchor"]
            if anchor not in returned and used + len(hit["text"]) > max_chars:
                omitted.append(anchor)
                continue
            if anchor not in returned:
                returned[anchor] = {**hit, "source_sha256": source_hash, "text_sha256": hashlib.sha256(hit["text"].encode()).hexdigest(),
                                    "inspection_status": "reported_inspected" if anchor in inspected else "not_reported_inspected"}
                used += len(hit["text"])
            anchors.append(anchor)
        quote_anchors = [a for a in anchors if normalized_quote(quote or "") in normalized_quote(returned[a]["text"])] if quote else []
        limited = total is not None and total > len(hits)
        request_rows.append({"request_id": identifier, "selector": selector, "selector_value": value,
                             "candidate_count": len(hits) if total is None else total, "limit_reached": limited,
                             "status": "not_found" if not hits else "budget_limited" if omitted else
                                       "needs_visual_review" if all(h["visual_review_required"] and not h["text"] for h in hits) else
                                       "needs_ocr" if all(h["ocr_review_required"] and not h["text"] for h in hits) else "resolved",
                             "passage_anchors": anchors, "omitted_anchors": omitted,
                             "quotation_status": "not_requested" if quote is None else "matched" if quote_anchors else
                                                 "not_assessed" if omitted or limited or not anchors or any(h["ocr_review_required"] or
                                                                                           h["visual_review_required"] for h in hits) else "not_matched",
                             "quotation_match_anchors": quote_anchors})
    delivered = set(returned)
    section_rows = []
    for section in sections:
        anchors = {u["anchor"] for u in units if u.get("section_id") == section["section_id"] and u["kind"] in section_kinds}
        section_rows.append({**section, "text_units": len(anchors), "units_in_packet": len(anchors & delivered),
                             "units_reported_inspected": len(anchors & set(inspected))})
    return {"schema_version": "1.0", "source_id": source_id, "source_sha256": source_hash, "bundle_sha256": canonical_hash(bundle),
            "locator_mode": mode, "passages": list(returned.values()), "requests": request_rows,
            "coverage": {"sections": section_rows, "unvisited_section_ids": [s["section_id"] for s in section_rows if not s["units_reported_inspected"]],
                         "ocr_required_pages": bundle.get("ocr_required_pages", []),
                         "visual_review_pending": [u["anchor"] for u in units if u["visual_review_required"] and u["anchor"] not in inspected],
                         "characters_returned": used, "character_budget": max_chars},
            "interpretation": "Resolved text and quote occurrence only. Retrieval is not reading, and quote occurrence is not scientific claim support."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.resolve() in {args.bundle.resolve(), args.plan.resolve()}:
            raise ValueError("output must differ from inputs")
        result = build_packet(json.loads(args.bundle.read_text(encoding="utf-8-sig")), json.loads(args.plan.read_text(encoding="utf-8-sig")))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"passages": len(result["passages"]), "unresolved_requests": [r["request_id"] for r in result["requests"] if r["status"] != "resolved"]}))
        return 0
    except (ValueError, TypeError, OSError, KeyError, AttributeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
