# ZJU Research OS v1.2.0

这版集中改进四件事：文字更直接、文献能沿引用关系继续查、研究任务恢复时保留来龙去脉、论文汇报真正用上图表。

## 写作与答审

将 Kiterlin 的 Anti-Defensive Writing 融入写作、提案、预审和答审。改写会处理空泛自我评价、叠加保留词和反复辩解，同时保留数值、科学条件和必要的不确定性。新增中英文诊断脚本，返回具体位置、上下文和修改建议。

单段润色和单条答审直接给可用文字；完整论文或修回材料才展开对应的映射和跟踪表。四个实际任务的开发试用记录见 [writing-forward-2026-11.md](evaluation/writing-forward-2026-11.md)。

## 文献发现

新增 Semantic Scholar 检索、标识符查找和双向引文扩展。每条边都明确谁引用谁，保留分页、来源和未完成请求。离线快照可重复执行；原有 Crossref、OpenAlex、Europe PMC 和 PubMed 路由继续可用。

修复了合法 DOI 末尾的配对括号被误删的问题。现场 Semantic Scholar 无密钥请求遇到 HTTP 429，已经确认工具会保留部分结果并报告可重试状态；不将这次联网尝试写成检索成功。高频使用可配置自己的 `S2_API_KEY`。

## 任务恢复

新增 Research Brief，从现有 Mission 生成 JSON 与 Markdown，整理实验尝试、失败原因、决策、冲突和未决问题。相同条件的记录可供复用；条件变化后提示重新判断。完整记录保留在 JSON，简报超出阅读预算时会标出需要补读的内容。

## 论文汇报

融合 Nature 的 nature-paper2ppt，补充选页提图、实际图片嵌入、等比例图文布局、来源与讲稿，以及 OOXML 几何和媒体检查。原来的文字计划仍可使用。六类论文按各自论证组织汇报，不必套用同一页型。

本轮上游版本、许可证与采用内容见 [上游调研](upstream-review-2026-11.md) 和 [来源清单](../provenance/sources.yaml)。所有新增脚本均为本项目实现；核心 Skill 数保持 20 项，可选领域包保持 3 项。

发布验收的实际计数与提交绑定见 [distribution-release-v1.json](../provenance/distribution-release-v1.json)。原有 400 个 L2 用例与新增功能回归分别记录；L3/L4 仍待外部独立执行，正式能力总分保持 `null`。
