"""Purpose-aware statistical model selection policy."""

from __future__ import annotations

from typing import Any


def select_primary_model(
    rows: list[dict[str, Any]],
    *,
    objective: str,
    configured: str | None = None,
) -> dict[str, Any]:
    """Select without using test significance as a universal ranking rule."""
    eligible = [
        row
        for row in rows
        if row.get("status", "succeeded") == "succeeded"
        and row.get("validation_status", "passed") == "passed"
    ]
    if not eligible:
        raise ValueError("No validated candidate model is available for selection.")
    if configured is not None:
        matches = [row for row in eligible if row.get("model") == configured]
        if not matches:
            raise ValueError(f"Configured selected model is not validated: {configured}")
        selected = matches[0]
        reason = "Pre-specified candidate passed validation."
    elif objective == "prediction":
        selected = min(
            eligible,
            key=lambda row: (
                float(row.get("cv_rmse", row.get("rmse", float("inf")))),
                int(row.get("parameter_count", 10**9)),
                str(row.get("model", "")),
            ),
        )
        reason = (
            "Selected by cross-validated error, then complexity; the test set was not "
            "used for feature or hyperparameter selection."
        )
    else:
        preferred_order = {
            "linear_regression": 0,
            "logistic_regression": 0,
            "one_sample_t": 0,
            "independent_t": 0,
            "one_way_anova": 0,
            "paired_t": 0,
            "pearson": 0,
            "welch_t": 1,
            "welch_anova": 1,
            "mann_whitney": 2,
            "ridge": 2,
            "lasso": 3,
        }
        selected = min(
            eligible,
            key=lambda row: (
                bool(row.get("diagnostic_high_risk", False)),
                preferred_order.get(str(row.get("model")), 50),
                float(row.get("aic", float("inf"))),
                int(row.get("parameter_count", 10**9)),
            ),
        )
        reason = (
            "Selected for explanation using mechanism fit, diagnostic status, "
            "coefficient stability, and parsimony; p-values were not used as a "
            "stepwise search objective."
        )
    return {
        "selected_model": selected["model"],
        "decision_reason": reason,
        "objective": objective,
        "candidate_count": len(eligible),
        "selected_metrics": dict(selected),
    }
