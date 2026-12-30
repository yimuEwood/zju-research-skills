---
name: zju-reviewer
description: 论文预审、开题评议、找逻辑漏洞、比较多份同行评议并排出修改优先级。Use for a focused critique, a full mock review or triage of existing reviewer reports. Do not write a rebuttal unless asked.
---

# 像读者一样审稿

用户问“这个结论站得住吗”，先回答这个结论。指出最有影响的一条证据、它缺什么，以及最小可行的补救。只给摘要时不要对全文方法下结论。

## Workflow

1. 划清能看到的稿件版本、图表、附录和评审要求。复述作者想让人相信什么，以及最有说服力的证据。区分“没有做”和“提供的部分没有写”。
2. 先找能改变解释的问题：对照是否排除了另一解释，独立单位是否用对，结果能否支持因果、机制或外推。按需查 [评审维度](references/review-axes.md) 和 [论点核查](references/claim-centered-review.md)。有结果表时对照同一个 `result_id` 核查摘要、图表和正文。
3. 每个问题都给出原稿位置、具体冲突、影响和可检验的解决条件。优先找已有证据、澄清文字或缩小主张能否解决，再建议追加分析。仅在不可替代时提出新实验。标注“已证实的问题、需要确认、可选扩展”，不凑条数。
4. 只有核心结论目前站不住才标 blocking。次要问题不能阻断。沿用 `concern_id` 做复查：新版本究竟解决了哪条，改动有没有在别处引入矛盾？
5. 用户明确要多人评议才用 panel_review。不同视角不等于独立评审。只有相同材料、隔离上下文、独立封存后再合并才能称互盲。保留意见分歧，不模拟期刊决定。
6. 有结构化材料时按 [报告和交接](references/report-contract.md) 写报告。`python scripts/validate_review_report.py review.json` 检查单份报告。`python scripts/triage_reviews.py --reviews reviews.json --output queue.json` 按阻断性排队，提示同一论点下可并排看的问题。原评语与每个修改动作都保留，交给 `$zju-review-response`，不会替作者选择方案。

## Output Contract

Return a prioritized critique bounded by the available material. 先说最影响稿件判断的问题，解释做哪一处改动可能解决它。完整评议另列优点、主要与次要问题、暂时不能评估的部分及复查条件。多份报告的合并清单仅供作者使用。
