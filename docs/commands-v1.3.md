# 47 个命令怎么选

第一次用，建议直接看一套完整示例：[测量表](../examples/测量表/) · [组会试讲](../examples/组会演示/) · [改稿与答审](../examples/改稿复查/) · [单篇论文读图课](../examples/论文汇报/)。

下面的文件名是参数示例，换成自己的文件。运行前回到仓库根目录，按 [README](../README.md#安装) 配好依赖。命令前缀都是 `python -X utf8 tools/zju_skills.py run`，例如：

```powershell
python -X utf8 tools/zju_skills.py find "投稿前复查改稿"
python -X utf8 tools/zju_skills.py run revise --help
python -X utf8 tools/zju_skills.py run revise --input 新稿.docx --before 原稿.docx --output-dir revision
```

命令只完成其中能按固定规则执行的部分。点击左侧任务名看技能说明。涉及检索和获取的命令标了“联网”；除 PubChem 外，下表中带 `--live` 的示例还要在本次终端设置 `ZJU_RESEARCH_LIVE_API=1`。输入有多种格式时，以各条命令的 `--help` 为准。

## 手上有原始数据或报告

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [原始读数到组会报告](../skills/zju-research-director/SKILL.md) | `study --data samples.xlsx --spec study-spec.json --output-dir study-report` |
| [核对成品数字](../skills/zju-research-director/SKILL.md) | `check-study haze-demo --reanalyze --output check.md` |
| [查看表格字段、范围与缺失值](../skills/zju-statistics-audit/SKILL.md) | `profile --data data.csv --output profile.json` |
| [实验日志](../skills/zju-experiment-log/SKILL.md) | `log --input intake.json --output log.md --handoff-output design.json` |
| [汇总重复](../skills/zju-statistics-audit/SKILL.md) | `units --data readings.csv --handoff design.json --output units.json` |
| [执行统计](../skills/zju-statistics-audit/SKILL.md) | `stats --data data.csv --contract contract.json --output-dir results` |
| [绘制结果图](../skills/zju-scientific-figure/SKILL.md) | `plot --data data.csv --registry results/result-registry.json --spec figure.json --output-dir plots` |
| [定位统计报告里值得复核的表述](../skills/zju-statistics-audit/SKILL.md) | `scan --input results.md --output review.md` |

## 写稿、核引用、回审稿人

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [投稿前综合复查](../skills/zju-scientific-writing/SKILL.md) | `revise --input new.md --before old.md --library library.bib --output-dir revision` |
| [比较改稿](../skills/zju-scientific-writing/SKILL.md) | `diff --before old.md --after new.md --output changes.json` |
| [检查措辞](../skills/zju-scientific-writing/SKILL.md) | `style --input draft.md --output style.json` |
| [生成文档](../skills/zju-scientific-writing/SKILL.md) | `word --source paper.json --output paper.docx` |
| [核对正文与文末引用](../skills/zju-reference-audit/SKILL.md) | `citations draft.docx --library refs.bib --output check.md` |
| [核验 DOI 或 PMID 的书目记录](../skills/zju-reference-audit/SKILL.md)（联网） | `resolve --doi 10.1038/s41586-020-2649-2 --providers crossref,pubmed --live --output verified.json` |
| [核对引文](../skills/zju-reference-audit/SKILL.md) | `support claims.json --packet packet.json --output support.json` |
| [整理评审](../skills/zju-reviewer/SKILL.md) | `review --reviews reviews.json --output queue.json` |
| [核对答审](../skills/zju-review-response/SKILL.md) | `response --tracker tracker.json --before old.md --after new.md --output checks.json` |

## 做一场能讲完的报告

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [从论文到组会汇报](../skills/zju-research-director/SKILL.md) | `paper --pdf paper.pdf --query "Results" --output-dir paper-prep` |
| [制作汇报](../skills/zju-paper2ppt/SKILL.md) | `ppt --plan deck.json --output talk.pptx` |
| [讲稿排练](../skills/zju-paper2ppt/SKILL.md) | `rehearse --pptx talk.pptx --minutes 8 --discussion 45 --output rehearsal.md` |
| [检查幻灯片](../skills/zju-paper2ppt/SKILL.md) | `slide-qa talk.pptx --output qa.json` |
| [预览论文原图](../skills/zju-paper2ppt/SKILL.md) | `locate --pdf paper.pdf --pages 2,4-6 --output-dir preview` |
| [提取已选论文图](../skills/zju-paper2ppt/SKILL.md) | `crop --pdf paper.pdf --selections selected.json --output-dir assets` |

## 查文献、找全文、跟踪更新

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [检索文献](../skills/zju-literature-search/SKILL.md)（联网） | `search --query 'optical films' --providers crossref --live --output works.json` |
| [合并文献库](../skills/zju-literature-search/SKILL.md) | `library --input a.ris --input b.bib --output library.json --ris-output library.ris` |
| [比较检索式](../skills/zju-literature-search/SKILL.md) | `compare-search runs.json --output coverage.json` |
| [追踪一篇论文的上游和后续引用](../skills/zju-literature-search/SKILL.md)（联网） | `graph --seed 10.1038/s41586-020-2649-2 --direction both --live --output graph.json` |
| [根据题录整理全文入口](../skills/zju-fulltext-access/SKILL.md) | `access --input metadata.json --output routes.json` |
| [获取单篇开放全文](../skills/zju-fulltext-access/SKILL.md)（联网） | `open-text --pmcid PMC4161295 --provider pmc-oai --live --output-dir open-paper` |
| [整理全文](../skills/zju-fulltext-access/SKILL.md) | `source-pack --input inventory.json --output pack.json` |
| [解析论文](../skills/zju-paper-reader/SKILL.md) | `pdf --input paper.pdf --output source.json` |
| [从全文包提取章节、图表和公式](../skills/zju-paper-reader/SKILL.md) | `jats --input open-paper --output source.json` |
| [定位原文](../skills/zju-paper-reader/SKILL.md) | `read --bundle source.json --plan passages.json --output packet.json` |
| [把新题录同已有文献比对](../skills/zju-literature-monitor/SKILL.md) | `update-monitor monitor-input.json --output updates.json` |
| [追踪更新](../skills/zju-literature-monitor/SKILL.md) | `digest update.json --profile profile.json --output digest.json` |

## 判断哪些证据能放在一起

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [对比研究结论和不一致的条件](../skills/zju-evidence-synthesis/SKILL.md) | `conflicts evidence.json --output conflicts.json` |
| [合并效应](../skills/zju-evidence-synthesis/SKILL.md) | `pool effects.json --sensitivity --output pool.json` |
| [森林图](../skills/zju-scientific-figure/SKILL.md) | `forest --pool pool.json --output-dir figures` |
| [核对假设](../skills/zju-hypothesis-design/SKILL.md) | `decision --plan rules.json --observation observed.json --output interpretation.json` |
| [查化合物](../skills/zju-chemistry-databases/SKILL.md)（联网） | `pubchem --live --namespace name --term ethanol --output ethanol.json` |
| [核对物性测量条件能否比较](../skills/zju-chemistry-databases/SKILL.md) | `conditions records.json` |

## 继续课题、申报和交接

| 任务 | 接在 `run` 后面的命令和参数 |
|---|---|
| [恢复研究](../skills/zju-research-director/SKILL.md) | `brief --mission mission.json --output brief.json --markdown brief.md` |
| [试算延期](../skills/zju-proposal-writer/SKILL.md) | `schedule feasibility.json` |
| [把申请书内容排成 Word](../skills/zju-proposal-writer/SKILL.md) | `grant --proposal-manifest proposal.json --output proposal.docx` |
| [比对技术特征](../skills/zju-paper-to-patent/SKILL.md) | `disclosure --claims claims.json --sources sources.json --output comparison.json` |
| [打包数据](../skills/zju-data-availability/SKILL.md) | `archive --inventory inventory.json --output package.zip` |
| [追踪影响](../skills/zju-research-integrity/SKILL.md) | `impact --previous old.json --current new.json --output review.json` |

清单来自[命令目录](../skills/zju-research-director/references/local-actions.json)。示例参数由[自动测试](../tests/test_command_examples.py)对照各自的解析器检查，不代表所有示例都完成了联网或真实数据验证。
