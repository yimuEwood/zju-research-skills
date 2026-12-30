---
name: zju-review-response
description: 撰写或核对逐条答审、返修说明和 rebuttal，把评语与改前改后原文配对，区分已完成、待补和有依据的不同意见。Use for reviewer responses, editor letters, manuscript diffs and checks against the revised text. Never claim planned work is done.
---

# 回应审稿意见

先答对方问的事。只要一条英文回复时，给可直接复制的一小段，不附内部清单。礼貌无需逐句道谢。有充分理由不同意时，指出具体依据和愿意澄清的地方，不指责审稿人。

## Workflow

1. 把每条意见读到句末。遇到“解释差异并补做实验”，分成两个动作，保留同一个 `source_comment_id` 和整段 `verbatim_comment`，各自用独立 `comment_id`、`concern_id`、`action_id`。不同审稿人的原话互不转发。
2. 分清证据状态。已修改要对照原文、新文和位置。仅打算补测时说目前没有这项结果，不擅自许诺日期。没有数据不推断结果；只知道作者已改某句时不要声称自己核查了整篇稿件。
3. 按 [直接回应](references/direct-evidence-response.md) 写：直接答案、已采取的动作、最有用的一段证据或改文、位置。对方要多项内容时，写清每项的进度。缺页码可用已知章节或段落，不能捏造行号。
4. 要一起核实引文、统计和改稿时，把跟踪表交给 `$zju-scientific-writing/scripts/review_revision.py`，用 `--tracker tracker.json` 核对答复。同一位置仍有数字矛盾时，先查原始结果，再写“已解决”。大修时按 [跟踪表](references/response-tracker.md) 汇总。已有预审队列可直接填，作者先选择处理办法。新分析要核对结果版本和受影响的图表；改稿后按 [多文件核对](references/package-consistency.md) 重看摘要、附录、信件和数据说明。
5. `python scripts/validate_response_tracker.py tracker.json` 检查字段。对两版实际稿件，用 `python scripts/reconcile_responses.py --tracker tracker.json --before old.md --after new.md --output checks.json` 核对引文、位置和改动。两份 DOCX 也可直接核对；单份 Word 修订稿用 `--tracked 稿件.docx` 替代 `--before`、`--after`，需相邻的 `zju-scientific-writing`。仅读取正文和表格的文字修订，位置是文档结构编号，不是排版行号。指定 `--role reviewer_2 --output R2.md` 才会单独组装该人的信；待办未清时先交内部报告。脚本不能代替作者判断是否真正回答了问题。

## Output Contract

Return the requested response in the requested language. 短回复直接给正文。完整返修分别交编辑信、审稿人逐条回复和作者内部的修改对照。未提供评语时请用户补原话，已知事实先填；缺原文或还有待办就交草稿，不能称可提交。
