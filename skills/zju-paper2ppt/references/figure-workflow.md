# From selected paper figures to readable slides

Use this for a figure-based deck. Read the abstract, relevant results, methods, and legends before deciding what each figure establishes. Figure selection follows the presentation's question; there is no need to extract the whole PDF.

## Prepare a source figure

When an existing PNG/JPEG retains the original axes, panel labels, legend and scale bar, use it directly. For PDF pages, identify a rectangle by inspecting the page and run:

```text
python scripts/extract_figure_assets.py --pdf paper.pdf --selections selected-figures.json --output-dir assets --dpi 200
```

The selection file is an array. Page numbers are one-based; rectangles are `[x0, y0, x1, y1]` in displayed-page PDF points, measured from the top-left:

```json
[
  {
    "figure_id": "Fig2b",
    "page": 4,
    "rect": [50, 120, 540, 390],
    "padding_points": 6,
    "source_anchor": "Paper DOI, PDF p. 4, Fig. 2b",
    "caption": "采用原图中的样品分组和坐标单位。"
  }
]
```

The helper records the original PDF hash, page rotation, requested and padded rectangles, image size and hash in `figure-assets.json`. It does not locate figures automatically or decide whether a crop preserves the science. Inspect the actual image. Expand the rectangle if a label or condition is cut off; split a dense multi-panel figure when necessary. Copy no unsupported interpretation into the caption.

## Place a figure in the plan

Add `layout` and `figures` to a normal slide record:

```json
{
  "slide_id": "S04",
  "title": "标题写清该页的具体发现",
  "claim": "用一条短句解释图中有依据的比较。",
  "source_anchors": ["Paper DOI, Fig. 2b"],
  "speaker_notes": "说明比较对象、横纵坐标、对照条件和结果范围，再过渡到下一页。",
  "estimated_seconds": 60,
  "layout": "figure-dominant",
  "figures": [
    {
      "figure_id": "Fig2b",
      "path": "assets/Fig2b.png",
      "source_anchor": "Paper DOI, PDF p. 4, Fig. 2b",
      "caption": "图注保留必要的实验条件。",
      "alt_text": "根据原图填写可读的替代说明。"
    }
  ]
}
```

Paths resolve relative to the plan file, independent of the working directory. Each figure requires an ID, path, source anchor and caption. Reusing the same figure on another slide is allowed; duplicate IDs within one slide are rejected. Supported display formats are PNG and JPEG. Export PDF/SVG plots to one of these while retaining their originals alongside the deck.

| Layout | Figure count | Use |
|---|---:|---|
| `text` | 0 | Opening, synthesis, discussion; existing plans remain compatible. |
| `figure-dominant` | 1 | Wide or complex main evidence; a short claim above the image. |
| `figure-text` | 1 | Tall panel with a narrow explanation beside it. |
| `comparison` | 2 | Two legible panels, each with its own caption and source. |

If layout is omitted, the helper uses comparison for two images, figure-text for one portrait image, figure-dominant for one landscape image, and text otherwise. Images are contained at their original aspect ratio. The deck does not apply hidden crops. Captions and claims remain editable; scientific plots remain images. For original numbers, see [native tables, columns and lines](editable-evidence.md). Equations and custom scatter plots require a different authoring tool.

The text-fit estimate rejects clear overflow instead of reducing text to unreadable sizes. Shorten the displayed wording, move explanation into notes, or split the slide. Figure-dominant and comparison layouts are intentionally limited to a short interpretation line.

## Inspect the actual deck

```text
python scripts/build_presentation.py --plan deck-plan.json --output talk.pptx
python scripts/audit_presentation.py talk.pptx --output layout-qa.json
```

The manifest binds figures to slide IDs, sources, original bytes, dimensions, placement and effective DPI. The audit reads the PPTX itself and checks slide bounds, overlapping objects, embedded-image relationships, aspect ratios and speaker notes. It reports low image resolution and explicit PowerPoint crops for review.

Inspect rendered slides when a reliable renderer is available. Check Chinese glyphs, actual line breaks, axis legibility, figure labels, title hierarchy and whether each page's point is clear. An OOXML pass is not a rendered preview; keep `render_inspected` false until an actual preview has been inspected. If no renderer is available, report that once and still inspect the source images and structure.
