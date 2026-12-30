---
name: zju-research-director
description: 科研总控，按交付物组合文献检索、读文献、实验、统计、写作、绘图、组会和答审，支持续做旧课题。Use for multi-stage research, resuming work, selecting the right specialist or auditing handoffs. Route a simple standalone edit directly to its specialist instead.
---

# 科研任务总控

先弄清用户最后要拿到什么，再选择能做到这件事的最短路径。已经有原稿、可靠数据或可用图表时直接从那里开始。单项任务不必让用户填项目表。问“怎样改”就说明建议；说“帮我改”要实做并检查。

## Workflow

1. 选模式。小任务用 fast，按 [单任务分流](references/fast-mode.md) 直接交专用技能。只要方案用 plan，需要动手用 execute，带旧项目用 resume，只检查用 audit。后四种才需要持续维护任务状态。
2. 不知道具体入口时用 `python scripts/find_actions.py "我想给组会讲一篇论文"`。先看[适合的技能](references/specialist-index.json)，再看[可用命令](references/local-actions.json)。可重复 `--have` 标出已有输入。没有匹配的命令也可以让相应技能直接处理。结构化单项用 `scripts/route_fast_request.py`，遇到同名产物先分清是检索表还是综述表。
3. 两组连续测量要同时交统计图、Word 和组会幻灯片时，读 [完整测量示例](references/study-bundle.md)，用 `scripts/run_study.py` 复算，配对示例加 `--example paired`。只有一张测量表时按[测量表说明](references/import-measurements.md)用 `--data`、`--spec` 导入，先用 `--inspect` 核对单位和方向。交付前或手工改过文件后用 `scripts/audit_study.py 目录名` 回读正文、表格和讲稿。要从原读数重新计算，加 `--reanalyze`。
4. 单篇 PDF 做组会、读图课或 journal club，按 [从论文到汇报](references/paper-talk.md) 用 `scripts/run_paper.py` 找原文、选图和生成成品。助手负责读论文和编写讲稿，不让用户自己填中间表。
5. 投稿前要同时核对改稿、引文、统计和答审时，从 `$zju-scientific-writing/scripts/review_revision.py` 开始。用 `--tracker` 对回每项答审请求，用 `--study` 查测量报告。不要让作者手动合并四份清单。其他多步任务读 [任务格式](references/mission-schema.yaml)、[能力清单](references/capability-registry.yaml) 和 [选路规则](references/routing-policy.md)。按交付物反推必要前置。每步列明要哪些输入、会生成什么、如何验收。孤立的草稿、清单或大纲都不能代替用户请求的文件。
6. 有旧项目先按 [续做规则](references/research-memory.md) 用 `scripts/build_research_brief.py` 读取决策、负面结果、已变条件和未解决问题。1.0 项目先用 `scripts/migrate_mission.py` 带明确时间戳迁移至 1.1。换数据或版本时按依赖重验，只重做会受影响的部分。
7. 按 [授权范围](references/autonomy-levels.md) 确认边界，默认 L2。用 `scripts/plan_mission.py` 规划，`scripts/validate_mission.py` 复核。回复“继续”不能自动提升对外提交、账户、发布或专业判断的权限。
8. 只执行已具备输入的步骤。将当前问题、原始材料位置、限制、输出和检查标准传给对应 `zju-*` 技能。需要工具时读 [执行器清单](references/executor-registry.yaml)，以 `scripts/resolve_executor.py` 匹配主机实际提供的脚本或工具。匹配成功不代表运行成功。未提供的工具不要假装可用。
9. 跨步骤保留同一文献、原文位置、样本、结果与图表 ID。区分“找到了论文、原话存在、原话支持论断、统计成立”。发现矛盾先保留两边来源，说明影响哪项判断。不要因语言变得流畅而把证据说得更强。
10. 正式交接按 [执行顺序](references/mission-operations.md) 和 [验收项](references/gate-matrix.md) 处理。核对要求的文件、来源、内容和独立验证记录后再推进。挂起的步骤列出具体缺口和负责人，其他不依赖它的工作可以继续。

## Output Contract

Return the requested artifacts first. 单项任务给结果和影响使用的限制。持续项目在记录中保留任务状态、步骤与依赖、材料版本、验证、决策和风险；交接时说清哪些已完成、哪些未证实、下一步最值得做什么。Never report an outline, route or unchecked file as a completed deliverable.
