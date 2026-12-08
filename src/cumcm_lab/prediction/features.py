"""Leakage-safe lag feature construction."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from .base import FloatArray, as_float_array


def build_lagged_features(
    y: FloatArray,
    *,
    lags: int,
    exog: NDArray[np.float64] | None = None,
) -> tuple[NDArray[np.float64], FloatArray]:
    """Create rows using only y[t-1]..y[t-lags] and exog available at t."""
    values = as_float_array(y, minimum=lags + 2)
    if lags < 1:
        raise ValueError("lags must be positive.")
    if exog is not None:
        exog_array = np.asarray(exog, dtype=float)
        if exog_array.ndim != 2 or len(exog_array) != len(values):
            raise ValueError("Exogenous features must be 2D and align with the target.")
        if not np.all(np.isfinite(exog_array)):
            raise ValueError("Exogenous features contain NaN or infinite values.")
    else:
        exog_array = None
    rows: list[list[float]] = []
    targets: list[float] = []
    for index in range(lags, len(values)):
        row = [float(values[index - lag]) for lag in range(1, lags + 1)]
        if exog_array is not None:
            row.extend(float(item) for item in exog_array[index])
        rows.append(row)
        targets.append(float(values[index]))
    return np.asarray(rows, dtype=float), np.asarray(targets, dtype=float)


def recursive_feature_row(
    history: list[float],
    *,
    lags: int,
    exog_row: NDArray[np.float64] | None,
) -> NDArray[np.float64]:
    """Build one future feature row without using future target values."""
    if len(history) < lags:
        raise ValueError("Not enough history for the configured lag count.")
    values = [float(history[-lag]) for lag in range(1, lags + 1)]
    if exog_row is not None:
        array = np.asarray(exog_row, dtype=float)
        if array.ndim != 1 or not np.all(np.isfinite(array)):
            raise ValueError("Future exogenous row must be a finite one-dimensional array.")
        values.extend(float(item) for item in array)
    return np.asarray(values, dtype=float).reshape(1, -1)
