# Executable one-panel figure specification

`render_from_registry.py` turns a local table and one verified result-registry record into a real PNG, SVG, and/or PDF plus `figure-manifest.json`. It is a narrow reproducible renderer, not a general automatic figure designer.

## Shared fields

```json
{
  "figure_id": "FIG-1",
  "bounded_conclusion": "Response increases over the measured dose range.",
  "result_id": "RES-slope",
  "analysis_id": "AN-slope",
  "plot_type": "scatter_regression",
  "experimental_unit_column": "sample_id",
  "experimental_unit": "independent preparation",
  "width_mm": 89,
  "height_mm": 70,
  "dpi": 300,
  "formats": ["png", "svg", "pdf"]
}
```

`result_id` must resolve to exactly one `verified` result. `analysis_id`, when present, must match it. Formats must be a unique subset of `png`, `svg`, and `pdf`. The default size is 89 × 70 mm at 300 DPI for PNG; vector exports do not receive a fake DPI claim.

## Plot types

- `group_comparison`：声明 `value_column`、`group_column`、`experimental_unit_column`、`reference_group`、`comparison_group`、`group_order`、`x_label` 和 `y_label`。顺序固定为 [参照组, 比较组]。每组左侧是独立单位，右侧是该组均值和 95% t 区间；**不是组间差的置信区间**，后者从登记表取。并列点只横向避让；若 `details.point_layout.crowded_observations` 大于 0，请增宽图或改用分布图再复查。
- 中文图可用 `"group_labels":{"Control":"对照","Film":"涂层"}` 逐一重命名显示标签，原始组 ID 和比较方向不变。先检查字体覆盖，缺字时改用有该字体的环境或短标识。保存后确认中文、负号和单位清晰，别以通过计数校验替代看图。
- `paired_comparison`: use the same fields with exactly two conditions; `group_column` names the contract's `condition_column`. The plot shows complete pairs connected by lines and does not treat incomplete pairs as complete.
- `scatter_regression`: add `x_column`, `y_column`, `x_label`, and `y_label`. If the canonical result was produced by `simple_ols`, the stored slope and intercept determine the fitted line. Pearson results produce points without an invented regression line.
- `multi_group_comparison`: bind `value_column`, `group_column`, `experimental_unit_column`, and the exact ANOVA `group_order`. It shows all observations plus per-group means and 95% t intervals while retaining the omnibus result as canonical.
- `logistic_curve`: bind `outcome_column`, `predictor_column`, `experimental_unit_column`, `event_value`, and `non_event_value`. The stored GLM slope and intercept determine the probability curve; observed binary values remain visible.

The renderer uses an Okabe-Ito palette, hides nonessential top/right spines, embeds editable text in SVG/PDF when supported, hashes every input and export, and records the exact analysis/result IDs. When the registry contains `execution_provenance.data_sha256`, the data file must match it exactly. Rendered experimental-unit and observation counts must also match canonical `n`; a mismatch stops export rather than drawing a different dataset under the same `result_id`. It does not perform grayscale simulation, semantic visual inspection, or a full data-to-mark audit; those remain explicit QA tasks.

## 森林图

`python scripts/render_forest.py --pool pooled.json --output-dir forest --dpi 300`

使用 `pool_effects.py` 的完整输出。方块面积对应随机效应权重，菱形跨度表示合并置信区间；不把预测区间画成汇总置信区间。比值还原到原尺度，在对数轴上以 1 为参考；Fisher z 还原到相关系数，在常规轴上以 0 为参考。生成 PNG、SVG、PDF 及 `forest-manifest.json`。使用简短唯一的研究标签，缺中文字形时选择具备相应字体的环境或用研究 ID 加独立索引。超出单页的长清单应单独设计布局，不要分组重算来适配版面。
