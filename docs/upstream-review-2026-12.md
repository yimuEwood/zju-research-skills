# 这轮参考了哪些项目

2026 年 12 月 29 日记录了 16 个 GitHub 仓库的元数据，选出下列 9 个核对具体文件与许可。星数是当日的项目快照，不是近期新增星数，也不是能力排名。链接指向当时查看的文件版本，完整路径、许可文件和受影响的技能见 [来源清单](../provenance/sources.yaml)。历史提交和历史评测仍使用各自的版本。

| 项目和固定提交 | 当时的 stars | 许可 | 采用的做法 | 没有照搬的做法 |
|---|---:|---|---|---|
| [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/cf1d86a151032053f89089b79f24642240b754cb) `cf1d86a1` | 62,128 | MIT | 从标识符选数据库，保留核验字段；区分组内区间和组间差，写出竞争解释。 | 不由一次诊断检验自动挑模型，不凭名称相似认定样品。 |
| [Yuan1z0825/nature-skills](https://github.com/Yuan1z0825/nature-skills/tree/6e09c67fd12bb7e9daa1b30acaa1ce8c4f57c3fc) `6e09c67f` | 58,633 | Apache-2.0 | 来源和图号逐条对应、样本层级、先选证据再排幻灯片、稿件与回复联查。 | 不要求套用固定论文结构；不把图数、篇幅或模板匹配当质量。 |
| [wanshuiyin/Auto-claude-code-research-in-sleep](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/tree/8233d9718d90f6a6a72c8e73a8776973c4fed56a) `8233d971` | 21,457 | MIT | 区分实验输入、结果、论断和报告，按真实依赖传播变化；讲稿独立估时。 | 不假设后台自动运行和外部账户，试讲估时不等于实际时长。 |
| [Adkid-Zephyr/anti-defensive-writing-Skill](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill/tree/e65bd9d8bf8ed8b9af809e5aff8237d76370876d) `e65bd9d8` | 8,610 | MIT | 先说可证明的事实；如实说明代价、先决条件和未知项。 | 不以减少特定词汇的比例衡量文章好坏。 |
| [WUBING2023/PaperSpine](https://github.com/WUBING2023/PaperSpine/tree/fc38fab29c0f744c601fa41a07bd665c8ca8b4be) `fc38fab2` | 6,739 | MIT | 把补充材料与正文分开登记，修图后追踪受影响的判断。 | 不以图像外观替代原始数值，也不让整篇文稿无差别作废。 |
| [Galaxy-Dawn/claude-scholar](https://github.com/Galaxy-Dawn/claude-scholar/tree/74244bc3279ed5448d815dc1e4202499932b0419) `74244bc3` | 6,262 | MIT | 一条长评可拆成多个可检查的请求，仍保留审稿人原句和稿件位置。 | 不把拟做的实验写成已完成，不合并不同审稿人各自的要求。 |
| [Kiterlin/anti-defensive-writing](https://github.com/Kiterlin/anti-defensive-writing/tree/f516147d017a3fe43ae99192cb89d8261b0c8679) `f516147d` | 2,838 | MIT | 优先写有证据的判断，把限制放到真正受它影响的句子里。 | 润色不等于删除不确定性，更不能改变 P 值或负面结果。 |
| [Gabberflast/academic-pptx-skill](https://github.com/Gabberflast/academic-pptx-skill/tree/9f2b703ffe8d1449851617665ab1ffb3516d54ac) `9f2b703f` | 1,967 | MIT | 一页集中回答一个问题；看数字用表，看分布用图，材料出处跟页走。 | 不固定页数，不把单张截图宣称为可编辑数据图。 |
| [WenyuChiou/academic-writing-skills](https://github.com/WenyuChiou/academic-writing-skills/tree/d3f0c66c780d24adb70b1aa1ebb660919fa89645) `d3f0c66c` | 875 | MIT | 根据读者需要区分改语言、改论证和指出证据缺口。 | 不默认重写全文；改动的科学含义要单独说明。 |

## 怎样判断借来的思路有没有用

没有把外部仓库复制进插件，也没有把外部得分移植过来。每一项都对照本项目里的一个具体失败情形。表格中的测试检查可复现行为，不能证明生成文字优于其他项目。

- [K-Dense-AI/scientific-agent-skills 选读](https://github.com/K-Dense-AI/scientific-agent-skills/blob/cf1d86a151032053f89089b79f24642240b754cb/skills/paper-lookup/SKILL.md) → [test_measurement_replay.py](../tests/test_measurement_replay.py)、[test_forest_sensitivity.py](../tests/test_forest_sensitivity.py)
- [Yuan1z0825/nature-skills 选读](https://github.com/Yuan1z0825/nature-skills/blob/6e09c67fd12bb7e9daa1b30acaa1ce8c4f57c3fc/skills/nature-paper-card/references/evidence-and-provenance.md) → [test_observation_pipeline.py](../tests/test_observation_pipeline.py)、[test_native_presentations.py](../tests/test_native_presentations.py)
- [wanshuiyin/Auto-claude-code-research-in-sleep 选读](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/8233d9718d90f6a6a72c8e73a8776973c4fed56a/skills/research-wiki/SKILL.md) → [test_study_bundle.py](../tests/test_study_bundle.py)、[test_research_memory.py](../tests/test_research_memory.py)
- [Adkid-Zephyr/anti-defensive-writing-Skill 选读](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill/blob/e65bd9d8bf8ed8b9af809e5aff8237d76370876d/skills/anti-defensive-writing/SKILL.md) → [test_revision_workflow.py](../tests/test_revision_workflow.py)
- [WUBING2023/PaperSpine 选读](https://github.com/WUBING2023/PaperSpine/blob/fc38fab29c0f744c601fa41a07bd665c8ca8b4be/src/scripts/supplement_evidence_index.py) → [test_study_bundle.py](../tests/test_study_bundle.py)
- [Galaxy-Dawn/claude-scholar 选读](https://github.com/Galaxy-Dawn/claude-scholar/blob/74244bc3279ed5448d815dc1e4202499932b0419/skills/review-response/SKILL.md) → [test_revision_workflow.py](../tests/test_revision_workflow.py)
- [Kiterlin/anti-defensive-writing 选读](https://github.com/Kiterlin/anti-defensive-writing/blob/f516147d017a3fe43ae99192cb89d8261b0c8679/SKILL.md) → [test_revision_workflow.py](../tests/test_revision_workflow.py)
- [Gabberflast/academic-pptx-skill 选读](https://github.com/Gabberflast/academic-pptx-skill/blob/9f2b703ffe8d1449851617665ab1ffb3516d54ac/SKILL.md) → [test_native_presentations.py](../tests/test_native_presentations.py)、[test_paper2ppt_figures.py](../tests/test_paper2ppt_figures.py)
- [WenyuChiou/academic-writing-skills 选读](https://github.com/WenyuChiou/academic-writing-skills/blob/d3f0c66c780d24adb70b1aa1ebb660919fa89645/skills/academic-writing-skills-zh-cn/SKILL.md) → [test_revision_workflow.py](../tests/test_revision_workflow.py)

## 两个需要独立核对的细节

- [SciPy 的 Wilcoxon 文档](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.wilcoxon.html) 提醒，差值在相减时的舍入误差会影响秩次。这里在读取十进制技术重复、构造配对差值时避免提前做二进制减法，不对所有样品一刀切地取两位小数。[Shapiro 文档](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.shapiro.html) 也提醒大样本的 P 值存在精度限制。执行器保留全样本的统计量并标出限制。
- [PubChem PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) 的名称、属性与标识符接口按官方定义使用。[乙醇回放](../examples/pubchem/ethanol.json) 是公开查询的记录，不等于对实验室样品做了鉴定。

其余 7 个仓库只作为检索候选，不把它们的内容纳入发布包：[ningzimu/codex-ppt-skill](https://github.com/ningzimu/codex-ppt-skill/tree/781c3cc1a29fe91bda3392b684d104a13342dace)、[op7418/guizang-ppt-skill](https://github.com/op7418/guizang-ppt-skill/tree/93d21bf4a73a851907a6eb00acbf30618236667a)、[bahayonghang/academic-writing-skills](https://github.com/bahayonghang/academic-writing-skills/tree/b387eeac88ccf2edb5ddd349f9db2aa029f6ca96)、[google-deepmind/science-skills](https://github.com/google-deepmind/science-skills/tree/370f8f33e5bb27dffe8289ea9bdec436686613ce)、[K-Dense-AI/claude-scientific-writer](https://github.com/K-Dense-AI/claude-scientific-writer/tree/9820740d252800ecf0b8fc066ffb5bf9659f4a51)、[zarazhangrui/frontend-slides](https://github.com/zarazhangrui/frontend-slides/tree/9906a34d640d2111f724544cbc50f7f130569ae1)、[LearnPrompt/humanize-ppt](https://github.com/LearnPrompt/humanize-ppt/tree/ff96752c04ce4902d9a714da9fb72db6c1fb4f4b)。

## 数据库接口复核（2026-12-30）

用 [NumPy 论文](https://doi.org/10.1038/s41586-020-2649-2) 的 DOI 发起小规模联机检查。Crossref、PubMed 和 Europe PMC 都返回精确匹配。OpenAlex 这次返回 429，只有模拟响应和历史快照用例可供对照，不能写成四库实时成功。复核时分别参照 [OpenAlex 认证](https://help.openalex.org/api/authentication/)、[分页说明](https://help.openalex.org/api/paging/) 和 [Europe PMC API 说明，第 17 页](https://dev.europepmc.org/docs/EBI_Europe_PMC_Web_Service_Reference.pdf#page=17)。另用 `TITLE:graphene` 请求 Europe PMC 两页，每页 2 条，收到 4 个不同记录；这只检验翻页，不测召回率。

用 [PubChem 的乙醇记录](https://pubchem.ncbi.nlm.nih.gov/compound/702) 核对名称检索、CID 与属性重放。新的联机响应不纳入冻结评测，仓库离线测试不要求账号或 API 密钥。

单篇全文用 [Rougier 等人的公开论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC4161295/) 试跑。Europe PMC 题录可达，该次全文接口超时。按 [PMC OAI-PMH 文档](https://pmc.ncbi.nlm.nih.gov/tools/oai/) 指定 `pmc-oai`，从 DOI 解析到 PMC4161295，实际取回正文并离线重放。解析得到 11 节、25 个正文段落、8 幅图的图注、5 个图片形式的公式和 10 条文末文献。这里只测这篇的取文和定位，不推断其他文献可访问。

## 报告中的统计量和 P 值

参考 [statcheck 对可识别报告格式的说明](https://statcheck.io/)选择相邻检验的核对任务，未引入它的源码、数据或评分。数值复算调用 SciPy 的 [t](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.t.html)、[F](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.f.html)、[χ²](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.chi2.html) 和 [标准正态](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.norm.html)尾概率，相关检验限常规 [Pearson](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.pearsonr.html) 情形。显示精度、未决条件和双语复核单由本项目实现。解释时参照 [ASA 的 P 值声明](https://www.amstat.org/Asa/Files/pdfs/p-valuestatement.pdf)，不把越过阈值当作效应大小或重要性。
