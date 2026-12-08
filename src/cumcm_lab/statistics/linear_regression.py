"""Ordinary least squares with conventional and robust inference kept separate."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import statsmodels.api as sm

from .intervals import PredictionIntervals, regression_prediction_intervals
from .types import (
    CoefficientEstimate,
    ConfidenceInterval,
    _json_safe,
    as_numeric_matrix,
    as_numeric_vector,
)


ROBUST_COVARIANCE_TYPES = {"HC0", "HC1", "HC2", "HC3"}


@dataclass
class LinearRegressionFit:
    """A fitted OLS model plus serializable inferential evidence."""

    model: Any = field(repr=False)
    robust_model: Any | None = field(default=None, repr=False)
    predictor_names: list[str] = field(default_factory=list)
    coefficient_names: list[str] = field(default_factory=list)
    coefficients: list[CoefficientEstimate] = field(default_factory=list)
    design_matrix: np.ndarray = field(default_factory=lambda: np.empty((0, 0)), repr=False)
    outcome: np.ndarray = field(default_factory=lambda: np.empty(0), repr=False)
    fitted_values: np.ndarray = field(default_factory=lambda: np.empty(0))
    residuals: np.ndarray = field(default_factory=lambda: np.empty(0))
    n: int = 0
    parameter_count: int = 0
    degrees_of_freedom_residual: float = 0.0
    r_squared: float = 0.0
    adjusted_r_squared: float = 0.0
    rmse: float = 0.0
    mae: float = 0.0
    f_statistic: float | None = None
    f_p_value: float | None = None
    aic: float = 0.0
    bic: float = 0.0
    robust_covariance: str | None = None
    standardized_coefficients: dict[str, float] = field(default_factory=dict)
    add_intercept: bool = True

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "predictor_names": self.predictor_names,
                "coefficient_names": self.coefficient_names,
                "coefficients": [item.to_dict() for item in self.coefficients],
                "fitted_values": self.fitted_values,
                "residuals": self.residuals,
                "n": self.n,
                "parameter_count": self.parameter_count,
                "degrees_of_freedom_residual": self.degrees_of_freedom_residual,
                "r_squared": self.r_squared,
                "adjusted_r_squared": self.adjusted_r_squared,
                "rmse": self.rmse,
                "mae": self.mae,
                "f_statistic": self.f_statistic,
                "f_p_value": self.f_p_value,
                "aic": self.aic,
                "bic": self.bic,
                "robust_covariance": self.robust_covariance,
                "standardized_coefficients": self.standardized_coefficients,
                "add_intercept": self.add_intercept,
            }
        )


def fit_ols(
    predictors: Sequence[Sequence[float]] | Sequence[float] | np.ndarray,
    outcome: Sequence[float] | np.ndarray,
    feature_names: Sequence[str] | None = None,
    *,
    add_intercept: bool = True,
    robust_covariance: str | None = "HC3",
    confidence: float = 0.95,
) -> LinearRegressionFit:
    """Fit OLS and optionally add HC0-HC3 robust inferential columns."""
    matrix = np.asarray(predictors, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    matrix = as_numeric_matrix(matrix, label="predictors", minimum_rows=3)
    target = as_numeric_vector(outcome, label="outcome", minimum=3)
    if matrix.shape[0] != target.size:
        raise ValueError("predictors and outcome must have equal row counts.")
    names = (
        [str(item) for item in feature_names]
        if feature_names is not None
        else [f"x{index + 1}" for index in range(matrix.shape[1])]
    )
    if len(names) != matrix.shape[1] or len(set(names)) != len(names):
        raise ValueError("feature_names must be unique and match predictor columns.")
    if not 0 < float(confidence) < 1:
        raise ValueError("confidence must be between zero and one.")
    if robust_covariance is not None:
        robust_covariance = str(robust_covariance).upper()
        if robust_covariance not in ROBUST_COVARIANCE_TYPES:
            raise ValueError("robust_covariance must be HC0, HC1, HC2, HC3, or None.")
    design = sm.add_constant(matrix, has_constant="add") if add_intercept else matrix.copy()
    coefficient_names = (["intercept"] if add_intercept else []) + names
    if target.size <= design.shape[1]:
        raise ValueError("OLS requires more observations than estimated parameters.")
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("OLS design matrix is rank deficient.")
    model = sm.OLS(target, design, hasconst=add_intercept).fit()
    robust_model = (
        model.get_robustcov_results(cov_type=robust_covariance)
        if robust_covariance is not None
        else None
    )
    conventional_intervals = np.asarray(
        model.conf_int(alpha=1 - confidence),
        dtype=float,
    )
    robust_intervals = (
        np.asarray(robust_model.conf_int(alpha=1 - confidence), dtype=float)
        if robust_model is not None
        else None
    )
    estimates: list[CoefficientEstimate] = []
    for index, name in enumerate(coefficient_names):
        estimates.append(
            CoefficientEstimate(
                name,
                float(model.params[index]),
                float(model.bse[index]),
                float(model.tvalues[index]),
                float(model.pvalues[index]),
                ConfidenceInterval(
                    float(conventional_intervals[index, 0]),
                    float(conventional_intervals[index, 1]),
                    confidence,
                    "ols_t",
                ),
                (
                    float(robust_model.bse[index])
                    if robust_model is not None
                    else None
                ),
                (
                    float(robust_model.tvalues[index])
                    if robust_model is not None
                    else None
                ),
                (
                    float(robust_model.pvalues[index])
                    if robust_model is not None
                    else None
                ),
                (
                    ConfidenceInterval(
                        float(robust_intervals[index, 0]),
                        float(robust_intervals[index, 1]),
                        confidence,
                        robust_covariance or "",
                    )
                    if robust_intervals is not None
                    else None
                ),
            )
        )
    fitted = np.asarray(model.fittedvalues, dtype=float)
    residuals = np.asarray(model.resid, dtype=float)
    standardized: dict[str, float] = {}
    target_scale = float(np.std(target, ddof=1))
    if target_scale > 0:
        for index, name in enumerate(names):
            standardized[name] = float(
                model.params[index + int(add_intercept)]
                * np.std(matrix[:, index], ddof=1)
                / target_scale
            )
    return LinearRegressionFit(
        model=model,
        robust_model=robust_model,
        predictor_names=names,
        coefficient_names=coefficient_names,
        coefficients=estimates,
        design_matrix=design,
        outcome=target,
        fitted_values=fitted,
        residuals=residuals,
        n=int(target.size),
        parameter_count=int(design.shape[1]),
        degrees_of_freedom_residual=float(model.df_resid),
        r_squared=float(model.rsquared),
        adjusted_r_squared=float(model.rsquared_adj),
        rmse=float(np.sqrt(np.mean(residuals**2))),
        mae=float(np.mean(np.abs(residuals))),
        f_statistic=_optional_float(model.fvalue),
        f_p_value=_optional_float(model.f_pvalue),
        aic=float(model.aic),
        bic=float(model.bic),
        robust_covariance=robust_covariance,
        standardized_coefficients=standardized,
        add_intercept=add_intercept,
    )


def predict_ols(
    fitted: LinearRegressionFit,
    predictors: Sequence[Sequence[float]] | Sequence[float] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> PredictionIntervals:
    """Predict with separate mean-confidence and new-observation intervals."""
    matrix = np.asarray(predictors, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    matrix = as_numeric_matrix(matrix, label="predictors")
    if matrix.shape[1] != len(fitted.predictor_names):
        raise ValueError("Prediction columns do not match the fitted model.")
    design = (
        sm.add_constant(matrix, has_constant="add")
        if fitted.add_intercept
        else matrix
    )
    return regression_prediction_intervals(
        fitted.model,
        design,
        confidence=confidence,
    )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if np.isfinite(number) else None
