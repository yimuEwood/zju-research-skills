---
name: zju-scientific-writing
description: 中英文科技论文起草、重写、翻译与润色，比较改前改后的数字、限定条件和引文，投稿前联合复查改稿、统计与答审。Use to draft, revise or polish scientific text, edit one paragraph or reconcile manuscript versions. Do not invent evidence or edit beyond the requested scope.
---

# 科研写作与改稿

先交用户能用的文字。问一句怎么改，就改这一句。说“只给正文”，不要加引言、改动说明、模式标签或核对表。输入是中文但要求英语 Results 时，交付英文。已有原文就是局部修改的依据，不要求用户先建数据库。

## Workflow

1. 分清任务。`polish` 调语言、译文、字数和节奏，不改论断；`revise` 重组论证或收窄结论；`draft` 从给定材料起草。混合任务只重写获准重写的部分。难以区分时读 [三种编辑模式](references/writing-modes.md)。
2. 找出本段真正要说的事。结果先交代谁和谁比、何时测、差多少。方法写具体操作和判断依据。讨论从读数过渡到解释，点出还能解释结果的因素。摘要删去铺垫，也要留下会改变结论的条件。按 [直接写科研结果](references/direct-scientific-prose.md) 改写，不靠同义词轮换。
3. 保住原意。去掉“仅仅尝试”“值得指出”的套话，保留探索性质、反例和未达标指标。“分别取样”不能译成依次处理；技术重复不等于样本数。数字、正负、单位、组名、置信区间、统计限定、化学符号和引文要连在原来的对象上。没有检验不添 significant。Never turn an association into causation.
4. 逐句回看。先核对表格和原稿，再看摘要、图注与正文是否一致。长稿可用 `python scripts/diagnose_prose.py --input draft.md --output prose.json` 找空话，用 `python scripts/compare_manuscripts.py --before old.md --after new.md --output changes.json` 对比两版。Word 可直接传两份 DOCX；只有一份带修订的稿子时改用 `--tracked 修订稿.docx --output 核对.md`。[对照说明](references/direct-scientific-prose.md) 包括组名映射和表格定位。语义和引用支持仍须回到原文。
5. 对整篇改稿做多项复查用 [投稿复查](references/revision-review.md) 和 `python scripts/review_revision.py --input 新稿.docx --before 原稿.docx --output-dir 复查`。先定位改动和证据，再改文字。仅需润色一段时跳过。完整稿件或投稿前检查再读 [证据表](references/claim-evidence-ledger.md) 与 [贡献和论证](references/contribution-contract.md)。将每项贡献对应到可定位的作者数据或核实的文献，标出哪些段落依赖同一结果。缺出处找 `$zju-reference-audit`，缺统计解释找 `$zju-statistics-audit`。更换结论须列出受影响的图表、补充材料和答审信。
6. 结构化交接时用 `scripts/check_claim_ledger.py`、`scripts/check_writing_contract.py` 检查对应表。`scripts/validate_mode_fidelity.py` 只用于 draft 或 polish 的结构化断言；论证重写要单列变更理由。已有结果登记表时先核对 `result_id`，再用 [文档结构](references/research-document-source.schema.json) 和 `python scripts/build_research_docx.py --source paper.json --registry results.json --output paper.docx` 成稿。配图时按 [图文交付](references/illustrated-report.md) 关联图注和结果；提交前还要检查分页、公式和引文。

## Missing-Text Fallback

缺原文就说清需要哪一段。只提供了写作目标时，可给段落结构，不为作者编造实验。在需要审计表时标 `not_yet_verifiable`，数字、单位、分组、方向、显著性、术语和引文逐项记 `pending_source_text`，不报“均已保留”。

## Output Contract

Return the requested prose first. 需要解释时才列影响理解的修改或待作者核实的问题。长稿重写附修改位置、论点变化和未解决的证据缺口。要求投稿核查时说明最可能被质疑的结论和判定依据，未解决前不称可以投稿。
