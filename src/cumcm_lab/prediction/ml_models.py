"""Controlled lag-feature machine-learning forecasters."""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Lasso, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from .base import FloatArray, Forecaster, as_float_array
from .features import build_lagged_features, recursive_feature_row


class LagRegressorForecaster(Forecaster):
    """Recursively predict from strictly past target lags and known exogenous values."""

    complexity = 4
    supports_exogenous = True

    def __init__(
        self,
        model_name: str,
        *,
        lags: int = 6,
        random_seed: int = 20260726,
        parameters: dict[str, Any] | None = None,
    ) -> None:
        if lags < 1:
            raise ValueError("ML lag count must be positive.")
        self.name = model_name
        self.lags = lags
        self.random_seed = random_seed
        self.parameters = parameters or {}
        self.model = self._build_model()

    def _build_model(self) -> Any:
        if self.name == "ridge":
            alpha = float(self.parameters.get("alpha", 1.0))
            return make_pipeline(StandardScaler(), Ridge(alpha=alpha))
        if self.name == "lasso":
            alpha = float(self.parameters.get("alpha", 0.01))
            return make_pipeline(
                StandardScaler(),
                Lasso(alpha=alpha, max_iter=10000, random_state=self.random_seed),
            )
        if self.name == "random_forest":
            return RandomForestRegressor(
                n_estimators=int(self.parameters.get("n_estimators", 200)),
                max_depth=self.parameters.get("max_depth"),
                random_state=self.random_seed,
                n_jobs=1,
            )
        if self.name == "gradient_boosting":
            return GradientBoostingRegressor(
                n_estimators=int(self.parameters.get("n_estimators", 100)),
                max_depth=int(self.parameters.get("max_depth", 3)),
                random_state=self.random_seed,
            )
        if self.name == "svr":
            return make_pipeline(
                StandardScaler(),
                SVR(
                    C=float(self.parameters.get("C", 1.0)),
                    epsilon=float(self.parameters.get("epsilon", 0.1)),
                ),
            )
        raise ValueError(f"Unsupported ML model: {self.name}")

    def fit(
        self,
        y: FloatArray,
        exog: NDArray[np.float64] | None = None,
    ) -> "LagRegressorForecaster":
        values = as_float_array(y, minimum=max(self.lags + 6, 12))
        matrix, target = build_lagged_features(values, lags=self.lags, exog=exog)
        self.model.fit(matrix, target)
        self.history = values.tolist()
        self.exog_width = 0 if exog is None else int(np.asarray(exog).shape[1])
        return self

    def predict(
        self,
        horizon: int,
        exog_future: NDArray[np.float64] | None = None,
    ) -> FloatArray:
        if horizon < 1:
            raise ValueError("Forecast horizon must be positive.")
        if self.exog_width:
            if exog_future is None:
                raise ValueError("Future exogenous values are required for this fitted model.")
            exog_array = np.asarray(exog_future, dtype=float)
            if exog_array.shape != (horizon, self.exog_width):
                raise ValueError(
                    "Future exogenous data must match forecast horizon and feature count."
                )
        else:
            exog_array = None
        history = list(self.history)
        predictions: list[float] = []
        for step in range(horizon):
            row = recursive_feature_row(
                history,
                lags=self.lags,
                exog_row=None if exog_array is None else exog_array[step],
            )
            prediction = float(self.model.predict(row)[0])
            if not np.isfinite(prediction):
                raise ValueError(f"{self.name} produced a non-finite prediction.")
            predictions.append(prediction)
            history.append(prediction)
        return np.asarray(predictions, dtype=float)

    def parameter_count(self) -> int | None:
        final_model = self.model.steps[-1][1] if hasattr(self.model, "steps") else self.model
        coefficients = getattr(final_model, "coef_", None)
        if coefficients is not None:
            return int(np.asarray(coefficients).size + 1)
        return None
