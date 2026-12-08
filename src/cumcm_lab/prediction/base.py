"""Common forecaster interface and input validation."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
from numpy.typing import NDArray


FloatArray = NDArray[np.float64]


def as_float_array(values: object, *, minimum: int = 1) -> FloatArray:
    """Return a finite one-dimensional float array."""
    array = np.asarray(values, dtype=float)
    if array.ndim != 1:
        raise ValueError("Expected a one-dimensional target array.")
    if len(array) < minimum:
        raise ValueError(f"Expected at least {minimum} observations, got {len(array)}.")
    if not np.all(np.isfinite(array)):
        raise ValueError("Target contains NaN or infinite values after preprocessing.")
    return array


class Forecaster(ABC):
    """Minimal fit/predict contract shared by all prediction models."""

    name = "forecaster"
    complexity = 1
    requires_extra_dependency = False
    supports_exogenous = False

    @abstractmethod
    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "Forecaster":
        """Fit only on observations available at the current origin."""

    @abstractmethod
    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        """Predict future observations without reading future target values."""

    def parameter_count(self) -> int | None:
        """Return an approximate fitted parameter count when available."""
        return None
