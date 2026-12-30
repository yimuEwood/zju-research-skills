# Review report contract

Every concern needs:

```yaml
concern_id: R1-M1
severity: major | minor
blocking: true | false
axis: ""
claim_pointer: "section/paragraph/figure or not_locatable"
evidence_pointer: "source anchor or missing"
claim_ids: []
evidence_ids: []
result_ids: []
concern: ""
why_it_matters: ""
requested_evidence: []
action_options: []
resolution_test: ""
```

Minor concerns must never be blocking. A missing pointer is an explicit limitation, not permission to invent a line number. Recommendation posture should be conditional and must not masquerade as an editor decision.

For workflow version `2.0`, the ID lists, `requested_evidence`, and `action_options` are required. Phrase a resolution test as an observable pass condition: the analysis/experiment/edit to inspect, the expected artifact or result ID, and what outcome would resolve, narrow, or preserve the concern. This lets the response workflow verify work instead of merely restating promises.

For a blind panel, store the immutable packet hash, reviewer invocation IDs, freeze times, and synthesis time. The synthesis may reconcile concern IDs only after reports are frozen.

## 把报告转成交给作者的修改清单

将完整的 2.0 报告放入 `{"reports":[...]}`，每份另设唯一 `source_role`（如 reviewer_1）。单份也可。最小例子：

```json
{"reports":[{"source_role":"reviewer_1","workflow_version":"2.0","mode":"single_review","assessment_boundary":"摘要和表 2","concerns":[{"concern_id":"M1","severity":"major","blocking":true,"axis":"scope","claim_pointer":"摘要末句","evidence_pointer":"表 2","claim_ids":["C1"],"evidence_ids":["T2"],"result_ids":[],"concern":"只有一个时间点却声称长期稳定。","why_it_matters":"单点差异不能确定持续时间。","requested_evidence":["已测时间点和每组读数"],"action_options":["收窄到已测时间点","若有后续读数则给出"],"resolution_test":"摘要与表 2 的时间范围一致，或增加有依据的随访结果。"}]}]}
```

`scripts/triage_reviews.py` 按阻断、主要、次要排列，保留每份报告的依据、解决条件和可选动作。同一论点同一维度的意见会并排列出，不因看似相似就合掉。缺原始评语时 `origin: review_report` 表示这是一条预审建议，不得冒充外部审稿人原话。复制到正式返修信前必须由作者核对来源、处理动作和证据。
