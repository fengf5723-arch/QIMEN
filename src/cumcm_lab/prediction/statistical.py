"""Optional statsmodels-based time-series forecasters with graceful availability checks."""

from __future__ import annotations


import numpy as np
from numpy.typing import NDArray

from .base import FloatArray, Forecaster, as_float_array

try:
    from statsmodels.tsa.ar_model import AutoReg
    from statsmodels.tsa.arima.model import ARIMA
    from statsmodels.tsa.holtwinters import (
        ExponentialSmoothing,
        Holt,
        SimpleExpSmoothing,
    )

    STATSMODELS_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only in dependency-degraded environments.
    AutoReg = ARIMA = ExponentialSmoothing = Holt = SimpleExpSmoothing = None
    STATSMODELS_AVAILABLE = False


def require_statsmodels() -> None:
    """Raise a clear error instead of pretending optional models ran."""
    if not STATSMODELS_AVAILABLE:
        raise RuntimeError(
            "statsmodels is not installed; install the 'statistical' extra or skip this model."
        )


class ExponentialSmoothingForecaster(Forecaster):
    """Simple, Holt, or additive Holt-Winters exponential smoothing."""

    complexity = 3
    requires_extra_dependency = True

    def __init__(self, kind: str = "simple", seasonal_period: int | None = None) -> None:
        if kind not in {"simple", "holt", "holt_winters"}:
            raise ValueError(f"Unsupported exponential smoothing kind: {kind}")
        if kind == "holt_winters" and (seasonal_period is None or seasonal_period < 2):
            raise ValueError("Holt-Winters requires an explicit seasonal period.")
        self.kind = kind
        self.name = {
            "simple": "exponential_smoothing",
            "holt": "holt",
            "holt_winters": "holt_winters",
        }[kind]
        self.seasonal_period = seasonal_period

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "ExponentialSmoothingForecaster":
        require_statsmodels()
        minimum = 4
        if self.kind == "holt_winters":
            minimum = 2 * int(self.seasonal_period or 1)
        values = as_float_array(y, minimum=minimum)
        if self.kind == "simple":
            self.result = SimpleExpSmoothing(values, initialization_method="estimated").fit(
                optimized=True
            )
        elif self.kind == "holt":
            self.result = Holt(
                values,
                damped_trend=True,
                initialization_method="estimated",
            ).fit(optimized=True)
        else:
            self.result = ExponentialSmoothing(
                values,
                trend="add",
                seasonal="add",
                seasonal_periods=self.seasonal_period,
                initialization_method="estimated",
            ).fit(optimized=True)
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        values = np.asarray(self.result.forecast(horizon), dtype=float)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{self.name} produced non-finite predictions.")
        return values

    def parameter_count(self) -> int | None:
        params = getattr(self.result, "params", None)
        return len(params) if params is not None else None


class AutoRegressiveForecaster(Forecaster):
    """A fixed-lag autoregression selected outside the test window."""

    name = "ar"
    complexity = 3
    requires_extra_dependency = True

    def __init__(self, lags: int = 3) -> None:
        if lags < 1:
            raise ValueError("AR lags must be positive.")
        self.lags = lags

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "AutoRegressiveForecaster":
        require_statsmodels()
        values = as_float_array(y, minimum=max(10, 3 * self.lags))
        self.result = AutoReg(values, lags=self.lags, old_names=False, trend="ct").fit()
        self.length = len(values)
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        values = self.result.predict(
            start=self.length,
            end=self.length + horizon - 1,
            dynamic=False,
        )
        return np.asarray(values, dtype=float)

    def parameter_count(self) -> int:
        return int(len(self.result.params))


class ArimaForecaster(Forecaster):
    """ARIMA/SARIMA/SARIMAX with explicitly configured orders."""

    complexity = 4
    requires_extra_dependency = True
    supports_exogenous = False

    def __init__(
        self,
        *,
        name: str = "arima",
        order: tuple[int, int, int] = (1, 1, 0),
        seasonal_order: tuple[int, int, int, int] | None = None,
    ) -> None:
        if name not in {"arima", "sarima", "sarimax"}:
            raise ValueError(f"Unsupported ARIMA family name: {name}")
        self.name = name
        self.order = order
        self.seasonal_order = seasonal_order or (0, 0, 0, 0)
        self.supports_exogenous = name == "sarimax"

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "ArimaForecaster":
        require_statsmodels()
        values = as_float_array(y, minimum=16)
        if self.supports_exogenous:
            exog_array = None if exog is None else np.asarray(exog, dtype=float)
            if exog_array is None:
                raise ValueError("SARIMAX requires configured exogenous features.")
        else:
            exog_array = None
        self.result = ARIMA(
            values,
            exog=exog_array,
            order=self.order,
            seasonal_order=self.seasonal_order,
            trend=None,
        ).fit()
        self.exog_width = 0 if exog_array is None else int(exog_array.shape[1])
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if self.supports_exogenous and self.exog_width:
            if exog_future is None:
                raise ValueError("Future exogenous data is required by the fitted ARIMA model.")
            exog_array = np.asarray(exog_future, dtype=float)
            if exog_array.shape != (horizon, self.exog_width):
                raise ValueError("Future exogenous data shape does not match the forecast.")
        else:
            exog_array = None
        values = np.asarray(self.result.forecast(steps=horizon, exog=exog_array), dtype=float)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{self.name} produced non-finite predictions.")
        return values

    def parameter_count(self) -> int:
        return int(len(self.result.params))
