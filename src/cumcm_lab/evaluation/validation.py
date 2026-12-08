"""Independent validation gates for comprehensive-evaluation results."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .ahp import AHPResult
from .comparison import (
    spearman_rank_correlation,
    top_k_consistency,
)
from .stability import RankStabilityResult
from .weights import validate_weights


@dataclass
class EvaluationValidation:
    """Validation checks and blockers for the VALIDATED state."""

    valid: bool
    checks: dict[str, bool]
    errors: list[str]
    metrics: dict[str, Any]

    def require_valid(self) -> None:
        if not self.valid:
            raise ValueError("Evaluation validation failed: " + "; ".join(self.errors))

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checks": dict(self.checks),
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
        }


def validate_closed_loop_evidence(
    *,
    weights: Sequence[float],
    baseline_ranks: Sequence[float] | None,
    selected_ranks: Sequence[float] | None,
    normalization_rankings: Mapping[str, Sequence[float]] | None,
    stability: RankStabilityResult | Mapping[str, Any] | None,
    ahp_result: AHPResult | None = None,
    unresolved_high_warnings: int = 0,
    top_k: int = 3,
    tolerance: float = 1e-9,
) -> EvaluationValidation:
    """Verify the minimum evidence required before entering VALIDATED."""
    checks: dict[str, bool] = {}
    errors: list[str] = []
    metrics: dict[str, Any] = {}
    try:
        checked = validate_weights(weights, tolerance=tolerance)
    except ValueError as exc:
        checks["weight_validity"] = False
        errors.append(str(exc))
    else:
        checks["weight_validity"] = True
        metrics["weight_sum"] = float(np.sum(checked))
    baseline_ok = baseline_ranks is not None and selected_ranks is not None
    checks["equal_baseline_comparison"] = baseline_ok
    if not baseline_ok:
        errors.append("Equal-weight baseline and selected rankings are both required.")
    else:
        baseline = np.asarray(baseline_ranks, dtype=float)
        selected = np.asarray(selected_ranks, dtype=float)
        if baseline.shape != selected.shape or baseline.ndim != 1:
            checks["equal_baseline_comparison"] = False
            errors.append("Baseline and selected rankings must be equal-length vectors.")
        else:
            try:
                k = min(top_k, baseline.size)
                metrics["rank_correlation_with_baseline"] = spearman_rank_correlation(
                    baseline, selected
                )
                metrics["top_k_consistency"] = top_k_consistency(
                    baseline, selected, k
                )
            except ValueError as exc:
                checks["equal_baseline_comparison"] = False
                errors.append(str(exc))
    normalization_ok = (
        normalization_rankings is not None
        and len(normalization_rankings) >= 2
        and all(np.asarray(item).ndim == 1 for item in normalization_rankings.values())
    )
    checks["normalization_comparison"] = normalization_ok
    if not normalization_ok:
        errors.append("At least two normalization-specific rankings are required.")
    stability_ok = stability is not None
    checks["rank_stability"] = stability_ok
    if not stability_ok:
        errors.append("Weight perturbation or bootstrap stability evidence is required.")
    elif isinstance(stability, RankStabilityResult):
        metrics["first_place_retention"] = stability.first_place_retention
        metrics["mean_stability_spearman"] = stability.mean_spearman
        metrics["mean_stability_kendall"] = stability.mean_kendall
    else:
        required = {"first_place_retention", "mean_spearman", "mean_kendall"}
        stability_ok = required.issubset(stability)
        checks["rank_stability"] = stability_ok
        if not stability_ok:
            errors.append("Stability mapping lacks required metrics.")
    ahp_ok = ahp_result is None or ahp_result.consistent
    checks["ahp_consistency"] = ahp_ok
    if not ahp_ok:
        errors.append(
            f"AHP consistency ratio {ahp_result.consistency_ratio:.6g} exceeds "
            f"{ahp_result.consistency_threshold:.6g}."
        )
    warnings_ok = (
        isinstance(unresolved_high_warnings, int)
        and not isinstance(unresolved_high_warnings, bool)
        and unresolved_high_warnings == 0
    )
    checks["no_unresolved_high_warnings"] = warnings_ok
    metrics["unresolved_high_warnings"] = unresolved_high_warnings
    if not warnings_ok:
        errors.append("Unresolved high-severity warnings block VALIDATED.")
    return EvaluationValidation(not errors, checks, errors, metrics)


def validate_ranking(
    scores: Sequence[float],
    ranks: Sequence[float],
    *,
    tolerance: float = 1e-12,
) -> None:
    """Check that higher scores never receive worse (larger) ranks."""
    score_values = np.asarray(scores, dtype=float)
    rank_values = np.asarray(ranks, dtype=float)
    if (
        score_values.ndim != 1
        or rank_values.ndim != 1
        or score_values.size != rank_values.size
        or score_values.size == 0
    ):
        raise ValueError("Scores and ranks must be equal-length non-empty vectors.")
    if not np.all(np.isfinite(score_values)) or not np.all(np.isfinite(rank_values)):
        raise ValueError("Scores and ranks must be finite.")
    for left in range(score_values.size):
        for right in range(score_values.size):
            if score_values[left] > score_values[right] + tolerance:
                if not rank_values[left] < rank_values[right]:
                    raise ValueError("Ranking order contradicts score order.")
