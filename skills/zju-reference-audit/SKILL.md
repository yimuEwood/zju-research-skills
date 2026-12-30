---
name: zju-reference-audit
description: 核对正文引用编号、文末文献、BibTeX 引用键、DOI 和 Zotero 字段，检查正文引用是否支持具体说法。Use to verify bibliographic metadata, locate quoted evidence and assess citation support without inventing missing details.
---

# 引用核验

把三件事分开：文献是不是这篇，原话在哪里，这句话能不能支持作者的主张。只核对一条时，先给要改的地方。

## Workflow

1. 保留原始引用及编号。检查整份稿件时先照[正文与文末对照](references/citation-map.md)用 `scripts/map_citations.py` 查漏引、重号和重复文献，按段落或表格位置反馈。DOI 或 PMID 用 `scripts/resolve_reference.py` 解析，快照用 `--snapshot-dir`，实时请求与 $zju-literature-search 采用相同设置。按 `references/reference-resolution.schema.json` 查看来源差异。退出码 5 表示结果不完整；来源之间互相转录时不当作独立佐证。
2. 按 `references/audit-protocol.md` 比对原题名、作者顺序、期刊、出版年、卷期、页码或文章号。批量字段差异用 `scripts/compare_metadata.py`。区别在线发表与正式卷期，优先说明影响定位的差异，标点另列。
3. 向出版方核实版本、更正、关注声明或撤稿。用 `scripts/validate_status_freshness.py` 的 `--as-of` 指定本次核验日期，按任务选 `--max-age-days`。过期或未查标 `not_verified`；无记录不等于没有更正。
4. 按 `references/support-assessment.md` 拆开数值、对象、对照、时点与因果判断。用 `scripts/audit_claim_support.py` 对照结构化事实；有阅读包时加 `--packet packet.json`。回到整段和图表检查含义，别把原话匹配当成科学支持。
5. 只有用户描述的研究设计时，标明 `Bibliographic identity: not assessed`；另给 `Claim support` 和 `[user-provided study design]`，说明还需哪一段原文。找不到原文时不补造引文或页码。

## Output Contract

Return the discrepancy, its source and a usable correction. 批量任务按原编号列出原值、核验值、来源和 Zotero 修改建议。支撑程度分 direct、partial、context_only、contradicted、not_assessable；给出最窄的有证据表述。保留来源冲突和待核实项，不自动替换文献。
