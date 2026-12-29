# Design-to-analysis handoff

Create this handoff before confirmatory data collection or as soon as a legacy experiment is reconstructed. It is the bridge from the laboratory record to `$zju-statistics-audit`; it does not replace a protocol or preregistration.

## Study design snapshot

Record:

- `study_id`, `experiment_id`, hypothesis/question, domain profile, and design stage;
- experimental unit, observational unit, biological replicate, technical replicate, and how technical replicates will be aggregated;
- factors, groups, controls, assignment/randomization unit, blocking, nesting/clustering, pairing, repeated measures, and time points;
- planned, generated, excluded, analyzed, and plotted counts at the experimental-unit and observation levels;
- primary, secondary, and exploratory outcomes with stable `outcome_id`, measurement method, scale, unit, time point, and blinded assessment status;
- prespecified exclusions, outlier handling, stopping rule, missingness events, protocol deviations, and amendment history.

Use `unknown` for facts that cannot be reconstructed. Distinguish `not_applicable` from `not_recorded`.

## Analysis contract link

Link the record to a versioned analysis contract with:

```yaml
analysis_contract:
  contract_id: AC-001
  path: analysis-contract.json
  sha256: "..."
  status: draft | frozen | amended | not_applicable
  frozen_at: "ISO-8601 or unknown"
  amendment_ids: []
```

The contract should be validated with `$zju-statistics-audit/scripts/validate_analysis_contract.py`. A completed run may produce data without a frozen analysis contract, but it must then be labelled `retrospective_analysis` rather than silently presented as prespecified.

## Artifact roles

Give every downstream artifact a stable ID and one role: `raw_data`, `metadata`, `qc`, `processed_data`, `analysis_output`, `result_registry`, `figure_source`, `table_source`, or `other`. Preserve lineage as `derived_from` artifact IDs. This allows figures, tables, prose, supplements, and availability statements to refer to the same scientific objects instead of copying values by hand.

## 导出可直接分析的技术读数

在已有 2.0 清单中加入下列字段。`data_lineage` 中的 RAW 必须为带实际 `path` 的 raw_data；`outcome_ids` 应含 Y1。技术重复的汇总方法写在 `repeats.technical_replicate_aggregation`，只接受明确的 mean 或 median。

```json
{"technical_readings":{"outcome_id":"Y1","artifact_id":"RAW","design":"independent",
 "experimental_unit_column":"id","group_column":"arm","reading_id_column":"read","value_column":"signal",
 "groups":["Ref","Coat"],"expected_readings":3,"constant_columns":["time"],"unit":"mV"}}
```

`python scripts/build_log.py --input intake.json --output log.md --handoff-output design.json`。独立设计每片只能在一组；前后测量设 `design: paired`、`repeated_measures: true`，两次使用同一个样品 ID。组顺序是对照、比较，分析报告比较减对照。若实际测量次数低于预期，不默认丢行或补值。
