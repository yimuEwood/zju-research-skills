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

## 多栏 PDF

新 PDF 的 `section` 请求按文本块返回；旧索引保留按行读取。`block_id` 表示提取时的原位置，`reading_order` 是推测的阅读次序，两者不必相同。例如三栏论文左下方是第 1 节，第二栏顶端是第 2 节，优先从左栏读到底。`column_count_candidate`、`reading_column` 和 `detection: typography_candidate` 都是版式提示；原页与提示不一致时以原页为准。整页文字在左右栏间可能交错，核对引句时优先使用块锚点。

图题、小字、页脚未必属于最近的章节，脚本会把一部分标成 `text_role_candidate`，仍可按 `query`、`object` 或 `anchor` 单独取回。混排、无编号标题、图文跨页或扫描件不要仅靠章节命中判断完整性。`page_start` / `page_end` 表示识别到的块所在范围，并非独立核验的印刷页码。
