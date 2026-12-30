# Changelog

## 1.3.0 - 2026-12-30

- 一张 XLSX、CSV 或 TSV 可以生成样品汇总表、统计图、Word、组会 PPT 和讲稿。能从随附读数重算并核对原始工作表、样品和成品里的登记值。
- PowerPoint 支持原生表格、柱形图、折线图和均值差区间图，附内嵌工作簿。另存文件后能按实际关联核对坐标与单元格。现有 PPTX 可按放映顺序重读备注、排除隐藏页并接收逐页试讲时间。
- 读多栏论文时保留段落、图注和采图范围。可以从选定的原图和引文生成附逐页出处的汇报。
- 核对 Word 修订、文献编号、统计量与 P 值；`revise` 把统计、引文、措辞和答复放进同一份改稿清单。
- 命令行可按中文任务查找技能与本地操作。更新了校外访问说明、三类选装包和 20 个核心技能的工作说明。
- [五轮改动](docs/five-round-optimization-v1.3.md)和[开发复测](docs/field-trials-v1.3.md)说明了哪些任务实际跑过、哪些仍需人工判断。

## 1.2.0 - 2026-11-10

- 增加中英文行文检查，改稿和答审时保留必要的研究条件与不确定性。
- 支持从一篇论文向前后追查引用关系，恢复项目时保留失败尝试与矛盾证据。
- 加入 PDF 选页提图和带原图的组会 PPT，详见[当次更新说明](docs/release-notes-v1.2.0.md)。

## 1.1.0 - 2026-08-15

- 文献链加入 Crossref、OpenAlex、Europe PMC 和 PubMed 执行器，以及合法开放全文 JATS 获取和真实 PDF 页面锚点解析。
- 统计与交付链加入 EDA、单因素方差分析、单预测量二项 Logistic GLM、结果绑定制图、DOCX 和 PPTX 生成。
- 20 个核心 Skills 完成 400/400 条 L2 确定性功能测试；L3/L4 外部盲测仍待独立人员执行，正式能力分继续为空。
- 加入 Codex、Claude Code、OpenCode 的一键安装、更新、诊断与卸载，并提供单 Skill 的 Fast Mode。
- 新增可选的组学、材料计算和药物发现领域包，不改变核心 20 项的默认行为。
- 重写 README，使项目说明更接近日常开源文档；宣传图不再写入容易过期的测试数字。

## 1.0.0 - 2026-08-15

- 发布首个稳定发行包，冻结当前 20-Skill 目录、公共交接契约和三种 Agent 的项目级入口。
- 加入机器可读的发行资格门，明确区分 `distribution_status: stable` 与 `capability_evaluation_status: beta`。
- 将完整离线测试、脚本静态扫描和发行资格检查接入分支 CI 与标签发布流水线。
- 保留 protocol v3 的 fail-closed 能力门：没有独立冻结盲测时，正式能力分继续为 `null`。

早期版本的详细迭代记录见 [README](README.md) 和 [`docs/iteration-review-v0.5.md`](docs/iteration-review-v0.5.md)。
