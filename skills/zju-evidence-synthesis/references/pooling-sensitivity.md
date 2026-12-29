# 什么情况下合并结果会变？

先确认各项研究独立、方向一致、单位和时间点可比。共享对照、同一队列的多篇报告或不同时间点重复结果不能直接作为多项独立研究输入。

`python scripts/pool_effects.py effects.json --sensitivity --output pooled.json`

输入包括 `effect_measure`、`estimand`、`outcome`、`time_point` 和 `analysis_scale`，每条 `effects` 记录也写这五项以便核对。提供唯一 study_id、effect_estimate、standard_error，建议带 label 和 source_anchor。若只有区间，ci_lower、ci_upper 和 confidence_level 必须描述分析尺度上的近似对称正态区间。比值用 log，相关系数用 fisher_z，均值差用 identity；不要把原始比值直接填到 log 字段。

- 明确 `independent_estimates: true`；事先选定 `tau_squared_estimator`（reml 或 dersimonian_laird）、`random_effects_inference`（normal、hartung_knapp 或 hartung_knapp_modified）和置信水平。
- `--sensitivity` 在至少三项研究时逐项剔除再计算，完整保留所有结果。可用 `sensitivity_models` 列出仅含上述两个模型字段的备选项。不要因为某项研究改变方向就将它排除，也不要根据输出改选主模型。
- 对照点估计、区间、异质性和预测区间。研究少时说明研究间变异估计不稳定，不能把未显著解读为没有影响。`study_estimates` 里的单项区间由分析尺度 SE 按统一水平重算，可能与原文使用其他方法的区间不同。
