# Evidence-linked monitoring

Use this reference after an evidence synthesis or hypothesis plan exists. The monitor should watch decisions, not just keywords.

## Watch-target types

Maintain stable watch targets in the profile:

- `query`: broad and domain-specific saved searches;
- `seed_record`: forward citations, related records, and version transitions;
- `claim`: new support, contradiction, correction, or retraction for a synthesis claim;
- `gap`: a missing population/system, method, outcome, time point, mechanism, or negative result;
- `hypothesis`: evidence whose prospective pattern would change a decision rule;
- `trial_or_protocol`: status/result changes for registered work;
- `dataset_or_code`: releases that make a prior result reproducible or re-analyzable.

Each target stores `target_id`, `target_type`, `query_or_identifier`, `decision_changed_if`, cadence, and last checked time.

## Run portfolio

A complete update cycle should include, when supported:

1. date-bounded rerun of the frozen core queries;
2. forward-citation and related-record expansion for seed records;
3. version/publication/correction/retraction check for preprints and pivotal studies;
4. gap-targeted queries from the current `evidence-map.json`;
5. prediction-signature queries from `hypothesis-plan.json`;
6. one contradiction-oriented query for null, adverse, failure, or non-replication evidence.

Do not compare raw result counts across query versions as trend evidence. Compare the same source, query version, and coverage window.

## Decision-changing digest

Prioritize records by downstream effect:

1. correction, expression of concern, or retraction affecting an active claim;
2. result matching a prespecified hypothesis discriminator;
3. direct evidence that closes or reframes an important gap;
4. stronger/independent replication or substantive contradiction;
5. method, dataset, or code enabling reanalysis;
6. general topic relevance.

Pass record IDs to `$zju-fulltext-access`, then paper spines to `$zju-evidence-synthesis`. Reopen certainty or hypothesis status only after those stages, not from a title or abstract alert.

## 从变动追到原稿

先运行 `python scripts/update_monitor_state.py run.json --output changes.json`，再运行 `python scripts/build_monitor_digest.py changes.json --profile profile.json --output digest.json`。两份输入应使用相同的 `profile_id`。

```json
{"profile_id":"M1","watch_targets":[
  {"target_id":"P1","target_type":"seed_record","source_identity":"doi:10.1234/demo"},
  {"target_id":"C1","target_type":"claim","depends_on":["P1"],"decision_changed_if":"主结果被订正"},
  {"target_id":"H1","target_type":"hypothesis","depends_on":["C1"]}
]}
```

这个示例的 P1 有更正时，C1 和 H1 都需复查，输出会保留 `P1 → C1 → H1` 路径。记录可直接给 `watch_target_ids` 或 `claim_ids` 等类型化关联；不认识的 ID 进 `unresolved`。同一对象有多条提示时按最高紧急程度排列，保留各触发来源。
