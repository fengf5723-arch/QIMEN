"""Sample, variable, and model-readiness audit for statistical workflows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .variables import VariableSpec


@dataclass(frozen=True)
class StatisticsAuditReport:
    """Structured audit evidence and deterministic blockers."""

    summary: dict[str, Any]
    variable_rows: tuple[dict[str, Any], ...]
    missingness_rows: tuple[dict[str, Any], ...]
    blockers: tuple[dict[str, str], ...]
    warnings: tuple[dict[str, str], ...]

    @property
    def passed(self) -> bool:
        return not self.blockers

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "variables": list(self.variable_rows),
            "missingness": list(self.missingness_rows),
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "passed": self.passed,
        }


def audit_statistics_frame(
    frame: pd.DataFrame,
    *,
    specs: list[VariableSpec],
    config: dict[str, Any],
) -> StatisticsAuditReport:
    """Audit sample structure without mutating the source frame."""
    if frame.empty:
        return StatisticsAuditReport(
            summary={"sample_size": 0, "variable_count": int(frame.shape[1])},
            variable_rows=(),
            missingness_rows=(),
            blockers=(
                _issue("EMPTY_SAMPLE", "The input contains no sample rows.", "high"),
            ),
            warnings=(),
        )
    analysis = config["analysis"]
    data = config["data"]
    task_type = config["task"]["type"]
    spec_map = {spec.name: spec for spec in specs}
    referenced = list(
        dict.fromkeys(
            [
                *([analysis["outcome"]] if analysis.get("outcome") else []),
                *analysis.get("predictors", []),
                *analysis.get("controls", []),
                *([analysis["group"]] if analysis.get("group") else []),
                *analysis.get("paired_columns", []),
                *(
                    [data["id_column"]]
                    if isinstance(data.get("id_column"), str)
                    else []
                ),
                *(
                    [data["pair_id_column"]]
                    if isinstance(data.get("pair_id_column"), str)
                    else []
                ),
            ]
        )
    )
    blockers: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    missing_columns = [name for name in referenced if name not in frame.columns]
    if missing_columns:
        blockers.append(
            _issue(
                "MISSING_COLUMNS",
                f"Configured columns are absent: {sorted(missing_columns)}",
                "high",
            )
        )
    metadata_missing = [name for name in referenced if name not in spec_map]
    if metadata_missing:
        blockers.append(
            _issue(
                "MISSING_VARIABLE_METADATA",
                f"Configured variables lack metadata: {sorted(metadata_missing)}",
                "high",
            )
        )

    id_column = data.get("id_column")
    duplicate_ids = 0
    if isinstance(id_column, str) and id_column in frame:
        duplicate_ids = int(frame[id_column].duplicated(keep=False).sum())
        if duplicate_ids:
            blockers.append(
                _issue(
                    "DUPLICATE_SAMPLE_ID",
                    f"{duplicate_ids} rows have duplicated sample identifiers.",
                    "high",
                )
            )
    pair_id = data.get("pair_id_column")
    if task_type == "paired_comparison":
        if not isinstance(pair_id, str) or pair_id not in frame:
            blockers.append(
                _issue(
                    "PAIR_ID_REQUIRED",
                    "Paired analysis requires a present pair identifier.",
                    "high",
                )
            )
        elif frame[pair_id].isna().any() or frame[pair_id].duplicated().any():
            blockers.append(
                _issue(
                    "INVALID_PAIR_ID",
                    "Pair identifiers must be complete and unique per paired row.",
                    "high",
                )
            )

    duplicate_rows = int(frame.duplicated().sum())
    if duplicate_rows:
        has_id_column = isinstance(id_column, str) and id_column in frame
        frame_specs = [spec for spec in specs if spec.name in frame]
        discrete_types = {"nominal", "binary", "ordinal", "count"}
        all_discrete = bool(frame_specs) and all(
            str(
                spec.variable_type.value
                if hasattr(spec.variable_type, "value")
                else spec.variable_type
            )
            in discrete_types
            for spec in frame_specs
        )
        if not has_id_column and (
            task_type in {"contingency", "proportion_comparison"} or all_discrete
        ):
            warnings.append(
                _issue(
                    "DISCRETE_CELL_REPLICATES",
                    f"{duplicate_rows} identical discrete row(s) retained as "
                    "independent unit-level cell observations (no id_column).",
                    "warning",
                )
            )
        else:
            blockers.append(
                _issue(
                    "UNEXPLAINED_DUPLICATE_ROWS",
                    f"{duplicate_rows} exact duplicate row(s) require source-level "
                    "explanation before statistical modelling.",
                    "high",
                )
            )

    variable_rows: list[dict[str, Any]] = []
    missing_rows: list[dict[str, Any]] = []
    for spec in specs:
        if spec.name not in frame:
            continue
        series = frame[spec.name]
        missing = int(series.isna().sum())
        missing_rows.append(
            {
                "variable": spec.name,
                "missing_count": missing,
                "missing_fraction": missing / len(frame),
            }
        )
        row: dict[str, Any] = {
            "variable": spec.name,
            "display_name": spec.display_name,
            "type": spec.variable_type,
            "role": spec.role,
            "unit": spec.unit,
            "sample_size": int(series.notna().sum()),
            "missing_count": missing,
            "unique_count": int(series.nunique(dropna=True)),
        }
        numeric_encoding_required = (
            spec.variable_type in {"continuous", "count"}
            or (
                spec.variable_type in {"binary", "ordinal"}
                and spec.encoding in {"numeric", "none"}
            )
        )
        if numeric_encoding_required:
            numeric = pd.to_numeric(series, errors="coerce")
            nonnumeric = int((series.notna() & numeric.isna()).sum())
            finite = numeric.replace([np.inf, -np.inf], np.nan)
            infinite = int(np.isinf(numeric.to_numpy(dtype=float, na_value=np.nan)).sum())
            row.update(
                {
                    "non_numeric_count": nonnumeric,
                    "infinite_count": infinite,
                    "minimum": _finite_or_none(finite.min()),
                    "maximum": _finite_or_none(finite.max()),
                    "standard_deviation": _finite_or_none(finite.std(ddof=1)),
                }
            )
            if nonnumeric or infinite:
                blockers.append(
                    _issue(
                        "NONFINITE_NUMERIC",
                        f"{spec.name} contains {nonnumeric} non-numeric and "
                        f"{infinite} infinite value(s).",
                        "high",
                    )
                )
            if spec.reasonable_range is not None:
                lower, upper = spec.reasonable_range
                out = pd.Series(False, index=series.index)
                if lower is not None:
                    out |= finite < lower
                if upper is not None:
                    out |= finite > upper
                count = int(out.fillna(False).sum())
                row["outside_reasonable_range"] = count
                if count:
                    warnings.append(
                        _issue(
                            "OUTSIDE_REASONABLE_RANGE",
                            f"{spec.name} has {count} value(s) outside its recorded range.",
                            "warning",
                        )
                    )
            observed_numeric = finite.dropna()
            if len(observed_numeric) >= 4 and observed_numeric.nunique() > 1:
                first_quartile, third_quartile = observed_numeric.quantile([0.25, 0.75])
                iqr = float(third_quartile - first_quartile)
                if iqr > 0:
                    outside_iqr = int(
                        (
                            (observed_numeric < first_quartile - 1.5 * iqr)
                            | (observed_numeric > third_quartile + 1.5 * iqr)
                        ).sum()
                    )
                    extreme_iqr = int(
                        (
                            (observed_numeric < first_quartile - 3.0 * iqr)
                            | (observed_numeric > third_quartile + 3.0 * iqr)
                        ).sum()
                    )
                else:
                    outside_iqr = 0
                    extreme_iqr = 0
                row["iqr_outlier_count"] = outside_iqr
                row["extreme_iqr_count"] = extreme_iqr
                if outside_iqr:
                    warnings.append(
                        _issue(
                            "POTENTIAL_OUTLIERS",
                            f"{spec.name} has {outside_iqr} IQR-flagged value(s), "
                            f"including {extreme_iqr} extreme value(s); they are "
                            "retained pending influence analysis.",
                            "warning",
                        )
                    )
        else:
            counts = series.value_counts(dropna=True)
            row["levels"] = {str(key): int(value) for key, value in counts.items()}
            sparse = (
                [str(key) for key, value in counts.items() if value < 5]
                if spec.role.value != "identifier"
                else []
            )
            if sparse:
                preview = sparse[:10]
                suffix = (
                    f" and {len(sparse) - len(preview)} more"
                    if len(sparse) > len(preview)
                    else ""
                )
                warnings.append(
                    _issue(
                        "SPARSE_CATEGORY",
                        f"{spec.name} has sparse level(s): {preview}{suffix}",
                        "warning",
                    )
                )
        variable_rows.append(row)
        if spec.name in referenced and missing and config["missing"]["strategy"] == "report":
            blockers.append(
                _issue(
                    "UNHANDLED_MISSING",
                    f"Required variable {spec.name} has {missing} missing value(s) "
                    "under strategy='report'.",
                    "high",
                )
            )
        if spec.name in referenced and series.dropna().nunique() <= 1:
            blockers.append(
                _issue(
                    "CONSTANT_VARIABLE",
                    f"Required variable {spec.name} is constant or entirely missing.",
                    "high",
                )
            )
        elif spec.name in referenced:
            counts = series.value_counts(dropna=True)
            dominant_fraction = (
                float(counts.iloc[0] / counts.sum()) if not counts.empty else 1.0
            )
            unique_fraction = float(series.nunique(dropna=True) / max(series.notna().sum(), 1))
            row["dominant_fraction"] = dominant_fraction
            row["unique_fraction"] = unique_fraction
            if dominant_fraction >= 0.98 or (
                spec.variable_type in {"continuous", "count"}
                and unique_fraction < 0.02
            ):
                warnings.append(
                    _issue(
                        "NEAR_CONSTANT_VARIABLE",
                        f"{spec.name} is near-constant "
                        f"(dominant fraction={dominant_fraction:.3f}).",
                        "warning",
                    )
                )
        if (
            spec.name in referenced
            and spec.variable_type in {"continuous", "count"}
            and not (spec.unit or "").strip()
        ):
            warnings.append(
                _issue(
                    "MISSING_UNIT_METADATA",
                    f"{spec.name} is numeric but has no recorded unit.",
                    "warning",
                )
            )
        if spec.name in referenced and series.dropna().nunique() == 2:
            counts = series.value_counts(dropna=True)
            minority = int(counts.min())
            if minority / max(int(counts.sum()), 1) < 0.1:
                warnings.append(
                    _issue(
                        "CLASS_IMBALANCE",
                        f"{spec.name} minority class has {minority} observation(s).",
                        "warning",
                    )
                )

    outcome = analysis.get("outcome")
    if isinstance(outcome, str) and outcome in frame:
        y = frame[outcome].dropna()
        if y.empty:
            blockers.append(
                _issue("OUTCOME_ALL_MISSING", "The outcome is entirely missing.", "high")
            )
        if task_type == "binary_relationship" and y.nunique() != 2:
            blockers.append(
                _issue(
                    "NONBINARY_OUTCOME",
                    "Logistic regression requires exactly two observed outcome classes.",
                    "high",
                )
            )
        outcome_spec = spec_map.get(outcome)
        if (
            task_type == "binary_relationship"
            and outcome_spec is not None
            and outcome_spec.variable_type != "binary"
        ):
            blockers.append(
                _issue(
                    "OUTCOME_TYPE_MISMATCH",
                    "binary_relationship requires outcome metadata type='binary'.",
                    "high",
                )
            )
        if (
            task_type
            in {
                "linear_relationship",
                "one_sample_comparison",
                "group_comparison",
            }
            and outcome_spec is not None
            and outcome_spec.variable_type not in {"continuous", "count"}
        ):
            blockers.append(
                _issue(
                    "OUTCOME_TYPE_MISMATCH",
                    f"{task_type} requires a continuous or count outcome.",
                    "high",
                )
            )
    predictor_names = [
        *analysis.get("predictors", []),
        *analysis.get("controls", []),
    ]
    leakage_roles = {
        name: spec_map[name].role.value
        for name in predictor_names
        if name in spec_map
        and spec_map[name].role.value in {"outcome", "identifier", "weight"}
    }
    if leakage_roles:
        blockers.append(
            _issue(
                "PREDICTOR_ROLE_LEAKAGE",
                f"Predictor/control roles indicate leakage or identifiers: "
                f"{leakage_roles}.",
                "high",
            )
        )
    time_columns = [
        spec.name
        for spec in specs
        if spec.role.value == "time" and spec.name in frame
    ]
    time_order_issues: dict[str, bool] = {}
    for column in time_columns:
        ordered = pd.to_datetime(frame[column], errors="coerce")
        invalid = bool(ordered.isna().any())
        nonmonotonic = bool(not ordered.dropna().is_monotonic_increasing)
        time_order_issues[column] = invalid or nonmonotonic
        if invalid or nonmonotonic:
            warnings.append(
                _issue(
                    "TIME_ORDER_RISK",
                    f"{column} has invalid or non-monotonic time order; "
                    "cross-sectional validation must not imply temporal validation.",
                    "warning",
                )
            )
    parameter_count = (
        len(analysis.get("predictors", []))
        + len(analysis.get("controls", []))
        + len(analysis.get("interactions", []))
        + 1
    )
    if task_type in {"linear_relationship", "binary_relationship"}:
        if len(frame) <= parameter_count + 1:
            blockers.append(
                _issue(
                    "INSUFFICIENT_SAMPLE_FOR_PARAMETERS",
                    f"Sample size {len(frame)} is insufficient for "
                    f"{parameter_count} model parameters.",
                    "high",
                )
            )
        elif len(frame) / parameter_count < 10:
            warnings.append(
                _issue(
                    "LOW_SAMPLE_PARAMETER_RATIO",
                    f"Only {len(frame) / parameter_count:.2f} observations per parameter.",
                    "warning",
                )
            )
    summary = {
        "sample_size": int(len(frame)),
        "variable_count": int(frame.shape[1]),
        "configured_variable_count": len(specs),
        "duplicate_row_count": duplicate_rows,
        "duplicate_id_row_count": duplicate_ids,
        "parameter_count": parameter_count,
        "task_type": task_type,
        "analysis_objective": config["task"]["objective"],
        "missing_strategy": config["missing"]["strategy"],
        "source_data_modified": False,
        "causal_claim_supported": bool(config["task"]["causal_claim_supported"]),
        "missing_pattern_count": int(
            frame[referenced].isna().drop_duplicates().shape[0]
            if referenced and not missing_columns
            else 0
        ),
        "complete_case_count": int(
            frame[referenced].dropna().shape[0]
            if referenced and not missing_columns
            else len(frame)
        ),
        "paired_structure_checked": task_type == "paired_comparison",
        "repeated_measurement_clue": bool(
            isinstance(id_column, str) and duplicate_ids
        ),
        "time_columns": time_columns,
        "time_order_issues": time_order_issues,
        "selection_bias_assessment": (
            "Cannot be established from the analysis table alone; source and "
            "sampling documentation require manual review."
        ),
        "independence_assessment": (
            "No duplicate identifier or explicit repeated-measurement clue was "
            "detected; substantive independence still requires design evidence."
        ),
        "data_leakage_assessment": (
            "Configured outcome/identifier/weight roles were excluded from "
            "predictors; fold-local preprocessing remains required."
        ),
        "separation_check_stage": (
            "model_estimation" if task_type == "binary_relationship" else "not_applicable"
        ),
        "collinearity_check_stage": (
            "model_diagnostics"
            if task_type in {"linear_relationship", "binary_relationship", "correlation"}
            else "not_applicable"
        ),
        "influence_check_stage": (
            "model_diagnostics"
            if task_type in {"linear_relationship", "binary_relationship"}
            else "not_applicable"
        ),
    }
    return StatisticsAuditReport(
        summary=summary,
        variable_rows=tuple(variable_rows),
        missingness_rows=tuple(missing_rows),
        blockers=tuple(_deduplicate(blockers)),
        warnings=tuple(_deduplicate(warnings)),
    )


def audit_markdown(report: StatisticsAuditReport, *, synthetic: bool) -> str:
    """Render a compact human-readable audit without inventing conclusions."""
    lines = [
        "# 统计样本与变量审计",
        "",
        f"- 样本量：{report.summary.get('sample_size', 0)}",
        f"- 数据变量数：{report.summary.get('variable_count', 0)}",
        f"- 任务类型：`{report.summary.get('task_type')}`",
        f"- 缺失策略：`{report.summary.get('missing_strategy')}`",
        f"- 原始数据修改：{'是' if report.summary.get('source_data_modified') else '否'}",
        f"- 审计结果：{'通过' if report.passed else '阻断'}",
        "",
        "## 阻断项",
        "",
    ]
    if report.blockers:
        lines.extend(
            f"- `{item['code']}`：{item['message']}" for item in report.blockers
        )
    else:
        lines.append("- 无。")
    lines.extend(["", "## 警告", ""])
    if report.warnings:
        lines.extend(
            f"- `{item['code']}`（{item['severity']}）：{item['message']}"
            for item in report.warnings
        )
    else:
        lines.append("- 无。")
    lines.extend(
        [
            "",
            "> 本审计只说明已检查的数据结构，不证明抽样无偏、独立性成立或存在因果关系。",
        ]
    )
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"


def _issue(code: str, message: str, severity: str) -> dict[str, str]:
    return {"code": code, "message": message, "severity": severity}


def _finite_or_none(value: Any) -> float | None:
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if np.isfinite(converted) else None


def _deduplicate(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, str]] = []
    for item in items:
        key = (item["code"], item["message"])
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result
