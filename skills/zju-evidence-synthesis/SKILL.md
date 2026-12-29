---
name: zju-evidence-synthesis
description: 文献综述、证据表、矛盾研究比较和 Meta 分析。Use for systematic or narrative synthesis, compatible effect pooling and leave-one-study-out checks. Do not count multiple reports of one study as independent.
---

# 证据综合与 Meta 分析

先回答研究问题，再说明哪些研究支持、哪些不支持，以及差异是否来自人群、材料、方法或测量时间。用户手上只有几篇文章时，限定结论范围，不把小范围阅读写成系统综述。

## Workflow

1. 按 `references/synthesis-protocol.md` 确定问题、纳入条件、结局、时点和分析单位。区分系统、范围、快速、叙述、证据地图和定量综述；需要比较模式时用 `scripts/select_protocol.py`。没有完整检索时给方案和现有证据，不虚构覆盖情况或第二名筛选者。
2. 接收 $zju-literature-search 的检索日志和 $zju-paper-reader 的原文锚点。多篇报告来自同一研究时共用 `study_id`，分开不同结局与时点。按 `references/evidence-table.md` 提取效应、对照、单位、区间、偏倚和适用条件，用 `scripts/validate_evidence_table.py` 核对。
3. 结果相反时，读 `references/conflict-analysis.md` 并用 `scripts/build_conflict_matrix.py` 区分方向冲突、条件不同与证据强弱不对称。先统一比较方向，避免把“对照减实验”和“实验减对照”当成分歧。
4. 只有独立、可比、具备不确定性的估计才合并。按 `references/pooling-sensitivity.md` 用 `scripts/pool_effects.py` 计算主模型，另做逐篇剔除和预设模型比较。报告异质性、预测区间及少量研究的限制。需要森林图时把输出原样传给 $zju-scientific-figure。
5. 按每个主张分别说明证据方向、幅度、精度、适用条件和判断理由。把未解决的冲突交给 $zju-hypothesis-design，把关键研究和更新触发条件交给 $zju-literature-monitor。

## Output Contract

Return a bounded synthesis and the studies behind each inference. 短答给核心发现、冲突和最重要的空白。完整任务附检索与筛选计数、方案偏离、来源表、偏倚和确定性、`evidence-map.json`、适用的合并结果及敏感性分析。缺原始数据的项目留空，并说明需补什么。
