"""Naive and simple interpretable forecasting models."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from .base import FloatArray, Forecaster, as_float_array


class LastValueForecaster(Forecaster):
    """Repeat the latest observation."""

    name = "last_value"
    complexity = 0

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "LastValueForecaster":
        values = as_float_array(y)
        self.last_value = float(values[-1])
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        return np.full(horizon, self.last_value, dtype=float)

    def parameter_count(self) -> int:
        return 1


class HistoricalMeanForecaster(Forecaster):
    """Repeat the training-set historical mean."""

    name = "historical_mean"
    complexity = 0

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "HistoricalMeanForecaster":
        values = as_float_array(y)
        self.mean = float(np.mean(values))
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        return np.full(horizon, self.mean, dtype=float)

    def parameter_count(self) -> int:
        return 1


class DriftForecaster(Forecaster):
    """Extrapolate the line connecting the first and last training observations."""

    name = "drift"
    complexity = 1

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "DriftForecaster":
        values = as_float_array(y, minimum=2)
        self.last_value = float(values[-1])
        self.slope = float((values[-1] - values[0]) / (len(values) - 1))
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        steps = np.arange(1, horizon + 1, dtype=float)
        return self.last_value + self.slope * steps

    def parameter_count(self) -> int:
        return 2


class SeasonalNaiveForecaster(Forecaster):
    """Repeat observations from the latest explicitly configured season."""

    name = "seasonal_naive"
    complexity = 1

    def __init__(self, seasonal_period: int) -> None:
        if seasonal_period < 2:
            raise ValueError("Seasonal naive requires seasonal_period >= 2.")
        self.seasonal_period = seasonal_period

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "SeasonalNaiveForecaster":
        values = as_float_array(y, minimum=self.seasonal_period)
        self.season = values[-self.seasonal_period :].copy()
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        indices = np.arange(horizon) % self.seasonal_period
        return self.season[indices].astype(float)

    def parameter_count(self) -> int:
        return self.seasonal_period


class MovingAverageForecaster(Forecaster):
    """Recursively forecast with a trailing simple moving average."""

    name = "moving_average"
    complexity = 1

    def __init__(self, window: int = 3) -> None:
        if window < 1:
            raise ValueError("Moving-average window must be positive.")
        self.window = window

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "MovingAverageForecaster":
        values = as_float_array(y, minimum=self.window)
        self.history = values.copy().tolist()
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        history = list(self.history)
        predictions: list[float] = []
        for _ in range(horizon):
            prediction = float(np.mean(history[-self.window :]))
            predictions.append(prediction)
            history.append(prediction)
        return np.asarray(predictions, dtype=float)

    def parameter_count(self) -> int:
        return self.window


class PolynomialTrendForecaster(Forecaster):
    """Fit a centered polynomial trend of degree one to three."""

    complexity = 2

    def __init__(self, degree: int = 1) -> None:
        if not 1 <= degree <= 3:
            raise ValueError("Polynomial trend degree must be between 1 and 3.")
        self.degree = degree
        self.name = "linear_trend" if degree == 1 else "polynomial_trend"

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "PolynomialTrendForecaster":
        values = as_float_array(y, minimum=max(self.degree + 2, 4))
        self.length = len(values)
        self.center = (self.length - 1) / 2.0
        self.scale = max(self.center, 1.0)
        x = (np.arange(self.length, dtype=float) - self.center) / self.scale
        vandermonde = np.vander(x, self.degree + 1)
        condition = float(np.linalg.cond(vandermonde))
        if not np.isfinite(condition) or condition > 1e8:
            raise ValueError(
                f"Polynomial trend is numerically unstable (condition={condition:.3g})."
            )
        self.coefficients = np.polyfit(x, values, self.degree)
        self.condition_number = condition
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        index = np.arange(self.length, self.length + horizon, dtype=float)
        x = (index - self.center) / self.scale
        predictions = np.polyval(self.coefficients, x)
        if not np.all(np.isfinite(predictions)):
            raise ValueError("Polynomial extrapolation produced non-finite values.")
        return np.asarray(predictions, dtype=float)

    def parameter_count(self) -> int:
        return self.degree + 1


class LinearTrendForecaster(PolynomialTrendForecaster):
    """A degree-one time-index trend."""

    name = "linear_trend"

    def __init__(self) -> None:
        super().__init__(degree=1)
