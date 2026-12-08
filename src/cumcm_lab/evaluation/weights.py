"""Weight validation, equal baseline, and transparent combination."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from .types import WeightResult


def validate_weights(
    weights: Sequence[float],
    *,
    expected_size: int | None = None,
    tolerance: float = 1e-9,
    require_sum_one: bool = True,
) -> np.ndarray:
    """Return a checked copy of nonnegative finite weights."""
    values = np.asarray(weights, dtype=float)
    if values.ndim != 1 or values.size == 0:
        raise ValueError("Weights must be a non-empty one-dimensional array.")
    if expected_size is not None and values.size != expected_size:
        raise ValueError(
            f"Weight dimension mismatch: expected {expected_size}, got {values.size}."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("Weights must be finite.")
    if np.any(values < -tolerance):
        raise ValueError("Weights must be nonnegative.")
    values = np.maximum(values, 0.0)
    total = float(values.sum())
    if total <= tolerance:
        raise ValueError("Weights must have a positive sum.")
    if require_sum_one and not np.isclose(total, 1.0, rtol=0.0, atol=tolerance):
        raise ValueError(f"Weights must sum to one; observed {total:.16g}.")
    return values.copy()


def normalize_weights(
    weights: Sequence[float],
    *,
    tolerance: float = 1e-12,
) -> np.ndarray:
    """Normalize nonnegative raw weights after validation."""
    values = validate_weights(
        weights,
        tolerance=tolerance,
        require_sum_one=False,
    )
    return values / float(values.sum())


def equal_weights(
    indicator_count: int,
    *,
    indicator_ids: Sequence[str] | None = None,
) -> WeightResult:
    """Build the mandatory transparent equal-weight baseline."""
    if not isinstance(indicator_count, int) or isinstance(indicator_count, bool):
        raise ValueError("indicator_count must be an integer.")
    if indicator_count < 1:
        raise ValueError("indicator_count must be positive.")
    ids = (
        [str(item) for item in indicator_ids]
        if indicator_ids is not None
        else [f"I{index + 1}" for index in range(indicator_count)]
    )
    if len(ids) != indicator_count:
        raise ValueError("indicator_ids length must match indicator_count.")
    weights = np.full(indicator_count, 1.0 / indicator_count, dtype=float)
    return WeightResult(
        method="equal",
        raw_weights=np.ones(indicator_count, dtype=float),
        weights=weights,
        source="mandatory equal-weight baseline",
        details={"indicator_ids": ids},
    )


def combine_weights(
    subjective: Sequence[float],
    objective: Sequence[float],
    alpha: float,
    *,
    alpha_source: str,
    subjective_source: str = "validated subjective weights",
    objective_source: str = "validated objective weights",
) -> WeightResult:
    """Combine verified sources as ``alpha*subjective + (1-alpha)*objective``."""
    if (
        not isinstance(alpha, (int, float))
        or isinstance(alpha, bool)
        or not 0 <= float(alpha) <= 1
    ):
        raise ValueError("alpha must be between zero and one.")
    if not alpha_source.strip():
        raise ValueError("alpha_source must explain where alpha came from.")
    subjective_values = validate_weights(subjective)
    objective_values = validate_weights(
        objective,
        expected_size=subjective_values.size,
    )
    raw = float(alpha) * subjective_values + (1.0 - float(alpha)) * objective_values
    combined = normalize_weights(raw)
    return WeightResult(
        method="combination",
        raw_weights=raw,
        weights=combined,
        source=f"{subjective_source}; {objective_source}; alpha: {alpha_source}",
        details={
            "alpha": float(alpha),
            "alpha_source": alpha_source,
            "subjective_weights": subjective_values,
            "objective_weights": objective_values,
        },
        human_confirmed=True,
    )


def alpha_weight_path(
    subjective: Sequence[float],
    objective: Sequence[float],
    alphas: Sequence[float],
) -> dict[float, np.ndarray]:
    """Return normalized combined weights for an explicit alpha grid."""
    subjective_values = validate_weights(subjective)
    objective_values = validate_weights(
        objective,
        expected_size=subjective_values.size,
    )
    result: dict[float, np.ndarray] = {}
    for alpha in alphas:
        if not isinstance(alpha, (int, float)) or not 0 <= float(alpha) <= 1:
            raise ValueError("Every alpha must be between zero and one.")
        value = float(alpha)
        result[value] = normalize_weights(
            value * subjective_values + (1.0 - value) * objective_values
        )
    if not result:
        raise ValueError("At least one alpha value is required.")
    return result


def weights_as_mapping(
    weights: Sequence[float],
    indicator_ids: Sequence[str],
) -> Mapping[str, float]:
    """Create an ordered, validated indicator-to-weight mapping."""
    values = validate_weights(weights, expected_size=len(indicator_ids))
    return {str(key): float(value) for key, value in zip(indicator_ids, values)}
