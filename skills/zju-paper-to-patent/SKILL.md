---
name: zju-paper-to-patent
description: 把论文、图纸和实验记录整理为中文技术交底，核对特征依据和从属关系，逐篇比较已有公开材料。Use to map technical features to evidence and prepare a disclosure or drafting aid for professional review. Do not give patentability opinions.
---

# 从论文中整理技术交底

先问清用户要提炼技术点、写交底书，还是核查现有草稿。一段材料也能先整理“特征、来源、效果、待确认问题”，不替用户补全没有证据的参数、实施例或发明人。

## Workflow

1. 记录材料的公开状态、版本、原文位置、目标地区和已发生的公开事件。未公开材料留在已授权范围内。公开时间或归属可能影响下一步时，列事实和缺口，请学校技术转移部门或专利专业人士判断，不假设存在宽限期。Authorship is never inventorship evidence. 不按作者顺序推断发明人，逐项由相关人员确认构思贡献。
2. 读 [从来源到特征](references/source-to-claim.md)。为原文、公式、图、代码、实验和补充说明分配 ID。把要解决的技术问题、必要步骤、参数及其条件、能观察到的效果分列，保留“原文明确、必然包含、待确认、无支持”四种状态。后两类不能写成已实现。
3. 按 [技术映射](references/research-to-invention-map.md) 建特征表。替代方案要有来源和判别证据。`scripts/validate_feature_ledger.py` 检查 2.0 工作表；`scripts/audit_claim_map.py` 查从属关系、循环和继承的限制特征。逐项复核数字与单位（digit-by-digit invariant check），差一位也是 blocking integrity failure，先更正再交稿。
4. 用 `scripts/separate_prior_art.py` 把本项目证据、日期在前的候选、较晚背景和日期未明记录分开。按 [逐篇比较](references/disclosure-comparison.md) 运行 `python scripts/compare_disclosures.py --claims claims.json --sources sources.json --output matrix.json`。不得把几篇材料中的零散特征拼成单篇完整命中。没标到出处不等于未披露。
5. 需要成文时看 [技术交底结构](references/disclosure-structure.md)，先写关键步骤及可复现实例，再核对摘要、附图、公式、术语和符号。图上不许增加来源里没有的部件。把未解决的问题留在正式草案之外。

## Output Contract

Return a feature table, not a prose-only list. 每行保留原文、精确位置、支持状态、技术效果和保密状态，缺锚点标 `SOURCE_REQUIRED`。末尾对照原值与草稿值。按用户需要附草案、逐篇比对表或待确认清单。只作技术整理，不给新颖性、授权、侵权或权利范围结论。
