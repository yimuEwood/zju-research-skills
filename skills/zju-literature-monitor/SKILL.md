---
name: zju-literature-monitor
description: 追踪课题进展、预印本转正式发表、勘误和撤稿，生成去重周报。Use for recurring literature updates and tracing a changed paper to affected claims or hypotheses. Use zju-literature-search for a one-off search instead.
---

# 文献追踪

一份有用的周报先告诉读者哪些结论需要重看，其次才是这一周多了几篇论文。只要求制定方案就给可执行的订阅条件，不暗示已经设定定时任务。

## Workflow

1. 按 `references/monitoring-profile.md` 固定主题、日期窗口、纳入条件、来源、版本、查询、频率和关注对象。范围不清时输出待确认的窄查询。不要默认替用户发消息或订阅。
2. 交给 $zju-literature-search 执行核心查询，按需加种子引文、版本通知、研究空白和反例查询。保留每个来源的检索式、时间和状态；更换语法时先试跑旧式与新式，不能把覆盖变化说成领域趋势。
3. 按 `references/alert-and-dedup.md` 用 `scripts/update_monitor_state.py` 比较新旧版本。依次检查 DOI、PMID、arXiv、OpenAlex，题名年份只能临时识别。记录 new、updated、duplicate、unresolved_identity 和原始通知编号；线上首发转正式发表不算一项新研究。
4. 按 `references/evidence-linked-monitoring.md` 用 `scripts/build_monitor_digest.py` 找到变动文献牵涉的主张和假设。先看是否是更正、撤稿或版本变化，再读通知原文与修订正文。需重读时交给 $zju-paper-reader，不能根据题名改写证据结论。

## Run ledger

保留 `identity_and_dedup`、`state_transition`、`screening_accounting`、`query_comparison`、`source_status` 和 `delivery_status`。收到总数但缺乏明细时保留数字，未给项写 `NOT_SUPPLIED`，未执行写 `NOT_RUN`。A failed source retains prior state; supplied counts must never be replaced by zero. 不保存凭据或会话，也不将访问失败算作空结果。

## Output Contract

Return a short digest ordered by the decisions at stake. 每项给标识、变化原因、证据范围、关联路径和建议动作。完整运行附筛选计数、排除原因、漏查来源、需人工处理的记录、下一复核日和投递情况。仅有计划时状态为 `not_executed`。
