# 从仪器导出到独立样本

可直接参考 [完整可运行的统计方案](../../zju-research-director/assets/haze/analysis-contract.json) 和 [配套的实验设计](../../zju-research-director/assets/haze/intake.json)。`expected_constants` 可要求所有记录恰好是某时点或量纲，避免整列来自错误时点却被当作一致。

仅在同一实验单位、同一条件的技术重复被明确标注时使用。示例：每片薄膜测 3 次，4 片对照和 4 片涂层共 24 条读数，最终的独立样本是 8 片，不是 24 片。

```text
python scripts/aggregate_readings.py --data raw.csv --handoff design.json --output units.json
python scripts/execute_analysis.py --data units.json --contract analysis-contract.json --output-dir run
```

- `design.json` 来自实验日志 2.0 的 `--handoff-output`。按 `experimental_unit_column` 与 `group_column` 分组，用 `reading_id_column` 检查重复导入；`constant_columns` 可约束时间、量纲或指标。先把互不相同的结局分开。
- 技术重复按登记的 mean 或 median 汇总，`expected_readings` 必填，默认要求齐全；只有方案明确容许缺测时才给 `minimum_readings`。`lineage.record` 从第一条数据记作 1，不包含表头。
- 只支持两组独立 Welch 或相同单位两次配对 t。若设计含区组、嵌套或多时间点，用相应的模型。组别顺序、单位和结局必须与合同一致；合同可用 `execution.technical_replicate_aggregation` 固定汇总方法。
- `result-registry.json` 的 observations 是实际进入分析的观测数；`execution_provenance.unit_preparation.counts` 另存原始读数、缺测和单位数。作图继续传同一份 `units.json`，不要改用原始重复行。
- 透过率由 90% 变为 91% 时，差值是 1 个百分点，不是相对提高 1%。若原始表是 0–100 刻度，设 `execution.unit: "%"` 和 `execution.effect_unit: "个百分点"`。Welch 和配对 t 结果的 `measurement_unit` 供组均值和图轴使用，`unit` 与 `effect_unit` 供差值、区间和决策规则使用。未指定差值单位时默认用 percentage points。若原始值为比例 0–1，应保留 proportion 或先另存换算表，不能只换标签。
