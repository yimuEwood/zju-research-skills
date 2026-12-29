# 在原文里找证据

把 PDF 或 JATS 先按主入口解析。以下命令从已经生成的索引取回段落，不发网络请求。

`python scripts/build_reading_packet.py --bundle reader-source-bundle.json --plan plan.json --output packet.json`

```json
{"source_id":"P1","max_chars":8000,"requests":[
  {"request_id":"Q1","section":"Results"},
  {"request_id":"Q2","object":{"kind":"figure","label":"Fig. 2"}},
  {"request_id":"Q3","query":"透过率","limit":3},
  {"request_id":"Q4","anchor":"[p. 4, line 12]","quotation":"no difference at 24 h"}
]}
```

- 已有来源包时，传入匹配的 `source_sha256`。一个请求只放一个选择器。`object.kind` 可用 figure、table、equation；`anchor` 要从索引复制。JATS 用段落、图表或公式 ID。
- `query` 是词面检索，中文支持连续子串。想确认“没有提到”，须核对同义词、未取回的命中、字数限制、未识别页和附录。`budget_limited`、`needs_ocr` 与 `not_found` 含义不同。
- `quotation` 只折叠空白及 Unicode 规范等价，不按意思模糊匹配。核对上下文中的否定、比较对象、时间和单位；同一段内有“提高”并不说明所有指标都提高。
- 看到原页或图表后再把相应索引锚点列入 `inspected_anchors`。`coverage` 记录了提取和自报查阅情况，不是独立的阅读证明。核验时给 $zju-reference-audit 传原始 packet 和逐条事实，不必复制整篇。
