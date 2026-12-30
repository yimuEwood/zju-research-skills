# Canonical result registry

Use one versioned registry as the numerical single source of truth for manuscript outputs. Store machine-readable values, not rounded prose fragments.

```json
{
  "schema_version": "1.0",
  "study_id": "STUDY-001",
  "analysis_contract_id": "AC-001",
  "registry_version": "2026-08-11.1",
  "results": [
    {
      "result_id": "RES-primary-day14",
      "analysis_id": "AN-primary",
      "outcome_id": "OUT-primary",
      "result_kind": "inferential",
      "analysis_population": "all randomized experimental units with observed day-14 outcome",
      "effect_measure": "adjusted mean difference",
      "estimate": -2.4,
      "unit": "mg/L",
      "direction": "lower_in_treatment",
      "ci": {"level": 0.95, "lower": -3.7, "upper": -1.1},
      "p_value": {"operator": "<", "value": 0.002},
      "multiplicity_status": "primary_single_test",
      "n": {"experimental_units": 48, "observations": 48},
      "diagnostics": [{"check": "residual_pattern", "result": "acceptable", "consequence": "none"}],
      "sensitivity_analyses": [{"analysis_id": "AN-primary-robust", "conclusion": "direction_and_material_magnitude_preserved"}],
      "source_anchor": "analysis/output.json#/primary",
      "status": "verified"
    }
  ],
  "uses": [
    {
      "use_id": "USE-F2A",
      "consumer_type": "figure",
      "anchor": "Fig. 2a",
      "result_id": "RES-primary-day14",
      "values": {"estimate": {"rendered": "-2.4", "format": ".1f"}, "unit": "mg/L", "p_value": {"operator": "<", "value": 0.002}, "n.experimental_units": 48}
    }
  ]
}
```

Run `scripts/reconcile_result_registry.py --analysis-contract analysis-contract.json` before delivery. Every `analysis_id` and `outcome_id` must exist in that contract, and an outcome must belong to the referenced analysis. Represent an exact P value as a number and a bounded value as `{"operator": "<", "value": 0.001}`. A `use` may report a subset of canonical fields. Store exact values directly; store a rounded display as `{"rendered": "-2.4", "format": ".1f"}` so the validator can reproduce the rounding. Create a new result version after reanalysis; never silently edit a released value.

For the supported local execution core, generate the registry with `execute_analysis.py` instead of transcribing software output. It adds an `execution_provenance` block and stores the unrounded estimate, interval, P value, sample counts, diagnostics, method details, and sensitivity results. Preserve these additional fields even though the base reconciler does not require all of them.

For machine-generated text, legends, or tables, use tokens such as `{{result:RES-primary-day14:estimate|.1f}}`, `{{result:RES-primary-day14:ci.lower|.1f}}`, and `{{result:RES-primary-day14:n.experimental_units}}`, then run `scripts/render_result_tokens.py` with `--consumer-type` and `--anchor`. Its output contains standard `use_id`, `consumer_type`, `anchor`, `result_id`, and `values` records that can be appended directly to the registry and revalidated.

## 配对比较与跨文件复查

`paired_ttest` 在 `paired_changes` 返回每对“比较条件 − 参照条件”的正、负、零计数和最小值、中位数、最大值。片内平均差不代表每片的方向；统计上未见差异也不表示两种条件等效。`ci.level` 是比例，`{{result:RT:ci.level|.0%}}` 可显示整百分数置信水平，非整数百分数应保留足够位数。

由研究总控生成的 `result-uses.json` 还会记录 `presentation` 和 `speaker_notes`，把显示位置和统计登记表分开保存。对完整成品使用 $zju-research-director 的 `audit_study.py` 复查原始输入、显示值和改动位置。
