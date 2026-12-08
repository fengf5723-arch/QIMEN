"""Time-ordered holdout and rolling-origin backtesting."""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from .base import FloatArray, Forecaster
from .metrics import metric_bundle


@dataclass(frozen=True)
class Fold:
    """Half-open training and test index ranges."""

    fold: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int


def make_folds(
    length: int,
    *,
    method: str,
    forecast_horizon: int,
    folds: int = 5,
    step: int = 1,
    initial_train_size: int | None = None,
    test_size: int | None = None,
    window_size: int | None = None,
    minimum_train_size: int = 8,
) -> list[Fold]:
    """Create time-respecting folds without random shuffling or future leakage."""
    if length < 2:
        raise ValueError("Backtesting requires at least two observations.")
    if forecast_horizon < 1 or folds < 1 or step < 1:
        raise ValueError("forecast_horizon, folds, and step must be positive.")
    size = test_size or forecast_horizon
    if size < 1:
        raise ValueError("test_size must be positive.")
    if method == "holdout":
        train_end = length - size
        if train_end < minimum_train_size:
            raise ValueError(
                f"Data is too short for holdout: need at least "
                f"{minimum_train_size + size}, got {length}."
            )
        return [Fold(1, 0, train_end, train_end, length)]
    if method not in {"rolling_origin", "expanding_window", "sliding_window"}:
        raise ValueError(f"Unsupported time-series split method: {method}")
    if initial_train_size is None:
        initial_train_size = length - size - step * (folds - 1)
    if initial_train_size < minimum_train_size:
        maximum_folds = max(0, (length - size - minimum_train_size) // step + 1)
        raise ValueError(
            f"Requested {folds} folds would leave only {initial_train_size} training rows. "
            f"Use at most {maximum_folds} folds or reduce test_size."
        )
    output: list[Fold] = []
    for index in range(folds):
        test_start = initial_train_size + index * step
        test_end = test_start + size
        if test_end > length:
            raise ValueError(
                f"Fold {index + 1} exceeds data length; reduce folds, step, or test_size."
            )
        if method == "sliding_window":
            if window_size is None:
                raise ValueError("sliding_window requires window_size.")
            train_start = max(0, test_start - window_size)
        else:
            train_start = 0
        if test_start - train_start < minimum_train_size:
            raise ValueError(f"Fold {index + 1} has an unreasonably small training set.")
        output.append(Fold(index + 1, train_start, test_start, test_start, test_end))
    return output


def _timestamp(value: Any) -> str:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return str(value)


def _causal_fold_inputs(
    values: FloatArray,
    exog_array: NDArray[np.float64] | None,
    fold: Fold,
    *,
    missing_strategy: str,
) -> tuple[FloatArray, FloatArray, NDArray[np.float64] | None, NDArray[np.float64] | None]:
    raw_train_y = values[fold.train_start : fold.train_end]
    test_y = values[fold.test_start : fold.test_end].copy()
    if np.isnan(raw_train_y).any():
        if missing_strategy != "forward_fill":
            raise ValueError("Target contains NaN or infinite values after preprocessing.")
        train_y = pd.Series(raw_train_y, dtype=float).ffill().to_numpy(dtype=float)
        if not np.all(np.isfinite(train_y)):
            raise ValueError(
                "Causal forward filling cannot fill leading missing values."
            )
    else:
        train_y = raw_train_y.copy()

    if exog_array is None:
        return train_y, test_y, None, None

    raw_train_exog = exog_array[fold.train_start : fold.train_end]
    raw_test_exog = exog_array[fold.test_start : fold.test_end]
    if np.isnan(raw_train_exog).any() or np.isnan(raw_test_exog).any():
        if missing_strategy != "forward_fill":
            raise ValueError("Exogenous features remain non-finite after preprocessing.")
        train_exog = pd.DataFrame(raw_train_exog).ffill().to_numpy(dtype=float)
        if not np.all(np.isfinite(train_exog)):
            raise ValueError(
                "Causal forward filling cannot fill leading missing values."
            )
        # Never forward-fill test_exog from post-origin observations (>= fold.train_end);
        # carry forward only the last pre-origin training state.
        test_exog = np.where(np.isnan(raw_test_exog), train_exog[-1:], raw_test_exog)
    else:
        train_exog = raw_train_exog.copy()
        test_exog = raw_test_exog.copy()
    return train_y, test_y, train_exog, test_exog


def _naive_scale(insample: FloatArray, seasonal_period: int | None) -> float | None:
    period = seasonal_period or 1
    finite = insample[np.isfinite(insample)]
    if len(finite) <= period:
        return None
    scale = float(np.mean(np.abs(finite[period:] - finite[:-period])))
    if scale <= 1e-12:
        return None
    return scale


def backtest_model(
    factory: Callable[[], Forecaster],
    *,
    y: FloatArray,
    times: Sequence[Any],
    folds: Sequence[Fold],
    seasonal_period: int | None,
    exog: NDArray[np.float64] | None = None,
    missing_strategy: str = "report",
) -> dict[str, Any]:
    """Fit a fresh model per fold and aggregate out-of-sample predictions."""
    values = np.asarray(y, dtype=float)
    if values.ndim != 1:
        raise ValueError("Expected a one-dimensional target array.")
    if len(values) < 1:
        raise ValueError("Expected at least 1 observations, got 0.")
    if np.any(np.isinf(values)):
        raise ValueError("Target contains NaN or infinite values after preprocessing.")
    if len(times) != len(values):
        raise ValueError("Time labels must align with target values.")
    if exog is not None:
        exog_array = np.asarray(exog, dtype=float)
        if exog_array.ndim != 2 or len(exog_array) != len(values):
            raise ValueError("Exogenous data must be 2D and align with the target.")
        if np.any(np.isinf(exog_array)):
            raise ValueError("Exogenous features remain non-finite after preprocessing.")
    else:
        exog_array = None
    first_model = factory()
    result: dict[str, Any] = {
        "model": first_model.name,
        "status": "running",
        "complexity": first_model.complexity,
        "requires_extra_dependency": first_model.requires_extra_dependency,
        "parameter_count": None,
        "folds": [],
        "predictions": [],
        "metrics": {},
        "warnings": [],
        "error_type": None,
        "error_message": None,
    }
    all_actual: list[float] = []
    all_predicted: list[float] = []
    pooled_scaled_errors: list[float] = []
    try:
        for fold in folds:
            model = factory()
            train_y, test_y, train_exog, test_exog = _causal_fold_inputs(
                values,
                exog_array,
                fold,
                missing_strategy=missing_strategy,
            )
            missing_test_count = int(np.isnan(test_y).sum())
            if missing_test_count > 0:
                result["warnings"].append(
                    f"Fold {fold.fold} contains {missing_test_count} missing test target "
                    "observation(s); metrics evaluate finite test pairs without imputing test_y."
                )
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                model.fit(train_y, train_exog)
                predicted = np.asarray(model.predict(len(test_y), test_exog), dtype=float)
                if predicted.ndim != 1 or len(predicted) != len(test_y):
                    raise ValueError("Predictions must be one-dimensional and match the test length.")
                if not np.all(np.isfinite(predicted)):
                    raise ValueError("Predictions contain NaN or infinite values.")
                if np.any(np.isfinite(test_y)):
                    fold_metrics = metric_bundle(
                        test_y,
                        predicted,
                        insample=train_y,
                        seasonal_period=seasonal_period,
                    )
                else:
                    fold_metrics = {
                        "mae": None,
                        "rmse": None,
                        "smape": None,
                        "mape": None,
                        "r2": None,
                        "mase": None,
                    }
            fold_scale = _naive_scale(train_y, seasonal_period)
            result["warnings"].extend(str(item.message) for item in caught)
            result["folds"].append(
                {
                    **asdict(fold),
                    "train_time_start": _timestamp(times[fold.train_start]),
                    "train_time_end": _timestamp(times[fold.train_end - 1]),
                    "test_time_start": _timestamp(times[fold.test_start]),
                    "test_time_end": _timestamp(times[fold.test_end - 1]),
                    "metrics": fold_metrics,
                }
            )
            for offset, (actual_value, predicted_value) in enumerate(
                zip(test_y, predicted, strict=True)
            ):
                actual_finite = bool(np.isfinite(actual_value))
                result["predictions"].append(
                    {
                        "fold": fold.fold,
                        "row_index": fold.test_start + offset,
                        "time": _timestamp(times[fold.test_start + offset]),
                        "actual": float(actual_value) if actual_finite else None,
                        "predicted": float(predicted_value),
                        "residual": (
                            float(actual_value - predicted_value) if actual_finite else None
                        ),
                    }
                )
                if actual_finite:
                    all_actual.append(float(actual_value))
                    all_predicted.append(float(predicted_value))
                    if fold_scale is not None:
                        pooled_scaled_errors.append(
                            float(abs(actual_value - predicted_value) / fold_scale)
                        )
            result["parameter_count"] = model.parameter_count()
        first_train, _, _, _ = _causal_fold_inputs(
            values,
            exog_array,
            folds[0],
            missing_strategy=missing_strategy,
        )
        pooled_metrics = metric_bundle(
            all_actual,
            all_predicted,
            insample=first_train,
            seasonal_period=seasonal_period,
        )
        pooled_mase = (
            float(np.mean(pooled_scaled_errors)) if pooled_scaled_errors else None
        )
        pooled_metrics["mase"] = (
            pooled_mase if pooled_mase is not None and math.isfinite(pooled_mase) else None
        )
        result["metrics"] = pooled_metrics
        primary_values = [
            fold_result["metrics"]["rmse"]
            for fold_result in result["folds"]
            if fold_result["metrics"]["rmse"] is not None
        ]
        result["stability"] = {
            "fold_rmse_mean": float(np.mean(primary_values)),
            "fold_rmse_std": float(np.std(primary_values)),
        }
        result["status"] = "succeeded"
    except Exception as exc:
        result["status"] = "failed"
        result["error_type"] = type(exc).__name__
        result["error_message"] = str(exc)
    return result


def backtest_models(
    factories: Sequence[Callable[[], Forecaster]],
    *,
    y: FloatArray,
    times: Sequence[Any],
    folds: Sequence[Fold],
    seasonal_period: int | None,
    exog: NDArray[np.float64] | None = None,
    missing_strategy: str = "report",
) -> list[dict[str, Any]]:
    """Evaluate every model on exactly the same time-ordered folds."""
    return [
        backtest_model(
            factory,
            y=y,
            times=times,
            folds=folds,
            seasonal_period=seasonal_period,
            exog=exog,
            missing_strategy=missing_strategy,
        )
        for factory in factories
    ]
