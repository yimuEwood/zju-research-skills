#!/usr/bin/env python3
"""Find candidate figure captions and nearby visual objects for explicit human selection."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

CAPTION = re.compile(
    r"^\s*(?:Supplementary\s+|Extended\s+Data\s+)?(?:Fig(?:ure)?\.?|附?图)\s*"
    r"((?:[A-Z]\.?)?\d+(?:[.-]\d+)*[a-z]?)(?![A-Za-z0-9]|[.-]\d)\s*(?:[|:：.、．。–—-]\s*|\s+|(?=[\u4e00-\u9fff]))",
    re.I,
)
PROSE = re.compile(r"^(?:(?:also|further)\s+)?(?:shows?|showed|illustrates?|presents?|displays?|depicts?|reports?|"
                   r"compares?|compared|summari[sz]es?|lists?|provides?|demonstrates?|is|was)\b"
                   r"|^(?:显示|中|所示|说明|可见|表明|展示|给出|为|是|列出|比较|对比|汇总|进一步)", re.I)


def coordinates(rect):
    return [round(v, 3) for v in rect]


def page_numbers(value, count):
    if value is None:
        if count > 20:
            raise ValueError("choose at most 20 pages per pass with --pages 2,5-8")
        return list(range(1,count+1))
    wanted = set()
    for term in value.split(","):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?",term.strip())
        if not match:
            raise ValueError("use page numbers or ranges, e.g. 1,4-7")
        a, b = int(match[1]), int(match[2] or match[1])
        if not 1 <= a <= b <= count or b-a >= 20:
            raise ValueError("page out of range or selection exceeds 20 pages")
        wanted.update(range(a,b+1))
    if len(wanted) > 20:
        raise ValueError("choose at most 20 pages per pass")
    return sorted(wanted)


def marginal_rule(rect, bounds):
    """Do not let journal rules join an entire page to a cluster of drawings."""
    if rect.width > bounds.width * .75 and rect.height < 2:
        return min(rect.y0-bounds.y0, bounds.y1-rect.y1) < bounds.height * .13
    if rect.height > bounds.height * .75 and rect.width < 2:
        return min(rect.x0-bounds.x0, bounds.x1-rect.x1) < bounds.width * .13
    return False


def page_geometry(page):
    """Reason in the original media orientation; output coordinates use displayed rotation."""
    import fitz
    bounds = page.rect * page.derotation_matrix
    lines, captions, large = [], [], []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line_index, item in enumerate(block.get("lines", [])):
            line = "".join(span["text"] for span in item["spans"]).strip()
            if not line:
                continue
            box = fitz.Rect(item["bbox"]) & bounds
            if box.is_empty:
                continue
            match = CAPTION.match(line)
            if (match and not PROSE.match(line[match.end(1):].lstrip())
                    and (not line_index or line[match.end():].strip())):
                captions.append((box, match[1], line))
            else:
                lines.append((box, line))
    visuals, rules = [], []
    drawings = []
    for path in page.get_drawings():
        if marginal_rule(path["rect"], bounds):
            rules.append(path["rect"])
        else:
            drawings.append(path)
    for kind, regions in (
        ("raster", [fitz.Rect(i["bbox"]) for i in page.get_image_info()]),
        ("vector", page.cluster_drawings(drawings=drawings, x_tolerance=8, y_tolerance=8) if drawings else []),
    ):
        for box in regions:
            box = box & bounds
            if box.get_area() > .88*bounds.get_area():
                large.append(kind)
            elif box.width >= 22 and box.height >= 16 and box.get_area() >= 750:
                if not any((box & prev).get_area() > .93*box.get_area() for prev,_ in visuals):
                    visuals.append((box, kind))
    return bounds, lines, captions, visuals, large, rules


def distance_to_caption(box, caption):
    overlap = min(caption.x1, box.x1) - max(caption.x0, box.x0)
    if overlap < .16 * min(caption.width,box.width):
        return None
    above = caption.y0 - box.y1
    below = box.y0 - caption.y1
    if above >= -3:
        gap = max(above,0)
    elif below >= -3:
        gap = max(below,0)+22
    else:
        return None
    if gap > 132:
        return None
    return gap + .08*abs(caption.x0-box.x0)

def top_panel_band(geometry):
    """A single top float can mix diagram paths, axis labels and a column of code."""
    import fitz
    bounds, lines, captions, visuals, large, rules = geometry
    if len(captions) != 1 or large:
        return None
    caption = captions[0][0]
    headers = [r.y1 for r in rules if r.width > bounds.width * .75 and r.y1 < caption.y0]
    if not headers or caption.y0 > bounds.height * .72:
        return None
    top = max(headers)
    band = fitz.Rect(bounds.x0, top+1, bounds.x1, caption.y0)
    shapes = [(box, kind) for box, kind in visuals if band.contains(box)]
    if not shapes:
        return None
    labels = [box for box, line in lines if band.contains(box)]
    if any(len(line) > 58 or box.height > 26 for box, line in lines if band.contains(box)):
        return None
    union = fitz.Rect(shapes[0][0])
    for box in [b for b, _ in shapes] + labels:
        union |= box
    if union.y0 - top > 28 or caption.y0 - union.y1 > 36 or union.height < 50:
        return None
    return (fitz.Rect(union.x0-4, union.y0-4, union.x1+4, union.y1+4) & band,
            sorted({kind for _, kind in shapes}))


def preceding_grid_rows(row, geometry):
    """Extend only a repeating multi-column grid, stopping at any caption or body text."""
    import fitz
    _, lines, captions, visuals, _, _ = geometry
    if len(row) < 2:
        return []
    extra = []
    while row:
        previous = []
        for lower in row:
            aligned = []
            for box, kind in visuals:
                gap = lower.y0 - box.y1
                if not 0 <= gap <= min(44, lower.height + 8):
                    continue
                if (min(lower.width, box.width) < .78 * max(lower.width, box.width)
                        or min(lower.height, box.height) < .65 * max(lower.height, box.height)):
                    continue
                overlap = min(lower.x1, box.x1) - max(lower.x0, box.x0)
                if overlap >= .8 * max(lower.width, box.width):
                    aligned.append((gap, box, kind))
            if not aligned:
                return extra
            previous.append(min(aligned, key=lambda item: item[0]))
        row = [item[1] for item in previous]
        if (len({tuple(b) for b in row}) != len(row)
                or max(b.y0 for b in row) >= min(b.y1 for b in row)):
            return extra
        band = fitz.Rect(min(b.x0 for b in row),min(b.y0 for b in row),
                         max(b.x1 for b in row),max(b.y1 + gap for gap,b,_ in previous))
        if any(b.intersects(band) for b,_,_ in captions) or any(
                b.intersects(band) and len(text) > 58 for b,text in lines):
            return extra
        extra.extend((box, kind) for _,box,kind in previous)
    return extra


def candidate_rect(index, geometry):
    import fitz
    bounds, lines, captions, visuals, large, rules = geometry
    caption = captions[index][0]
    warnings = ["confirm_axes_labels_legend_scale_and_all_panels"]
    band = top_panel_band(geometry)
    if band is not None:
        return *band, warnings + ["top_float_check_labels_and_adjacent_columns"]
    distances = []
    for box, kind in visuals:
        candidates = sorted((d,i) for i,(cap,_,_) in enumerate(captions)
                            if (d := distance_to_caption(box,cap)) is not None)
        if candidates and candidates[0][1] == index:
            distances.append((candidates[0][0],box,kind))
    if not distances:
        return None, [], warnings+["no_nearby_object_select_manually"]
    distances.sort(key=lambda item:item[0])
    best = distances[0][1]
    above = best.y1 <= caption.y0+3
    union = fitz.Rect(best)
    row = [best]
    kinds = [distances[0][2]]
    for gap, box, kind in distances[1:]:
        if ((box.y1 <= caption.y0+3) == above and gap <= distances[0][0]+42
                and min(box.y1,best.y1)-max(box.y0,best.y0) >= min(box.height,best.height)*.4):
            union |= box
            row.append(box)
            kinds.append(kind)
    stacked = preceding_grid_rows(row, geometry) if above else []
    for box, kind in stacked:
        union |= box
        kinds.append(kind)
    if stacked:
        warnings.append("stacked_grid_check_all_rows")
    if len(kinds)>1 or len(distances)>len(kinds):
        warnings.append("multiple_objects_check_panel_extent")
    if not above:
        warnings.append("graphic_below_caption_check_association")
    # Pull nearby short axis labels into a candidate but never silently include
    # the identified caption or a paragraph of body text.
    if stacked:
        label_zone = fitz.Rect(union.x0-23, union.y0-12, union.x1+14, union.y1+38)
    else:
        label_zone = fitz.Rect(union.x0-52, union.y0-22, union.x1+26, union.y1+38)
    for box, line in lines:
        # Composite bitmaps normally contain their own ticks. In dense
        # journals the last line of prose is often only 12 pt above them.
        if kinds == ["raster"] and (box.y1 <= best.y0-9 or box.y0 >= best.y1+9):
            continue
        short_axis = box.height < 25 or (box.width < 25 and box.height < union.height * 1.1)
        if ((box & label_zone).get_area() and len(line)<=46 and short_axis and
                (box.y1 <= caption.y0+1 if above else box.y0 >= caption.y1-1)):
            union |= box
    margin = fitz.Rect(union.x0-5,union.y0-5,union.x1+5,union.y1+5)
    if above:
        margin.y1 = min(margin.y1,caption.y0)
    else:
        margin.y0 = max(margin.y0,caption.y1)
    return margin & bounds, kinds, warnings


def crop_risks(page, displayed):
    """Flag geometric cuts only; objects inside a raster cannot be inspected this way."""
    import fitz
    region = displayed * page.derotation_matrix
    risks = []
    for word in page.get_text("words"):
        box = fitz.Rect(word[:4])
        inside = (box & region).get_area()
        if 0 < inside < .92*box.get_area():
            risks.append({"kind":"cut_word","text":word[4][:80],
                          "box":coordinates(box*page.rotation_matrix)})
    for picture in page.get_image_info():
        box = fitz.Rect(picture["bbox"])
        inside = (box & region).get_area()
        if 0 < inside < .98*box.get_area():
            risks.append({"kind":"partial_raster","box":coordinates(box*page.rotation_matrix)})
    return {"possible_cuts":len(risks), "first_items":risks[:10]}


def preview(page, choices, output):
    from PIL import Image, ImageDraw
    import fitz
    scale = min(1.7, 1520/max(page.rect.width,page.rect.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale), alpha=False, annots=False)
    image = Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
    draw = ImageDraw.Draw(image)
    for index, item in enumerate(choices,1):
        for key, color in (("rect","#087276"),("caption_rect","#b74600")):
            if item.get(key):
                box = [round(x*scale) for x in item[key]]
                draw.rectangle(box,outline=color,width=2)
                x,y = max(0,box[0]-18),max(0,box[1]-2)
                draw.rectangle([x,y,x+16,y+15],fill=color)
                draw.text((x+2,y+1),str(index),fill="white")
    image.save(output)
    return {"path":output.name, "pixel_scale":scale, "size_px":[pix.width,pix.height]}

def inventory(pdf, target, pages=None, bundle=None):
    import fitz
    source_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()
    mentions = []
    if bundle is not None:
        reader = json.loads(bundle.read_text(encoding="utf-8-sig"))
        if (reader.get("bundle_type") != "reader-source-bundle"
                or reader.get("source",{}).get("sha256") != source_hash):
            raise ValueError("reader bundle is not from the same PDF")
        mentions = reader["inventories"]["figures"]
    output = {"schema_version":"1.0","source_pdf":pdf.name,"source_sha256":source_hash,
              "coordinate_system":"displayed_page_points_top_left","pages":[],"candidates":[],
              "scope":"Suggestions only. Confirm figure identity and boundaries against each original page."}
    with fitz.open(pdf) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("an accessible PDF is required")
        numbers = page_numbers(pages,len(document))
        if target.exists() and any(target.iterdir()):
            raise ValueError("choose an empty preview folder")
        target.mkdir(parents=True,exist_ok=True)
        for number in numbers:
            page = document[number-1]
            geometry = page_geometry(page)
            _, lines, captions, visuals, large, rules = geometry
            rows = []
            for index,(bbox,label,excerpt) in enumerate(captions):
                region,kinds,warnings = candidate_rect(index, geometry)
                rect = (region * page.rotation_matrix) & page.rect if region else None
                anchors = [m["anchor"] for m in mentions if m["page_number"] == number
                           and m["label"].casefold()==label.casefold() and m["role"]=="caption_candidate"
                           and " ".join(excerpt.split()).startswith(m["excerpt"].rstrip("…"))]
                item = {"figure_id":f"P{number}-Fig{label}-{index+1}", "page":number,
                        "label":label,"caption_excerpt":excerpt,
                        "caption_rect":coordinates(bbox*page.rotation_matrix),
                        "rect":coordinates(rect) if rect else None,"padding_points":0,
                        "source_sha256":source_hash, "source_anchor":f"{pdf.name}, p. {number}, Fig. {label}",
                        "reader_caption_anchors":anchors,"object_types":kinds,
                        "crop_confirmed":False, "caption":"", "review":warnings}
                if rect:
                    item["edge_check"] = crop_risks(page,rect)
                rows.append(item)
            info = {"page":number,"rotation":page.rotation,"size_points":list(page.rect)[2:],
                    "preview":preview(page,rows,target/f"page-{number}.png"),
                    "candidate_count":len(rows),"graphic_objects":len(visuals),
                    "large_background_or_scan":bool(large),
                    "manual_review":True, "manual_selection_required":not rows or bool(large) or
                    any(r["rect"] is None or r["edge_check"]["possible_cuts"] for r in rows)}
            output["pages"].append(info)
            output["candidates"].extend(rows)
    for filename, value in (("figure-index.json",output), ("selections.draft.json",output["candidates"])):
        (target/filename).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf",type=Path,required=True)
    parser.add_argument("--pages",help="one-based pages, e.g. 2,4-6; at most 20 per pass")
    parser.add_argument("--bundle",type=Path,help="optional source bundle from prepare_source.py")
    parser.add_argument("--output-dir",type=Path,required=True)
    args = parser.parse_args()
    try:
        result = inventory(args.pdf,args.output_dir,args.pages,args.bundle)
        print(json.dumps({"pages":len(result["pages"]), "candidates":len(result["candidates"]),
                          "confirmed":0,"draft":"selections.draft.json"}))
    except (OSError,ValueError,KeyError,TypeError,AttributeError,ImportError,RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
