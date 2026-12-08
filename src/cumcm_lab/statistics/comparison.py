"""Purpose-neutral model metric comparison on a fixed evaluation sample."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from .logistic_regression import evaluate_binary
from .types import _json_safe, as_numeric_vector


@dataclass
class ModelComparisonRow:
    """Named model metrics calculated on one declared evaluation sample."""

    model: str
    outcome_type: str
    n: int
    metrics: dict[str, float]
    complexity: int | None = None
    aic: float | None = None
    bic: float | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(self.__dict__)


def continuous_metrics(
    outcome: Sequence[float] | np.ndarray,
    prediction: Sequence[float] | np.ndarray,
) -> dict[str, float]:
    """RMSE, MAE, and R² on aligned finite observations."""
    target = as_numeric_vector(outcome, label="outcome", minimum=2)
    predicted = as_numeric_vector(prediction, label="prediction", minimum=2)
    if target.size != predicted.size:
        raise ValueError("outcome and prediction must have equal length.")
    return {
        "rmse": float(np.sqrt(mean_squared_error(target, predicted))),
        "mae": float(mean_absolute_error(target, predicted)),
        "r_squared": float(r2_score(target, predicted)),
    }


def compare_continuous_models(
    outcome: Sequence[float] | np.ndarray,
    predictions: Mapping[str, Sequence[float] | np.ndarray],
    *,
    training_mean: float | None = None,
    metadata: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[ModelComparisonRow]:
    """Compare predictions without choosing a winner from a single metric."""
    if not predictions:
        raise ValueError("At least one model prediction is required.")
    target = as_numeric_vector(outcome, label="outcome", minimum=2)
    candidates: dict[str, Sequence[float] | np.ndarray] = dict(predictions)
    if training_mean is not None:
        if not np.isfinite(training_mean):
            raise ValueError("training_mean must be finite.")
        candidates = {
            "mean_baseline": np.full(target.size, float(training_mean)),
            **candidates,
        }
    rows: list[ModelComparisonRow] = []
    for name, prediction in candidates.items():
        details = dict((metadata or {}).get(name, {}))
        rows.append(
            ModelComparisonRow(
                str(name),
                "continuous",
                int(target.size),
                continuous_metrics(target, prediction),
                _optional_int(details.get("complexity")),
                _optional_float(details.get("aic")),
                _optional_float(details.get("bic")),
                list(details.get("notes", [])),
            )
        )
    return rows


def compare_binary_models(
    outcome: Sequence[int] | np.ndarray,
    probabilities: Mapping[str, Sequence[float] | np.ndarray],
    *,
    threshold: float = 0.5,
    majority_probability: float | None = None,
    metadata: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[ModelComparisonRow]:
    """Compare binary probability models, optionally including a training baseline."""
    if not probabilities:
        raise ValueError("At least one probability model is required.")
    target = as_numeric_vector(outcome, label="outcome", minimum=2)
    candidates: dict[str, Sequence[float] | np.ndarray] = dict(probabilities)
    if majority_probability is not None:
        if not 0 <= float(majority_probability) <= 1:
            raise ValueError("majority_probability must lie between zero and one.")
        candidates = {
            "majority_baseline": np.full(target.size, float(majority_probability)),
            **candidates,
        }
    rows: list[ModelComparisonRow] = []
    for name, probability in candidates.items():
        binary = evaluate_binary(target, probability, threshold=threshold)
        details = dict((metadata or {}).get(name, {}))
        rows.append(
            ModelComparisonRow(
                str(name),
                "binary",
                int(target.size),
                {
                    "accuracy": binary.accuracy,
                    "precision": binary.precision,
                    "recall": binary.recall,
                    "f1": binary.f1,
                    "roc_auc": binary.roc_auc,
                    "brier_score": binary.brier_score,
                },
                _optional_int(details.get("complexity")),
                _optional_float(details.get("aic")),
                _optional_float(details.get("bic")),
                list(details.get("notes", [])),
            )
        )
    return rows


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    converted = float(value)
    return converted if np.isfinite(converted) else None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    converted = int(value)
    return converted if converted >= 0 else None
