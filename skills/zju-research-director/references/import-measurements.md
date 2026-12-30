# 用一张测量表出报告

一行是一次读数。只用于两个独立组，或相同实验单位在两个条件下的配对测量。只分析一个连续指标。多层取样、时间序列、多指标、随机区组和需要调整协变量的设计另拟方案。

## 从用户提供的表开始

让用户说清实验单位、比较方向、技术重复和计量单位，再根据真实列名写 `study-spec.json`。不确定是否配对、是否独立、是否把重复当成样本时，先问会影响结论的那一项，不要凭列的顺序决定。下面是一个模拟示例。

```json
{
  "study_id": "PAIR-T",
  "outcome": "透过率",
  "condition": "550 nm",
  "method": "paired_ttest",
  "reference": "第一次",
  "comparison": "第二次",
  "unit": "%",
  "experimental_unit": "一片玻璃",
  "columns": {
    "id": "样片编号",
    "group": "测量阶段",
    "reading": "读数序号",
    "value": "透过率（%）"
  },
  "readings": 2,
  "value_scale": "fraction",
  "expected_constants": {
    "波长（nm）": 550
  },
  "plot_labels": {
    "reference": "First",
    "comparison": "Second",
    "y_axis": "Transmittance at 550 nm"
  },
  "sheet": "透过率",
  "data_kind": "simulated",
  "assignment": "simulated",
  "provenance": "教学用合成数据。"
}
```

1. 用 `python scripts/run_study.py --data samples.xlsx --spec study-spec.json --inspect --output-dir prepared` 核对有效样本数与配对。只检查和汇总，不拟合。输出中的 A 是参照组，B 是比较组，差值按 B − A 计算。只比较一个完整数据集，不自动删行。
2. 核对 `import.json`、`units.json`、分析方案和模板。可直接改 `report.json` 与 `deck.json` 的措辞。需要改列、改单位或换数据时从原表重新导入。
3. 运行 `python scripts/run_study.py --input-dir prepared --output-dir report-01`。如已确认所有输入，也可省去 `--inspect`，直接输出报告。成品见 [整套检查](study-bundle.md)。
4. 用 `python scripts/audit_study.py report-01 --source samples.xlsx` 核对原文件、报告、幻灯片和讲稿。`external_source` 比对整个输入文件的字节，其他工作表改动也会影响结果。加 `--reanalyze` 会按原配置重读选中表格，逐行对照读数；同时从报告内保存的 `raw.csv` 重建实验单位并重跑原分析，见[复算说明](study-bundle.md)。没给原文件时只核对输出目录。

## 表格和说明怎么改

- CSV/TSV 用 UTF-8，去掉 `sheet`。XLSX 明确给工作表名。以第一条非空行为列名。列名不重复；样本编号按文本保存，例如 `001` 和 `1` 分开。公式、错误值、日期、依靠数字格式补零的编号先导出为已核对的值。隐藏或筛选掉的行仍会被读取。
- `columns` 指定样本、组别、读数编号和测量值。每个样本在每种条件下的读数编号必须唯一。`readings` 为 1 时可省略 `reading`。`aggregation` 可填 `mean`（默认）或 `median`。含缺失、额外读数或不完整配对时先检查原记录。
- `expected_constants` 可锁定温度、时间、波长或单位列，逐行核对；`ignore_columns` 只列已确认与分析无关的列名，不要把批次、嵌套层级、其他实验条件塞进去。未声明的列会提示复核。用 `condition` 给报告写清测量条件，不能由任意文字替代真实的列核对。
- `unit` 为 `%` 必须明确 `value_scale`。`fraction` 读 0.891 并换为 89.1%，适合 Excel 百分比单元格；`percent` 读普通数字 89.1。不能把 89.1% 当成带百分号的文本，也不要混用两种尺度。本入口只接受 0 至 100% 的比例；相对增幅可超出此范围，应另作分析。其他单位填入 `unit` 并去掉 `value_scale`。
- `method` 为 `paired_ttest` 或 `welch_ttest`，均为双侧，报告 95% 置信区间。前者同一编号必须出现于两种条件，后者同一编号只能在一个组里出现。`assignment` 记录真实分配方式，随机化设计请用完整方案说明随机化单位。`data_kind` 根据来源填 `observations` 或 `simulated`，不要沿用模拟标记。默认探索性，不能把导入时固定的规则当成预注册。
- `decimals` 控制常用小数位数，默认 2。差值在舍入前计算；若端点会被舍入到零或与估计值重合，显示时会增加精度。可选 `plot_labels` 为图件单独指定组名与纵轴名称，程序补单位。组名短一点，长解释放讲稿。若系统没有覆盖中文字符的字体，可用英文图轴，报告正文仍使用原组名。
- `import.json` 保存原文件名、摘要、工作表、列对应关系、倍率和原行号。`units.json` 中 `lineage[].readings[].record` 从 1 开始，原表行号是 `source_rows[record - 1]`。不会复制整份工作簿；需保留原文件。

示例中的样本和数据均为合成数据。不能推断构造者未记录的设计事实。
