# 把统计图放进 Word

在来源 JSON 的某个 `sections` 元素下加 `figures`。用原图文件，不截屏重制。每幅图要求唯一编号、图片、图注、替代文字和已声明的来源编号。示例：

```json
{
  "figures": [{
    "figure_id": "F6",
    "path": "F6.png",
    "manifest": "figure-manifest.json",
    "source_id": "DATA",
    "caption": "图 1  各片雾度及组均值。每组 95% 置信区间以黑线表示。",
    "alt_text": "两组分别展示独立样片、均值和置信区间，纵轴为百分比。",
    "width_inches": 4.5
  }]
}
```

路径以来源 JSON 所在目录为准。图像按比例嵌入正文，图注紧跟图片；建议先确认清晰度和色彩，再看导出结果的分页。PNG 和 JPEG 需方向正确。图注和正文可写 `{{result:R6:estimate|+.2f}}` 绑定数值。

统计图加 `manifest` 时，会与 `--registry` 核对，是旧图、旧登记表或图号错配就停止。无底层数据的论文插图可不传清单，仍要给出准确出处并人工核对。`--provenance compact` 在正文保留结果 ID，把字段明细放进附带的清单；默认 full 会在文末列出明细。
