"""OLS regression (with VIF, heteroskedasticity & influence diagnostics) and Logistic regression (separation & ORs)."""

from __future__ import annotations

import math
import warnings
from typing import Any, Sequence

import numpy as np
from scipy import stats
import statsmodels.api as sm
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.stattools import durbin_watson
from statsmodels.tools.sm_exceptions import ConvergenceWarning, PerfectSeparationError, PerfectSeparationWarning


def _as_design(X: Sequence[Sequence[float]] | Sequence[float] | np.ndarray, feature_names: Sequence[str] | None, min_rows: int = 3) -> tuple[np.ndarray, list[str]]:
    mat = np.asarray(X, dtype=float)
    if mat.ndim == 1: mat = mat.reshape(-1, 1)
    if mat.ndim != 2 or mat.shape[0] < min_rows or mat.shape[1] < 1 or not bool(np.all(np.isfinite(mat))):
        raise ValueError(f"X must be finite 2D with >= {min_rows} rows.")
    names = [str(n) for n in feature_names] if feature_names is not None else [f"x{i + 1}" for i in range(mat.shape[1])]
    if len(names) != mat.shape[1] or len(set(names)) != len(names): raise ValueError("Invalid feature_names.")
    return mat, names


def compute_vif(X: Sequence[Sequence[float]] | np.ndarray, *, feature_names: Sequence[str] | None = None, vif_warning_threshold: float = 5.0) -> dict[str, Any]:
    """Compute per-predictor VIF, tolerance, and design-matrix condition number."""
    mat, names = _as_design(X, feature_names, 3)
    rows, cols = mat.shape
    stds = np.std(mat, axis=0, ddof=1)
    if bool(np.any(stds <= 1e-15)): raise ValueError("VIF undefined for constant predictor(s).")
    z = (mat - np.mean(mat, axis=0)) / stds
    vifs, tols = {}, {}
    for j, name in enumerate(names):
        if cols == 1: tols[name], vifs[name] = 1.0, 1.0; continue
        tgt, oth = z[:, j], np.column_stack([np.ones(rows), np.delete(z, j, axis=1)])
        pred = oth @ np.linalg.lstsq(oth, tgt, rcond=None)[0]
        tol = max(0.0, float(np.sum((tgt - pred) ** 2)) / max(float(np.sum((tgt - np.mean(tgt)) ** 2)), 1e-30))
        tols[name], vifs[name] = tol, (float("inf") if tol <= 1e-12 else 1.0 / tol)
    cond = float(np.linalg.cond(z))
    return {"vif": {k: (v if math.isfinite(v) else None) for k, v in vifs.items()}, "vif_raw": vifs, "tolerance": tols, "condition_number": cond if math.isfinite(cond) else None, "rank": int(np.linalg.matrix_rank(z)), "high_vif_features": [k for k, v in vifs.items() if (not math.isfinite(v)) or v >= vif_warning_threshold]}


def fit_ols(X: Sequence[Sequence[float]] | Sequence[float] | np.ndarray, y: Sequence[float] | np.ndarray, *, feature_names: Sequence[str] | None = None, add_intercept: bool = True, robust_cov: str | None = "HC3", confidence: float = 0.95, alpha: float = 0.05) -> dict[str, Any]:
    """Fit OLS with HC3 robust SEs, mean-baseline comparison, VIF, Breusch-Pagan, and influence diagnostics."""
    mat, names = _as_design(X, feature_names, 4)
    tgt = np.asarray(y, dtype=float).reshape(-1)
    if tgt.size != mat.shape[0] or not bool(np.all(np.isfinite(tgt))): raise ValueError("Invalid outcome y.")
    des = sm.add_constant(mat, has_constant="add") if add_intercept else mat.copy()
    if tgt.size <= des.shape[1] or int(np.linalg.matrix_rank(des)) < des.shape[1]: raise ValueError("OLS design matrix is rank deficient or underdetermined.")
    m = sm.OLS(tgt, des, hasconst=add_intercept).fit()
    rob = m.get_robustcov_results(cov_type=robust_cov.upper()) if robust_cov else None
    ci_c = np.asarray(m.conf_int(alpha=1.0 - confidence), dtype=float)
    ci_r = np.asarray(rob.conf_int(alpha=1.0 - confidence), dtype=float) if rob is not None else None
    coefs = [
        {"name": nm, "estimate": float(m.params[i]), "se": float(m.bse[i]), "t": float(m.tvalues[i]), "p_value": float(m.pvalues[i]),
         "ci": [float(ci_c[i, 0]), float(ci_c[i, 1])], "robust_se": None if rob is None else float(rob.bse[i]),
         "robust_p_value": None if rob is None else float(rob.pvalues[i]), "robust_ci": None if ci_r is None else [float(ci_r[i, 0]), float(ci_r[i, 1])]}
        for i, nm in enumerate((["intercept"] if add_intercept else []) + names)
    ]
    res = np.asarray(m.resid, dtype=float)
    rmse, mae, b_rmse = float(np.sqrt(np.mean(res ** 2))), float(np.mean(np.abs(res))), float(np.sqrt(np.mean((tgt - np.mean(tgt)) ** 2)))
    vif_rep = compute_vif(mat, feature_names=names) if np.all(np.std(mat, axis=0, ddof=1) > 1e-15) else None
    lm, lm_p, fs, fp = het_breuschpagan(res, des if add_intercept else sm.add_constant(des, has_constant="add"), robust=True)
    sh_p = float(stats.shapiro(res).pvalue) if (3 <= res.size <= 5000 and float(np.std(res)) > 1e-12) else None
    infl = m.get_influence()
    infl_rows = [int(i) for i in np.where((np.asarray(infl.cooks_distance[0]) > 4.0 / tgt.size) | (np.asarray(infl.hat_matrix_diag) > 2.0 * des.shape[1] / tgt.size))[0]]
    warns = ([f"Heteroskedasticity detected (BP p={float(lm_p):.3g}); prefer {robust_cov or 'HC3'} SEs."] if float(lm_p) < alpha else []) + ([f"High VIF: {vif_rep['high_vif_features']}"] if (vif_rep and vif_rep["high_vif_features"]) else [])
    return {
        "n": int(tgt.size), "r_squared": float(m.rsquared), "adjusted_r_squared": float(m.rsquared_adj),
        "rmse": rmse, "mae": mae, "baseline_mean_rmse": b_rmse, "rmse_improvement_vs_mean_baseline": (b_rmse - rmse) / max(b_rmse, 1e-12),
        "f_statistic": float(m.fvalue) if math.isfinite(float(m.fvalue)) else None, "f_p_value": float(m.f_pvalue) if math.isfinite(float(m.f_pvalue)) else None,
        "aic": float(m.aic), "bic": float(m.bic), "robust_cov": robust_cov, "coefficients": coefs,
        "diagnostics": {"vif": vif_rep, "breusch_pagan_lm": float(lm), "breusch_pagan_p_value": float(lm_p), "breusch_pagan_f": float(fs), "breusch_pagan_f_p_value": float(fp), "heteroskedasticity_detected": bool(float(lm_p) < alpha), "shapiro_p_value": sh_p, "durbin_watson": float(durbin_watson(res)), "influential_rows": infl_rows},
        "warnings": warns,
    }


def fit_logistic(X: Sequence[Sequence[float]] | Sequence[float] | np.ndarray, y: Sequence[int] | np.ndarray, *, feature_names: Sequence[str] | None = None, add_intercept: bool = True, confidence: float = 0.95, max_iter: int = 200, allow_quasi_separation: bool = False) -> dict[str, Any]:
    """Fit binary Logit with complete-separation detection, Odds Ratios, CIs, and majority baseline."""
    mat, names = _as_design(X, feature_names, 4)
    tgt = np.asarray(y, dtype=float).reshape(-1)
    if tgt.size != mat.shape[0] or not bool(np.all(np.isfinite(tgt))) or np.unique(tgt).tolist() != [0.0, 1.0]:
        raise ValueError("Logistic regression requires finite binary (0/1) outcome with both classes.")
    if min(int(np.sum(tgt == 0)), int(np.sum(tgt == 1))) < 2: raise ValueError("Need >= 2 obs per class.")
    des = sm.add_constant(mat, has_constant="add") if add_intercept else mat.copy()
    if tgt.size <= des.shape[1] or int(np.linalg.matrix_rank(des)) < des.shape[1]: raise ValueError("Rank-deficient or underdetermined logistic design.")
    warns: list[str] = []
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            m = sm.Logit(tgt, des).fit(disp=False, maxiter=max_iter, warn_convergence=True)
        for item in caught:
            if issubclass(item.category, PerfectSeparationWarning): raise ValueError("Complete separation prevents ordinary logistic inference.")
            if issubclass(item.category, (ConvergenceWarning, RuntimeWarning)): warns.append(str(item.message))
    except PerfectSeparationError as exc:
        raise ValueError("Complete separation prevents ordinary logistic inference.") from exc
    except np.linalg.LinAlgError as exc:
        raise ValueError("Singular Fisher information matrix in logistic regression.") from exc
    params, probs = np.asarray(m.params, dtype=float), np.asarray(m.predict(des), dtype=float)
    max_c = float(np.max(np.abs(params))) if bool(np.all(np.isfinite(params))) else math.inf
    ext_f = float(np.mean((probs < 1e-8) | (probs > 1.0 - 1e-8)))
    eta = des @ params if bool(np.all(np.isfinite(params))) else np.zeros_like(tgt)
    sep = bool(bool(np.all(np.isfinite(params))) and (float(np.min(eta[tgt == 1])) > float(np.max(eta[tgt == 0])) if add_intercept else float(np.min(eta[tgt == 1])) > 0.0 > float(np.max(eta[tgt == 0]))))
    conv = bool(m.mle_retvals.get("converged", False))
    if sep and (not conv or max_c > 20.0 or ext_f > 0.95 or float(m.llf) > -1e-4):
        raise ValueError("Complete separation prevents ordinary logistic inference.")
    if not conv: raise ValueError("Logistic regression did not converge.")
    if (max_c > 20.0 or ext_f > 0.95) and not allow_quasi_separation: raise ValueError("Quasi-complete separation suspected.")
    ci = np.asarray(m.conf_int(alpha=1.0 - confidence), dtype=float)
    coefs = [
        {"name": nm, "estimate": float(m.params[i]), "se": float(m.bse[i]), "z": float(m.tvalues[i]), "p_value": float(m.pvalues[i]),
         "ci": [float(ci[i, 0]), float(ci[i, 1])], "odds_ratio": float(math.exp(float(m.params[i]))),
         "odds_ratio_ci": [float(math.exp(float(ci[i, 0]))), float(math.exp(float(ci[i, 1])))]}
        for i, nm in enumerate((["intercept"] if add_intercept else []) + names)
    ]
    p1 = float(np.mean(tgt))
    return {"n": int(tgt.size), "event_count": int(np.sum(tgt)), "log_likelihood": float(m.llf), "llr_statistic": float(m.llr), "llr_p_value": float(m.llr_pvalue), "pseudo_r_squared": float(m.prsquared), "converged": conv, "accuracy": float(np.mean((probs >= 0.5) == (tgt == 1))), "majority_baseline_accuracy": max(p1, 1.0 - p1), "brier_score": float(np.mean((probs - tgt) ** 2)), "coefficients": coefs, "warnings": warns}
