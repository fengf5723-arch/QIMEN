"""Leakage-safe Ridge and Lasso fitting with fold-local standardization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
from sklearn.linear_model import Lasso, Ridge
from sklearn.model_selection import KFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .types import _json_safe, as_numeric_matrix, as_numeric_vector


@dataclass
class RegularizationResult:
    """Selected penalized model and its auditable cross-validation path."""

    kind: str
    model: Any = field(repr=False)
    feature_names: list[str] = field(default_factory=list)
    selected_alpha: float = 0.0
    intercept: float = 0.0
    coefficients: np.ndarray = field(default_factory=lambda: np.empty(0))
    alphas: np.ndarray = field(default_factory=lambda: np.empty(0))
    coefficient_path: np.ndarray = field(default_factory=lambda: np.empty((0, 0)))
    cross_validation_rmse: np.ndarray = field(default_factory=lambda: np.empty(0))
    fold_rmse: np.ndarray = field(default_factory=lambda: np.empty((0, 0)))
    fold_preprocessing: list[dict[str, Any]] = field(default_factory=list)
    cv_folds: int = 0
    random_seed: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "kind": self.kind,
                "feature_names": self.feature_names,
                "selected_alpha": self.selected_alpha,
                "intercept": self.intercept,
                "coefficients": self.coefficients,
                "alphas": self.alphas,
                "coefficient_path": self.coefficient_path,
                "cross_validation_rmse": self.cross_validation_rmse,
                "fold_rmse": self.fold_rmse,
                "fold_preprocessing": self.fold_preprocessing,
                "cv_folds": self.cv_folds,
                "random_seed": self.random_seed,
                "warnings": self.warnings,
            }
        )


def fit_regularized(
    predictors: Sequence[Sequence[float]] | np.ndarray,
    outcome: Sequence[float] | np.ndarray,
    feature_names: Sequence[str] | None = None,
    *,
    kind: str = "ridge",
    alphas: Sequence[float] | np.ndarray | None = None,
    cv_folds: int = 5,
    random_seed: int = 20260726,
    max_iterations: int = 100000,
) -> RegularizationResult:
    """Choose alpha by K-fold CV with a scaler fitted inside every training fold."""
    matrix = as_numeric_matrix(predictors, label="predictors", minimum_rows=4)
    target = as_numeric_vector(outcome, label="outcome", minimum=4)
    if matrix.shape[0] != target.size:
        raise ValueError("predictors and outcome must have equal row counts.")
    if kind not in {"ridge", "lasso"}:
        raise ValueError("kind must be 'ridge' or 'lasso'.")
    if (
        not isinstance(cv_folds, int)
        or isinstance(cv_folds, bool)
        or not 2 <= cv_folds <= target.size
    ):
        raise ValueError("cv_folds must be between two and the observation count.")
    names = (
        [str(item) for item in feature_names]
        if feature_names is not None
        else [f"x{index + 1}" for index in range(matrix.shape[1])]
    )
    if len(names) != matrix.shape[1] or len(set(names)) != len(names):
        raise ValueError("feature_names must be unique and match predictor columns.")
    alpha_values = np.asarray(
        (
            np.logspace(-4, 3, 20)
            if kind == "ridge"
            else np.logspace(-4, 1, 20)
        )
        if alphas is None
        else alphas,
        dtype=float,
    )
    if (
        alpha_values.ndim != 1
        or alpha_values.size < 1
        or not np.all(np.isfinite(alpha_values))
        or np.any(alpha_values < 0)
        or (kind == "lasso" and np.any(alpha_values <= 0))
    ):
        raise ValueError("alphas must be a finite vector (strictly positive for Lasso).")
    alpha_values = np.unique(alpha_values)
    splitter = KFold(n_splits=cv_folds, shuffle=True, random_state=random_seed)
    splits = list(splitter.split(matrix))
    fold_rmse = np.empty((alpha_values.size, cv_folds), dtype=float)
    fold_preprocessing: list[dict[str, Any]] = []
    for fold, (train_indices, validation_indices) in enumerate(splits):
        scaler = StandardScaler().fit(matrix[train_indices])
        fold_preprocessing.append(
            {
                "fold": fold + 1,
                "train_size": int(train_indices.size),
                "validation_size": int(validation_indices.size),
                "scaler_mean": scaler.mean_.tolist(),
                "scaler_scale": scaler.scale_.tolist(),
            }
        )
    for alpha_index, alpha in enumerate(alpha_values):
        for fold, (train_indices, validation_indices) in enumerate(splits):
            model = _pipeline(kind, float(alpha), random_seed, max_iterations)
            model.fit(matrix[train_indices], target[train_indices])
            prediction = np.asarray(
                model.predict(matrix[validation_indices]),
                dtype=float,
            )
            fold_rmse[alpha_index, fold] = float(
                np.sqrt(np.mean((target[validation_indices] - prediction) ** 2))
            )
    mean_rmse = np.mean(fold_rmse, axis=1)
    selected_index = int(np.argmin(mean_rmse))
    selected_alpha = float(alpha_values[selected_index])
    selected_model = _pipeline(
        kind,
        selected_alpha,
        random_seed,
        max_iterations,
    )
    selected_model.fit(matrix, target)
    intercept, coefficients = _source_scale_coefficients(selected_model)
    coefficient_path = np.empty((alpha_values.size, matrix.shape[1]), dtype=float)
    for index, alpha in enumerate(alpha_values):
        path_model = _pipeline(kind, float(alpha), random_seed, max_iterations)
        path_model.fit(matrix, target)
        _, coefficient_path[index] = _source_scale_coefficients(path_model)
    warnings = [
        "Regularized coefficients are predictive shrinkage estimates and do not "
        "inherit ordinary OLS p-values or causal meaning."
    ]
    if kind == "lasso" and np.any(np.isclose(coefficients, 0.0, atol=1e-12)):
        warnings.append(
            "Lasso-selected zero coefficients are not evidence that excluded variables "
            "lack scientific importance."
        )
    return RegularizationResult(
        kind,
        selected_model,
        names,
        selected_alpha,
        intercept,
        coefficients,
        alpha_values,
        coefficient_path,
        mean_rmse,
        fold_rmse,
        fold_preprocessing,
        cv_folds,
        int(random_seed),
        warnings,
    )


def predict_regularized(
    fitted: RegularizationResult,
    predictors: Sequence[Sequence[float]] | np.ndarray,
) -> np.ndarray:
    """Predict using the selected scaler/model pipeline."""
    matrix = as_numeric_matrix(predictors, label="predictors")
    if matrix.shape[1] != len(fitted.feature_names):
        raise ValueError("Prediction columns do not match the fitted model.")
    prediction = np.asarray(fitted.model.predict(matrix), dtype=float)
    if not np.all(np.isfinite(prediction)):
        raise ValueError("Regularized model produced non-finite predictions.")
    return prediction


def _pipeline(kind: str, alpha: float, seed: int, max_iterations: int) -> Any:
    estimator: Any
    if kind == "ridge":
        estimator = Ridge(alpha=alpha)
    else:
        estimator = Lasso(
            alpha=alpha,
            max_iter=max_iterations,
            random_state=seed,
            selection="cyclic",
        )
    return make_pipeline(StandardScaler(), estimator)


def _source_scale_coefficients(model: Any) -> tuple[float, np.ndarray]:
    scaler = model.steps[0][1]
    estimator = model.steps[-1][1]
    standardized = np.asarray(estimator.coef_, dtype=float)
    coefficients = standardized / scaler.scale_
    intercept = float(estimator.intercept_ - np.sum(standardized * scaler.mean_ / scaler.scale_))
    return intercept, coefficients
