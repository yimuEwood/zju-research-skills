---
name: zju-hypothesis-design
description: 从观察提出竞争假设，选择能区分解释的实验，按事先写下的规则解释新结果。Use to prioritize experiments and apply prespecified predictions to observed intervals or categorical outcomes. Never convert a match into a probability of truth.
---

# 假设与判别实验

先问“如果两种解释都成立，会看到什么不同？”如果两者预测一样，再做一次相同测量只能提高精度，不能回答机制问题。

## Workflow

1. 按 `references/hypothesis-canvas.md` 把观察、已核证据、前提与猜想分开。保留原文或数据位置、研究对象、单位和时间尺度。来源互相矛盾时先用 $zju-evidence-synthesis 查明条件差异。
2. 为主要解释列出竞争机制、可能的测量假象或零效应。分别写预测、可以推翻它的结果以及适用边界。明确混杂、批次效应和未测变量，别把相关性直接写成机制。
3. 按 `references/experiment-discrimination.md` 预先约定主要结局、对照、实验单位、哪种观测能区分假设、测量失败和无法区分时怎么办。先做成本低且能检验关键前提的一步，再考虑正交证据。
4. 完整方案用 `scripts/validate_hypothesis_set.py` 核对 `hypothesis-plan.json`。按 `references/ranking-and-information-gain.md` 解读可行性与成对区分度。预算有限时，用 `scripts/select_experiment_portfolio.py` 考虑成本单位、资格、前置条件和互斥项；列出仍无法区分的组合，不称贪心选择是全局最优。
5. 有新结果时，按 `references/decision-tables.md` 用 `scripts/apply_decision_table.py` 对照事先写下的区间或分类规则。保留原表，变更另记原因。把可能改变判断的新证据条件交给 $zju-literature-monitor。

## Output Contract

Return the most discriminating observation and explain which alternatives remain. 只问下一步时给建议、预期差异和停止条件；完整方案再附证据图、竞争解释、判别表、实施条件和优先次序。已有结果时先说明落在哪个区间或为何还无法判断，再给下一步。
