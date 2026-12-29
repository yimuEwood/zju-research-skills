# 一页放什么

希望听众逐项对数或对比不同单位，用表。比较同一量纲的几组值，可用柱图。等间隔、有顺序的多个时间点才考虑折线。已有论文原图而没有数据时保留原图，不能凭像素估读再冒充可编辑原始值。

以下片段放进同一份 `deck.json` 的某一页。`claim` 是图表上方的一句结论或条件，`on_slide_text` 最多放一行说明。每页只用一个表或一个图。表图均继承本页 `source_anchors`，可用自己的 `source_anchor` 追加一个来源。标题不要重复读出图上每个数。

### 表

```json
{"layout":"table","table":{"values":[["指标","对照","涂层","涂层减对照"],["透过率","90.2%","91.1%","+0.9 个百分点"],["接触角","82°","78°","−4°"]],"emphasis_column":3}}
```

2–6 列，第一行表头，另有 1–6 行数据。`emphasis_column` 按 0 起算，可不填。缺测写清楚，不补零。保留有效位数时用字符串。`{{result:R1:estimate|.2f}}` 可绑定核准结果。省略 layout 时也会生成原生表。太宽先缩短列名，再拆页，不能删结果列。

### 原生数据图

```json
{"chart":{"type":"column","categories":["材料 A","材料 B"],"y_title":"合格率","format":"0%","series":[{"name":"合格率","values":[0.78,0.86]}]}}
```

比例用小数存储，`0.0%` 决定显示精度。普通数据用 `0`、`0.0` 等。每个类别有一个值，缺失不应填 0 或跨缺口连线。每页 2–12 个类别、1–4 个同单位序列。`type: line` 还要求 `equally_spaced: true`，先核实实际间隔。横坐标不等距、误差棒、对数轴或原始点分布用专门绘图工具。数值可引用 `{{result:R1:estimate}}`，不要在图数据里四舍五入。

`build_presentation.py` 调用同目录的 `native_chart.py`，用 openpyxl 写入可编辑的内嵌工作簿，回读核对单元格及图表缓存。需要保留原 Excel 工作簿、公式或链接时应改用能保留它们的流程。这里生成的是数值快照，改图表后，标题、讲稿和分析结果不会跟着更新，须重新核对。

### 最小可运行输入（示意数据）

```json
{"project_id":"Demo","source_id":"教学样例","paper_type":"materials","audience":"组会","duration_minutes":1,"discussion_seconds":10,"terminology_ledger":{},"slides":[{"slide_id":"S1","title":"两种材料的合格率相差 8 个百分点","claim":"两组演示样片各 100 片。","source_anchors":["演示样例，非科研数据"],"speaker_notes":"材料 A 有七十八片合格，材料 B 有八十六片。这次比较中，两组相差八个百分点。","estimated_seconds":35,"table":{"values":[["材料","合格片数"],["A",78],["B",86]]}}]}
```
