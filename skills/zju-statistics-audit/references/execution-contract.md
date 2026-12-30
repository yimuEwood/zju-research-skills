# Bounded analysis execution contract

The offline executor consumes the existing frozen or amended analysis contract. Add one `execution` object to each analysis that should actually run. The executor deliberately supports a small core; an unsupported method is a routing requirement, not permission to approximate it.

## Shared fields

```json
{
  "analysis_id": "AN-primary",
  "outcome_ids": ["OUT-primary"],
  "analysis_population": "all complete independent units in the prespecified groups",
  "effect_measure": "mean difference",
  "multiplicity_family": "primary_family",
  "execution": {
    "method": "welch_ttest",
    "result_id": "RES-primary",
    "experimental_unit_column": "sample_id",
    "confidence_level": 0.95,
    "multiplicity_method": "holm"
  }
}
```

`result_id` should be supplied when downstream artifacts already reference it. `confidence_level` defaults to `0.95`. When more than one executed result belongs to the same `multiplicity_family`, set every member to the same `multiplicity_method`: `holm` or `benjamini_hochberg`. A single-result family is left unadjusted and marked accordingly.

When `analysis_ids` select only part of a contract, the executor refuses to adjust a family if another analysis in that family lacks an execution block. Execute the complete declared family or amend and version the contract first; a selected subset must not be treated as the whole multiplicity family.

## Method-specific fields

| Method | Required execution fields | Canonical estimate |
|---|---|---|
| `welch_ttest` | `value_column`, `group_column`, `experimental_unit_column`, `reference_group`, `comparison_group` | comparison mean minus reference mean |
| `paired_ttest` | `value_column`, `condition_column`, `experimental_unit_column`, `reference_group`, `comparison_group` | mean within-unit comparison minus reference difference |
| `pearson_correlation` | `x_column`, `y_column`, `experimental_unit_column` | Pearson correlation coefficient |
| `simple_ols` | `x_column`, `y_column`, `experimental_unit_column` | unadjusted slope for one continuous predictor |
| `one_way_anova` | `value_column`, `group_column`, `experimental_unit_column`, unique `group_order` of at least three groups; `effect_measure` must be `eta_squared` | omnibus eta squared with fixed-seed within-group percentile bootstrap interval |
| `binomial_logistic_glm` | `outcome_column`, `predictor_column`, `experimental_unit_column`, `event_value`, `non_event_value`; `effect_measure` must be `log_odds_ratio_per_unit` | unadjusted log odds ratio per one raw predictor unit |

Optional `unit` records the estimate unit. Use explicit axis/result units such as `mg/L`, `unitless`, or `response units per dose unit`; do not infer one from a column name.

## Input and output behavior

- Accepted data: CSV, TSV, JSON/JSONL row objects, and XLSX when openpyxl is available. Legacy binary `.xls` is not accepted; convert it to `.xlsx` or CSV explicitly so the parser/runtime is known.
- Missing tokens are excluded only from the variables required by that analysis and are listed in `analysis-run.json`.
- Unpaired analyses reject repeated experimental-unit IDs so technical replicates are not silently counted as independent data.
- Paired analyses use complete pairs and list incomplete pair IDs that were excluded.
- One-way ANOVA is limited to independent units and one fixed factor. It rejects unlisted groups, repeated/clustered designs, blocks, covariates, and within-unit factors. Its bootstrap seed and iteration count are recorded.
- The binomial GLM is limited to one continuous predictor, independent unweighted units, at least 20 complete rows, and at least five events and non-events. It rejects extra covariates, offsets, weights, clusters, small-sample/penalized cases, separation, singular information, and non-convergence.
- `result-registry.json` is immediately compatible with `reconcile_result_registry.py` and retains an `execution_binding` with the exact value, group/condition, x/y, experimental-unit, and reference/comparison fields used by the method.
- `analysis-run.json` records data, contract, and executor SHA-256 values plus Python, NumPy, and SciPy versions.

The executor verifies arithmetic and lineage. It does not verify randomization, measurement quality, causal identification, model adequacy, or domain interpretation. Inspect the emitted diagnostics and run a justified sensitivity analysis before release.

## Excel 里的工作表和百分数

同一工作簿可以存多张表。直接分析时，在分析方案顶层用 `sheet` 指定其中一张，不能放进 `execution`。只有一张表时可省略。表头在第 1 行，列名不能重复；原始编号以文本保存。不得默读有公式、错误值、日期型编号或合并标题的表作为测量值。普通 CSV/TSV 不填工作表参数。

Excel 将 89.1% 存成 0.891。比较比例时，顶层 `excel_percent_scale: "percent"` 转成数值 89.1，`unit: "%"` 对应百分点差；选择 `"fraction"` 则保留 0.891，配套使用比例单位。只转换带百分比格式的列，不修改普通数值或原文件。不要在同一列混用。原始表概览可用 `python scripts/profile_dataset.py --data measurements.xlsx --sheet 透过率 --excel-percent-scale percent --output profile.json`。

分析记录、结果登记表和绘图清单都会保留工作表与尺度。换表要重新跑分析，不能只更换绘图参数。Welch 与配对结果的 `contrast_summary` 依据未舍入的均值差置信区间标出正、负或包含零。区间端点非零时，固定小数位不足会自动增加显示精度。
