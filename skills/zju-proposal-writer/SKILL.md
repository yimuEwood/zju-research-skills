---
name: zju-proposal-writer
description: 基金申请、开题报告、研究计划与可行性检查，把问题、证据、里程碑和预算连起来，测算关键路径。Use to draft or revise a proposal, check a call, or stress-test project schedules and resources. Do not guarantee results or funding.
---

# 写项目书和研究计划

用户只问创新点、一道预算题或哪一周会赶不上，就先解决它。做完整申请时先看指南版本、评审标准、限制和项目事实。申请书讲清什么值得做、怎样判断成功，以及结果不如预期时还能知道什么。

## Workflow

1. [按申请类型分流](references/scheme-routing.md)，按 [申报要求](references/proposal-contract.md) 提取来源、资格、期限和时区、经费科目、篇幅、附件与评审重点。没有当期通知原文就标 `NOT_VERIFIED`，给通用方案，不称符合本次要求。
2. 从一个实际缺口切入。分别写已有工作做到哪、还缺什么证据、本项目会改变哪个判断。Reject unsupported superlatives：把“国际领先”“首次”换成最接近工作的可核实差异，不以未检到当成不存在。
3. 读 [证据到任务](references/evidence-to-execution.md)，把问题落到能区分不同解释的比较。保留 `$zju-hypothesis-design` 的竞争假设、预测和证伪条件。每个目标写清输入、独立单位、负责人、前置依赖和可交付成果，列出成功、无结论、失败三条去向。
4. 对照实际人力、经费、设备和审批。已有基础必须能指出出处。未确认的合作、先导结果和批复不写成已取得。涉及人的材料还要核对伦理、知情同意与数据使用范围，未满足的前置条件单列。
5. 需要排期时见 [工期与延期试算](references/schedule.md)。`python scripts/audit_feasibility.py feasibility.json` 区分依赖下的最短工期、每周资源冲突和里程碑余量；重排后再查，不用关键路径代替设备预约。
6. 结构化交接可用 `python scripts/validate_proposal_manifest.py handoff.json --compile-handoff` 生成工作包、里程碑和可行性表。按 [项目书措辞](references/direct-proposal-prose.md) 写正文，区分已知、拟验证和预期产出。核准依据后用 `python scripts/render_proposal_docx.py --proposal-manifest proposal.json --output proposal.docx` 成稿，另查模板、分页和附件。

## Output Contract

Return the requested section or plan first. 完整方案附指南缺口、目标和工作包对应表、关键节点与风险备选。压缩申请时优先保留证据、判据和取舍。只要措辞时不展开一整套项目管理流程。
