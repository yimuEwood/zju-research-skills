# v1.3 复测笔记

2026-12-30。这里记录开发过程中实际做过的事，包括失败后修正的样例。**这些题已经见过。** 它们适合重跑、找回归，不用于估计陌生课题的效果，也不为全项目打分。

## 四份模拟报告：把原始行、样品和成品对起来

| 输入 | 原始读数 | 独立样品 | 比较方向 | 均值差与 95% 置信区间 | 双侧 P 值 | Word / PPT / 讲稿核对位置 |
|---|---:|---:|---|---|---:|---:|
| 薄膜雾度（独立） | 20 | 10 | 试制减标准 | −1.30 [−1.69, −0.91] 个百分点 | 0.0000714 | 14 / 26 / 10 |
| 玻璃透过率（配对） | 24 | 6 | 处理后减处理前 | +0.85 [+0.16, +1.54] 个百分点 | 0.0244 | 13 / 24 / 8 |
| Excel 透过率（配对） | 24 | 6 | 第二次减第一次 | +0.67 [−0.34, +1.68] 个百分点 | 0.151 | 14 / 29 / 14 |
| Excel 厚度（独立） | 8 | 8 | B 减 A | +0.148 [+0.004, +0.291] mm | 0.0454 | 13 / 28 / 13 |

同一片样品的重复读数先取平均。独立两组用 Welch 检验，配对资料比较片内差。两份透过率样例的原始数据不同，不能互换结论。表里先算未舍入的差，再排版。例如，Excel 示例的两个均值显示为 90.07% 和 90.73%，直接相减得到 0.66；未舍入的配对差均值为 0.666…，显示为 0.67 个百分点。

四套成品共有 **206** 处自动填入的字段（含重复出现的数值、单位、图表说明和讲稿），按各自格式从文件回读，全部与结果登记表一致。每份 Word 又用 `scan` 单独核对正文中的 t、自由度和 P 值，4 组都在显示精度允许的范围内。检查不覆盖自由文字的科学含义，也不会把“未提及多重比较”自动认定为“做错了多重比较”。

在仓库根目录安装 [运行依赖](../requirements-runtime.txt)，使用四个新目录：

```powershell
python -X utf8 tools/zju_skills.py demo --output-dir haze
python -X utf8 tools/zju_skills.py demo --example paired --output-dir glass
python -X utf8 tools/zju_skills.py run study --data examples/测量表/模拟测量.xlsx --spec examples/测量表/透过率.json --output-dir trans
python -X utf8 tools/zju_skills.py run study --data examples/测量表/模拟测量.xlsx --spec examples/测量表/厚度.json --output-dir thickness
python -X utf8 tools/zju_skills.py run check-study trans --source examples/测量表/模拟测量.xlsx --output 成品核对.md
python -X utf8 tools/zju_skills.py run scan --input trans/report.docx --output 统计核对.md
```

各目录的 `study-manifest.json` 有原始行数、分析单位数及绑定字段数；`result-uses.json` 留下对应位置。把整个目录复制一份，在副本里改一个表格数字，再运行 `check-study`。返回码 1 表示有改动或差异，并非命令崩溃。

### 改过的成品能不能查出来

- 桌面 PowerPoint 16.0 打开组会表格，修改副本，保存、重开后再次读取；另一次把配对例第 2 页第 2 行第 2 列从 88.58% 改为 91.6%，当时 41 个位置中只报这一格。随后增加自由度和检验统计量，现版该例为 45 处。
- 只看数字是否曾经出现，会漏掉表格改错但备注里仍写对的情况。现在逐处核对。Word 首段加字、插入整段，能找回唯一原文时另列位置变化。将 5.60% 改成 6.500% 后，应列出完整新值，不能只显示 500，也不能连带把后面一整段判错。
- 直接改了分析数据但没有更新成品时，字段可能仍全部对得上。程序另查文件摘要；给出 `--source` 时也核对外部输入表。图件有导出记录，图像像素的含义仍需人工查看。

## 读论文、写汇报

用两篇不同排版的公开 PDF 实测。第一遍发现分栏和通栏混读、向量插图漏检、把正文认作图题等问题，下表对比的是同一轮开发中的修正前后，起点**不是** v1.2.0 的独立跑分。

| 文献 | 发现的问题 | 修改后的观察 |
|---|---|---|
| Harris 等，[Array programming with NumPy](https://doi.org/10.1038/s41586-020-2649-2) | 首次未定位章节；有图注但找不到插图区域 | 定位 4 个章节和 3 个候选插图区域 |
| Rougier 等，[Ten Simple Rules for Better Figures](https://doi.org/10.1371/journal.pcbi.1003833) | 三栏混读，首次只识别出参考文献标题；9 个候选里有正文误报 | 正序读出 10 条规则，定位 8 幅图。逐页检查裁区，本例未再切入相邻正文 |

第二篇另外走了一次 [PMC 的开放全文入口](https://pmc.ncbi.nlm.nih.gov/articles/PMC4161295/)。正文、图题与图像公式分开，25 段正文没有再把 8 个图题重复算进去。遇到只有图片的公式，保留图像引用，不能当作已恢复可计算的公式。一次 Europe PMC 全文请求超时，改用 [PMC OAI-PMH](https://pmc.ncbi.nlm.nih.gov/tools/oai/) 的可复用记录；这不表示任意 PMC 文章都能获取全文。

[两分钟读图课](../examples/论文汇报/)使用第 6 图。三页 PPT、四条短引文和讲稿都对应同一份 PDF。用桌面 PowerPoint 打开并逐页看图；示例中 3 倍半径对应 9 倍面积，不能把绘图比例写成实验效果。该图来自 Rougier、Droettboom 和 Bourne（2014），[CC0](https://creativecommons.org/publicdomain/zero/1.0/)，README 展示本项目中文幻灯片的导出图。

## 题录、引文和稿件

- 用 NumPy 论文 DOI 查 Crossref、PubMed 和 Europe PMC，均找到同一篇。一次 OpenAlex 请求遇到 HTTP 429，记录为受限，不能当作零结果。另用 Europe PMC 的 `TITLE:graphene` 试了两页，每页两条，得到四条不同的记录。这些只是连通性与翻页检查。
- 对照 PMID 32939066、题名和卷期页码，保留不同信息对应的来源。真实 Word 测试稿通过段落样式继承编号，修正前没有识别两条题录，修正后识别 2/2。另用带修订的 Word 副本核对段落里的 5.60 → 6.50。
- 复现：[带错误的引文样例](../examples/引用核对/)与[含统计疑点的稿件](../examples/统计核对/)。匹配引用编号不等于论文支持某句话，仍须回到论文的具体图表或原文。
- 用 `python -X utf8 evals/check_reporting_triage.py` 重跑统计材料。20 条公开缺陷样例覆盖 28 个已标注问题，全部命中；32 条对照没有触发对应问题。另有 60 个按已知分布构造的数值对和 60 个刻意偏移的 P 值，前者均相容，后者均识别出不相容。只考查脚本声明支持的统计量和格式，不能推断真实投稿中的漏报率。

## 从一句话找到入口

先在提交 [3059de8](https://github.com/yimuEwood/zju-research-skills/commit/3059de8) 固定 70 条找命令的中文请求，再用同一评分器比较前后结果。另用早期 19 项单技能各 10 条请求，查看专业技能能否排在前面。早期版本没有单独推荐技能时，按顺序取命令所属的第一个不同技能。

| 目标 | 改前首选 / 前三 | 改后首选 / 前三 | 分母 |
|---|---:|---:|---:|
| 指定本地命令 | 34 / 43 | 70 / 70 | 70 |
| 按命令所属技能去重 | 17 / 24 | 75 / 87 | 190 |
| 展示给读者的专业技能建议 | 17 / 24 | 143 / 171 | 190 |

这是本地 `find` 的排序测试。开发时看过题，调整过别名。本表既不评测 Codex、Claude Code、OpenCode 的自动触发，也不比较模型写作质量。旧稿的 190 条中还有 47 条首选不对。例如，有的任务同时要检索、评审和写作，原题只指定了一个主技能。

```powershell
python -X utf8 evals/score_action_discovery.py
python -X utf8 evals/score_action_discovery.py --legacy
python -X utf8 evals/score_action_discovery.py --legacy --specialists
```

对比旧版本时，把 `git archive --format=zip --output=old-finder.zip 3059de8 skills` 导出的文件解压到一个新目录 `old-finder`，给上述三条命令分别加 `--root old-finder`。不要运行来自陌生仓库的脚本。

## 独立上下文试用，不是外部盲评

未参与相应实现的 Agent 试用了改稿、测量与汇报。第一组示例与指南数字重合，不能用作未见题。换数据后，试用中区分了 15 分钟的 −0.40 个百分点和 48 小时的 +0.4 dB，也没有把尚未做的实验写进答复。另一组 16 条读数仅对应 8 个独立样品，由此发现浮点平均值会破坏并列关系，图上均值点也会遮住观测值。随后补了十进制聚合、点位分开和差值单位的测试。

这些发现用来改代码。要评价科研能力是否优于其他技能，仍需按[独立测评方案](evaluation/external-blind-evaluation-v3.md)组织外部评阅、未见题和首次作答；项目目前没有这样的正式成绩。
