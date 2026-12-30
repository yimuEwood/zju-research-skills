# ZJU Research OS v1.3.0

这次可以拿一张测量表或一篇论文，做一次完整的组会汇报。依然是 20 个核心技能和 3 个可选领域包，更新后不必重新记一批技能名。

## 从哪里试

- [用一张模拟表做报告](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/测量表)：24 条读数，6 片玻璃。先按样片和条件汇总，再做配对检验。Word、PPT、图和逐页讲稿引用同一份结果；区间图可在 PowerPoint 里编辑，端点挤在一起时改用数值表。手改数字后能从原始读数复算，还能查到具体样品和工作表行号。
- [两分钟读图课](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/论文汇报)：从 PDF 第 5 页找出第 6 图，讲清楚半径与面积为什么不能混用。每页都能回到出处。可编辑表格和图表另见[组会演示](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/组会演示)。
- [改稿前核对引用](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/引用核对)和[统计量](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/统计核对)：支持 Word、编号引用、两稿比较和修订文本。把可直接核查的数值矛盾与上下文缺失分开列出。
- [拿两稿和答审记录一起检查](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0/examples/改稿复查)：定位同编号却换了文献的地方、同一段中的数值疑点和答复提到但稿件里找不到的改动。
- 已有 PPTX 能按实际页序提取备注，导入演讲者记录的试讲秒数。参见[命令速查](https://github.com/yimuEwood/zju-research-skills/blob/v1.3.0/docs/commands-v1.3.md)。
- 多库检索保留分页中断状态；可复用的 PMC 开放正文、来源清单和原文定位可以交给阅读与写作技能。现在 `find` 会同时给出适合的技能与能直接运行的命令。

## 离线试用

下载源码，解压后在仓库根目录运行，推荐 Python 3.11 或 3.13 虚拟环境。

```powershell
python -m pip install -r requirements-runtime.txt
python -X utf8 tools/zju_skills.py demo --output-dir haze
python -X utf8 tools/zju_skills.py run check-study haze --reanalyze --output 核对单.md
```

打开 `haze/report.docx` 或 `haze/meeting.pptx`。示例为模拟数据。已有安装请用相同的客户端、安装范围和项目目录执行 `update`；新用户见[安装说明](https://github.com/yimuEwood/zju-research-skills/tree/v1.3.0#安装)。

## 测到什么程度

120 项基础检查、400 个确定性案例，覆盖全部 20 个核心技能。离线回归从 362 项增至 660 项，干净检出时有 1 项本地缓存检查可跳过。四套模拟报告回读了 218 处自动填入的字段。这些是软件可复现性的证据，不是发表质量或文献召回率。独立 L3/L4 评测未完成，科研能力仍为 Beta，正式总分留空。

[实测记录与复现方法](https://github.com/yimuEwood/zju-research-skills/blob/v1.3.0/docs/field-trials-v1.3.md) · [五轮修改](https://github.com/yimuEwood/zju-research-skills/blob/v1.3.0/docs/five-round-optimization-v1.3.md) · [参考项目与取舍](https://github.com/yimuEwood/zju-research-skills/blob/v1.3.0/docs/upstream-review-2026-12.md)
