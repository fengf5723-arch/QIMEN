"""Residual, heteroskedasticity, dependence, and influence diagnostics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import stats
import statsmodels.api as sm
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.stattools import durbin_watson

from .linear_regression import LinearRegressionFit
from .types import _json_safe


@dataclass
class RegressionDiagnostics:
    """Diagnostic statistics and row-level influence evidence."""

    residual_fitted_correlation: float
    shapiro_statistic: float | None
    shapiro_p_value: float | None
    breusch_pagan_lm: float
    breusch_pagan_p_value: float
    breusch_pagan_f: float
    breusch_pagan_f_p_value: float
    durbin_watson: float
    leverage: np.ndarray
    studentized_residuals: np.ndarray
    cooks_distance: np.ndarray
    dffits: np.ndarray
    dfbetas: np.ndarray
    leverage_threshold: float
    cooks_distance_threshold: float
    dffits_threshold: float
    influential_rows: list[int]
    warnings: list[str] = field(default_factory=list)
    heteroskedasticity_test: str = "koenker_breusch_pagan"

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(self.__dict__)


def diagnose_linear_model(
    fitted: LinearRegressionFit,
    *,
    alpha: float = 0.05,
) -> RegressionDiagnostics:
    """Diagnose a fitted OLS model without deleting or altering observations."""
    if not 0 < float(alpha) < 1:
        raise ValueError("alpha must be between zero and one.")
    model = fitted.model
    residuals = np.asarray(model.resid, dtype=float)
    predicted = np.asarray(model.fittedvalues, dtype=float)
    if residuals.size < 3:
        raise ValueError("Regression diagnostics require at least three residuals.")
    residual_fitted = (
        float(np.corrcoef(residuals, predicted)[0, 1])
        if np.std(predicted) > 0 and np.std(residuals) > 0
        else 0.0
    )
    shapiro_statistic: float | None = None
    shapiro_p_value: float | None = None
    warnings: list[str] = []
    if 3 <= residuals.size <= 5000:
        shapiro = stats.shapiro(residuals)
        shapiro_statistic = float(shapiro.statistic)
        shapiro_p_value = float(shapiro.pvalue)
        if shapiro_p_value < alpha:
            warnings.append(
                "Residual normality is doubtful; this chiefly affects small-sample inference."
            )
    else:
        warnings.append("Shapiro-Wilk was omitted outside its configured sample-size range.")
    exog = np.asarray(model.model.exog, dtype=float)
    if exog.ndim == 1:
        exog = exog.reshape(-1, 1)
    has_const_col = any(
        float(np.ptp(exog[:, col])) <= 1e-12 and bool(np.all(np.abs(exog[:, col]) > 1e-12))
        for col in range(exog.shape[1])
    )
    bp_exog = (
        exog
        if has_const_col
        else np.asarray(sm.add_constant(exog, has_constant="add"), dtype=float)
    )
    lm, lm_p, f_value, f_p = het_breuschpagan(
        residuals,
        bp_exog,
        robust=True,
    )
    if float(lm_p) < alpha:
        warnings.append(
            "The studentized Koenker-Breusch-Pagan diagnostic indicates "
            "heteroskedasticity; prefer robust standard errors or a justified "
            "transformation."
        )
    dw_value = float(durbin_watson(residuals))
    influence = model.get_influence()
    leverage = np.asarray(influence.hat_matrix_diag, dtype=float)
    studentized = np.asarray(influence.resid_studentized_external, dtype=float)
    cooks = np.asarray(influence.cooks_distance[0], dtype=float)
    dffits = np.asarray(influence.dffits[0], dtype=float)
    dfbetas = np.asarray(influence.dfbetas, dtype=float)
    rows = residuals.size
    parameters = fitted.parameter_count
    leverage_threshold = 2 * parameters / rows
    cooks_threshold = 4 / rows
    dffits_threshold = 2 * np.sqrt(parameters / rows)
    influential_mask = (
        (leverage > leverage_threshold)
        | (np.abs(studentized) > 3)
        | (cooks > cooks_threshold)
        | (np.abs(dffits) > dffits_threshold)
        | np.any(np.abs(dfbetas) > 2 / np.sqrt(rows), axis=1)
    )
    influential = np.where(influential_mask)[0].astype(int).tolist()
    if influential:
        warnings.append(
            "Influential observations were detected; verify data and compare retained/"
            "excluded sensitivity without automatic deletion."
        )
    warnings.append(
        "Durbin-Watson is only an auxiliary ordered-residual check and cannot prove "
        "cross-sectional independence."
    )
    return RegressionDiagnostics(
        residual_fitted,
        shapiro_statistic,
        shapiro_p_value,
        float(lm),
        float(lm_p),
        float(f_value),
        float(f_p),
        dw_value,
        leverage,
        studentized,
        cooks,
        dffits,
        dfbetas,
        float(leverage_threshold),
        float(cooks_threshold),
        float(dffits_threshold),
        influential,
        warnings,
    )


def component_residuals(
    fitted: LinearRegressionFit,
) -> dict[str, np.ndarray]:
    """Return component-plus-residual values for every fitted predictor.

    For predictor ``x_j`` this interface returns ``e + beta_j * x_j``.  It uses
    the already fitted design matrix and never refits, searches, or evaluates a
    formula string.  Curvature in a component-residual plot is diagnostic
    evidence, not automatic permission to add a polynomial term.
    """
    design = np.asarray(fitted.design_matrix, dtype=float)
    residuals = np.asarray(fitted.residuals, dtype=float)
    coefficients = np.asarray(fitted.model.params, dtype=float)
    if design.ndim != 2 or design.shape[0] != residuals.size:
        raise ValueError(
            "Fitted design matrix and residuals must have aligned rows."
        )
    offset = 1 if fitted.add_intercept else 0
    if design.shape[1] != len(fitted.predictor_names) + offset:
        raise ValueError(
            "Fitted design columns do not match registered predictor names."
        )
    if coefficients.size != design.shape[1]:
        raise ValueError(
            "Fitted coefficients do not match the stored design matrix."
        )
    result = {
        name: residuals + coefficients[index + offset] * design[:, index + offset]
        for index, name in enumerate(fitted.predictor_names)
    }
    if not all(np.isfinite(values).all() for values in result.values()):
        raise ValueError("Component residuals contain non-finite values.")
    return result
