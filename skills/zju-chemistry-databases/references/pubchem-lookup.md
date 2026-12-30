# 公开小分子：查一次，保留当时返回的候选

```text
python scripts/lookup_pubchem.py --live --namespace name --term ethanol --expect-key LFQSCWFLJHTTHZ-UHFFFAOYSA-N --save-capture captured.json --output checked.json
python scripts/lookup_pubchem.py --replay captured.json --output replay.json
python scripts/validate_chemistry_records.py checked.json
```

联网需明确 `--live`。只查可公开的名称、CID 或完整 InChIKey（`name / cid / inchikey`）。名称查询用完整名称，先保留候选 CID，再合并查询指定属性。默认取前 8 条，`--limit` 为 1–10。截断记录保留在 `omitted_or_missing_cids`，不对其推断。重放不访问网络；想复核同一次比对时也传相同的 `--expect-key`。

- `lookup_status` 区分返回、部分结果、未匹配。接口超时、限流或格式错误按失败处理，不能当成“未检到”。
- `identifier_consistency` 只说明完整键和返回记录是否对应。只传名称时，候选仍是 provisional 或 ambiguous。即使返回盐的一个结构，也不能据此判断手头样品的水合状态、纯度或批次。
- 读 `SMILES` 和 `ConnectivitySMILES` 时要留意后者不携带立体和同位素信息。`CovalentUnitCount` 大于一提示需要核实组分，不直接把多组分记录都判成盐。分子量为数据库计算值，不是实验测量值。

接口和字段以 [NCBI PubChem PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) 为准。若缺少测量条件，另查有方法与出处的原始文献。
