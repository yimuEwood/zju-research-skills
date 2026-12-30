---
name: zju-paper2ppt
description: 把论文、实验数据或已有讲稿做成适合组会、答辩和会议的中文或双语 PPT，支持可编辑表格、柱图、折线图、均值差区间图及逐页讲稿。Use for research presentations, slide plans, rehearsal timing and targeted revisions of existing talks. Do not rebuild a deck for a single text edit.
---

# 从实验结果到一场讲得清楚的报告

先看交付物。只要某页标题、两分钟讲稿或大纲，就直接给那一项。改旧稿时先看原文件，沿用页面顺序、模板和术语，检查改动牵涉的交叉引用。要 PPTX 就实际生成、打开并核对文件，不把大纲当成幻灯片。

## Workflow

1. 用已有信息确定听众、场合、时间、语种和材料范围。默认中文、16:9，优先采用用户模板。三分钟的同学组会可以只讲一个比较。答辩要留出问题背景和关键对照。仅当缺失信息改变讲法才追问。
2. 从听众听完要能回答的问题排页。方法、材料、综述等选线看 [报告结构](references/deck-spec.md)。结果页把最有用的发现写进标题，图或表让人能自己核对。首段讲清对象和对照，收尾留一个能讨论的问题。别把论文目录逐节搬上来。
3. 列出页码、图号、原始数据或用户材料的出处。只有摘要时标清范围，需要全文时转 `$zju-fulltext-access`；没有来源的完整报告只出逐页蓝图，缺口写 `SOURCE_REQUIRED`。不要把假设、作者解释或讲者推断改成实测结论。
4. 只有一篇 PDF、需要完整新汇报且无指定模板时，优先按 $zju-research-director/references/paper-talk.md 连接阅读、选图和生成。分步处理 PDF 时先用 `scripts/locate_figures.py` 看图注和候选框；按 [选图与裁切](references/figure-workflow.md) 确认后用 `scripts/extract_figure_assets.py` 提取，保留坐标、图例、比例尺和面板对应关系。用户想改数字时用 [原生表格与数据图](references/editable-evidence.md)，不要把表格转成图片。均值差有已核准的置信区间时用原生区间图，讲清比较方向、单位和零线。不同单位优先同表分行；不同时间间距不能用等距折线。
5. 每页写口语化讲稿：从哪儿看、看见什么、条件怎样影响判断、下一页为什么值得看。不要把备注写成“此处解释结果”这样的写作指令。术语首次出现时说明缩写。理论报告另做公式取舍表（equation-selection table），标出原式位置、变量单位、假设、推导作用与时间。
6. 先扣讨论时间，再分配每页秒数。报告前用 `python scripts/rehearse_talk.py --plan deck.json --output 排练.md` 定位超时页。若标题或讲稿含结果字段，排练和生成演示稿要使用同一份 `--registry`；默认中文每分钟 220 字、英文 130 词、每页停 2 秒，可按试讲调 `--cpm --wpm --pause`。已有 PPTX 请直接按[成品排练说明](references/rehearsal.md)读取放映顺序和备注。用户有逐页秒数时加 `--times`，不要把字数估算当成实测。
7. 无指定模板、资料齐全时按 [计划格式](references/deck-plan.schema.json) 生成。`python scripts/validate_deck_plan.py deck.json`，通过后 `python scripts/build_presentation.py --plan deck.json --output talk.pptx`。使用核准数值令牌另加 `--registry result-registry.json`。复杂公式、动画、原模板修改另用兼容的演示工具。
8. `python scripts/audit_presentation.py talk.pptx --output qa.json`。按 [逐页检查](references/slide-qa.md) 渲染、看图、修正、重看（fix-render-reinspect loop）。核对标题与原始读数、备注、图例、字形、裁切、对齐及投影可读性。要求可编辑时在副本里实际改值、保存并重开。

## Output Contract

Return the requested artifact. 完整报告交 PPTX 和需要的讲稿或源文件，注明资料覆盖范围和仍会影响使用的问题。页序、术语、时长、每页出处与检查记录留在计划或附件里，不默认把整套工作记录贴进聊天。分别说明已拟稿、已生成和已看过渲染的状态；文件打不开、缺原图或看不到预览时如实说清。
