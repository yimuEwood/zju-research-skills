# 把一组测量写成报告和组会幻灯片

适合两组独立样本或同一批样品的两种配对条件、有技术重复、一个预先明确的连续结局。用户只要图或只要统计时直接用专用技能。涉及重复随访、随机区组、分层抽样或多重结局时不要套本模板。

手头只有原表？按[测量表说明](import-measurements.md)指定列、实验单位和条件，可从 XLSX、CSV 或 TSV 生成下面六个文件，无需手改两套模拟案例。

## 先试一次

在本技能目录执行前两行试用独立组和配对示例。第三行复查成品，后两行用于创建可编辑模板、读入自己的材料。

```text
python scripts/run_study.py --output-dir demo
python scripts/run_study.py --example paired --output-dir glass-demo
python scripts/audit_study.py glass-demo
python scripts/run_study.py --init --output-dir inputs
python scripts/run_study.py --input-dir inputs --output-dir run-02
```

两个案例都使用人工构造的数据。

- **独立组**：薄膜雾度，6 小时、每组 5 片、每片 2 次测量。标准组平均 5.60%，试制组 4.30%，试制减标准为 −1.30 个百分点。
- **配对**：玻璃透过率，同一批 6 片玻璃处理前后各测 2 次。24 条读数对应 6 个片内差。处理后减处理前，平均差为 +0.85 个百分点，5 片升高、1 片降低。以 `--example paired --init` 为起点，避免错用独立组模板。

数字只用来演示文件间的核对流程，不代表材料性能。脚本依赖相邻的实验记录、统计、绘图、写作和 PPT 技能，以及 numpy、scipy、matplotlib 和 Pillow。当前目录只放了这一个技能时，应先补齐配套技能。

## 换成自己的课题

选择 [两组独立样片](../assets/haze/) 或 [同一批配对样片](../assets/paired/)，逐项替换其中六个文件。正式运行时每份输入都保留副本；不得把示例的冻结状态、叙述或结论沿用成真实实验信息。

| 文件 | 需要确认 |
|---|---|
| `raw.csv` | 一行一读数，第一列标明独立单位；同一样片标识不能指不同样品。百分数用 0–100，不带 % 符号。 |
| `intake.json` | 样片、条件、读数、时间、单位列；`expected_constants` 可固定时点和量纲。`technical_readings.groups` 的顺序是参照组、比较组。 |
| `analysis-contract.json` | 标清方案依据与阶段、结局、方法、缺失策略、组别方向、单位和技术重复。运行时会记录方案文件摘要；这不是预注册。 |
| `figure-spec.json` | 列绑定和比较方向须与分析相同；保留 PNG 供 Word、PPT 插图，SVG 供编辑。 |
| `report.json` | 结论只按证据写。数字用 `{{result:R6:estimate\|+.2f}}` 等字段生成（JSON 内竖线前不写反斜杠）。 |
| `deck.json` | 讲稿、标题、表格和图注引用同一批结果；图的路径、ID、清单要和绘图输出一致。 |

配对设计还要指定 `repeated_measures: true`、`design: paired`、`method: paired_ttest`、`condition_column`、`grouping_terms` 和 `plot_type: paired_comparison`。图中的连线才表示同一实验单位。配对示例遇到缺失阶段会停止，不擅自删掉不完整的样片。`paired_changes` 按比较组减参照组的正、零、负统计方向；绝对差接近零不等于通过等效性检验。更换指标时改掉所有写死的单位、限定词、组名和讲稿。

## 交付前检查

1. `study-manifest.json` 最后生成，列出各文件摘要。失败的目录保留中间证据，不能当成交付物。`analysis-run.json` 可核对引入了哪些行；`units.json` 可追溯每片来自哪几条记录。
2. 看 `report.docx` 和 `meeting.pptx`。报告和幻灯片须同时引用同一差值、区间和 P 值；插图及所用登记表摘要必须与绘图清单一致。`rehearsal.md` 只估算时长。
3. 任何数据修改均在新目录重建。脚本会更新绑定的字段，**不能替作者检查自由文字、对照方向的中文描述、图注结论或是否值得推广**。检查最终版布局、文字和来源，保留读数与报告的对应关系。

## 在 Office 中改过之后

保留整份目录，另存一份副本再手工改。运行 `python scripts/audit_study.py 目录名`，或在仓库根目录运行 `python tools/zju_skills.py run check-study 目录名`。

- `result-uses.json` 记录位置和显示格式，`display-check.json` 是刚生成时的核对结果。复查命令单独读取此刻的 Word、PPT 和排练单，按位置与统计登记表比对。它不改原文件。
- `display_issues` 指出具体位置。`meeting.pptx#slide[2].table.r2c3` 指第 2 页表格第 2 行第 3 列，行号包含表头。Word 段落序号也从 1 开始，标题和行内图片各占一段。
- `changed_files` 单列发生变化的文件。保存时 Office 可能只改了排版或文档属性；文字增删也可能使定位偏移。先比较上下文，再决定是否重新生成。检查结果只能覆盖模板绑定的字段，不能认证自由文字和编辑后的图形。

需要一份中文核对单时，加 `--output 复核.md`，也可用 `--output 复核.json` 留给后续脚本。请选择新文件名。例：在仓库根目录运行 `python tools/zju_skills.py run check-study glass-demo --output 复核.md`。返回码 0 表示登记字段和受检文件一致，1 表示有改动或差异，2 表示检查未完成。

新生成的 `result-uses.json` 包含原位置的文字。Word 中插入一整段后，程序会按**唯一且完全相同**的段落找回原来的值；在段内增删文字时则比较前后位置。`moved_positions` 单列移动过的字段，不会因为同一个数也出现在其他句子里就消掉差异。段落重复、改写很大、幻灯片换了页序或使用旧版记录时，请人工对照原稿。

第三页是均值差的原生区间图，和第一页的原始样本图回答不同问题。图中有竖直零线，横线与菱形分别显示置信区间与均值差。若区间太窄则换成数值表，原因见 `meeting.manifest.json`。反查会同时读取图表缓存和内嵌工作簿；只改了后者时，`workbook_cell` 给出工作表坐标。Office 另存后的链接按文件中的关系重新解析。即使值未变，也要检查改动过的坐标轴、单位和颜色。

## 不覆盖原文件，检查一份改稿

```text
python scripts/audit_study.py glass-demo --document 修改稿.docx --reanalyze --output 复算核对.md
```

`--document` 指向从本报告另存的副本。默认仍看报告目录里的 Word。改稿与生成件字节不同会列入变更，即使显示值都对。`--reanalyze` 先从 `raw.csv` 重建实验单位和每条读数的来源，再按原来的两组比较方法重跑。同一执行器重算不是独立统计验证；它能区分登记结果变化和排版或转录时引入的差异。

用外部表生成的报告可附 `--source 原表.xlsx`。不复算时只核验整份文件的摘要。复算时另按原来的工作表、列、换算比例重新导入，比较所选读数与行号。文件另存即使改变了字节，也可能读出同样的数据。若读数确实变了，用新目录重做分析。原结果不会自动套用到新表。

`study.md` 或复算核对单最多展示 40 行。机器可读结果在 JSON 的 `reanalysis.reading_map.rows`：`source_rows` 为原表行号，`reading_records` 是随报告保存的读数记录号（从 1 起，不含表头）。图或表换页、结果页隐藏时，先恢复材料对应关系，再判断数值是否抄错。
