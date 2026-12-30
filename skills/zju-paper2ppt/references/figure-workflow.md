# From selected paper figures to readable slides

Use this for a figure-based deck. Read the abstract, relevant results, methods, and legends before deciding what each figure establishes. Figure selection follows the presentation's question; there is no need to extract the whole PDF.

## 从论文里找图

已有完整的图文件时可直接用。PDF 只有图号时，先预览相应页面。下面的 `source.json` 是 $zju-paper-reader 的 `prepare_source.py` 输出；没有阅读包时省略 `--bundle`。

```text
python scripts/locate_figures.py --pdf paper.pdf --pages 2,4-6 --bundle source.json --output-dir preview
```

1. 打开 `preview/page-4.png` 等整页预览。橙色框标图注候选，青色框标附近的位图或矢量图，框旁的数字只在本页内编号。图框由空间位置估计；图注与正文交叉引用、跨页图、分栏多面板、扫描页都要回原文确认。每次最多看 20 页。
2. 对照 `figure-index.json`，将 `selections.draft.json` 另存成 `selected-figures.json`。删去不需要的条目，按显示页面左上角坐标（PDF 点）修改 `rect`；从预览像素换算时除以该页的 `preview.pixel_scale`。若框为空，手工补坐标；若没有识别到图注，可按下节独立填写。
3. 检查图号、坐标、图例、标尺、面板字母和脚注，写出适合本页问题的 `caption`，只对已经看过的条目标 `crop_confirmed: true`。不把 `caption_excerpt` 的第一行当作完整图注。检查 `edge_check` 中可能切到的文字或大图；它不能检测位图内部的内容或完全落在框外的文字。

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

裁图命令保存来源摘要、旋转角度、实际区域、图像大小和摘要到 `figure-assets.json`。只渲染已选的区域，不包含阅读器的批注层。保留 PDF 原件和选区文件，逐张查看裁图。 Expand the rectangle if a label or condition is cut off; split a dense multi-panel figure when necessary. Copy no unsupported interpretation into the caption.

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
      "manifest": "assets/figure-assets.json",
      "source_anchor": "Paper DOI, PDF p. 4, Fig. 2b",
      "caption": "图注保留必要的实验条件。",
      "alt_text": "根据原图填写可读的替代说明。"
    }
  ]
}
```

用裁图清单时将 `source_anchor` 原样带入。PPT 构建时会核对图号、图文件的内容和来源标注，并把 PDF 页码、选框及阅读位置保存在成品清单中；不会从清单反推科研结论。普通外部图片可省略 `manifest`。

Paths resolve relative to the plan file, independent of the working directory. Each figure requires an ID, path, source anchor and caption. Reusing the same figure on another slide is allowed; duplicate IDs within one slide are rejected. Supported display formats are PNG and JPEG. Export PDF/SVG plots to one of these while retaining their originals alongside the deck.

| Layout | Figure count | Use |
|---|---:|---|
| `text` | 0 | Opening, synthesis, discussion; existing plans remain compatible. |
| `figure-dominant` | 1 | Wide or complex main evidence; a short claim above the image. |
| `figure-text` | 1 | Tall panel with a narrow explanation beside it. |
| `comparison` | 2 | Two legible panels, each with its own caption and source. |

If layout is omitted, the helper uses comparison for two images, figure-text for one portrait image, figure-dominant for one landscape image, and text otherwise. Images are contained at their original aspect ratio. The deck does not apply hidden crops. Captions and claims remain editable; scientific plots remain images. For original numbers, see [native tables, columns, lines and mean-difference intervals](editable-evidence.md). Equations and custom scatter plots require a different authoring tool.

The text-fit estimate rejects clear overflow instead of reducing text to unreadable sizes. Shorten the displayed wording, move explanation into notes, or split the slide. Figure-dominant and comparison layouts are intentionally limited to a short interpretation line.

## Inspect the actual deck

```text
python scripts/build_presentation.py --plan deck-plan.json --output talk.pptx
python scripts/audit_presentation.py talk.pptx --output layout-qa.json
```

The manifest binds figures to slide IDs, sources, original bytes, dimensions, placement and effective DPI. The audit reads the PPTX itself and checks slide bounds, overlapping objects, embedded-image relationships, aspect ratios and speaker notes. It reports low image resolution and explicit PowerPoint crops for review.

Inspect rendered slides when a reliable renderer is available. Check Chinese glyphs, actual line breaks, axis legibility, figure labels, title hierarchy and whether each page's point is clear. An OOXML pass is not a rendered preview; keep `render_inspected` false until an actual preview has been inspected. If no renderer is available, report that once and still inspect the source images and structure.

## 期刊边线和整栏插图

期刊页眉的细长分隔线可能连到全页图形。`locate_figures.py` 会先排除贴边的长线，再寻找图题附近的图形。`top_float_check_labels_and_adjacent_columns` 表示它以页眉线和图题为界合并了顶部面板，代码、轴标或别栏文字可能也在里面。对照原图检查整张图和面板字母。`possible_cuts = 0` 只表示没有检测到截断单词或部分位图，不代表图例齐全。
