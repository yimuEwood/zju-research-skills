#!/usr/bin/env python3
"""Prepare a PDF reading index, then build a talk from selected evidence and confirmed crops."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def modules():
    original = sys.path[:]
    try:
        siblings = [ROOT / ("zju-" + s) / "scripts" for s in ("paper-reader", "paper2ppt", "scientific-writing")]
        if any(not folder.is_dir() for folder in siblings):
            raise ValueError("Install zju-paper-reader, zju-paper2ppt and zju-scientific-writing alongside this skill")
        sys.path[:0] = list(map(str,siblings))
        yield
    finally:
        sys.path[:] = original


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)+"\n", encoding="utf-8")


def normalized(text):
    return " ".join(text.split())


def blocks_of(bundle):
    blocks = {}
    for page in bundle["pages"]:
        for b in sorted(page["layout_blocks"], key=lambda item:item.get("reading_order",0)):
            if b["type"] == "text" and b["text"].strip():
                key = f"p{page['page_number']}b{int(b['block_id'].split('-')[-1])}"
                blocks[key] = {"page":page["page_number"], "anchor":b["anchor"], "text":b["text"],
                               "section_id":b.get("section_id"), "column":b.get("reading_column"),
                               "role_hint":b.get("text_role_candidate")}
    return blocks


def short_text(text, width=145, offset=0):
    text = normalized(text)
    start = max(0,offset-width//3)
    return ("…" if start else "") + text[start:start+width] + ("…" if len(text)>start+width else "")


def searchable(bundle, blocks, queries):
    from build_reading_packet import build_packet, locate_number, numbered_locator
    if not queries:
        return []
    mapping = {b["anchor"]:key for key,b in blocks.items()}
    requests = [{"request_id":f"Q{i}","query":term,"limit":5} for i,term in enumerate(queries,1)]
    packets = build_packet(bundle,{"requests":requests,"max_chars":sum(len(b["text"]) for b in blocks.values())+1})
    results = []
    for query in packets["requests"]:
        term = normalized(query["selector_value"])
        locator = numbered_locator(term)
        matches = []
        for anchor in query["passage_anchors"]:
            key = mapping[anchor]
            block = blocks[key]
            body = normalized(block["text"])
            mapped = locate_number(body, locator) if locator else None
            offset = mapped.start() if mapped else body.casefold().find(term.casefold())
            literal = (mapped.group(0).casefold() == term.casefold() if mapped
                       else offset >= 0)
            matches.append({"block":key,"exact_phrase":literal,
                            **({"numbered_locator":True} if mapped else {}),
                            "excerpt":short_text(block["text"],210,max(0,offset))})
        results.append({"query":term, "matches":matches,"candidates":query["candidate_count"]})
    return results


def index_text(bundle, blocks, queries, previews):
    lines = ["# 论文定位表", "", f"{bundle['source']['filename']}，共 {bundle['page_count']} 个 PDF 文件页。",
             "段落号来自文本块。下面是检索线索，完整文本在 blocks.json，文字顺序和图题需对照原页。"]
    for query in queries:
        lines.extend(["", f"## {query['query']}：{query['candidates']} 处候选", ""])
        for match in query["matches"]:
            label = ("连续短语" if match["exact_phrase"] else
                     "同一编号" if match.get("numbered_locator") else "部分词命中")
            lines.append(f"- {match['block']}（{label}） {match['excerpt']}")
    sections = {s["anchor"]:s["heading"] for s in bundle["detected_sections"]}
    page_map = {p["page"]:p for p in previews["pages"]}
    need = {p["page_number"] for p in bundle["ocr_required_pages"]}
    by_page = {}
    for key, block in blocks.items():
        by_page.setdefault(block["page"],[]).append((key,block))
    for page in bundle["pages"]:
        number = page["page_number"]
        lines.extend(["", f"## PDF 第 {number} 页", ""])
        if number in need:
            lines.extend(["可提取文字很少，回看原页并检查 OCR。",""])
        if number in page_map:
            preview = page_map[number]["preview"]["path"]
            lines.extend([f"[核对原页与选图框](preview/{preview})",""])
        for item in previews["candidates"]:
            if item["page"] == number:
                status = "待确认" if item["rect"] else "需要手工选框"
                lines.append(f"- {item['figure_id']}（{status}） {item['caption_excerpt']}")
        for key, block in by_page.get(number,[]):
            if block["anchor"] in sections:
                lines.extend(["", "### "+sections[block["anchor"]],""])
            if len(block["text"].strip()) >= 12 or block["anchor"] in sections:
                lines.append(f"- {key}  {short_text(block['text'])}")
    return "\n".join(lines)+"\n"


def prepare(pdf, out, bundle, pages=None, queries=()):
    import locate_figures
    blocks = blocks_of(bundle)
    save(out/"reader-source-bundle.json",bundle)
    scope = "1-20" if pages is None and bundle["page_count"]>20 else pages
    preview = locate_figures.inventory(pdf,out/"preview",scope,out/"reader-source-bundle.json")
    preview_pages = [r["page"] for r in preview["pages"]]
    results = searchable(bundle, blocks, queries)
    save(out/"blocks.json",blocks)
    save(out/"matches.json",results)
    (out/"index.md").write_text(index_text(bundle,blocks,results,preview), encoding="utf-8")
    plan = {"source_sha256":bundle["source"]["sha256"], "source_id":"", "credit":"", "project_id":pdf.stem,
            "paper_type":"methods", "audience":"课题组", "duration_minutes":5, "discussion_seconds":45,
            "terminology_ledger":{}, "figures":preview["candidates"], "slides":[
                {"title":"","claim":"","evidence":[{"block":"","quotation":""}],
                 "speaker_notes":"","figure_ids":[],"estimated_seconds":45}]}
    save(out/"plan.draft.json",plan)
    return {"status":"prepared", "pages":bundle["page_count"],"preview_pages":preview_pages,
            "blocks":len(blocks), "sections":len(bundle["detected_sections"]),
            "ocr_pages":[r["page_number"] for r in bundle["ocr_required_pages"]],
            "figure_candidates":len(plan["figures"]), "queries":len(results),
            "open":"index.md", "next":"plan.draft.json"}


def required(item, key, at="plan"):
    value = item.get(key)
    if not isinstance(value,str) or not value.strip():
        raise ValueError(f"{at}.{key} must be non-empty text")
    return value.strip()


def verify_text(bundle, plan):
    from build_reading_packet import build_packet
    checksum = bundle["source"]["sha256"]
    if plan.get("source_sha256") != checksum:
        raise ValueError("source_sha256 differs from the current PDF; rebuild the reading index")
    source = required(plan,"source_id")
    required(plan,"credit")
    if not isinstance(plan.get("slides"), list) or not plan["slides"]:
        raise ValueError("plan.slides must be a non-empty list")
    blocks = blocks_of(bundle)
    requests, records, inspections = [], [], []
    for number, slide in enumerate(plan["slides"],1):
        refs = slide.get("evidence")
        if not isinstance(refs,list) or not refs:
            raise ValueError(f"slide {number}: supply at least one evidence block and quotation")
        for j, ref in enumerate(refs,1):
            rid = f"S{number}E{j}"
            key = required(ref,"block",rid)
            if key not in blocks:
                raise ValueError(f"{rid}: unknown block {key}; use a block ID in blocks.json")
            block = blocks[key]
            quote = required(ref,"quotation",rid)
            if len(normalized(quote)) < 4:
                raise ValueError(f"{rid}: use a meaningful quotation, not just an isolated value")
            if ref.get("inspected") is True:
                inspections.append(block["anchor"])
            requests.append({"request_id":rid,"anchor":block["anchor"],"quotation":quote})
            records.append({"slide":number,"block":key, "page":block["page"], "anchor":block["anchor"],
                            "source_id":source, "source_sha256":checksum, "quotation":quote,
                            "request_id":rid, "section_id":block["section_id"]})
    packet = build_packet(bundle, {"requests":requests,"source_id":source, "source_sha256":checksum,
                          "inspected_anchors":inspections,
                          "max_chars":sum(len(blocks[row["block"]]["text"]) for row in records)})
    passages = {r["anchor"]:r for r in packet["passages"]}
    for result, row in zip(packet["requests"],records,strict=True):
        if result["quotation_status"] != "matched":
            raise ValueError(f"{row['request_id']}: quotation not located in {row['block']}")
        passage = passages[row["anchor"]]
        if passage["ocr_review_required"] and passage["inspection_status"] != "reported_inspected":
            raise ValueError(f"{row['block']}: inspect this sparse or OCR page first; mark the evidence inspected")
        row["text_sha256"] = passage["text_sha256"]
        row["inspection_status"] = passage["inspection_status"]
    return packet, records


def take_figures(pdf, out, plan, bundle):
    from extract_figure_assets import extract_assets
    figures = {}
    for fig in plan.get("figures",[]):
        fid = required(fig,"figure_id","figure")
        if fid in figures:
            raise ValueError(f"duplicate figure_id: {fid}")
        figures[fid] = fig
    used = {}
    captions = {m["anchor"]:m for m in bundle["inventories"]["figures"] if m["role"]=="caption_candidate"}
    for number, slide in enumerate(plan["slides"],1):
        ids = slide.get("figure_ids",[])
        if not isinstance(ids,list) or len(ids)>2 or len(set(ids))!=len(ids):
            raise ValueError(f"slide {number}: use zero, one or two unique figure_ids")
        for fid in ids:
            if fid in used:
                continue
            if fid not in figures:
                raise ValueError(f"slide {number}: missing selection {fid}")
            f = figures[fid].copy()
            if f.get("crop_confirmed") is not True:
                raise ValueError(f"{fid}: inspect original, rect, labels and caption before setting crop_confirmed")
            if f.get("source_sha256") != plan["source_sha256"]:
                raise ValueError(f"{fid}: figure belongs to a different source")
            label = required(f,"label",fid)
            anchors = f.get("reader_caption_anchors",[])
            if not isinstance(anchors,list):
                raise ValueError(f"{fid}: reader_caption_anchors must be a list")
            if not anchors and not f.get("manual_reason","").strip():
                raise ValueError(f"{fid}: no reader caption anchor; explain the manual selection with manual_reason")
            for anchor in anchors:
                line = captions.get(anchor)
                if not line or line["page_number"]!=f["page"] or line["label"].casefold()!=label.casefold():
                    raise ValueError(f"{fid}: caption anchor differs from selected figure or page")
            f["source_anchor"] = f"PDF p. {f['page']}, Fig. {label}"
            used[fid] = f
    if not used:
        return {}
    assets = extract_assets(pdf,list(used.values()),out/"assets",dpi=240)
    for item in assets["assets"]:
        meta = used[item["figure_id"]]
        if item["edge_check"]["possible_cuts"] and not meta.get("edge_review","").strip():
            raise ValueError(f"{item['figure_id']}: possible object cuts; revise rect or explain edge_review")
        for k in ("manual_reason","edge_review"):
            if k in meta:
                item[k] = meta[k]
    save(out/"assets"/"figure-assets.json",assets)
    return {f["figure_id"]:{"figure_id":f["figure_id"],"manifest":"assets/figure-assets.json",
             "path":"assets/"+f["path"],"source_anchor":f["source_anchor"],"caption":f["caption"],
             "alt_text":used[f["figure_id"]].get("alt_text",f["caption"])} for f in assets["assets"]}


def compose(plan, records, figures):
    keys = ("project_id","source_id","duration_minutes","paper_type","audience",
            "discussion_seconds","terminology_ledger","aspect_ratio")
    extras = set(plan) - set(keys) - {"slides","credit","figures","source_sha256"}
    if extras:
        raise ValueError(f"unsupported plan keys: {sorted(extras)}")
    deck = {k:plan[k] for k in keys if k in plan}
    deck.setdefault("terminology_ledger",{})
    deck["slides"] = []
    ledger = ["# 逐页出处", "", plan["credit"], "", "下列引文已在指定文本块中定位。是否支持这页的结论，还需核对上下文、图表和研究条件。"]
    for number, source in enumerate(plan["slides"],1):
        allowed = {"slide_id","title","claim","speaker_notes","estimated_seconds","transition",
                   "layout","on_slide_text","evidence","figure_ids","boundary"}
        if set(source)-allowed:
            raise ValueError(f"slide {number}: unsupported keys {sorted(set(source)-allowed)}")
        slide = {k:v for k,v in source.items() if k not in {"evidence","figure_ids","boundary"}}
        slide.setdefault("slide_id",f"S{number}")
        title = required(slide,"title",f"slide {number}")
        claim = required(slide,"claim",f"slide {number}")
        notes = required(slide,"speaker_notes",f"slide {number}")
        if "[Sources]" in notes:
            raise ValueError("supply only spoken text in speaker_notes; citations are added separately")
        slide["figures"] = [figures[f] for f in source.get("figure_ids",[])]
        refs = [r for r in records if r["slide"] == number]
        slide["source_anchors"] = list(dict.fromkeys(
            [f"{plan['source_id']} · PDF p. {r['page']} ({r['block']})" for r in refs]
            + [f["source_anchor"] for f in slide["figures"]]))
        ledger.extend(["",f"## {number}. {title}","",claim,""])
        for ref in refs:
            ledger.extend([f"- {ref['block']}  {ref['anchor']}","","> "+normalized(ref["quotation"]),""])
        for f in slide["figures"]:
            ledger.append(f"- [{f['source_anchor']}]({f['path']})：{f['caption']}")
        if "boundary" in source:
            ledger.extend(["","解读边界："+required(source,"boundary",f"slide {number}")])
        slide["source_details"] = [normalized(plan["credit"])] + [
            f"{r['block']} {r['anchor']} — {normalized(r['quotation'])}" for r in refs]
        if source.get("boundary"):
            slide["source_details"].append("解读边界：" + normalized(source["boundary"]))
        deck["slides"].append(slide)
    return deck, "\n".join(ledger)+"\n"


def deliver(pdf, out, bundle, plan):
    import build_presentation
    import rehearse_talk
    packet, records = verify_text(bundle,plan)
    figures = take_figures(pdf,out,plan,bundle)
    deck, ledger = compose(plan,records,figures)
    talk = rehearse_talk.timing(deck)
    save(out/"deck.json", deck)
    manifest = build_presentation.build_presentation(out/"deck.json",out/"meeting.pptx")
    save(out/"meeting.manifest.json",manifest)
    save(out/"plan.json",plan)
    save(out/"reading-packet.json",packet)
    save(out/"evidence.json",records)
    (out/"sources.md").write_text(ledger,encoding="utf-8")
    (out/"rehearsal.md").write_text(rehearse_talk.as_text(talk),encoding="utf-8")
    return {"status":"generated", "slides":manifest["slide_count"],"matched_quotations":len(records),
            "quoted_pdf_pages":sorted({r["page"] for r in records}),
            "figure_placements":len(manifest["figure_assets"]), "distinct_crops":len(figures),
            "overlong_slides":talk["overlong_slides"],"layout_warnings":manifest["qa"]["geometry_and_media"]["warnings"],
            "review_required":["scientific claim support","visual context of crops","rendered pages","timed rehearsal"],
            "open":"meeting.pptx"}


def run(pdf, output, *, plan=None, pages=None, queries=()):
    if output.exists():
        raise ValueError("choose a new output folder to keep earlier work intact")
    if plan is not None and (pages or queries):
        raise ValueError("use --pages and --query when indexing, not when building from --plan")
    if pdf.suffix.lower() != ".pdf":
        raise ValueError("supply a local PDF")
    with modules():
        from prepare_source import prepare_source
        bundle = prepare_source(pdf)
        output.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".paper-",dir=output.parent) as temp:
            out = Path(temp)/"results"
            out.mkdir()
            if plan is None:
                result = prepare(pdf,out,bundle,pages,queries)
            else:
                result = deliver(pdf,out,bundle,json.loads(plan.read_text(encoding="utf-8-sig")))
            result["source_sha256"] = bundle["source"]["sha256"]
            result["source_file"] = pdf.name
            result["files"] = {p.relative_to(out).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(out.rglob("*")) if p.is_file()}
            save(out/"paper-manifest.json",result)
            if output.exists():
                raise ValueError("output appeared during run; choose another folder")
            out.rename(output)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path, help="local PDF; use the same file in both steps")
    parser.add_argument("--pages", help="preview up to 20 pages, e.g. 1,3-5; text is indexed on all pages")
    parser.add_argument("--query", action="append", default=[], help="term to find in the source; repeatable")
    parser.add_argument("--plan", type=Path, help="build from an edited plan.draft.json with evidence per slide")
    parser.add_argument("--output-dir", required=True,type=Path,help="new output directory")
    args = parser.parse_args()
    try:
        result = run(args.pdf,args.output_dir,plan=args.plan,pages=args.pages,queries=args.query)
        print(json.dumps({k:v for k,v in result.items() if k!="files"},ensure_ascii=False))
        return 0
    except (AttributeError, ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        print(json.dumps({"status":"error","error":str(error)},ensure_ascii=False),file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
