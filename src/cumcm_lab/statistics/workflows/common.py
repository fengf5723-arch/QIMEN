"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any, Iterable

import numpy as np

from .._workflow_context import WorkflowContext, clean_json, register_warning


from .contracts import StatisticsEvidence


def _warning_rows(
    messages: Iterable[str],
    *,
    code_prefix: str,
    category: str,
) -> list[dict[str, str]]:
    unique = list(dict.fromkeys(message.strip() for message in messages if message.strip()))
    return [
        {
            "stage": "method_diagnostics",
            "category": category,
            "code": f"{code_prefix}_{index + 1}",
            "message": message,
            "severity": "warning",
            "source_function": "run_statistical_methods",
        }
        for index, message in enumerate(unique)
    ]


def _validation_flags(
    *,
    baseline: bool,
    interval: bool,
    effect: bool,
    diagnostics: bool,
    multicollinearity: bool,
    sample_out: bool,
    robustness: bool,
    hypothesis_rows: list[dict[str, Any]],
    correction: str,
) -> dict[str, bool]:
    test_count = len(
        [
            row
            for row in hypothesis_rows
            if row.get("p_value") is not None
            and row.get("multiplicity_role", "primary") in {"primary", "posthoc"}
        ]
    )
    multiple_required = test_count > 1
    multiple_completed = (
        not multiple_required
        or all(
            row.get("adjusted_p_value") is not None
            for row in hypothesis_rows
            if row.get("p_value") is not None
            and row.get("multiplicity_role", "primary") in {"primary", "posthoc"}
        )
    )
    return {
        "baseline_present": bool(baseline),
        "interval_present": bool(interval),
        "effect_size_present": bool(effect),
        "diagnostics_present": bool(diagnostics),
        "multicollinearity_checked": bool(multicollinearity),
        "sample_out_validation": bool(sample_out),
        "robustness_present": bool(robustness),
        "multiple_testing_required": bool(multiple_required),
        "multiple_testing_completed": bool(
            multiple_completed and (correction != "none" or not multiple_required)
        ),
    }


def _apply_evidence_to_context(
    context: WorkflowContext,
    evidence: StatisticsEvidence,
) -> None:
    context.selected_model = evidence.selected_model
    context.baseline_type = evidence.baseline_type
    context.estimation_method = evidence.estimation_method
    context.coefficient_count = len(evidence.coefficient_rows)
    context.model_results = clean_json(evidence.model_comparison_rows)
    selected = _model_row(
        evidence.model_comparison_rows,
        evidence.selected_model,
        required=False,
    )
    context.metrics = clean_json(
        _metric_payload(selected)
        if selected is not None
        else dict(evidence.primary_results)
    )
    if evidence.vif_rows:
        context.maximum_vif = _finite_max(
            np.asarray([row["vif"] for row in evidence.vif_rows], dtype=float)
        )
    context.diagnostic_status = "warning" if evidence.warnings else "passed"
    for warning in evidence.warnings:
        register_warning(context, **warning)


def _metric_payload(row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {}
    excluded = {
        "model",
        "role",
        "status",
        "validation_status",
        "notes",
        "evaluation_split",
        "diagnostic_high_risk",
        "outcome_type",
    }
    return {
        key: clean_json(value)
        for key, value in row.items()
        if key not in excluded
    }


def _model_row(
    rows: list[dict[str, Any]],
    model: str,
    *,
    required: bool = True,
) -> dict[str, Any] | None:
    match = next((row for row in rows if row.get("model") == model), None)
    if match is None and required:
        raise ValueError(f"Missing model-comparison row for {model}.")
    return match


def _finite_max(values: np.ndarray) -> float | None:
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    return float(np.max(finite)) if finite.size else None


__all__ = [
    "_warning_rows",
    "_validation_flags",
    "_apply_evidence_to_context",
    "_metric_payload",
    "_model_row",
    "_finite_max",
]
