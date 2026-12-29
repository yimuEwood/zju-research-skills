# Citation support assessment

Evaluate one atomic claim at a time.

1. Split compound sentences into factual units: population/system, intervention or exposure, direction, magnitude, uncertainty, timing, and causal language.
2. Locate the relevant source passage, table, figure, supplement, or dataset.
3. Compare scope: species/cohort/material, conditions, outcome, direction, magnitude, and study design.
4. Assign one status:
   - `direct`: the cited evidence supports the full scoped claim.
   - `partial`: only part of the claim is supported; specify the unsupported part.
   - `context_only`: relevant background but not evidence for the asserted result.
   - `contradicted`: source evidence conflicts with the claim.
   - `not_assessable`: full evidence was unavailable or ambiguous.
5. Record an anchor and suggest the smallest safe wording change.

Causal claims require a design capable of supporting causal inference. Statistical significance does not establish practical importance, mechanism, or generalizability.

## 把引用落到实际段落

`python scripts/audit_claim_support.py claims.json --packet paper1.json --packet paper2.json --output report.json`

`claims.json` 含 `claims` 与 `evidence_facts` 两个列表。每个 claim 用 `claim_id`、`atoms`；每个原子写 `atom_id`、`key`、`value`、`unit` 和 `evidence_fact_ids`。事实按下例记录：

```json
{"fact_id":"F1","key":"24h.transmittance.coated","value":91.1,"unit":"%",
 "source_id":"P1","source_sha256":"替换为阅读包中的完整文件哈希",
 "source_anchor":"[p. 4, line 12]","quotation":"transmittance was 91.1%"}
```

同一页码不是同一来源，标识、文件哈希和锚点要同时匹配。`quotation_located` 只说明在给定文本内找到了这段话。`supported` 仅说明录入的结构化事实一致；要核实事实提取是否正确，还需检查原句是否有否定、单位变化、时间点错位、不同组别或图形限制。缺包时只做结构化比对，不声称检查过原文。
