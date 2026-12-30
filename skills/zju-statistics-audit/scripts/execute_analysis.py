#!/usr/bin/env python3
"""Execute a narrow, design-bound set of confirmatory analyses offline.

The supported core is intentionally explicit and numerically testable:
Welch and paired t tests, Pearson correlation, simple OLS, one-way ANOVA,
and a single-continuous-predictor binomial logistic GLM. Unsupported designs
fail instead of being silently approximated by a simpler model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import sys
from pathlib import Path
from typing import Any, Iterable

try:
    import numpy as np
    import scipy
    from scipy import special, stats
except ImportError as exc:  # pragma: no cover - exercised only in incomplete runtimes
    raise SystemExit(
        "execute_analysis.py requires numpy and scipy; install them in the active Python environment"
    ) from exc


SUPPORTED_METHODS = {
    "welch_ttest",
    "paired_ttest",
    "pearson_correlation",
    "simple_ols",
    "one_way_anova",
    "binomial_logistic_glm",
}
MISSING = {"", "na", "n/a", "nan", "none", "null", "."}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


_SCRIPTS = str(Path(__file__).resolve().parent)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
from measurement_io import load_rows, read_table  # noqa: E402


def numeric(value: Any, column: str, row_number: int) -> float | None:
    if value is None or str(value).strip().casefold() in MISSING:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"row {row_number}: {column} is not numeric: {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"row {row_number}: {column} must be finite")
    return number


def require_columns(rows: list[dict[str, Any]], columns: Iterable[str]) -> None:
    if not rows:
        raise ValueError("data table is empty")
    available = set().union(*(row.keys() for row in rows))
    missing = [column for column in columns if not column or column not in available]
    if missing:
        raise ValueError(f"data table is missing required columns: {sorted(set(missing))}")


def profile_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a deterministic, bounded EDA profile without guessing data types."""

    if not rows:
        raise ValueError("data table is empty")
    columns = sorted(set().union(*(row.keys() for row in rows)))
    summaries: list[dict[str, Any]] = []
    for column in columns:
        raw = [row.get(column) for row in rows]
        present = [value for value in raw if value is not None and str(value).strip().casefold() not in MISSING]
        numeric_values: list[float] = []
        non_numeric = 0
        for value in present:
            try:
                number = float(value)
            except (TypeError, ValueError):
                non_numeric += 1
                continue
            if math.isfinite(number):
                numeric_values.append(number)
            else:
                non_numeric += 1
        summary: dict[str, Any] = {
            "column": column,
            "rows": len(rows),
            "missing": len(raw) - len(present),
            "missing_rate": (len(raw) - len(present)) / len(raw),
            "unique_nonmissing": len({str(value) for value in present}),
            "numeric_parseable": len(numeric_values),
            "non_numeric_nonmissing": non_numeric,
        }
        if numeric_values and not non_numeric:
            values = np.asarray(numeric_values, dtype=float)
            quartiles = np.quantile(values, [0.25, 0.5, 0.75])
            summary["numeric_summary"] = {
                "min": float(np.min(values)),
                "q1": float(quartiles[0]),
                "median": float(quartiles[1]),
                "q3": float(quartiles[2]),
                "max": float(np.max(values)),
                "mean": float(np.mean(values)),
                "sd": float(np.std(values, ddof=1)) if len(values) > 1 else None,
            }
        summaries.append(summary)
    canonical_rows = [stable_json({key: row.get(key) for key in columns}) for row in rows]
    duplicate_rows = len(canonical_rows) - len(set(canonical_rows))
    return {
        "rows": len(rows),
        "columns": len(columns),
        "column_order": columns,
        "duplicate_full_rows": duplicate_rows,
        "column_profiles": summaries,
        "scope_note": "Descriptive profile only; inferred data types and design validity were not asserted.",
    }


def result_id_for(analysis: dict[str, Any], execution: dict[str, Any]) -> str:
    supplied = str(execution.get("result_id") or "").strip()
    if supplied:
        return supplied
    safe = re.sub(r"[^A-Za-z0-9._:-]+", "-", str(analysis["analysis_id"])).strip("-")
    return f"RES-{safe}"


def _direction(estimate: float, positive_label: str) -> str:
    if estimate > 0:
        return f"higher_{positive_label}"
    if estimate < 0:
        return f"lower_{positive_label}"
    return "no_numeric_direction"


def _shapiro(values: np.ndarray, label: str) -> dict[str, Any]:
    if len(values) < 3:
        return {"check": f"shapiro_{label}", "result": "not_assessed", "reason": "fewer_than_3_values"}
    if len(values) > 5000:
        return {"check": f"shapiro_{label}", "result": "not_assessed", "n": len(values),
                "reason": "p_value_not_reliable_above_5000", "consequence": "inspect the full distribution and Q-Q plot"}
    scope = "all_values"
    if np.ptp(values) == 0:
        return {"check": f"shapiro_{label}", "result": "not_assessed", "reason": "constant_values"}
    statistic, p_value = stats.shapiro(values)
    return {
        "check": f"shapiro_{label}",
        "result": "possible_non_normality" if p_value < 0.05 else "no_strong_departure_detected",
        "statistic": float(statistic),
        "p_value": float(p_value),
        "scope": scope,
        "consequence": "inspect distribution and sensitivity analysis; do not treat this test as an automatic model selector",
    }


def _ci(estimate: float, standard_error: float, df: float, level: float) -> dict[str, float]:
    critical = float(stats.t.ppf(0.5 + level / 2.0, df))
    return {
        "level": level,
        "lower": estimate - critical * standard_error,
        "upper": estimate + critical * standard_error,
    }


def _unit_counts(
    rows: list[dict[str, Any]],
    unit_column: str,
    selected_indices: list[int],
    *,
    paired: bool = False,
) -> tuple[int, int]:
    identifiers = [str(rows[index].get(unit_column, "")).strip() for index in selected_indices]
    if any(identifier.casefold() in MISSING for identifier in identifiers):
        raise ValueError(f"{unit_column} contains missing experimental-unit identifiers")
    unique = set(identifiers)
    if not paired and len(unique) != len(identifiers):
        raise ValueError(
            "multiple observations were found for an experimental unit; aggregate technical replicates "
            "according to the frozen contract before execution"
        )
    return len(unique), len(identifiers)


def execute_welch(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    value_column = str(execution.get("value_column") or "")
    group_column = str(execution.get("group_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or "")
    reference = str(execution.get("reference_group") or "")
    comparison = str(execution.get("comparison_group") or "")
    require_columns(rows, [value_column, group_column, unit_column])
    if not reference or not comparison or reference == comparison:
        raise ValueError("Welch t test requires distinct reference_group and comparison_group")

    values: dict[str, list[tuple[int, float]]] = {reference: [], comparison: []}
    excluded: list[int] = []
    for index, row in enumerate(rows):
        group = str(row.get(group_column, "")).strip()
        if group not in values:
            continue
        number = numeric(row.get(value_column), value_column, index + 2)
        if number is None:
            excluded.append(index + 2)
            continue
        values[group].append((index, number))
    if min(map(len, values.values())) < 2:
        raise ValueError("Welch t test requires at least two complete experimental units per group")
    selected = [index for pairs in values.values() for index, _ in pairs]
    unit_count, observation_count = _unit_counts(rows, unit_column, selected)
    ref = np.asarray(sorted(number for _, number in values[reference]), dtype=float)
    comp = np.asarray(sorted(number for _, number in values[comparison]), dtype=float)
    mean_ref = float(np.mean(ref))
    mean_comp = float(np.mean(comp))
    estimate = mean_comp - mean_ref
    var_ref = float(np.var(ref, ddof=1)) if np.ptp(ref) else 0.0
    var_comp = float(np.var(comp, ddof=1)) if np.ptp(comp) else 0.0
    se2_ref = var_ref / len(ref)
    se2_comp = var_comp / len(comp)
    standard_error = math.sqrt(se2_ref + se2_comp)
    if standard_error == 0:
        raise ValueError("Welch t test is undefined because both groups have zero variance")
    df = (se2_ref + se2_comp) ** 2 / (
        (se2_ref**2) / (len(ref) - 1) + (se2_comp**2) / (len(comp) - 1)
    )
    statistic = estimate / standard_error
    p_value = float(2 * stats.t.sf(abs(statistic), df))
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")

    pooled_denominator = len(ref) + len(comp) - 2
    pooled_sd = math.sqrt(
        ((len(ref) - 1) * var_ref + (len(comp) - 1) * var_comp) / pooled_denominator
    )
    cohen_d = estimate / pooled_sd if pooled_sd else None
    correction = 1 - 3 / (4 * (len(ref) + len(comp)) - 9)
    hedges_g = cohen_d * correction if cohen_d is not None else None
    with np.errstate(invalid="ignore", divide="ignore"):
        levene_stat, levene_p = stats.levene(ref, comp, center="median")
    levene_ok = math.isfinite(levene_stat) and math.isfinite(levene_p)
    mw = stats.mannwhitneyu(comp, ref, alternative="two-sided")
    diagnostics = [
        _shapiro(ref, f"{reference}"),
        _shapiro(comp, f"{comparison}"),
        {
            "check": "levene_median",
            "result": "not_estimable" if not levene_ok else
                      "variance_difference_flag" if levene_p < 0.05 else "no_strong_variance_difference_detected",
            "statistic": float(levene_stat) if levene_ok else None,
            "p_value": float(levene_p) if levene_ok else None,
            "consequence": "Welch inference remains primary; inspect group distributions and influential values",
        },
    ]
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": analysis["effect_measure"],
        "estimate": estimate,
        "unit": execution.get("unit") or "not_specified",
        "direction": _direction(estimate, f"in_{comparison}_versus_{reference}"),
        "ci": _ci(estimate, standard_error, df, level),
        "p_value": p_value,
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": unit_count, "observations": observation_count},
        "diagnostics": diagnostics,
        "sensitivity_analyses": [{
            "analysis_id": f"{analysis['analysis_id']}-MWU",
            "method": "mann_whitney_u_two_sided",
            "statistic": float(mw.statistic),
            "p_value": float(mw.pvalue),
        }],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "welch_ttest",
        "test_statistic": statistic,
        "degrees_of_freedom": df,
        "standard_error": standard_error,
        "group_summaries": {
            reference: {"n": len(ref), "mean": mean_ref, "sd": math.sqrt(var_ref)},
            comparison: {"n": len(comp), "mean": mean_comp, "sd": math.sqrt(var_comp)},
        },
        "effect_sizes": {"cohen_d": cohen_d, "hedges_g": hedges_g},
        "execution_binding": {
            "value_column": value_column,
            "group_column": group_column,
            "experimental_unit_column": unit_column,
            "reference_group": reference,
            "comparison_group": comparison,
        },
        "verification_scope": "deterministic_numeric_execution_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "welch_ttest",
        "rows_input": len(rows),
        "rows_used": observation_count,
        "excluded_source_rows": excluded,
        "columns": {
            "value": value_column,
            "group": group_column,
            "experimental_unit": unit_column,
        },
        "groups": {"reference": reference, "comparison": comparison},
    }
    return result, run


def execute_paired(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    value_column = str(execution.get("value_column") or "")
    condition_column = str(execution.get("condition_column") or execution.get("group_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or execution.get("pair_id_column") or "")
    reference = str(execution.get("reference_group") or "")
    comparison = str(execution.get("comparison_group") or "")
    require_columns(rows, [value_column, condition_column, unit_column])
    if not reference or not comparison or reference == comparison:
        raise ValueError("Paired t test requires distinct reference_group and comparison_group")
    pairs: dict[str, dict[str, tuple[int, float]]] = {}
    excluded: list[int] = []
    for index, row in enumerate(rows):
        condition = str(row.get(condition_column, "")).strip()
        if condition not in {reference, comparison}:
            continue
        unit = str(row.get(unit_column, "")).strip()
        if unit.casefold() in MISSING:
            raise ValueError(f"row {index + 2}: missing paired experimental-unit identifier")
        number = numeric(row.get(value_column), value_column, index + 2)
        if number is None:
            excluded.append(index + 2)
            continue
        if condition in pairs.setdefault(unit, {}):
            raise ValueError(f"paired unit {unit!r} has duplicate observations for {condition!r}")
        pairs[unit][condition] = (index, number)
    complete_ids = sorted(unit for unit, values in pairs.items() if set(values) == {reference, comparison})
    incomplete = sorted(set(pairs) - set(complete_ids))
    if len(complete_ids) < 2:
        raise ValueError("Paired t test requires at least two complete pairs")
    ref = np.asarray([pairs[unit][reference][1] for unit in complete_ids], dtype=float)
    comp = np.asarray([pairs[unit][comparison][1] for unit in complete_ids], dtype=float)
    # Calculate contrasts on the decimal scale before ranking them. Binary
    # subtraction of e.g. 0.3-0.2 and 0.2-0.1 can break a genuine tie.
    from decimal import Decimal
    differences = np.array([float(Decimal(str(b)) - Decimal(str(a))) for b, a in zip(comp, ref)])
    if not np.ptp(differences):
        raise ValueError("Paired t test is undefined because all pair differences are identical")
    estimate = float(np.mean(differences))
    sd_difference = float(np.std(differences, ddof=1))
    standard_error = sd_difference / math.sqrt(len(differences))
    if standard_error == 0:
        raise ValueError("Paired t test is undefined because all pair differences are identical")
    df = float(len(differences) - 1)
    statistic = estimate / standard_error
    p_value = float(2 * stats.t.sf(abs(statistic), df))
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")
    try:
        sensitivity = stats.wilcoxon(differences, alternative="two-sided")
        sensitivity_record: dict[str, Any] = {
            "analysis_id": f"{analysis['analysis_id']}-WILCOXON",
            "method": "wilcoxon_signed_rank_two_sided",
            "statistic": float(sensitivity.statistic),
            "p_value": float(sensitivity.pvalue),
        }
    except ValueError as exc:
        sensitivity_record = {
            "analysis_id": f"{analysis['analysis_id']}-WILCOXON",
            "method": "wilcoxon_signed_rank_two_sided",
            "status": "not_assessed",
            "reason": str(exc),
        }
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": analysis["effect_measure"],
        "estimate": estimate,
        "unit": execution.get("unit") or "not_specified",
        "direction": _direction(estimate, f"in_{comparison}_versus_{reference}"),
        "ci": _ci(estimate, standard_error, df, level),
        "p_value": p_value,
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": len(complete_ids), "observations": 2 * len(complete_ids)},
        "diagnostics": [_shapiro(np.sort(differences), "paired_differences")],
        "sensitivity_analyses": [sensitivity_record],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "paired_ttest",
        "test_statistic": statistic,
        "degrees_of_freedom": df,
        "standard_error": standard_error,
        "pair_difference_sd": sd_difference,
        "paired_changes": {
            "increased": int(np.sum(differences > 0)),
            "unchanged": int(np.sum(differences == 0)),
            "decreased": int(np.sum(differences < 0)),
            "minimum": float(np.min(differences)),
            "median": float(np.median(differences)),
            "maximum": float(np.max(differences)),
        },
        "group_summaries": {
            reference: {"n": len(ref), "mean": float(np.mean(ref)), "sd": float(np.std(ref, ddof=1))},
            comparison: {"n": len(comp), "mean": float(np.mean(comp)), "sd": float(np.std(comp, ddof=1))},
        },
        "effect_sizes": {"cohen_dz": estimate / sd_difference if sd_difference else None},
        "execution_binding": {
            "value_column": value_column,
            "condition_column": condition_column,
            "experimental_unit_column": unit_column,
            "reference_group": reference,
            "comparison_group": comparison,
        },
        "verification_scope": "deterministic_numeric_execution_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "paired_ttest",
        "rows_input": len(rows),
        "rows_used": 2 * len(complete_ids),
        "complete_pair_ids": complete_ids,
        "incomplete_pair_ids_excluded": incomplete,
        "excluded_source_rows": excluded,
        "columns": {
            "value": value_column,
            "condition": condition_column,
            "experimental_unit": unit_column,
        },
        "groups": {"reference": reference, "comparison": comparison},
    }
    return result, run


def _complete_xy(
    rows: list[dict[str, Any]], x_column: str, y_column: str, unit_column: str
) -> tuple[np.ndarray, np.ndarray, list[int], list[int]]:
    require_columns(rows, [x_column, y_column, unit_column])
    selected: list[int] = []
    excluded: list[int] = []
    x_values: list[float] = []
    y_values: list[float] = []
    for index, row in enumerate(rows):
        x = numeric(row.get(x_column), x_column, index + 2)
        y = numeric(row.get(y_column), y_column, index + 2)
        if x is None or y is None:
            excluded.append(index + 2)
            continue
        selected.append(index)
        x_values.append(x)
        y_values.append(y)
    _unit_counts(rows, unit_column, selected)
    if len(selected) < 4:
        raise ValueError("Correlation and simple OLS require at least four complete experimental units")
    x_array = np.asarray(x_values, dtype=float)
    y_array = np.asarray(y_values, dtype=float)
    if np.ptp(x_array) == 0 or np.ptp(y_array) == 0:
        raise ValueError("Correlation and simple OLS require variation in both variables")
    return x_array, y_array, selected, excluded


def execute_pearson(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    x_column = str(execution.get("x_column") or "")
    y_column = str(execution.get("y_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or "")
    x, y, selected, excluded = _complete_xy(rows, x_column, y_column, unit_column)
    statistic = stats.pearsonr(x, y)
    estimate = float(statistic.statistic)
    p_value = float(statistic.pvalue)
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")
    # Fisher-z interval; clipping avoids infinities for near-perfect sampled r.
    clipped = max(-0.999999999999, min(0.999999999999, estimate))
    z = math.atanh(clipped)
    z_critical = float(stats.norm.ppf(0.5 + level / 2))
    z_se = 1 / math.sqrt(len(x) - 3)
    ci = {
        "level": level,
        "lower": math.tanh(z - z_critical * z_se),
        "upper": math.tanh(z + z_critical * z_se),
    }
    spearman = stats.spearmanr(x, y)
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": analysis["effect_measure"],
        "estimate": estimate,
        "unit": execution.get("unit") or "unitless",
        "direction": "positive_association" if estimate > 0 else "negative_association" if estimate < 0 else "no_numeric_direction",
        "ci": ci,
        "p_value": p_value,
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": len(selected), "observations": len(selected)},
        "diagnostics": [
            {"check": "linearity", "result": "requires_visual_inspection", "consequence": "inspect scatter and residual structure"},
            {"check": "influential_points", "result": "requires_visual_inspection", "consequence": "inspect sensitivity to influential observations"},
        ],
        "sensitivity_analyses": [{
            "analysis_id": f"{analysis['analysis_id']}-SPEARMAN",
            "method": "spearman_rank_correlation",
            "estimate": float(spearman.statistic),
            "p_value": float(spearman.pvalue),
        }],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "pearson_correlation",
        "execution_binding": {
            "x_column": x_column,
            "y_column": y_column,
            "experimental_unit_column": unit_column,
        },
        "verification_scope": "deterministic_numeric_execution_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "pearson_correlation",
        "rows_input": len(rows),
        "rows_used": len(selected),
        "excluded_source_rows": excluded,
        "columns": {"x": x_column, "y": y_column, "experimental_unit": unit_column},
    }
    return result, run


def execute_ols(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    x_column = str(execution.get("x_column") or "")
    y_column = str(execution.get("y_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or "")
    x, y, selected, excluded = _complete_xy(rows, x_column, y_column, unit_column)
    fitted = stats.linregress(x, y)
    estimate = float(fitted.slope)
    standard_error = float(fitted.stderr)
    df = float(len(x) - 2)
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")
    residuals = y - (float(fitted.intercept) + estimate * x)
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": analysis["effect_measure"],
        "estimate": estimate,
        "unit": execution.get("unit") or "outcome_units_per_predictor_unit",
        "direction": "positive_slope" if estimate > 0 else "negative_slope" if estimate < 0 else "zero_slope",
        "ci": _ci(estimate, standard_error, df, level),
        "p_value": float(fitted.pvalue),
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": len(selected), "observations": len(selected)},
        "diagnostics": [
            _shapiro(np.sort(residuals), "ols_residuals"),
            {"check": "homoscedasticity", "result": "requires_residual_plot_inspection", "consequence": "consider robust or transformed sensitivity analysis if violated"},
            {"check": "influential_points", "result": "requires_influence_inspection", "consequence": "report sensitivity to influential observations"},
        ],
        "sensitivity_analyses": [],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "simple_ols",
        "intercept": float(fitted.intercept),
        "intercept_standard_error": float(fitted.intercept_stderr),
        "r_squared": float(fitted.rvalue**2),
        "standard_error": standard_error,
        "degrees_of_freedom": df,
        "execution_binding": {
            "x_column": x_column,
            "y_column": y_column,
            "experimental_unit_column": unit_column,
        },
        "verification_scope": "deterministic_numeric_execution_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "simple_ols",
        "rows_input": len(rows),
        "rows_used": len(selected),
        "excluded_source_rows": excluded,
        "columns": {"x": x_column, "y": y_column, "experimental_unit": unit_column},
    }
    return result, run


def _eta_squared(groups: list[np.ndarray]) -> float:
    combined = np.concatenate(groups)
    grand_mean = float(np.mean(combined))
    between = sum(len(group) * (float(np.mean(group)) - grand_mean) ** 2 for group in groups)
    total = float(np.sum((combined - grand_mean) ** 2))
    if total <= 0:
        raise ValueError("one-way ANOVA requires non-zero total outcome variation")
    return float(between / total)


def execute_one_way_anova(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run an independent-units, fixed one-factor omnibus ANOVA.

    This is deliberately not a repeated-measures, factorial, covariate-adjusted,
    mixed, or clustered ANOVA implementation.
    """

    if str(analysis.get("effect_measure")) != "eta_squared":
        raise ValueError("one_way_anova requires effect_measure='eta_squared'")
    value_column = str(execution.get("value_column") or "")
    group_column = str(execution.get("group_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or "")
    group_order = [str(item) for item in execution.get("group_order", [])]
    require_columns(rows, [value_column, group_column, unit_column])
    if len(group_order) < 3 or len(group_order) != len(set(group_order)) or any(not item for item in group_order):
        raise ValueError("one_way_anova requires a unique group_order with at least three groups")
    for forbidden in ("subject_column", "cluster_column", "block_column", "covariate_columns", "within_factor"):
        if execution.get(forbidden) not in (None, "", []):
            raise ValueError(f"one_way_anova does not support {forbidden}; route to a design-appropriate provider")

    values: dict[str, list[tuple[int, float]]] = {group: [] for group in group_order}
    excluded: list[int] = []
    unlisted: set[str] = set()
    for index, row in enumerate(rows):
        group = str(row.get(group_column, "")).strip()
        number = numeric(row.get(value_column), value_column, index + 2)
        if number is None:
            excluded.append(index + 2)
            continue
        if group not in values:
            unlisted.add(group or "<missing>")
            continue
        values[group].append((index, number))
    if unlisted:
        raise ValueError(
            "one_way_anova found finite outcomes in groups absent from group_order: "
            f"{sorted(unlisted)}; freeze the exact analysis population instead of dropping them silently"
        )
    if any(len(group_values) < 2 for group_values in values.values()):
        raise ValueError("one_way_anova requires at least two complete independent units per group")
    selected = [index for group_values in values.values() for index, _ in group_values]
    unit_count, observation_count = _unit_counts(rows, unit_column, selected)
    arrays = [np.asarray([number for _, number in values[group]], dtype=float) for group in group_order]
    if not any(np.ptp(group) > 0 for group in arrays):
        raise ValueError("one_way_anova needs nonzero within-group variability")
    omnibus = stats.f_oneway(*arrays)
    estimate = _eta_squared(arrays)
    df_between = float(len(arrays) - 1)
    df_within = float(observation_count - len(arrays))

    iterations = int(execution.get("bootstrap_iterations", 2000))
    seed = int(execution.get("bootstrap_seed", 20260815))
    if not 200 <= iterations <= 10000:
        raise ValueError("bootstrap_iterations must be between 200 and 10000")
    rng = np.random.default_rng(seed)
    boot = np.empty(iterations, dtype=float)
    for index in range(iterations):
        sampled = [rng.choice(group, size=len(group), replace=True) for group in arrays]
        try:
            boot[index] = _eta_squared(sampled)
        except ValueError:
            boot[index] = 0.0
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")
    alpha = 1 - level
    lower, upper = np.quantile(boot, [alpha / 2, 1 - alpha / 2])
    lower = min(float(lower), estimate)
    upper = max(float(upper), estimate)

    combined = np.concatenate(arrays)
    fitted_means = np.concatenate([
        np.full(len(group), float(np.mean(group)), dtype=float) for group in arrays
    ])
    residuals = combined - fitted_means
    with np.errstate(invalid="ignore", divide="ignore"):
        levene = stats.levene(*arrays, center="median")
    levene_ok = math.isfinite(levene.statistic) and math.isfinite(levene.pvalue)
    kruskal = stats.kruskal(*arrays)
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": "eta_squared",
        "estimate": estimate,
        "unit": "proportion_of_total_variance",
        "direction": "non_directional_omnibus_group_effect",
        "ci": {"level": level, "lower": lower, "upper": upper},
        "p_value": float(omnibus.pvalue),
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": unit_count, "observations": observation_count},
        "diagnostics": [
            _shapiro(np.sort(residuals), "anova_residuals"),
            {
                "check": "levene_median",
                "result": "not_estimable" if not levene_ok else
                          "variance_difference_flag" if levene.pvalue < 0.05 else "no_strong_variance_difference_detected",
                "statistic": float(levene.statistic) if levene_ok else None,
                "p_value": float(levene.pvalue) if levene_ok else None,
                "consequence": "If variances materially differ, use a justified heteroscedastic or robust provider; this executor does not relabel the model.",
            },
        ],
        "sensitivity_analyses": [{
            "analysis_id": f"{analysis['analysis_id']}-KRUSKAL",
            "method": "kruskal_wallis",
            "statistic": float(kruskal.statistic),
            "p_value": float(kruskal.pvalue),
        }],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "one_way_anova",
        "test_statistic": float(omnibus.statistic),
        "degrees_of_freedom": {"between": df_between, "within": df_within},
        "group_summaries": {
            group: {
                "n": len(array),
                "mean": float(np.mean(array)),
                "sd": float(np.std(array, ddof=1)),
            }
            for group, array in zip(group_order, arrays)
        },
        "interval_method": {
            "name": "stratified_percentile_bootstrap",
            "iterations": iterations,
            "seed": seed,
            "resampling_unit": "experimental_unit_within_group",
        },
        "execution_binding": {
            "value_column": value_column,
            "group_column": group_column,
            "experimental_unit_column": unit_column,
            "group_order": group_order,
        },
        "verification_scope": "independent_one_factor_fixed_groups_numeric_execution_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "one_way_anova",
        "rows_input": len(rows),
        "rows_used": observation_count,
        "excluded_source_rows": excluded,
        "columns": {"value": value_column, "group": group_column, "experimental_unit": unit_column},
        "group_order": group_order,
        "model_boundary": "independent_units_one_factor_no_covariates_no_clustering_no_repeated_measures",
    }
    return result, run


def _fit_logistic(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Fit an unpenalized two-parameter logistic model with damped Newton steps."""

    mean_x = float(np.mean(x))
    sd_x = float(np.std(x, ddof=0))
    if not math.isfinite(sd_x) or sd_x <= 0:
        raise ValueError("binomial_logistic_glm requires a varying continuous predictor")
    z = (x - mean_x) / sd_x
    matrix = np.column_stack([np.ones(len(z)), z])
    event_rate = float(np.mean(y))
    beta = np.asarray([math.log(event_rate / (1 - event_rate)), 0.0], dtype=float)

    def log_likelihood(candidate: np.ndarray) -> float:
        eta = matrix @ candidate
        return float(np.sum(y * eta - np.logaddexp(0.0, eta)))

    converged = False
    iterations = 0
    for iterations in range(1, 101):
        eta = matrix @ beta
        probability = special.expit(eta)
        weights = probability * (1 - probability)
        if float(np.min(weights)) < 1e-14:
            raise ValueError("binomial_logistic_glm detected complete or quasi separation")
        information = matrix.T @ (weights[:, None] * matrix)
        score = matrix.T @ (y - probability)
        try:
            step = np.linalg.solve(information, score)
        except np.linalg.LinAlgError as exc:
            raise ValueError("binomial_logistic_glm information matrix is singular") from exc
        current = log_likelihood(beta)
        scale = 1.0
        candidate = beta + step
        while log_likelihood(candidate) < current and scale > 2 ** -20:
            scale /= 2
            candidate = beta + scale * step
        if scale <= 2 ** -20:
            raise ValueError("binomial_logistic_glm Newton step could not improve the likelihood")
        beta = candidate
        if float(np.max(np.abs(scale * step))) < 1e-10:
            converged = True
            break
    if not converged or float(np.max(np.abs(beta))) > 25:
        raise ValueError("binomial_logistic_glm did not converge to a finite non-separated maximum-likelihood estimate")

    probability = special.expit(matrix @ beta)
    weights = probability * (1 - probability)
    information = matrix.T @ (weights[:, None] * matrix)
    try:
        covariance_z = np.linalg.inv(information)
    except np.linalg.LinAlgError as exc:
        raise ValueError("binomial_logistic_glm covariance matrix is singular") from exc
    transform = np.asarray([[1.0, -mean_x / sd_x], [0.0, 1.0 / sd_x]])
    beta_raw = transform @ beta
    covariance_raw = transform @ covariance_z @ transform.T
    sqrt_weights = np.sqrt(weights)
    hat = (sqrt_weights[:, None] * matrix) @ covariance_z @ (sqrt_weights[:, None] * matrix).T
    diagnostics = {
        "iterations": iterations,
        "converged": converged,
        "predictor_center": mean_x,
        "predictor_scale": sd_x,
        "min_fitted_probability": float(np.min(probability)),
        "max_fitted_probability": float(np.max(probability)),
        "max_leverage": float(np.max(np.diag(hat))),
        "brier_score": float(np.mean((y - probability) ** 2)),
        "deviance": float(2 * np.sum(np.logaddexp(0.0, matrix @ beta) - y * (matrix @ beta))),
    }
    return beta_raw, covariance_raw, diagnostics


def execute_binomial_logistic_glm(
    rows: list[dict[str, Any]], analysis: dict[str, Any], execution: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run a binary GLM with one continuous predictor and independent units."""

    if str(analysis.get("effect_measure")) != "log_odds_ratio_per_unit":
        raise ValueError("binomial_logistic_glm requires effect_measure='log_odds_ratio_per_unit'")
    outcome_column = str(execution.get("outcome_column") or "")
    predictor_column = str(execution.get("predictor_column") or "")
    unit_column = str(execution.get("experimental_unit_column") or "")
    event_value = str(execution.get("event_value") if execution.get("event_value") is not None else "")
    non_event_value = str(execution.get("non_event_value") if execution.get("non_event_value") is not None else "")
    require_columns(rows, [outcome_column, predictor_column, unit_column])
    if not event_value or not non_event_value or event_value == non_event_value:
        raise ValueError("binomial_logistic_glm requires distinct event_value and non_event_value")
    for forbidden in (
        "predictor_columns", "covariate_columns", "cluster_column", "weights_column",
        "offset_column", "random_effects", "strata_column",
    ):
        if execution.get(forbidden) not in (None, "", []):
            raise ValueError(
                f"binomial_logistic_glm supports exactly one unweighted continuous predictor and does not support {forbidden}"
            )

    selected: list[int] = []
    excluded: list[int] = []
    x_values: list[float] = []
    y_values: list[float] = []
    unknown_outcomes: set[str] = set()
    for index, row in enumerate(rows):
        raw_outcome = row.get(outcome_column)
        raw_predictor = row.get(predictor_column)
        if raw_outcome is None or str(raw_outcome).strip().casefold() in MISSING:
            excluded.append(index + 2)
            continue
        predictor = numeric(raw_predictor, predictor_column, index + 2)
        if predictor is None:
            excluded.append(index + 2)
            continue
        outcome = str(raw_outcome).strip()
        if outcome not in {event_value, non_event_value}:
            unknown_outcomes.add(outcome)
            continue
        selected.append(index)
        x_values.append(predictor)
        y_values.append(1.0 if outcome == event_value else 0.0)
    if unknown_outcomes:
        raise ValueError(
            "binomial_logistic_glm found outcomes outside the declared binary coding: "
            f"{sorted(unknown_outcomes)}"
        )
    unit_count, observation_count = _unit_counts(rows, unit_column, selected)
    events = int(sum(y_values))
    non_events = observation_count - events
    if observation_count < 20 or min(events, non_events) < 5:
        raise ValueError(
            "binomial_logistic_glm requires at least 20 complete independent units and at least five events and non-events; "
            "small-sample or penalized inference must be routed elsewhere"
        )
    x = np.asarray(x_values, dtype=float)
    y = np.asarray(y_values, dtype=float)
    beta, covariance, fit = _fit_logistic(x, y)
    estimate = float(beta[1])
    standard_error = math.sqrt(float(covariance[1, 1]))
    if not math.isfinite(standard_error) or standard_error <= 0:
        raise ValueError("binomial_logistic_glm produced an invalid slope standard error")
    level = float(execution.get("confidence_level", 0.95))
    if not 0 < level < 1:
        raise ValueError("confidence_level must lie between 0 and 1")
    critical = float(stats.norm.ppf(0.5 + level / 2))
    lower = estimate - critical * standard_error
    upper = estimate + critical * standard_error
    statistic = estimate / standard_error
    p_value = float(2 * stats.norm.sf(abs(statistic)))

    event_rate = events / observation_count
    null_deviance = float(
        -2 * (events * math.log(event_rate) + non_events * math.log(1 - event_rate))
    )
    likelihood_ratio = max(0.0, null_deviance - float(fit["deviance"]))
    odds_ratio = math.exp(estimate)
    result = {
        "result_id": result_id_for(analysis, execution),
        "analysis_id": analysis["analysis_id"],
        "outcome_id": analysis["outcome_ids"][0],
        "result_kind": "inferential",
        "analysis_population": analysis["analysis_population"],
        "effect_measure": "log_odds_ratio_per_unit",
        "estimate": estimate,
        "unit": execution.get("unit") or "log_odds_per_predictor_unit",
        "direction": "higher_event_odds_per_unit" if estimate > 0 else "lower_event_odds_per_unit" if estimate < 0 else "no_numeric_direction",
        "ci": {"level": level, "lower": lower, "upper": upper},
        "p_value": p_value,
        "multiplicity_status": "pending_execution_family_reconciliation",
        "n": {"experimental_units": unit_count, "observations": observation_count},
        "diagnostics": [
            {
                "check": "maximum_likelihood_convergence_and_separation",
                "result": "passed_bounded_checks",
                "iterations": fit["iterations"],
                "fitted_probability_range": [fit["min_fitted_probability"], fit["max_fitted_probability"]],
                "consequence": "No complete/quasi-separation signal crossed the executor boundary; domain model adequacy remains reviewable.",
            },
            {
                "check": "leverage",
                "result": "review_required" if fit["max_leverage"] > 0.5 else "no_extreme_leverage_flag",
                "max_leverage": fit["max_leverage"],
                "consequence": "Inspect influential units and prespecified sensitivity analyses.",
            },
            {
                "check": "events_per_parameter",
                "result": "bounded_minimum_passed",
                "events": events,
                "non_events": non_events,
                "parameters": 2,
                "consequence": "This threshold is an execution guardrail, not a universal adequacy guarantee.",
            },
        ],
        "sensitivity_analyses": [],
        "source_anchor": "analysis-run.json#/analyses/" + str(execution["_run_index"]),
        "status": "verified",
        "method": "binomial_logistic_glm",
        "test_statistic": statistic,
        "standard_error": standard_error,
        "intercept": float(beta[0]),
        "intercept_standard_error": math.sqrt(float(covariance[0, 0])),
        "odds_ratio": odds_ratio,
        "odds_ratio_ci": {"level": level, "lower": math.exp(lower), "upper": math.exp(upper)},
        "likelihood_ratio": {
            "statistic": likelihood_ratio,
            "df": 1,
            "p_value": float(stats.chi2.sf(likelihood_ratio, 1)),
            "null_deviance": null_deviance,
            "residual_deviance": fit["deviance"],
        },
        "brier_score": fit["brier_score"],
        "execution_binding": {
            "outcome_column": outcome_column,
            "predictor_column": predictor_column,
            "experimental_unit_column": unit_column,
            "event_value": event_value,
            "non_event_value": non_event_value,
        },
        "verification_scope": "independent_units_one_continuous_predictor_unweighted_binomial_glm_only",
    }
    run = {
        "analysis_id": analysis["analysis_id"],
        "result_id": result["result_id"],
        "method": "binomial_logistic_glm",
        "rows_input": len(rows),
        "rows_used": observation_count,
        "excluded_source_rows": excluded,
        "columns": {"outcome": outcome_column, "predictor": predictor_column, "experimental_unit": unit_column},
        "outcome_coding": {"event": event_value, "non_event": non_event_value},
        "model_boundary": "binary_outcome_one_continuous_predictor_independent_unweighted_units",
    }
    return result, run


EXECUTORS = {
    "welch_ttest": execute_welch,
    "paired_ttest": execute_paired,
    "pearson_correlation": execute_pearson,
    "simple_ols": execute_ols,
    "one_way_anova": execute_one_way_anova,
    "binomial_logistic_glm": execute_binomial_logistic_glm,
}


def _holm(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=p_values.__getitem__)
    adjusted = [0.0] * len(p_values)
    running = 0.0
    total = len(p_values)
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (total - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def _benjamini_hochberg(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=p_values.__getitem__, reverse=True)
    adjusted = [0.0] * len(p_values)
    running = 1.0
    total = len(p_values)
    for reverse_rank, index in enumerate(order):
        rank = total - reverse_rank
        running = min(running, p_values[index] * total / rank)
        adjusted[index] = min(1.0, running)
    return adjusted


def apply_multiplicity(results: list[dict[str, Any]], analyses: list[dict[str, Any]]) -> None:
    analysis_by_id = {str(item["analysis_id"]): item for item in analyses}
    families: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        analysis = analysis_by_id[result["analysis_id"]]
        family = str(analysis.get("multiplicity_family") or "unspecified")
        families.setdefault(family, []).append(result)
    for family, members in families.items():
        methods = {
            str(analysis_by_id[item["analysis_id"]].get("execution", {}).get("multiplicity_method") or "none")
            for item in members
        }
        if len(methods) != 1:
            raise ValueError(f"multiplicity family {family!r} uses inconsistent correction methods: {sorted(methods)}")
        method = methods.pop()
        if len(members) == 1:
            members[0]["raw_p_value"] = members[0]["p_value"]
            members[0]["multiplicity_status"] = f"single_test_in_family:{family}"
            continue
        if method not in {"holm", "benjamini_hochberg"}:
            raise ValueError(
                f"multiplicity family {family!r} contains {len(members)} executed tests; "
                "set execution.multiplicity_method to holm or benjamini_hochberg"
            )
        raw = [float(item["p_value"]) for item in members]
        adjusted = _holm(raw) if method == "holm" else _benjamini_hochberg(raw)
        for item, raw_p, adjusted_p in zip(members, raw, adjusted):
            item["raw_p_value"] = raw_p
            item["p_value"] = adjusted_p
            item["multiplicity_status"] = f"{method}_adjusted_within:{family};m={len(members)}"


def _dependency_declared(value: Any) -> bool:
    if value in (None, False, 0, "", [], {}):
        return False
    if isinstance(value, str) and value.strip().casefold() in {"none", "no", "not_applicable", "independent"}:
        return False
    return True


def _contrast_units(execution, result, run_entry):
    """Separate a measurement scale from the unit of its difference; never rescale values."""
    if execution["method"] not in {"welch_ttest", "paired_ttest"}:
        if "effect_unit" in execution:
            raise ValueError("effect_unit is supported only for two-group mean differences")
        return
    measured = execution.get("unit") or "not_specified"
    if not isinstance(measured, str):
        raise ValueError("measurement unit must be a string")
    percent = measured.strip().casefold() in {"%", "％", "percent", "percentage", "百分比"}
    effect = execution.get("effect_unit", "percentage points" if percent else measured)
    if not isinstance(effect, str) or not effect.strip():
        raise ValueError("effect_unit must name the unit of the mean difference")
    if percent:
        if effect.strip().casefold() not in {"pp", "percentage points", "percentage point", "个百分点", "百分点"}:
            raise ValueError("differences of percent readings require percentage points, not relative percent")
    elif effect != measured:
        raise ValueError("effect_unit cannot change the measurement scale; convert values before analysis")
    result.update(measurement_unit=measured, effect_unit=effect, unit=effect)
    # The sign refers to comparison minus reference, not to benefit or causation.
    # Keep the wording in the result registry so reversing the contrast also
    # updates downstream titles and presenter notes, including saved templates.
    low, high = result["ci"]["lower"], result["ci"]["upper"]
    if low > 0:
        position, title, reading = "above_zero", "均值差的置信区间完全高于零", "按这一比较方向，区间内的差值均为正。"
    elif high < 0:
        position, title, reading = "below_zero", "均值差的置信区间完全低于零", "按这一比较方向，区间内的差值均为负。"
    else:
        position, title = "includes_zero", "均值差的置信区间包含零"
        reading = "现有数据尚不能确定差异方向，也不能由此认定两者等效。"
    result["contrast_summary"] = {"interval_position": position, "title_zh": title, "reading_zh": reading}
    run_entry.update(measurement_unit=measured, effect_unit=effect)


def _check_unit_table(table, contract, contract_path, analyses):
    linked = table.get("analysis_contract") or {}
    if table.get("study_id") != contract["study_id"] or linked.get("contract_id") != contract["contract_id"]:
        raise ValueError("unit table references another study or contract")
    if linked.get("status") not in {"frozen", "amended"} or linked.get("sha256") != sha256_file(contract_path):
        raise ValueError("unit table must link to this exact frozen or amended contract")
    for analysis in analyses:
        spec = analysis["execution"]
        if analysis["outcome_ids"] != [table["outcome_id"]] or spec.get("unit") != table["unit"]:
            raise ValueError("unit table outcome or measurement unit mismatch")
        expected = "paired_ttest" if table["design"] == "paired" else "welch_ttest"
        if spec["method"] != expected:
            raise ValueError("unit table design does not match the requested test")
        if spec.get("reference_group") != table["effect_order"]["reference"] or spec.get("comparison_group") != table["effect_order"]["comparison"]:
            raise ValueError("unit table contrast order mismatch")
        mapping = dict(spec)
        if expected == "paired_ttest":
            mapping["group_column"] = spec.get("condition_column") or spec.get("group_column")
            mapping["experimental_unit_column"] = spec.get("experimental_unit_column") or spec.get("pair_id_column")
        if any(mapping.get(k) != table["mapping"].get(k) for k in ("experimental_unit_column","group_column","value_column")):
            raise ValueError("unit table columns differ from the declared analysis")
        if spec.get("technical_replicate_aggregation") not in (None, table["aggregation"]):
            raise ValueError("unit table aggregation method differs from the contract")


def execute(
    data_path: Path,
    contract_path: Path,
    *,
    analysis_ids: set[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    data_path = data_path.resolve()
    contract_path = contract_path.resolve()
    if not data_path.is_file() or not contract_path.is_file():
        raise ValueError("data and analysis contract must both be existing local files")
    contract = json.loads(contract_path.read_text(encoding="utf-8-sig"))
    if not isinstance(contract, dict):
        raise ValueError("analysis contract must be a JSON object")
    if contract.get("design_stage") not in {"frozen", "amended"}:
        raise ValueError("execute only a frozen or amended analysis contract")
    if not contract.get("contract_id") or not contract.get("study_id"):
        raise ValueError("analysis contract requires contract_id and study_id")
    outcome_ids = {
        str(item.get("outcome_id")) for item in contract.get("outcomes", []) if isinstance(item, dict)
    }
    design = contract.get("design") if isinstance(contract.get("design"), dict) else {}
    has_clustered_design = _dependency_declared(design.get("clusters")) or _dependency_declared(design.get("nesting"))
    has_repeated_design = _dependency_declared(design.get("repeated_measures"))
    selected_analyses: list[dict[str, Any]] = []
    for analysis in contract.get("analyses", []):
        if not isinstance(analysis, dict):
            continue
        analysis_id = str(analysis.get("analysis_id") or "")
        if analysis_ids is not None and analysis_id not in analysis_ids:
            continue
        execution = analysis.get("execution")
        if execution is None:
            continue
        if not isinstance(execution, dict):
            raise ValueError(f"analysis {analysis_id}: execution must be an object")
        method = str(execution.get("method") or "")
        if method not in SUPPORTED_METHODS:
            raise ValueError(
                f"analysis {analysis_id}: unsupported execution method {method!r}; "
                f"supported methods are {sorted(SUPPORTED_METHODS)}"
            )
        if has_clustered_design:
            raise ValueError(
                f"analysis {analysis_id}: clustered or nested designs are outside this executor; "
                "use a provider that models the declared dependence structure"
            )
        if has_repeated_design and method != "paired_ttest":
            raise ValueError(
                f"analysis {analysis_id}: repeated measures are supported only for the exact two-condition paired_ttest core; "
                f"{method!r} cannot represent the declared dependence"
            )
        linked_outcomes = analysis.get("outcome_ids")
        if not isinstance(linked_outcomes, list) or len(linked_outcomes) != 1:
            raise ValueError(f"analysis {analysis_id}: this executor requires exactly one outcome_id")
        if str(linked_outcomes[0]) not in outcome_ids:
            raise ValueError(f"analysis {analysis_id}: unknown outcome ID {linked_outcomes[0]!r}")
        for required in ("analysis_population", "effect_measure", "multiplicity_family"):
            if not analysis.get(required):
                raise ValueError(f"analysis {analysis_id}: missing {required}")
        selected_analyses.append(analysis)
    if analysis_ids is not None:
        found = {str(item["analysis_id"]) for item in selected_analyses}
        if missing := analysis_ids - found:
            raise ValueError(f"requested analyses are missing or not executable: {sorted(missing)}")
    if not selected_analyses:
        raise ValueError("no analysis contains an executable execution block")

    selected_ids = {str(analysis.get("analysis_id") or "") for analysis in selected_analyses}
    execution_families = {
        str(analysis.get("multiplicity_family") or "") for analysis in selected_analyses
    }
    omitted_same_family = [
        str(analysis.get("analysis_id") or "")
        for analysis in contract.get("analyses", [])
        if isinstance(analysis, dict)
        and str(analysis.get("multiplicity_family") or "") in execution_families
        and str(analysis.get("analysis_id") or "") not in selected_ids
    ]
    if omitted_same_family:
        raise ValueError(
            "executed multiplicity families contain planned analyses without execution blocks: "
            f"{sorted(omitted_same_family)}; execute the complete family or amend the contract"
        )

    unit_table = None
    identifiers = {value for item in selected_analyses for name, value in item["execution"].items()
                   if name in {"group_column", "experimental_unit_column", "condition_column", "pair_id_column"}
                   and isinstance(value, str)}
    rows, source_options = read_table(data_path, sheet=contract.get("sheet"),
                                      excel_percent_scale=contract.get("excel_percent_scale"),
                                      identity_columns=identifiers)
    if data_path.suffix.lower() == ".json":
        document = json.loads(data_path.read_text(encoding="utf-8-sig"))
        if isinstance(document, dict) and document.get("bundle_type") == "experimental-unit-table":
            unit_table = document
            _check_unit_table(unit_table, contract, contract_path, selected_analyses)
    results: list[dict[str, Any]] = []
    run_entries: list[dict[str, Any]] = []
    seen_result_ids: set[str] = set()
    for run_index, analysis in enumerate(selected_analyses):
        execution = dict(analysis["execution"])
        execution["_run_index"] = run_index
        method = str(execution["method"])
        result, run_entry = EXECUTORS[method](rows, analysis, execution)
        _contrast_units(execution, result, run_entry)
        if result["result_id"] in seen_result_ids:
            raise ValueError(f"duplicate generated result ID: {result['result_id']}")
        seen_result_ids.add(result["result_id"])
        results.append(result)
        run_entries.append(run_entry)
    apply_multiplicity(results, selected_analyses)

    model_families = {str(analysis.get("multiplicity_family") or "") for analysis in selected_analyses}
    declared_families = {
        str(item.get("family_id") or item.get("multiplicity_family") or "")
        for item in contract.get("multiplicity_families", [])
        if isinstance(item, dict)
    }
    unknown_families = model_families - declared_families if declared_families else set()
    if unknown_families:
        raise ValueError(f"analyses reference undeclared multiplicity families: {sorted(unknown_families)}")

    data_hash = sha256_file(data_path)
    contract_hash = sha256_file(contract_path)
    code_hash = sha256_file(Path(__file__).resolve())
    run_digest = hashlib.sha256(
        (data_hash + contract_hash + code_hash + stable_json([item["analysis_id"] for item in selected_analyses])).encode("utf-8")
    ).hexdigest()
    run_id = f"RUN-{run_digest[:24].upper()}"
    registry = {
        "schema_version": "1.0",
        "study_id": contract["study_id"],
        "analysis_contract_id": contract["contract_id"],
        "registry_version": run_id,
        "results": results,
        "uses": [],
        "execution_provenance": {
            "run_id": run_id,
            "data_sha256": data_hash,
            "analysis_contract_sha256": contract_hash,
            "executor_sha256": code_hash,
        },
    }
    run_manifest = {
        "schema_version": "1.0",
        "run_id": run_id,
        "study_id": contract["study_id"],
        "analysis_contract_id": contract["contract_id"],
        "inputs": {
            "data": {"path": data_path.name, "sha256": data_hash, "rows": len(rows)},
            "analysis_contract": {"path": contract_path.name, "sha256": contract_hash},
            "executor": {"path": Path(__file__).name, "sha256": code_hash},
        },
        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "dataset_profile": profile_rows(rows),
        "analyses": run_entries,
        "result_registry": {"path": "result-registry.json", "sha256": "pending_write"},
        "scope_note": (
            "Numeric execution and lineage were checked. Design validity, scientific interpretation, "
            "and domain adequacy still require review."
        ),
    }
    if source_options:
        registry["execution_provenance"]["worksheet"] = source_options
        run_manifest["inputs"]["data"]["worksheet"] = source_options
    if unit_table:
        summary = {k: unit_table.get(k) for k in ("experiment_id", "data_sha256", "handoff_sha256", "counts", "aggregation", "design")}
        run_manifest["unit_preparation"] = summary
        registry["execution_provenance"]["unit_preparation"] = summary
    return registry, run_manifest


def write_outputs(registry: dict[str, Any], run_manifest: dict[str, Any], output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    registry_path = output_dir / "result-registry.json"
    run_path = output_dir / "analysis-run.json"
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    run_manifest["result_registry"]["sha256"] = sha256_file(registry_path)
    run_path.write_text(json.dumps(run_manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return {"registry": registry_path, "run": run_path}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--analysis-id", action="append", dest="analysis_ids")
    args = parser.parse_args()
    try:
        registry, run_manifest = execute(
            args.data,
            args.contract,
            analysis_ids=set(args.analysis_ids) if args.analysis_ids else None,
        )
        paths = write_outputs(registry, run_manifest, args.output_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({
        "valid": True,
        "run_id": run_manifest["run_id"],
        "analyses_executed": len(run_manifest["analyses"]),
        "result_registry": str(paths["registry"]),
        "analysis_run": str(paths["run"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
