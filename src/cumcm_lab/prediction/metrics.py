"""Prediction metrics with explicit NaN and zero handling."""

from __future__ import annotations

import math
import warnings
from typing import Iterable

import numpy as np
from numpy.typing import NDArray


FloatArray = NDArray[np.float64]


def _paired_with_coverage(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    allow_missing_predictions: bool = False,
) -> tuple[FloatArray, FloatArray, dict[str, int | float]]:
    actual_array = np.asarray(list(actual), dtype=float)
    predicted_array = np.asarray(list(predicted), dtype=float)
    if actual_array.ndim != 1 or predicted_array.ndim != 1:
        raise ValueError("Metrics require one-dimensional inputs.")
    if len(actual_array) != len(predicted_array):
        raise ValueError(
            f"Metric input lengths differ: {len(actual_array)} != {len(predicted_array)}."
        )
    actual_finite = np.isfinite(actual_array)
    predicted_finite = np.isfinite(predicted_array)
    missing_pred_count = int(np.sum(actual_finite & ~predicted_finite))
    if missing_pred_count > 0 and not allow_missing_predictions:
        raise ValueError(
            f"Predictions contain {missing_pred_count} non-finite value(s) on finite actual "
            "targets; pass allow_missing_predictions=True to evaluate partial coverage explicitly."
        )
    mask = actual_finite & predicted_finite
    if not np.any(mask):
        raise ValueError("No finite actual/predicted pairs remain after NaN filtering.")
    total_count = int(len(actual_array))
    actual_finite_count = int(np.sum(actual_finite))
    valid_count = int(np.sum(mask))
    coverage = float(valid_count / actual_finite_count) if actual_finite_count > 0 else 0.0
    meta: dict[str, int | float] = {
        "valid_count": valid_count,
        "total_count": total_count,
        "missing_prediction_count": missing_pred_count,
        "prediction_coverage": coverage,
    }
    return actual_array[mask], predicted_array[mask], meta


def _paired(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    allow_missing_predictions: bool = False,
) -> tuple[FloatArray, FloatArray]:
    actual_valid, predicted_valid, _ = _paired_with_coverage(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    return actual_valid, predicted_valid


def mae(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    allow_missing_predictions: bool = False,
) -> float:
    """Return mean absolute error in the target's original unit."""
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    return float(np.mean(np.abs(actual_array - predicted_array)))


def rmse(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    allow_missing_predictions: bool = False,
) -> float:
    """Return RMSE, which places more weight on large errors than MAE."""
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    return float(np.sqrt(np.mean(np.square(actual_array - predicted_array))))


def smape(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    epsilon: float = 1e-12,
    allow_missing_predictions: bool = False,
) -> float:
    """Return symmetric MAPE in percent, treating 0/0 pairs as zero contribution."""
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    denominator = np.abs(actual_array) + np.abs(predicted_array)
    contribution = np.zeros_like(denominator)
    valid = denominator > epsilon
    contribution[valid] = (
        2.0
        * np.abs(actual_array[valid] - predicted_array[valid])
        / denominator[valid]
    )
    return float(100.0 * np.mean(contribution))


def mape(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    epsilon: float = 1e-8,
    allow_missing_predictions: bool = False,
) -> float | None:
    """Return MAPE in percent, or disable it when actual values are near zero."""
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    if np.any(np.abs(actual_array) <= epsilon):
        warnings.warn(
            "MAPE is disabled because actual values contain zero or near-zero values.",
            RuntimeWarning,
            stacklevel=2,
        )
        return None
    return float(100.0 * np.mean(np.abs((actual_array - predicted_array) / actual_array)))


def r2(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    allow_missing_predictions: bool = False,
) -> float | None:
    """Return R² as a supplementary metric, or None when undefined."""
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    if len(actual_array) < 2:
        return None
    denominator = float(np.sum(np.square(actual_array - np.mean(actual_array))))
    if denominator <= 1e-12:
        return None
    numerator = float(np.sum(np.square(actual_array - predicted_array)))
    return 1.0 - numerator / denominator


def mase(
    actual: Iterable[float],
    predicted: Iterable[float],
    insample: Iterable[float],
    *,
    seasonal_period: int = 1,
    allow_missing_predictions: bool = False,
) -> float | None:
    """Return MASE using a non-seasonal or configured seasonal naive denominator."""
    if seasonal_period < 1:
        raise ValueError("MASE seasonal_period must be at least 1.")
    actual_array, predicted_array = _paired(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    insample_array = np.asarray(list(insample), dtype=float)
    insample_array = insample_array[np.isfinite(insample_array)]
    if len(insample_array) <= seasonal_period:
        return None
    scale = float(
        np.mean(np.abs(insample_array[seasonal_period:] - insample_array[:-seasonal_period]))
    )
    if scale <= 1e-12:
        return None
    return float(np.mean(np.abs(actual_array - predicted_array)) / scale)


def metric_bundle(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    insample: Iterable[float],
    seasonal_period: int | None,
    allow_missing_predictions: bool = False,
) -> dict[str, float | int | None]:
    """Calculate all supported metrics with explicit prediction coverage and JSON-safe values."""
    actual_valid, predicted_valid, coverage_meta = _paired_with_coverage(
        actual, predicted, allow_missing_predictions=allow_missing_predictions
    )
    period = seasonal_period or 1
    values: dict[str, float | None] = {
        "mae": mae(actual_valid, predicted_valid),
        "rmse": rmse(actual_valid, predicted_valid),
        "smape": smape(actual_valid, predicted_valid),
        "mape": mape(actual_valid, predicted_valid),
        "r2": r2(actual_valid, predicted_valid),
        "mase": mase(actual_valid, predicted_valid, insample, seasonal_period=period),
    }
    output: dict[str, float | int | None] = {
        key: value if value is None or math.isfinite(value) else None
        for key, value in values.items()
    }
    output.update(coverage_meta)
    return output
