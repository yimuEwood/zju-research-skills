# 2026 年 11 月：这次从上游吸收了什么

本轮在 2026-11-10 查询了 GitHub 仓库和近期提交。Star 数只帮助发现项目；是否采用，取决于现有功能的缺口、实现质量、许可证，以及能否在本项目中验证。

| 项目 | 当日 Stars | 最近代码推送 | 本轮决定 |
|---|---:|---|---|
| [Anti-Defensive Writing](https://github.com/Kiterlin/anti-defensive-writing) | 1,827 | 2026-10-17 | 融入论文写作、润色、评审、答审和提案：直接交代发现与范围，减少反复辩解和层层保留。 |
| [K-Dense Scientific Agent Skills](https://github.com/K-Dense-AI/scientific-agent-skills) | 56,677 | 2026-11-09 | 借鉴文献检索中的引用网络扩展，补充可执行的前向、后向文献发现。 |
| [ARIS](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) | 18,967 | 2026-11-08 | 借鉴 Research Wiki，将实验尝试、失败原因、决策和未解决问题整理成恢复任务时可读的研究简报。 |
| [Nature Skills / nature-paper2ppt](https://github.com/Yuan1z0825/nature-skills/tree/a1a8220366e82ecd8584ea3d7f46cb3969f4b018/skills/nature-paper2ppt) | 53,016 | 2026-11-10 | 吸收按论文类型组织汇报、图表优先和纠错式版面检查，补齐实际图片嵌入与选页提图。 |
| [Claude Scholar](https://github.com/Galaxy-Dawn/claude-scholar) | 6,023 | 2026-10-19 | 复查候选项目；这轮不扩大安装器或 Agent 生态，先完成上述三项。 |
| [PaperSpine](https://github.com/WUBING2023/PaperSpine) | 6,247 | 2026-10-14 | 保留之前采用的贡献与结果映射；本轮没有新增代码移植。 |
| [Google DeepMind Science Skills](https://github.com/google-deepmind/science-skills) | 3,441 | 2026-10-23 | 记录为领域工具候选；其软件、文档和第三方数据采用不同许可，本轮未移植内容。 |

检索条件包含 `research skills pushed:>=2026-09-01 stars:>100` 和 `scientific skills pushed:>=2026-09-01 stars:>100`。表中 Stars 与日期来自 GitHub 仓库 API 的 `stargazers_count`、`pushed_at`，会随时间变化。固定提交和实际阅读的文件见 [sources.yaml](../provenance/sources.yaml)。

## 写作：更直接，也更准确

Anti-Defensive Writing 最有用的部分，是先判断一句保留意见承担什么作用。没有信息的套话可以删；研究范围、方法条件和解释结果所需的不确定性要写清楚。

例如，“这些结果可能在一定程度上提示，X 或许与 Y 存在某种关联”，可以改为“在本研究样本中，X 与 Y 相关”。如果原文只提出一种可能的机制，就仍须保留“可能”。遇到观察性数据，改写也不能凭空变成因果结论。中文 SOP 中的“仅在完成标定后”同样是操作条件，不属于应删的套话。

这套方法被放进现有 Skill 的相关步骤。诊断工具只标出需要查看的片段和理由，最终改写仍由 Agent 结合证据完成。

## 文献：从种子论文继续向两端查

关键词检索之外，需要查清一篇论文依赖了哪些工作，以及后来哪些论文引用了它。新工具围绕给定种子保留有方向的引用关系、文献标识符和分页状态，再交给既有去重与筛选流程。

引用关系只能说明文献相连。某篇论文引用了另一篇，并不自动表示支持它；是否支持具体主张，仍要阅读原文。

## 研究简报：恢复任务时保留来龙去脉

简报从已有任务状态提取当前目标、已完成工作、失败或中断的尝试、关键决策、冲突证据和下一步。失败经验与当时的材料、数据、方法和条件一起保存；条件变化后会提示重新判断，避免把一次失败当作永久禁区。

JSON 保留完整记录，Markdown 提供便于阅读的简报。长度不足时会明确指出压缩或遗漏的内容。

## 怎么验证

论文汇报还增加了实际文件验证：使用项目自制的图表和 PDF 生成幻灯片，检查图片是否真正嵌入、比例是否保持、来源与讲稿是否完整，再查看可用的渲染结果。示例图表明确标为合成测试材料，不充当真实论文数据。

本轮新增测试关注具体行为：引用方向与分页是否正确、失败请求是否保留已有结果、写作诊断是否误伤必要限定、恢复任务是否保留失败与冲突。现有 20 项 Skill 的 400 个 L2 用例也会重新执行并绑定新提交。

这些结果用于确认功能与回归，不是对论文质量的独立评分。L3/L4 外部盲测的状态继续单独披露。
