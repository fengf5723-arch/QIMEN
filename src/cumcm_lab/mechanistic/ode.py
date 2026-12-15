"""Verified stiff/non-stiff ODE integration (tolerance/stiffness/invariant checks) & parameter calibration."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import least_squares
from scipy.stats import t as student_t


def _diff(sa: Any, sb: Any, t_eval: Sequence[float] | None) -> tuple[float, float, float]:
    if not (sa.success and sb.success) or sa.t.size == 0 or sb.t.size == 0:
        return math.inf, math.inf, math.inf
    ta, tb, yaa, ybb = np.asarray(sa.t, float), np.asarray(sb.t, float), np.asarray(sa.y, float), np.asarray(sb.y, float)
    ed = abs(float(ta[-1]) - float(tb[-1]))
    if t_eval is not None and yaa.shape == ybb.shape and bool(np.allclose(ta, tb)):
        ya, yb = yaa, ybb
    else:
        t0 = float(ta[0]); fwd = float(ta[-1]) >= t0 and float(tb[-1]) >= t0
        g = np.linspace(t0, min(float(ta[-1]), float(tb[-1])) if fwd else max(float(ta[-1]), float(tb[-1])), 64)
        ya = np.asarray(sa.sol(g), float) if getattr(sa, "sol", None) else np.vstack([np.interp(g, ta, r) for r in yaa])
        yb = np.asarray(sb.sol(g), float) if getattr(sb, "sol", None) else np.vstack([np.interp(g, tb, r) for r in ybb])
    d = np.abs(ya - yb)
    return float(np.max(d)), float(np.max(d / np.maximum(1.0, np.abs(yb)))), ed


def solve_ode_verified(
    rhs: Callable[[float, np.ndarray], Any], t_span: tuple[float, float], y0: Sequence[float], *,
    t_eval: Sequence[float] | None = None, events: Callable[..., Any] | Sequence[Callable[..., Any]] | None = None,
    method: str = "RK45", rtol: float = 1e-7, atol: float = 1e-10, max_step: float = math.inf,
    check_stiffness: bool = False, stiff_method: str = "Radau",
    invariant: Callable[[float, np.ndarray], Any] | Mapping[str, Callable[[float, np.ndarray], Any]] | None = None,
    invariant_tolerance: float = 1e-5, convergence_tolerance: float | None = None,
    event_tolerance: float = 1e-6, refinement_factor: float = 10.0,
) -> dict[str, Any]:
    """Solve ODE IVP with tolerance-refinement, stiffness auto-fallback, invariant drift, and event checks."""
    if refinement_factor <= 1.0 or rtol <= 0.0 or atol <= 0.0:
        raise ValueError("refinement_factor > 1 and rtol, atol > 0 required.")
    y0a = np.asarray(y0, dtype=float).reshape(-1)
    ctol = float(convergence_tolerance) if convergence_tolerance is not None else max(100.0 * rtol, 1e-5)
    dense, warns = (t_eval is None), []
    b = solve_ivp(rhs, t_span, y0a, t_eval=t_eval, events=events, method=method, rtol=rtol, atol=atol, max_step=max_step, dense_output=dense)
    rr, ra = rtol / refinement_factor, atol / refinement_factor
    r = solve_ivp(rhs, t_span, y0a, t_eval=t_eval, events=events, method=method, rtol=rr, atol=ra, max_step=max_step, dense_output=dense)
    ad, rd, ed = _diff(b, r, t_eval)
    ref_ok = bool(b.success and r.success and rd <= ctol and ed <= max(ctol, event_tolerance))
    act, m_used = (r if r.success else b), method
    alt = stiff_method if stiff_method != method else "BDF"
    s_rep: dict[str, Any] = {"checked": False, "stiff_method": alt, "stiffness_suspected": False, "stiff_fallback_used": False, "agreement_passed": True}
    if check_stiffness or not ref_ok:
        s1 = solve_ivp(rhs, t_span, y0a, t_eval=t_eval, events=events, method=alt, rtol=rr, atol=ra, max_step=max_step, dense_output=dense)
        sa, sr, se = _diff(r, s1, t_eval)
        rat = float(r.nfev) / max(1, int(s1.nfev))
        ag = bool(r.success and s1.success and sr <= ctol and se <= max(ctol, event_tolerance))
        susp = bool((not r.success and s1.success) or (rat > 4.0 and r.nfev > 300) or (s1.success and not ag))
        fb = False
        if (not act.success or not ref_ok) and s1.success:
            s2 = solve_ivp(rhs, t_span, y0a, t_eval=t_eval, events=events, method=alt, rtol=rr / refinement_factor, atol=ra / refinement_factor, max_step=max_step, dense_output=dense)
            _, srr, sre = _diff(s1, s2, t_eval)
            act, m_used, fb = (s2 if s2.success else s1), alt, True
            ref_ok = ag = bool(s1.success and s2.success and srr <= ctol and sre <= max(ctol, event_tolerance))
            warns.append(f"Switched to stiff solver {alt} (rel_diff={srr:.3e}).")
        s_rep = {"checked": True, "stiff_method": alt, "stiff_success": bool(s1.success), "stiffness_suspected": susp, "stiff_fallback_used": fb, "agreement_passed": ag, "max_abs_diff": sa if math.isfinite(sa) else None, "max_rel_diff": sr if math.isfinite(sr) else None, "explicit_nfev": int(r.nfev), "stiff_nfev": int(s1.nfev), "nfev_ratio": rat}

    inv_rep: dict[str, Any] = {"checked": False, "passed": True, "invariants": {}}
    if invariant is not None and act.success and act.t.size > 0:
        imap = dict(invariant) if isinstance(invariant, Mapping) else {"invariant": invariant}
        all_ok, det = True, {}
        for nm, fn in imap.items():
            v0 = np.asarray(fn(float(t_span[0]), y0a), dtype=float); sc = float(max(1.0, np.max(np.abs(v0))))
            ma = max((float(np.max(np.abs(np.asarray(fn(float(act.t[k]), act.y[:, k]), float) - v0))) for k in range(act.t.size)), default=0.0)
            ok = math.isfinite(ma) and ma <= invariant_tolerance; all_ok = all_ok and ok
            if not ok: warns.append(f"Invariant {nm!r} drifted by {ma:.3e} > {invariant_tolerance:g}.")
            det[str(nm)] = {"initial_value": float(v0) if v0.ndim == 0 else v0.tolist(), "max_abs_drift": ma, "max_rel_drift": ma / sc, "passed": ok}
        inv_rep = {"checked": True, "passed": all_ok, "tolerance": float(invariant_tolerance), "invariants": det}

    ev_ok, ev_d = True, []
    if events is not None and act.success:
        fns = [events] if callable(events) else list(events)
        tes, yes = getattr(act, "t_events", None) or [], getattr(act, "y_events", None) or []
        for idx, fn in enumerate(fns):
            ts = [float(x) for x in tes[idx]] if idx < len(tes) else []
            ys = yes[idx] if idx < len(yes) else np.empty((0, y0a.size))
            mr = max((abs(float(fn(tv, np.asarray(yv, float)))) for tv, yv in zip(ts, ys, strict=True)), default=0.0)
            ok = mr <= event_tolerance; ev_ok = ev_ok and ok
            ev_d.append({"name": getattr(fn, "__name__", f"event_{idx}"), "times": ts, "max_residual": mr, "passed": ok})

    return {
        "verified": bool(act.success and ref_ok and (not s_rep["checked"] or s_rep["agreement_passed"]) and inv_rep["passed"] and ev_ok),
        "success": bool(act.success), "method_used": m_used, "t": act.t, "y": act.y,
        "tolerance_refinement": {"max_abs_diff": ad if math.isfinite(ad) else None, "max_rel_diff": rd if math.isfinite(rd) else None, "passed": ref_ok},
        "stiffness_check": s_rep, "invariant_check": inv_rep, "event_check": {"checked": events is not None, "passed": ev_ok, "events": ev_d}, "warnings": warns,
    }


def calibrate_nonlinear_parameters(
    residual: Callable[[np.ndarray], Any], x0: Sequence[float], *,
    bounds: tuple[Any, Any] = (-math.inf, math.inf), jac: str | Callable[[np.ndarray], Any] = "2-point",
    method: str = "trf", parameter_names: Sequence[str] | None = None,
    confidence_level: float = 0.95, condition_number_threshold: float = 1e6,
) -> dict[str, Any]:
    """Calibrate mechanistic parameters with Jacobian SVD identifiability and Gauss-Newton CIs."""
    x0a = np.asarray(x0, dtype=float).reshape(-1); p = x0a.size
    names = [str(n) for n in parameter_names] if parameter_names is not None else [f"p_{i}" for i in range(p)]
    fit = least_squares(residual, x0a, bounds=bounds, jac=jac, method=method)
    th, r = np.asarray(fit.x, float), np.asarray(residual(fit.x), float).reshape(-1)
    n_obs, dof, rss = r.size, r.size - p, float(np.dot(r, r))
    J = np.asarray(fit.jac, float).reshape(-1, p)
    _, sv, vt = np.linalg.svd(J, full_matrices=False)
    smax, smin = (float(sv[0]), float(sv[-1])) if sv.size else (0.0, 0.0)
    rk = int(np.sum(sv > max(J.shape) * math.sqrt(np.finfo(float).eps) * max(smax, 1.0)))
    cond = (smax / smin) if (sv.size == p and smin > 0) else math.inf
    se_m: dict[str, float | None] = {n: None for n in names}; ci_m: dict[str, list[float | None]] = {n: [None, None] for n in names}
    if dof > 0 and rk == p and smin > 0:
        se = np.sqrt(np.maximum(0.0, np.diag((rss / dof) * ((vt.T / (sv ** 2)) @ vt))))
        tc = float(student_t.ppf(0.5 + 0.5 * confidence_level, df=dof))
        for i, n in enumerate(names): se_m[n] = float(se[i]); ci_m[n] = [float(th[i] - tc * se[i]), float(th[i] + tc * se[i])]
    return {
        "success": bool(fit.success), "parameters": {n: float(v) for n, v in zip(names, th, strict=True)},
        "standard_errors": se_m, "confidence_intervals": ci_m, "jacobian_rank": rk,
        "condition_number": cond if math.isfinite(cond) else None,
        "identifiable": bool(rk == p and math.isfinite(cond) and cond <= condition_number_threshold),
        "residual_diagnostics": {"n_observations": n_obs, "dof": dof, "rss": rss, "rmse": float(math.sqrt(rss / max(n_obs, 1))), "mae": float(np.mean(np.abs(r))), "durbin_watson": float(np.sum(np.diff(r) ** 2) / rss) if (n_obs >= 2 and rss > 0) else None},
    }


calibrate_ode_parameters = calibrate_nonlinear_parameters
