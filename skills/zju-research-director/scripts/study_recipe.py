"""Compile one explicit measurement description into the six editable study inputs."""
from __future__ import annotations

import json

from study_table import normalize, sha


def definitions(spec, provenance):
    study = spec["study_id"]
    endpoint, unit = spec["outcome"], spec["unit"]
    ref, comp = spec["reference"], spec["comparison"]
    paired = spec["method"] == "paired_ttest"
    condition = spec["condition"]
    n = spec["readings"]
    agg = spec.get("aggregation", "mean")
    label = "中位数" if agg == "median" else "均值"
    if paired:
        rule = f"每个样本在两种条件下各测 {n} 次，分别取{label}" if n > 1 else "每个样本在两种条件下各测一次"
    else:
        rule = f"每个样本测 {n} 次，取{label}后计为一个样本" if n > 1 else "每个样本只属于一组，测量一次"
    group_structure = "同一实验单位在两个条件下的配对测量" if paired else "两组独立实验单位"
    estimand = ("配对平均差" if paired else "两组均值差") + f"（{comp} − {ref}）"
    test = "双侧配对 t 检验" if paired else "双侧 Welch t 检验"
    effect = "个百分点" if unit == "%" else unit
    status = "模拟数据" if spec.get("data_kind") == "simulated" else "探索性分析"
    question = f"{condition}，{comp}与{ref}的{endpoint}相差多少？"
    stage = "frozen"  # The recipe is fixed at import, not a claim about registration.
    basis = "导入时固定分析规则，仅用于探索，不代表预注册。"
    design = {"experimental_unit": spec["experimental_unit"], "observational_unit": "一次读数",
              "assignment": spec["assignment"], "grouping_structure": group_structure,
              "technical_replicates": n, "technical_replicate_aggregation": agg, "repeated_measures": paired}
    execution = {"method": spec["method"], "result_id": "R1", "value_column": "value",
                 "reference_group": "A", "comparison_group": "B", "confidence_level": 0.95,
                 "experimental_unit_column": "sample", "unit": unit, "effect_unit": effect,
                 "technical_replicate_aggregation": agg, ("condition_column" if paired else "group_column"): "group"}
    analysis = {
        "analysis_id": "A1", "outcome_ids": ["Y1"], "estimand": estimand,
        "analysis_population": group_structure + "，" + rule, "model_family": test,
        "effect_measure": "mean_difference", "uncertainty": "95% t CI",
        "missing_data_strategy": "缺失、重复或额外读数必须核查，不自动排除",
        "multiplicity_family": "single_exploratory_outcome",
        "diagnostics": ["查看配对差的分布和异常值" if paired else "核对组内分布、异常值和方差"],
        "sensitivity_analyses": ["Wilcoxon signed-rank" if paired else "Mann–Whitney U used for distributional sensitivity only"],
        "execution": execution,
    }
    if paired:
        analysis["grouping_terms"] = ["sample: same unit under both conditions"]
    contract = {
        "schema_version": "1.0", "study_id": study, "contract_id": "AC-" + study, "question": question,
        "design_stage": stage, "provenance": basis + " " + provenance["spec_sha256"], "design": design,
        "outcomes": [{"outcome_id": "Y1", "role": "exploratory", "variable": "value", "label": endpoint,
                      "scale": "continuous", "timepoint": condition, "unit": unit}], "analyses": [analysis],
    }
    intake = {
        "schema_version": "2.0", "experiment_id": "EXP-" + study, "study_id": study, "design_stage": stage,
        "title": endpoint + "测量记录", "status": status, "objective": question,
        "procedure": group_structure + "。" + rule + "。" + basis,
        "materials_and_samples": spec.get("provenance", "见导入记录。"),
        "interpretation": "本次比较限于记录的两个条件，不作因果推断。",
        "experimental_unit": design["experimental_unit"], "observational_unit": design["observational_unit"],
        "repeated_measures": paired,
        "repeats": {"biological_replicate_definition": "not_applicable",
                    "technical_replicate_definition": rule, "technical_replicate_aggregation": agg},
        "randomization": {"assignment": spec["assignment"]},
        "hierarchy": {"group_structure": group_structure, "blocking_or_nesting": "none"},
        "outcome_ids": ["Y1"], "source_files": ["raw.csv"],
        "data_lineage": [{"artifact_id": "RAW", "role": "raw_data", "derived_from": [], "path": "raw.csv",
                          "sha256": provenance["raw_sha256"], "mapping": "import.json"}],
        "analysis_contract": {"contract_id": contract["contract_id"], "status": stage, "path": "analysis-contract.json"},
        "technical_readings": {"experimental_unit_column": "sample", "group_column": "group",
                               "reading_id_column": "reading", "value_column": "value",
                               "artifact_id": "RAW", "outcome_id": "Y1", "groups": ["A", "B"],
                               "design": "paired" if paired else "independent", "unit": unit, "expected_readings": n},
    }
    labels = spec.get("plot_labels", {})
    plot = {
        "figure_id": "F1", "result_id": "R1", "analysis_id": "A1",
        "plot_type": "paired_comparison" if paired else "group_comparison", "group_order": ["A", "B"],
        "group_column": "group", "value_column": "value", "experimental_unit_column": "sample",
        "experimental_unit": spec["experimental_unit"], "reference_group": "A", "comparison_group": "B",
        "group_labels": {"A": labels.get("reference", ref), "B": labels.get("comparison", comp)},
        "y_label": labels.get("y_axis", endpoint) + " (" + unit + ")",
        "x_label": "One line per pair" if paired else "Individual units   /   Mean and 95% CI",
        "bounded_conclusion": f"{status}，比较{condition}的{endpoint}，仅限所给样本。",
        "width_mm": 114, "height_mm": 70, "dpi": 300,
    }
    report, deck = narrative(spec, rule, test, estimand, status, effect, plot)
    return {"intake.json": intake, "analysis-contract.json": contract, "figure-spec.json": plot,
            "report.json": report, "deck.json": deck}


def token(field, fmt=""):
    return "{{result:R1:" + field + ("|" + fmt if fmt else "") + "}}"


def narrative(spec, rule, test, estimand, status, effect, plot):
    endpoint, unit = spec["outcome"], spec["unit"]
    ref, comp = spec["reference"], spec["comparison"]
    paired = spec["method"] == "paired_ttest"
    fmt = "." + str(spec.get("decimals", 2)) + "f"
    suffix = unit if unit == "%" else " " + unit
    mean_a, mean_b = [token("group_summaries." + x + ".mean", fmt) + suffix for x in "AB"]
    count_a, count_b = [token("group_summaries." + x + ".n") for x in "AB"]
    count = token("n.experimental_units")
    delta = token("estimate", "+" + fmt) + " " + effect
    interval = (token("ci.level", ".0%") + " 置信区间为 " + token("ci.lower", "+" + fmt)
                + " 至 " + token("ci.upper", "+" + fmt) + " " + effect)
    df = token("degrees_of_freedom", ".0f" if paired else ".3f")
    inference = test + "，t(" + df + ") = " + token("test_statistic", ".3f") + "，P = " + token("p_value", ".3g")
    contrast = f"{comp} − {ref}"
    means = f"平均{endpoint}分别为 {mean_a}（{ref}）和 {mean_b}（{comp}）。"
    rounding = "差值按未舍入的数值计算。"
    summary = f"{estimand}为 {delta}，{interval}。"
    reading = token("contrast_summary.reading_zh")
    caption = "每条线连接同一样本在两种条件下的测量值。" if paired else "彩色点代表各实验单位，黑点和线段表示组内均值和 95% 置信区间。"
    mapping = plot["group_labels"]
    if mapping != {"A": ref, "B": comp}:
        caption += f"左侧为{ref}，右侧为{comp}。"
    detail = (f"共 {count} 对，其中 " + token("paired_changes.increased") + " 对升高、"
              + token("paired_changes.decreased") + " 对降低、" + token("paired_changes.unchanged") + " 对不变。"
              if paired else f"共 {count} 个独立实验单位，其中 {ref} 有 {count_a} 个，{comp} 有 {count_b} 个。")
    limit = "两次测量的差异可能受其他条件影响。" if paired else "均值差本身不能说明差异产生的原因。"
    fig = {"figure_id": "F1", "path": "F1.png", "manifest": "figure-manifest.json", "caption": caption,
           "alt_text": f"{endpoint}。{caption}"}
    report = {
        "document_id": spec["study_id"] + "-SUMMARY", "title": endpoint + "的配对比较" if paired else endpoint + "的组间比较",
        "subtitle": f"{spec['condition']}（{status}）",
        "sources": [{"source_id": "DATA", "citation": "测量记录与样本编号", "anchor": "import.json，units.json"},
                    {"source_id": "TEST", "citation": "导入时确定的探索性比较", "anchor": "analysis-contract.json，R1"}],
        "sections": [{"heading": "平均差与不确定性", "level": 1,
                      "paragraphs": [means + summary + inference + "。[TEST] " + reading + rounding],
                      "figures": [{**fig, "source_id": "DATA", "caption": "图 1  " + caption, "width_inches": 4.55}]},
                     {"heading": "样本与测量", "level": 1,
                      "paragraphs": [detail + "实验单位为" + spec["experimental_unit"] + "。" + rule + "。[DATA] " + limit]}],
    }
    deck = {
        "project_id": spec["study_id"], "source_id": spec["study_id"] + "-TABLE", "paper_type": "methods",
        "audience": "组会", "duration_minutes": 2, "discussion_seconds": 20, "terminology_ledger": {"A": ref, "B": comp},
        "slides": [
            {"slide_id": "S1", "layout": "figure-text", "title": f"{endpoint}平均差为 {delta}（{contrast}）",
             "claim": f"{ref}  {mean_a}", "on_slide_text": [f"{comp}  {mean_b}", spec["condition"], "差值按未舍入的数值计算。"],
             "source_anchors": [status + " · F1"], "figures": [{**fig, "source_anchor": "units.json"}],
             "speaker_notes": f"在 {spec['condition']} 条件下，" + means + rounding + caption,
             "transition": "接下来核对实验单位和读数。", "estimated_seconds": 32},
            {"slide_id": "S2", "layout": "table", "title": (f"同一批样本，共 {count} 对测量" if paired else f"两组共 {count} 个独立样本"),
             "claim": rule + "。", "table": {"values": [
                 ["测量条件", "实验单位数", "均值", "标准差"],
                 [ref, count_a, mean_a, token("group_summaries.A.sd", fmt) + " " + effect],
                 [comp, count_b, mean_b, token("group_summaries.B.sd", fmt) + " " + effect],
             ], "emphasis_column": 2}, "source_anchors": [status + " · result-registry.json · R1"],
             "speaker_notes": "本次实验单位为" + spec["experimental_unit"] + "。" + rule + "。" + detail,
             "estimated_seconds": 32},
            {"slide_id": "S3", "layout": "chart", "chart": {"type":"interval", "result_id":"R1"},
             "title": token("contrast_summary.title_zh"),
             "claim": interval + "。", "on_slide_text": [inference + "。", reading, limit],
             "source_anchors": [status + " · analysis-contract.json · A1"],
             "speaker_notes": summary + reading + limit, "estimated_seconds": 32},
        ],
    }
    return report, deck


def prepare_table(table_path, spec_path, target):
    """Preserve only the selected and normalized measurements, not unrelated private worksheets."""
    payload = table_path.read_bytes()
    recipe = spec_path.read_bytes()
    spec = json.loads(recipe.decode("utf-8-sig"))
    data, provenance = normalize(payload, table_path.suffix.lower(), spec)
    provenance.update(schema_version="1.0", source=table_path.name, source_sha256=sha(payload),
                      sheet=spec.get("sheet"), spec_sha256=sha(recipe), mapping=spec["columns"])
    records = definitions(spec, provenance)
    target.mkdir(parents=True, exist_ok=False)
    (target / "raw.csv").write_bytes(data)
    (target / "study-spec.json").write_bytes(recipe)
    for name, item in {"import.json": provenance, **records}.items():
        (target / name).write_text(json.dumps(item, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return target.resolve()
