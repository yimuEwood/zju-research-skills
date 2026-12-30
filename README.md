# ZJU Research OS

[![offline capability checks](https://github.com/yimuEwood/zju-research-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/yimuEwood/zju-research-skills/actions/workflows/ci.yml)
[![GitHub release](https://img.shields.io/github/v/release/yimuEwood/zju-research-skills)](https://github.com/yimuEwood/zju-research-skills/releases)

这套工具是为实验室里几件经常连着发生的事写的：读完论文要开组会，做完实验要交报告，改完稿还得把正文、图表和答审信里的数字再对一遍。

比如手上有张 Excel 表，24 行读数，来自 6 片玻璃。每片测两轮，每轮读两次。这里能用来做配对检验的是 **6 对**，不是 24 个独立样本。下面这张幻灯片就是用[这张模拟表](examples/测量表/模拟测量.xlsx)生成的。平均差是 +0.67 个百分点，但有两片的读数下降了，95% 置信区间也包含零。

![Excel 配对示例：6 片玻璃，4 片上升、2 片下降](docs/assets/v13-paired.png)

**ZJU Research OS v1.3.1** 包含 19 个专业技能和 1 个负责衔接任务的 Research Director。可以在 Codex、Claude Code 或 OpenCode 里用，也可以单独运行仓库里的 Python 脚本。项目由社区维护，与浙江大学官方无关。

[安装](#安装) · [用自己的数据](skills/zju-research-director/references/import-measurements.md) · [论文读图课](examples/论文汇报/) · [五轮改动](docs/five-round-optimization-v1.3.md) · [测试记录](docs/field-trials-v1.3.md)

## 先跑一个例子

在仓库根目录打开终端。建议用 Python 3.11 或 3.13 的虚拟环境。第一次运行先装依赖；下面的示例不需要 API Key，也不用在本机安装 Office。

```powershell
python -m pip install -r requirements-runtime.txt
python -X utf8 tools/zju_skills.py run study --data examples/测量表/模拟测量.xlsx --spec examples/测量表/透过率.json --output-dir glass
python -X utf8 tools/zju_skills.py run check-study glass --reanalyze --source examples/测量表/模拟测量.xlsx --output 成品核对.md
```

打开 `glass/meeting.pptx` 看三页组会，`glass/report.docx` 看一页报告。想知道某个点怎么来的，看 `成品核对.md`。它会从原始读数重跑分析，再按样品列出原表的行号。[分步操作](examples/测量表/)里还有一份厚度数据，可以试试独立两组比较。第三页的[均值差区间图](docs/assets/v13-interval.png)可直接在 PowerPoint 里编辑。若端点挤在一起，会自动换成[数值表](docs/assets/v13-narrow.png)。改稿后可以再跑最后一行，给核对单换个新名字。若表格里的数字变了，程序会标明第几页、第几行、第几列。

想先看独立样本的例子？运行 `python -X utf8 tools/zju_skills.py demo --output-dir haze`。两个示例用的都是模拟数据，重跑时请换一个新目录。

## v1.3 这次改了什么

**按编号回到论文原页。** 搜“图 2”“Table A.1”或“算法 1”，先看对应的图题、表题或算法，再读引用它的正文。做组会时，多行子图会一起圈选。看一篇双栏论文的[定位结果与复现方法](docs/field-trials-v1.3.md#按编号读多栏论文)。

**拿论文开组会。** 给一篇 PDF，先看分栏正文、图注和截图范围，再选这次要讲的图。下面这页来自一篇讲科学绘图的文章。同一组数据，按面积和按半径画圆，给人的印象差得很远。幻灯片里保留原图、图号和出处，备注里有讲解和引文。想换成自己的论文，见[选图与讲稿示例](examples/论文汇报/)。

![论文第 6 图的中文讲解：按面积和按半径编码，圆的视觉差异不同](docs/assets/v13-figure6.png)

原图：Rougier、Droettboom 和 Bourne，[*Ten Simple Rules for Better Figures*，图 6](https://doi.org/10.1371/journal.pcbi.1003833.g006)，[CC0](https://creativecommons.org/publicdomain/zero/1.0/)。这里展示的是 PowerPoint 实际导出的页面。论文截图仍是图片；[另一个示例](examples/组会演示/)展示了可以直接编辑的原生表格、柱形图和折线图。

**改论文时，找出改了意思的地方。** 润色会把有依据的判断放在前面，删掉重复辩解，保留真正影响结论的条件。可以比较两版 Word，或查看一份带修订的文稿，核对改动有没有换掉组别、方向、数字、误差类型和引用。审稿人的一条长评可以拆开处理，答复还能对回原文。

**回复里写了“已修改”，稿子里能找到吗？** 用[这两份短稿和答审记录](examples/改稿复查/)试试。一个 P 值从 .151 改成了 .015，还有一句话连引用编号都没变，文末却换了篇论文。`run revise` 把这些问题放在同一张清单里，点开就能对照改稿和回复。

只想查其中一项也可以。 [引用核对](examples/引用核对/)里有个正文编号在文末找不到，另有两条文献共用一个 DOI；[统计核对](examples/统计核对/)里有一个均值差落在了自己的置信区间外。脚本会给出位置和回查线索，不会替你猜应该改成哪个数字。

**已经在 PowerPoint 里改完了？** [直接从成品排练](examples/组会演示/)，按实际页序提取讲稿，跳过隐藏页。试讲时记下每页秒数，就能看出哪里该压缩、还剩多久讨论。

**查文献时，保留没查完的部分。** Crossref、OpenAlex、Europe PMC、PubMed 的结果可以按稳定标识符合并，也能一起整理 RIS 和 BibTeX。多页查询中断时会标出进度。搜到题录后，可以继续找开放全文、读 JATS，或从正文回查某条引文。

不确定用哪个技能时，可以直接搜中文。`find` 会分别给出适合的技能和能运行的命令，不会开始下载或分析。

```powershell
python -X utf8 tools/zju_skills.py find "校外怎么访问 Web of Science"
python -X utf8 tools/zju_skills.py find "核对 Word 引用编号"
python -X utf8 tools/zju_skills.py run paper --help
```

目前有 [47 个命令入口，按任务整理](docs/commands-v1.3.md)。测量表自动报告只适用于一个连续指标的两组独立比较或两条件配对。复杂随访、分层抽样和多重结局需要另定分析方案。

## 能做什么

| 环节 | 主要 Skills | 典型产物 |
|---|---|---|
| 找文献 | `zju-literature-search`、`zju-literature-monitor`、`zju-fulltext-access` | 检索策略对照表、去重文献集、全文来源包 |
| 核对与阅读 | `zju-reference-audit`、`zju-paper-reader` | 字段差异表、引用支撑检查、逐段读稿、图表和原文位置 |
| 综合与设计 | `zju-evidence-synthesis`、`zju-hypothesis-design` | 证据表、冲突矩阵、竞争假设、判别实验 |
| 实验与分析 | `zju-experiment-log`、`zju-statistics-audit` | 可追溯实验日志、样品层面的汇总表、统计报告 |
| 写作与交流 | `zju-scientific-writing`、`zju-scientific-figure`、`zju-paper2ppt` | 论文草稿、图件、DOCX、PPTX |
| 审稿与交付 | `zju-reviewer`、`zju-review-response`、`zju-data-availability` | 预审报告、逐点答审、数据发布清单 |
| 立项与转化 | `zju-proposal-writer`、`zju-paper-to-patent` | 研究计划、工作包、技术特征和文献对照表 |
| 专业与规范 | `zju-chemistry-databases`、`zju-research-integrity` | 条件对齐的数据表、科研规范审计 |

完整目录见 [`skills/`](skills/)。如果任务横跨多个环节，可以从 [`zju-research-director`](skills/zju-research-director/) 开始。

## 安装

下载 [GitHub Release](https://github.com/yimuEwood/zju-research-skills/releases) 源码并解压，或克隆仓库。在仓库根目录执行以下命令，把 `D:\课题` 换成实际项目目录。只装给这个项目，便于和其他科研技能一起试用。

```powershell
python -X utf8 tools/zju_skills.py install --agent codex --scope project --project-dir "D:\课题" --with-runtime
python -X utf8 tools/zju_skills.py doctor --agent codex --scope project --project-dir "D:\课题"
```

把 `codex` 换成 `claude` 或 `opencode` 可安装到其他客户端。打开目标目录，新开一个对话试用。`--with-runtime` 在当前 Python 环境安装锁定版本的依赖；已经装过可以省略。使用虚拟环境时，运行脚本也要选同一个解释器。

如果你直接把源码仓库当工作区，项目目录填 `.`。Codex 扫描技能时会遇到 Git 仓库边界，装在上级目录里的技能不一定会出现在仓库里。本仓库忽略安装器生成的本地副本；开发时请编辑 `skills/` 或 `packs/`，再执行 `update` 同步。

<details>
<summary>安装到用户目录、更新和卸载</summary>

以下两种写法选一种。`all` 会安装到三个客户端的用户目录，只用其中一个就换成它的名字。

```powershell
.\install.ps1 -Agent all -WithRuntime
.\update.ps1 -Agent all -Pull -WithRuntime
```

```bash
sh install.sh --agent all --with-runtime
sh update.sh --agent all --pull --with-runtime
```

`--pull` 只在干净的 Git 仓库里快进更新。下载 ZIP 的用户请先解压新版本，再从新目录运行更新命令，省去 `--pull`。项目级更新请保留原来的 `--scope project --project-dir "D:\课题"`。可用 `python tools/zju_skills.py doctor --agent all` 检查用户级安装；卸载用 `uninstall`，指定与安装时相同的客户端和范围。安装器只管理登记过的目录，替换或卸载时先备份。

</details>

## 可以直接这样问

只做一件事，指名对应技能或要求 Fast Mode 就够了。

> 用 zju-scientific-writing 改这段讨论。先给修改稿，再指出哪句话缺证据。不要把相关性改成因果关系。

> 用 zju-research-director 的 Fast Mode 合并这份 RIS 和 BibTeX，列出不能确定是否重复的条目。

任务要做几天，可以用 Director 保存进度。下次继续时，先读上一次的材料。

> 用 zju-research-director 继续钙钛矿器件湿热稳定性项目。上次做过什么，哪些条件变了？先核对出现矛盾的两篇文章，再决定下一个实验。

## 可选领域包

三个领域包按需安装。下面示例在同一个项目里装入全部三个；只需要其中一项时，保留相应的包名即可。

```powershell
python -X utf8 tools/zju_skills.py install --agent codex --scope project --project-dir "D:\课题" --pack omics --pack materials --pack drug-discovery
```

- `omics`：检查原始计数与样本表，计算 library-size QC、确定性 PCA 和探索性两组筛选。复杂设计仍应使用 DESeq2、edgeR、limma 或单细胞工作流。
- `materials`：检查晶格、体积、组成、密度和周期距离；可以直接读静态 POSCAR。CIF 和扩展格式需另装 pymatgen。几何检查不代表材料稳定性。
- `drug-discovery`：整理有来源 ID 的靶点、化合物、活性、选择性、安全性和转化证据，并报告缺失信息与排名敏感性。结果只用于早期决策支持。

领域包位于 [`packs/`](packs/)，不会改变核心 20 项的默认行为。

## 浙大师生怎么找全文

校外看一篇文章，先去[浙大图书馆数据库导航](https://libdb.zju.edu.cn/)查目标库，再按[校外访问说明](https://libweb.zju.edu.cn/56334/list.htm)选择 WebVPN、CARSI 或适用的 RVPN。技能会提示 CNKI、Web of Science、Scopus、SciFinder、Reaxys 等检索入口，读不到时给出卷期核对和文献传递路径。具体能看哪些年份，取决于当日订阅和本人权限。

校内账号由本人登录，不交给脚本，也不用订阅资源批量下载。详见[访问说明](skills/zju-fulltext-access/references/zju-library-access.md)、[电子资源使用管理办法](https://libweb.zju.edu.cn/2016/1014/c55987a2245977/page.htm)和[科研规范](skills/zju-research-integrity/)。其他学校同样可以用检索、阅读、统计和写作部分。

## 测试情况

| 工程检查 | v1.2.0 | v1.3.1 |
|---|---:|---:|
| 核心技能 / 可选包 | 20 / 3 | 20 / 3 |
| 离线测试数 | 362 | 672 |
| 检查的 Python 执行脚本（含领域包） | 73 | 100 |
| L1 基础检查 | 120/120 | 120/120 |
| L1 纳入文件摘要的输入数 | 189 | 260 |
| L2 确定性案例 | 400/400 | 400/400 |

四套模拟报告共回读了 **218 处**自动填入的字段，另从 Word 正文复算了 4 组检验统计量与 P 值。脚本能检查数字和位置，不能替作者判断结论。测试题、运行命令、两篇公开 PDF 的实测记录和失败样例见[复测笔记](docs/field-trials-v1.3.md)。

本地完整回归包括 1 项依赖上游缓存的检查，干净检出时这项会跳过，其余 671 项必须通过。GitHub Actions 覆盖 Ubuntu、Windows 和 Python 3.11、3.13。L2 每个技能各 20 例，其中含 5 个反例。详见 [L2 报告](docs/evaluation/l2-deterministic-report-v3.md)和[发布记录](provenance/distribution-release-v1.json)。这些检查的范围有交集，不相加，也不换算成科研准确率。

应用包按正式版发布。独立科研能力测评仍是 Beta，**当前没有官方总分**。

<details>
<summary>首批 7 个技能的早期内部对照数据（非本版跑分）</summary>

2026-08-11，我们曾用 70 道内部测试题比较三种设置：不使用 Skill、使用固定版本的 Nature 上游，以及使用 ZJU 版本，共得到 210 份回答。评分时隐藏了设置名称，由同一评分模型独立评两次，分歧时再评一次。它不是第三方或独立人类测评。

| 评测臂 | 平均内部质量分 | 中位耗时 | 中位 Token | 关键失败 |
|---|---:|---:|---:|---:|
| 无 Skill | 56.759 | 31.377 秒 | 34,091 | 3/70 |
| 固定 Nature 上游 | 61.714 | 61.924 秒 | 96,989 | 4/70 |
| ZJU 版本 | **85.205** | **57.224 秒** | **72,893.5** | **0/70** |

这组数据只能用来判断早期开发方向：ZJU 版本比固定 Nature 上游高 23.491 分，中位耗时低 7.59%，Token 中位数低 24.84%。其中 7 道题参加过前期 pilot，三种设置的位置和工具条件也没有完全锁定，而且完整逐条记录尚未公开。因此它不能外推到全部 20 项，也不能当成准确率或正式 benchmark。

首批 7 项的分项结果：

| Skill | 相对“无 Skill / 上游中较高者”的内部分差 | 当时的通过方式 |
|---|---:|---|
| Literature Search | +26.063 | 质量 |
| Full-text Access | +22.187 | 质量 |
| Reference Audit | +30.124 | 质量；耗时下降 16.809%，Token 下降 41.991% |
| Paper Reader | +9.938 | 效率；耗时下降 26.958%，Token 下降 33.950% |
| Experiment Log | +24.437 | 质量 |
| Statistics Audit | +10.687 | 质量 |
| Scientific Writing | +28.125 | 质量 |

12 个扩展 Skills 还跑过 120 道开发测试题，平均内部得分 84.385/100，预设检查项命中率 84.58%，严重失败为 0。由于没有同时比较“不使用 Skill”和开源基线，这组数据同样只用于开发回归。

</details>

### 尚待完成：外部盲测

计划中的 L3 是每个 Skill 12 道已知任务、三种设置共 720 份回答；L4 是每项 15 道由外部人员保管的未见任务，共 900 份回答。两层都要提前固定开源基线，平衡三种设置，并由两名独立评分者评分；L4 还要保留首次作答记录和外部管理员签名。

如果你愿意参与独立测试，可以先看 [`外部盲测手册`](docs/evaluation/external-blind-evaluation-v3.md)，再通过 [独立评测报名表](https://github.com/yimuEwood/zju-research-skills/issues/new?template=independent-evaluator.yml) 选择角色。协议和当前状态见 [`evals/portfolio-protocol-v3.md`](evals/portfolio-protocol-v3.md)、[`evals/skill-evaluation-matrix-v3.json`](evals/skill-evaluation-matrix-v3.json) 和 [`provenance/evaluation-status-v3.yaml`](provenance/evaluation-status-v3.yaml)。

## 参考了哪些开源项目

中文科研流程从 [Nature Skills](https://github.com/Yuan1z0825/nature-skills) 起步。统计和数据库部分参考 [K-Dense](https://github.com/K-Dense-AI/scientific-agent-skills)，写作参考 [Anti-Defensive Writing](https://github.com/Kiterlin/anti-defensive-writing)。[PaperSpine](https://github.com/WUBING2023/PaperSpine)、[Claude Scholar](https://github.com/Galaxy-Dawn/claude-scholar) 和 [ARIS](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) 帮助我们重新考虑证据、答审和研究记录如何衔接。

这个项目的侧重点，是把一份材料用到下一步时还能查回去：讲稿里的一句话能找到论文中的原页，表格里一个数能找到它对应的读数。已有很多成熟的专科软件适合做复杂分析，不能靠一条通用命令替代。除了上面的早期试验，我们没有和其他开源项目做过同题盲测。

[本轮参考项目与取舍](docs/upstream-review-2026-12.md) · [上轮记录](docs/upstream-review-2026-11.md) · [版本、许可证和采用范围](provenance/sources.yaml) · [第三方归属](NOTICE)

## 项目结构

```text
skills/       20 个核心 Skills
packs/        可选领域包
examples/     测量表、读图课、试讲、改稿、答审与引用样例
evals/        案例、协议、评分器与证据模板
tests/        离线测试和真实产物测试
provenance/   来源、版本和发布状态
tools/        安装、更新与诊断工具
```

项目代码和原创工作流按 [Apache-2.0](LICENSE) 发布，第三方归属见 [`NOTICE`](NOTICE)。非商业或 Share-Alike 来源只用于比较，没有把其受限内容并入当前发行包。

遇到问题，欢迎带上运行命令、预期结果和可复现的脱敏样例[提交 Issue](https://github.com/yimuEwood/zju-research-skills/issues)。
