# 把新观测与原计划对照

`python scripts/apply_decision_table.py --plan hypothesis-plan.json --observation observed.json --registry result-registry.json --output interpretation.json`

在已有 `experiments[]` 中为一个 `experiment_id` 增加 `decision_table`，并保留 `hypothesis_ids`。下例展示结构，阈值仅为演示；实际界值应来自研究问题、仪器精度和事先确定的最小重要差异。

```json
{"rule_id":"R1","kind":"interval","outcome_id":"Y1","analysis_id":"A1","unit":"mV","confidence_level":0.95,
 "reference_group":"Ref","comparison_group":"Coat","regions":[
  {"region_id":"above","lower":1,"include_lower":false,"hypotheses":{"H1":"consistent","H2":"weakened"},"next_action":"换独立指标核实"},
  {"region_id":"small","lower":-1,"upper":1,"hypotheses":{"H1":"weakened","H2":"consistent"},"next_action":"核对仪器精度"}]}
```

- `observed.json` 指定 experiment_id、rule_id、result_id、source_anchor 和 manipulation_check（passed / failed / unknown / not_applicable）。测量失败或未确认时不判断假设。计划顶层 study_id、分析 ID、结局、单位、方向与区间水平需匹配注册表。
- 没有注册表时省略 `--registry`，直接给 outcome_id、unit、estimate 与 ci（lower、upper、level），标清来源。分类预测用 `kind: categorical`，每行以唯一 `code` 代替上下界，观测也给 code。
- 端点默认包含；相邻区间的一侧需显式写 false。区间未完全落入单一规则、未覆盖的值或未知分类都归入未决。允许只写 `unresolved` 的分支。符合预测不等于证明机制；观察后补设的界值只能用于探索。
