---
name: zju-experiment-log
description: 实验日志、样品记录、仪器导出和历史记录订正。Use to turn notes, photos, transcripts and data files into a laboratory record with traceable sample IDs and analysis units. Never infer unseen measurements.
---

# 实验记录

随手记一句话，就先整理可直接保存的记录。要用数据做分析时，再补实验单位、重复关系和文件对应表。既不要求先开通笔记工具，也不要求为了一条观察先填整份表。

## Workflow

1. 看清输入来源。照片记录可见内容、标签和模糊处；录音能转写才记原话，听不清的位置留时间点；仪器导出保留原文件、单位和样品映射。分清几批材料各自处理与同一批先后处理，不凭语序猜实验顺序。
2. 按 `references/log-schema.md` 分开原始观察、计算结果和解释。保留偏差、异常、失败与未知条件。用 `python scripts/build_log.py --input intake.json --output log.md` 生成带 YAML 的 Markdown。相对路径从清单所在目录解析。
3. 需要分析时读 `references/design-analysis-handoff.md`。明确哪个单位接受处理、哪几行只是重复读数、哪些是不同时间点。版本 2.0 可加 `--handoff-output design.json`，把设计、原始文件哈希和列映射交给 $zju-statistics-audit。缺条件时记录为 unknown，不事后冒充预设计划。
4. 可复现的仪器、仿真或分析任务另按 `references/run-manifest.md` 保存输入、程序、参数、输出和下一步，用 `scripts/validate_run_manifest.py` 与 `$zju-statistics-audit/scripts/validate_analysis_contract.py` 核对。需要同步到飞书或 Obsidian 时才读 `references/privacy-safety.md` 并确认目标位置。

## Correction Fallback

订正既有记录时保留原文，追加 `amendment_id`、`parent_record_id`、`recorded_at`、`actor`、`field`、`old_value`、`new_value`、`reason` 和 `source_anchor`。实际补记时间与实验发生时间分开。若使用事件链，用 `scripts/validate_append_only_log.py` 核实前一条记录、修订内容和原因。

## Output Contract

Return the log or its saved path. 日常记录让用户能看出“做了什么、看到了什么、哪里还不清楚”；完整记录再附样品、方法、结果、偏差、原始文件清单和下一步。有分析交接时分别报告样品数与读数，注明缺测、排除和合同状态。
