---
name: zju-statistics-audit
description: 实验单位判断、技术重复汇总、统计复算、效应量和稿件数字核对。Use for design-aware data analysis, method review, uncertainty estimates and reconciling results across text, figures and tables. Do not simplify dependent designs to independent tests.
---

# 统计分析与核对

先说清比较谁、差值按哪个方向算、哪个单位才算一个独立样本。只问统计方法是否合理时，基于现有材料诊断，不擅自重做分析。

## Workflow

1. 按 `references/audit-checklist.md` 核对分组、随机化、配对、层级、重复测量、缺失与排除。看到“每组 3 个重复”先区分 3 个独立样本与同一个样本测 3 次。需要时用 `scripts/profile_dataset.py` 看原始表。多工作表用 `--sheet` 明确选择，有百分比格式时指定 `--excel-percent-scale`。
2. 有技术重复时，按 `references/unit-preparation.md` 读取 $zju-experiment-log 导出的设计，用 `scripts/aggregate_readings.py` 汇总。保留原始行对应关系；不同时间点、独立制样和同一样品的测量不能混合平均。
3. 设计与复算按 `references/analysis-decision-map.md` 确定估计目标、主次结局、对照、分析人群与多重比较。用 `scripts/validate_analysis_contract.py` 核对方案。只将明确固定或修订过的分析方案交给 `scripts/execute_analysis.py`，格式见 `references/execution-contract.md`。导入数据时才固定的规则只支持探索性比较，不声称事前注册。
4. 内置 Welch、配对 t、Pearson、简单 OLS、独立单因素 ANOVA 和单连续预测量二项 Logistic。模型是否适合由研究设计决定，不能用正态性检验自动选模型。混合效应、聚类、生存和复杂纵向数据交给相应分析工具；非显著不能当成等效。
5. 报告样本与观测数、估计值、区间、假设检查、缺失处理、原始或调整后 P 值和敏感性。按 `references/result-registry.md` 让每个结果只登记一次。`scripts/render_result_tokens.py` 将同一 `result_id` 填进正文和图注；用 `scripts/reconcile_result_registry.py`、`scripts/validate_result_handoff.py` 检查跨文件一致性。
6. 稿件初筛按[报告检查说明](references/reporting-screen.md)用 `scripts/scan_reporting.py --input draft.docx --output review.md` 复核相邻统计量和 P 值、区间与分母，遇到校正、舍入和单侧方向不明时回查原始输出。按 `references/reporting-template.md` 标明严重性（explicit severity）、原文位置、影响和修法。伪重复（pseudoreplication）、用错实验单位或人群等可能改变主要结论的问题，通常为 critical；说明判断依据。

## Output Contract

Return the answer to the statistical question first. 单项核对先给结论和最小修法；实际复算交付 `analysis-run.json`、`result-registry.json`、必要的单位表和可复查结果。无数据只给方法建议，标清哪些数值无法核验。
