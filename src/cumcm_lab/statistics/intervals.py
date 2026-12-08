"""Classical confidence and prediction intervals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from scipy import stats

from .types import ConfidenceInterval, as_numeric_matrix, as_numeric_vector


@dataclass
class PredictionIntervals:
    """Point predictions, mean confidence intervals, and observation intervals."""

    predicted_mean: np.ndarray
    mean_lower: np.ndarray
    mean_upper: np.ndarray
    observation_lower: np.ndarray
    observation_upper: np.ndarray
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "predicted_mean": self.predicted_mean.tolist(),
            "mean_lower": self.mean_lower.tolist(),
            "mean_upper": self.mean_upper.tolist(),
            "observation_lower": self.observation_lower.tolist(),
            "observation_upper": self.observation_upper.tolist(),
            "confidence": self.confidence,
        }


def mean_confidence_interval(
    values: Sequence[float] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> ConfidenceInterval:
    """Return a Student-t confidence interval for an independent-sample mean."""
    checked = as_numeric_vector(values, minimum=2)
    _validate_confidence(confidence)
    mean = float(np.mean(checked))
    standard_error = float(stats.sem(checked))
    critical = float(stats.t.ppf(0.5 + confidence / 2, checked.size - 1))
    margin = critical * standard_error
    return ConfidenceInterval(mean - margin, mean + margin, confidence, "student_t")


def proportion_confidence_interval(
    successes: int,
    trials: int,
    *,
    confidence: float = 0.95,
    method: str = "wilson",
) -> ConfidenceInterval:
    """Return a Wilson or Wald interval for one binomial proportion."""
    if (
        not isinstance(successes, int)
        or isinstance(successes, bool)
        or not isinstance(trials, int)
        or isinstance(trials, bool)
        or trials < 1
        or not 0 <= successes <= trials
    ):
        raise ValueError("successes and trials must satisfy 0 <= successes <= trials.")
    _validate_confidence(confidence)
    estimate = successes / trials
    z_value = float(stats.norm.ppf(0.5 + confidence / 2))
    if method == "wald":
        margin = z_value * np.sqrt(estimate * (1 - estimate) / trials)
        lower, upper = estimate - margin, estimate + margin
    elif method == "wilson":
        denominator = 1 + z_value**2 / trials
        center = (estimate + z_value**2 / (2 * trials)) / denominator
        margin = (
            z_value
            * np.sqrt(
                estimate * (1 - estimate) / trials
                + z_value**2 / (4 * trials**2)
            )
            / denominator
        )
        lower, upper = center - margin, center + margin
    else:
        raise ValueError("method must be 'wilson' or 'wald'.")
    return ConfidenceInterval(
        float(max(0.0, lower)),
        float(min(1.0, upper)),
        confidence,
        method,
    )


def regression_prediction_intervals(
    fitted_model: Any,
    exog: Sequence[Sequence[float]] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> PredictionIntervals:
    """Extract mean and new-observation intervals from a fitted statsmodels OLS."""
    matrix = as_numeric_matrix(exog, label="exog")
    _validate_confidence(confidence)
    if not hasattr(fitted_model, "get_prediction"):
        raise ValueError("fitted_model must expose statsmodels get_prediction().")
    frame = fitted_model.get_prediction(matrix).summary_frame(alpha=1 - confidence)
    required = {
        "mean",
        "mean_ci_lower",
        "mean_ci_upper",
        "obs_ci_lower",
        "obs_ci_upper",
    }
    if not required.issubset(frame.columns):
        raise ValueError("Prediction result does not provide OLS observation intervals.")
    return PredictionIntervals(
        np.asarray(frame["mean"], dtype=float),
        np.asarray(frame["mean_ci_lower"], dtype=float),
        np.asarray(frame["mean_ci_upper"], dtype=float),
        np.asarray(frame["obs_ci_lower"], dtype=float),
        np.asarray(frame["obs_ci_upper"], dtype=float),
        confidence,
    )


def _validate_confidence(confidence: float) -> None:
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        raise ValueError("confidence must be numeric.")
    if not 0 < float(confidence) < 1:
        raise ValueError("confidence must be between zero and one.")
