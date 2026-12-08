"""Verified ODE initial-value integration and nonlinear parameter calibration."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any


def solve_nonlinear_least_squares(
    residual: Callable[[Any], Any],
    x0: Sequence[float],
    *,
    bounds: tuple[Any, Any] = (-float("inf"), float("inf")),
    jac: str | Callable[[Any], Any] = "2-point",
    max_nfev: int | None = None,
) -> Any:
    """Estimate parameters from an explicit residual vector."""
    from scipy.optimize import least_squares

    return least_squares(residual, x0, bounds=bounds, jac=jac, max_nfev=max_nfev)


def solve_ode_initial_value(
    rhs: Callable[[float, Any], Any], t_span: tuple[float, float], y0: Sequence[float], *,
    t_eval: Sequence[float] | None = None, events: Callable[..., Any] | Sequence[Callable[..., Any]] | None = None,
    method: str = "RK45", rtol: float = 1e-8, atol: float = 1e-10,
    max_step: float = float("inf"), dense_output: bool = False,
) -> Any:
    """Integrate an ODE IVP, preserving SciPy event semantics."""
    from scipy.integrate import solve_ivp

    return solve_ivp(
        rhs, t_span, y0, t_eval=t_eval, events=events, method=method,
        rtol=rtol, atol=atol, max_step=max_step, dense_output=dense_output,
    )


def _extract_event_arrays(sol: Any) -> tuple[list[Any], list[Any]]:
    import numpy as np

    return (
        [np.asarray(arr, dtype=float).reshape(-1) for arr in (getattr(sol, "t_events", None) or [])],
        [np.asarray(arr, dtype=float) for arr in (getattr(sol, "y_events", None) or [])],
    )


def _compare_ode_trajectories(
    sol_a: Any,
    sol_b: Any,
    *,
    t_eval: Sequence[float] | None,
) -> tuple[float, float, float]:
    """Compare two OdeResult objects on their overlapping time domain (or terminal events)."""
    import numpy as np

    if not (sol_a.success and sol_b.success):
        return math.inf, math.inf, math.inf

    ta = np.asarray(sol_a.t, dtype=float).reshape(-1)
    tb = np.asarray(sol_b.t, dtype=float).reshape(-1)
    if ta.size == 0 or tb.size == 0:
        if ta.size == 0 and tb.size == 0:
            tea, yea = _extract_event_arrays(sol_a)
            teb, yeb = _extract_event_arrays(sol_b)
            if len(tea) == len(teb) and any(arr.size > 0 for arr in tea):
                max_abs, max_rel, max_tdiff = 0.0, 0.0, 0.0
                for idx in range(len(tea)):
                    if tea[idx].size != teb[idx].size:
                        return math.inf, math.inf, math.inf
                    if tea[idx].size == 0:
                        continue
                    max_tdiff = max(max_tdiff, float(np.max(np.abs(tea[idx] - teb[idx]))))
                    if idx < len(yea) and idx < len(yeb) and yea[idx].shape == yeb[idx].shape and yea[idx].size > 0:
                        diff_ev = np.abs(yea[idx] - yeb[idx])
                        max_abs = max(max_abs, float(np.max(diff_ev)))
                        max_rel = max(max_rel, float(np.max(diff_ev / np.maximum(1.0, np.abs(yeb[idx])))))
                return max_abs, max_rel, max_tdiff
        return math.inf, math.inf, math.inf

    ya_arr = np.asarray(sol_a.y, dtype=float)
    yb_arr = np.asarray(sol_b.y, dtype=float)
    t0 = float(ta[0])
    ta_end = float(ta[-1])
    tb_end = float(tb[-1])
    end_time_diff = abs(ta_end - tb_end)
    forward = ta_end >= t0 and tb_end >= t0

    if t_eval is not None and ya_arr.shape == yb_arr.shape and np.allclose(ta, tb):
        ya, yb = ya_arr, yb_arr
    else:
        if forward:
            t_hi = min(ta_end, tb_end)
            if t_hi <= t0:
                return 0.0, 0.0, end_time_diff
            grid = np.linspace(t0, t_hi, 64)
        else:
            t_lo = max(ta_end, tb_end)
            if t_lo >= t0:
                return 0.0, 0.0, end_time_diff
            grid = np.linspace(t0, t_lo, 64)
        if getattr(sol_a, "sol", None) is not None and getattr(sol_b, "sol", None) is not None:
            ya = np.asarray(sol_a.sol(grid), dtype=float)
            yb = np.asarray(sol_b.sol(grid), dtype=float)
        elif forward:
            ya = np.vstack([np.interp(grid, ta, row) for row in ya_arr])
            yb = np.vstack([np.interp(grid, tb, row) for row in yb_arr])
        else:
            ya = np.vstack([np.interp(grid[::-1], ta[::-1], row[::-1])[::-1] for row in ya_arr])
            yb = np.vstack([np.interp(grid[::-1], tb[::-1], row[::-1])[::-1] for row in yb_arr])

    diff = np.abs(ya - yb)
    max_abs = float(np.max(diff))
    scale = np.maximum(1.0, np.abs(yb))
    max_rel = float(np.max(diff / scale))
    return max_abs, max_rel, end_time_diff


def solve_ode_verified(
    rhs: Callable[[float, Any], Any],
    t_span: tuple[float, float],
    y0: Sequence[float],
    *,
    t_eval: Sequence[float] | None = None,
    events: Callable[..., Any] | Sequence[Callable[..., Any]] | None = None,
    method: str = "RK45",
    rtol: float = 1e-7,
    atol: float = 1e-10,
    max_step: float = float("inf"),
    dense_output: bool = False,
    check_stiffness: bool = False,
    stiff_method: str = "Radau",
    invariant: Callable[[float, Any], Any] | Mapping[str, Callable[[float, Any], Any]] | None = None,
    invariant_tolerance: float = 1e-5,
    convergence_tolerance: float | None = None,
    event_tolerance: float = 1e-6,
    refinement_factor: float = 10.0,
) -> dict[str, Any]:
    """Solve an ODE IVP with tolerance-refinement, stiffness, invariant, and event verification."""
    import numpy as np
    from scipy.integrate import solve_ivp

    if float(refinement_factor) <= 1.0:
        raise ValueError("refinement_factor must be strictly greater than 1.0.")
    if float(rtol) <= 0.0 or float(atol) <= 0.0:
        raise ValueError("rtol and atol must be positive.")

    y0_arr = np.asarray(y0, dtype=float).reshape(-1)
    conv_tol = (
        float(convergence_tolerance)
        if convergence_tolerance is not None
        else max(100.0 * float(rtol), 1e-5)
    )
    need_dense = bool(dense_output or t_eval is None)
    warnings: list[str] = []

    base_sol = solve_ivp(
        rhs, t_span, y0_arr, t_eval=t_eval, events=events, method=method,
        rtol=float(rtol), atol=float(atol), max_step=max_step, dense_output=need_dense,
    )
    refined_rtol = float(rtol) / float(refinement_factor)
    refined_atol = float(atol) / float(refinement_factor)
    refined_sol = solve_ivp(
        rhs, t_span, y0_arr, t_eval=t_eval, events=events, method=method,
        rtol=refined_rtol, atol=refined_atol, max_step=max_step, dense_output=need_dense,
    )

    max_abs_diff, max_rel_diff, end_time_diff = _compare_ode_trajectories(
        base_sol, refined_sol, t_eval=t_eval
    )
    refinement_passed = (
        bool(base_sol.success)
        and bool(refined_sol.success)
        and math.isfinite(max_rel_diff)
        and max_rel_diff <= conv_tol
        and end_time_diff <= max(conv_tol, float(event_tolerance))
    )
    if not refinement_passed:
        warnings.append(
            f"Tolerance-refinement convergence check ({method}: rtol={rtol:g} vs {refined_rtol:g}) "
            f"did not pass (max_rel_diff={max_rel_diff:.3e}, end_time_diff={end_time_diff:.3e}, "
            f"tol={conv_tol:.3e})."
        )

    active_sol = refined_sol if refined_sol.success else base_sol
    method_used = method

    alt_stiff_method = stiff_method if stiff_method != method else "BDF"
    stiff_report: dict[str, Any] = {
        "checked": False, "stiff_method": alt_stiff_method, "stiffness_suspected": False,
        "stiff_fallback_used": False, "agreement_passed": True,
        "max_abs_diff": None, "max_rel_diff": None,
        "explicit_nfev": int(refined_sol.nfev), "stiff_nfev": None,
    }
    if check_stiffness or (not base_sol.success) or (not refined_sol.success) or (not refinement_passed):
        stiff_sol = solve_ivp(
            rhs, t_span, y0_arr, t_eval=t_eval, events=events, method=alt_stiff_method,
            rtol=refined_rtol, atol=refined_atol, max_step=max_step, dense_output=need_dense,
        )
        stiff_abs, stiff_rel, stiff_end_diff = _compare_ode_trajectories(
            refined_sol, stiff_sol, t_eval=t_eval
        )
        nfev_ratio = float(refined_sol.nfev) / float(max(1, int(stiff_sol.nfev)))
        stiff_agrees = (
            bool(refined_sol.success)
            and bool(stiff_sol.success)
            and math.isfinite(stiff_rel)
            and stiff_rel <= conv_tol
            and stiff_end_diff <= max(conv_tol, float(event_tolerance))
        )
        stiffness_suspected = (
            (not refined_sol.success and bool(stiff_sol.success))
            or (nfev_ratio > 4.0 and int(refined_sol.nfev) > 300)
            or (bool(stiff_sol.success) and not stiff_agrees)
        )
        stiff_fallback_used = False
        if (not active_sol.success or not refinement_passed) and stiff_sol.success:
            stiff_refined = solve_ivp(
                rhs, t_span, y0_arr, t_eval=t_eval, events=events, method=alt_stiff_method,
                rtol=refined_rtol / float(refinement_factor),
                atol=refined_atol / float(refinement_factor),
                max_step=max_step, dense_output=need_dense,
            )
            _, sr_rel, sr_end = _compare_ode_trajectories(stiff_sol, stiff_refined, t_eval=t_eval)
            active_sol = stiff_refined if stiff_refined.success else stiff_sol
            method_used = alt_stiff_method
            stiff_fallback_used = True
            refinement_passed = (
                bool(stiff_sol.success)
                and bool(stiff_refined.success)
                and sr_rel <= conv_tol
                and sr_end <= max(conv_tol, float(event_tolerance))
            )
            stiff_agrees = refinement_passed
            warnings.append(
                f"Primary method {method} failed or did not converge; switched to stiff "
                f"solver {alt_stiff_method} (self-refinement max_rel_diff={sr_rel:.3e})."
            )
        elif stiffness_suspected:
            warnings.append(
                f"Stiffness or method sensitivity detected comparing {method} vs {alt_stiff_method} "
                f"(max_rel_diff={stiff_rel:.3e}, nfev_ratio={nfev_ratio:.2f})."
            )
        stiff_report = {
            "checked": True, "stiff_method": alt_stiff_method,
            "stiff_success": bool(stiff_sol.success),
            "stiffness_suspected": bool(stiffness_suspected),
            "stiff_fallback_used": stiff_fallback_used,
            "agreement_passed": bool(stiff_agrees),
            "max_abs_diff": stiff_abs if math.isfinite(stiff_abs) else None,
            "max_rel_diff": stiff_rel if math.isfinite(stiff_rel) else None,
            "explicit_nfev": int(refined_sol.nfev), "stiff_nfev": int(stiff_sol.nfev),
            "nfev_ratio": nfev_ratio,
        }

    active_t = np.asarray(active_sol.t, dtype=float).reshape(-1)
    active_y = np.asarray(active_sol.y, dtype=float) if active_t.size > 0 else np.empty((y0_arr.size, 0), dtype=float)
    active_t_events, _ = _extract_event_arrays(active_sol)
    all_ev_times = [float(tv) for arr in active_t_events for tv in arr]
    event_terminated_before_t_eval = bool(
        active_sol.success and active_t.size == 0 and t_eval is not None and getattr(active_sol, "status", 0) == 1 and all_ev_times
    )
    if event_terminated_before_t_eval:
        t_eval_arr = np.asarray(t_eval, dtype=float).reshape(-1)
        first_te = f"{float(t_eval_arr[0]):g}" if t_eval_arr.size > 0 else "empty"
        no_regular_samples_reason: str | None = (
            f"Terminal event fired at t={all_ev_times[-1]:g} before first requested t_eval ({first_te}); inspect t_events and y_events."
        )
    elif active_t.size == 0:
        no_regular_samples_reason = "No regular sample points were returned by the ODE solver."
    else:
        no_regular_samples_reason = None

    invariant_report: dict[str, Any] = {
        "checked": False, "passed": True, "tolerance": float(invariant_tolerance), "invariants": {}
    }
    if invariant is not None and active_sol.success and active_t.size > 0:
        inv_map = dict(invariant) if isinstance(invariant, Mapping) else {"invariant": invariant}
        inv_details: dict[str, Any] = {}
        all_inv_ok = True
        for inv_name, inv_fn in inv_map.items():
            base_val = np.asarray(inv_fn(float(t_span[0]), y0_arr), dtype=float)
            base_scale = float(max(1.0, np.max(np.abs(base_val))))
            max_abs_drift = 0.0
            max_rel_drift = 0.0
            for k in range(active_t.size):
                cur_val = np.asarray(inv_fn(float(active_t[k]), active_y[:, k]), dtype=float)
                if not bool(np.all(np.isfinite(cur_val))):
                    max_abs_drift, max_rel_drift = math.inf, math.inf
                    break
                drift = float(np.max(np.abs(cur_val - base_val)))
                max_abs_drift = max(max_abs_drift, drift)
                max_rel_drift = max(max_rel_drift, drift / base_scale)
            passed_i = math.isfinite(max_abs_drift) and max_abs_drift <= float(invariant_tolerance)
            if not passed_i:
                all_inv_ok = False
                warnings.append(
                    f"Conservation invariant {inv_name!r} drifted by {max_abs_drift:.3e} "
                    f"(rel={max_rel_drift:.3e}), exceeding tolerance {invariant_tolerance:g}."
                )
            inv_details[str(inv_name)] = {
                "initial_value": float(base_val) if base_val.ndim == 0 else base_val.tolist(),
                "max_abs_drift": max_abs_drift if math.isfinite(max_abs_drift) else None,
                "max_rel_drift": max_rel_drift if math.isfinite(max_rel_drift) else None,
                "passed": passed_i,
            }
        invariant_report = {
            "checked": True, "passed": all_inv_ok,
            "tolerance": float(invariant_tolerance), "invariants": inv_details,
        }

    event_report: dict[str, Any] = {
        "checked": False, "passed": True, "tolerance": float(event_tolerance), "events": []
    }
    if events is not None and active_sol.success:
        event_fns = [events] if callable(events) else list(events)
        t_events_active = getattr(active_sol, "t_events", None) or []
        y_events_active = getattr(active_sol, "y_events", None) or []
        t_events_base = getattr(base_sol, "t_events", None) or []
        all_events_ok = True
        ev_details: list[dict[str, Any]] = []
        for idx, ev_fn in enumerate(event_fns):
            ev_name = getattr(ev_fn, "__name__", f"event_{idx}")
            times = [float(t) for t in t_events_active[idx]] if idx < len(t_events_active) else []
            states = (
                y_events_active[idx]
                if idx < len(y_events_active)
                else np.empty((0, y0_arr.size))
            )
            residuals = [
                abs(float(ev_fn(float(t_ev), np.asarray(y_ev, dtype=float))))
                for t_ev, y_ev in zip(times, states, strict=True)
            ]
            max_ev_res = max(residuals, default=0.0)
            base_times = [float(t) for t in t_events_base[idx]] if idx < len(t_events_base) else []
            count_match = True
            max_time_diff: float | None = 0.0
            if not stiff_report["stiff_fallback_used"] and base_sol.success:
                if len(times) != len(base_times):
                    count_match, max_time_diff = False, None
                elif times:
                    max_time_diff = max(abs(a - b) for a, b in zip(times, base_times, strict=True))
            ev_ok = (
                max_ev_res <= float(event_tolerance)
                and count_match
                and (max_time_diff is None or max_time_diff <= max(float(event_tolerance), conv_tol))
            )
            if not ev_ok:
                all_events_ok = False
                warnings.append(
                    f"Event verification failed for {ev_name!r} "
                    f"(max_residual={max_ev_res:.3e}, count_match={count_match}, "
                    f"max_time_diff={max_time_diff})."
                )
            ev_details.append(
                {
                    "name": ev_name, "count": len(times), "times": times, "residuals": residuals,
                    "max_residual": max_ev_res, "base_refinement_count_match": count_match,
                    "max_refinement_time_diff": max_time_diff, "passed": ev_ok,
                }
            )
        event_report = {
            "checked": True, "passed": all_events_ok,
            "tolerance": float(event_tolerance), "events": ev_details,
        }

    stiffness_ok = (not stiff_report["checked"]) or bool(stiff_report["agreement_passed"])
    verified = bool(
        active_sol.success
        and refinement_passed
        and stiffness_ok
        and invariant_report["passed"]
        and event_report["passed"]
    )
    return {
        "verified": verified,
        "success": bool(active_sol.success),
        "method_used": method_used,
        "t": active_t,
        "y": active_y,
        "t_events": getattr(active_sol, "t_events", None),
        "y_events": getattr(active_sol, "y_events", None),
        "event_terminated_before_t_eval": event_terminated_before_t_eval,
        "no_regular_samples_reason": no_regular_samples_reason,
        "solution": active_sol,
        "tolerance_refinement": {
            "base_rtol": float(rtol), "refined_rtol": refined_rtol,
            "base_atol": float(atol), "refined_atol": refined_atol,
            "tolerance": conv_tol,
            "max_abs_diff": max_abs_diff if math.isfinite(max_abs_diff) else None,
            "max_rel_diff": max_rel_diff if math.isfinite(max_rel_diff) else None,
            "end_time_diff": end_time_diff if math.isfinite(end_time_diff) else None,
            "passed": bool(refinement_passed),
        },
        "stiffness_check": stiff_report,
        "invariant_check": invariant_report,
        "event_check": event_report,
        "warnings": warnings,
    }


def calibrate_nonlinear_parameters(
    residual: Callable[[Any], Any],
    x0: Sequence[float],
    *,
    bounds: tuple[Any, Any] = (-float("inf"), float("inf")),
    jac: str | Callable[[Any], Any] = "2-point",
    method: str = "trf",
    loss: str = "linear",
    max_nfev: int | None = None,
    parameter_names: Sequence[str] | None = None,
    confidence_level: float = 0.95,
    condition_number_threshold: float = 1e6,
    bound_tolerance: float = 1e-6,
) -> dict[str, Any]:
    """Calibrate nonlinear parameters with Jacobian covariance, CI, and identifiability checks."""
    import numpy as np
    from scipy.optimize import least_squares
    from scipy.stats import t as student_t

    if not (0.0 < float(confidence_level) < 1.0):
        raise ValueError("confidence_level must lie strictly between 0 and 1.")

    x0_arr = np.asarray(x0, dtype=float).reshape(-1)
    n_params = int(x0_arr.size)
    if n_params == 0:
        raise ValueError("x0 must contain at least one parameter.")

    names = (
        [str(name) for name in parameter_names]
        if parameter_names is not None
        else [f"p_{i}" for i in range(n_params)]
    )
    if len(names) != n_params:
        raise ValueError("parameter_names length must match x0 length.")

    fit = least_squares(
        residual, x0_arr, bounds=bounds, jac=jac, method=method, loss=loss, max_nfev=max_nfev
    )
    theta = np.asarray(fit.x, dtype=float).reshape(-1)
    recomputed_r = np.asarray(residual(theta), dtype=float).reshape(-1)
    n_obs = int(recomputed_r.size)
    dof = n_obs - n_params

    warnings: list[str] = []
    if not bool(fit.success):
        warnings.append(f"least_squares did not report clean convergence: {fit.message}")
    if loss != "linear":
        warnings.append(
            f"Robust loss={loss!r} was used; Gauss-Newton covariance and CIs are approximate."
        )

    rss = float(np.dot(recomputed_r, recomputed_r)) if n_obs > 0 else math.nan
    rmse = float(math.sqrt(rss / n_obs)) if n_obs > 0 else math.nan
    mae = float(np.mean(np.abs(recomputed_r))) if n_obs > 0 else math.nan
    max_abs_res = float(np.max(np.abs(recomputed_r))) if n_obs > 0 else math.nan
    mean_res = float(np.mean(recomputed_r)) if n_obs > 0 else math.nan
    std_res = float(np.std(recomputed_r, ddof=1)) if n_obs > 1 else 0.0
    durbin_watson = (
        float(np.sum(np.diff(recomputed_r) ** 2) / rss)
        if n_obs >= 2 and math.isfinite(rss) and rss > 0.0
        else None
    )
    residual_variance = (rss / float(dof)) if dof > 0 and math.isfinite(rss) else None
    if dof <= 0:
        warnings.append(
            f"Insufficient degrees of freedom (n_obs={n_obs}, n_params={n_params}, dof={dof}); "
            "parameter covariance and confidence intervals cannot be estimated."
        )

    active_bounds: list[dict[str, Any]] = []
    lb_raw, ub_raw = bounds
    lb_arr = np.broadcast_to(np.asarray(lb_raw, dtype=float), (n_params,))
    ub_arr = np.broadcast_to(np.asarray(ub_raw, dtype=float), (n_params,))
    for idx, name in enumerate(names):
        if math.isfinite(float(lb_arr[idx])) and abs(theta[idx] - lb_arr[idx]) <= bound_tolerance:
            active_bounds.append({"parameter": name, "side": "lower", "bound": float(lb_arr[idx])})
        if math.isfinite(float(ub_arr[idx])) and abs(ub_arr[idx] - theta[idx]) <= bound_tolerance:
            active_bounds.append({"parameter": name, "side": "upper", "bound": float(ub_arr[idx])})
    if active_bounds:
        warnings.append(
            "One or more calibrated parameters lie on a bound "
            f"({', '.join(item['parameter'] for item in active_bounds)}); "
            "interior asymptotic confidence intervals may be invalid."
        )

    J = np.asarray(fit.jac, dtype=float)
    if J.ndim == 1:
        J = J.reshape(-1, n_params)
    _, singular_values, vt = np.linalg.svd(J, full_matrices=False)
    s_max = float(singular_values[0]) if singular_values.size else 0.0
    s_min = float(singular_values[-1]) if singular_values.size else 0.0
    eps = float(np.finfo(float).eps)
    if jac == "2-point":
        rank_tol = max(J.shape) * math.sqrt(eps) * max(s_max, 1.0)
    elif jac == "3-point":
        rank_tol = max(J.shape) * (eps ** (2.0 / 3.0)) * max(s_max, 1.0)
    else:
        rank_tol = max(J.shape) * eps * max(s_max, 1.0)
    jac_rank = int(np.sum(singular_values > rank_tol))
    cond_num = (
        float(s_max / s_min)
        if singular_values.size == n_params and s_min > 0.0
        else float("inf")
    )

    identifiable = (
        jac_rank == n_params
        and math.isfinite(cond_num)
        and cond_num <= float(condition_number_threshold)
    )
    if jac_rank < n_params:
        null_vec = vt[-1] if vt.size else np.zeros(n_params)
        dominant = [names[i] for i in range(n_params) if abs(float(null_vec[i])) >= 0.25]
        warnings.append(
            f"Jacobian is rank-deficient (rank={jac_rank} < n_params={n_params}); "
            f"parameters are locally unidentifiable (near-nullspace involves: {dominant or names})."
        )
    elif cond_num > float(condition_number_threshold):
        warnings.append(
            f"Jacobian is ill-conditioned (condition_number={cond_num:.3e} > "
            f"{condition_number_threshold:.3e}); parameter estimates are weakly identifiable."
        )

    covariance_list: list[list[float]] | None = None
    correlation_list: list[list[float]] | None = None
    std_errors: dict[str, float | None] = {name: None for name in names}
    conf_intervals: dict[str, tuple[float | None, float | None]] = {
        name: (None, None) for name in names
    }
    t_crit: float | None = None

    if dof > 0 and residual_variance is not None and jac_rank == n_params and s_min > 0.0:
        cov_unscaled = (vt.T / (singular_values ** 2)) @ vt
        cov = residual_variance * cov_unscaled
        se = np.sqrt(np.maximum(0.0, np.diag(cov)))
        t_crit = float(student_t.ppf(0.5 + 0.5 * float(confidence_level), df=dof))
        covariance_list = cov.tolist()
        denom = np.outer(se, se)
        with np.errstate(divide="ignore", invalid="ignore"):
            corr = np.where(denom > 0.0, cov / denom, np.nan)
        correlation_list = [
            [None if not math.isfinite(float(val)) else float(val) for val in row]
            for row in corr
        ]
        for idx, name in enumerate(names):
            se_i = float(se[idx])
            half_width = t_crit * se_i
            std_errors[name] = se_i
            conf_intervals[name] = (float(theta[idx] - half_width), float(theta[idx] + half_width))

    return {
        "success": bool(fit.success),
        "status": int(fit.status),
        "message": str(fit.message),
        "nfev": int(fit.nfev),
        "x": [float(v) for v in theta],
        "parameters": {name: float(val) for name, val in zip(names, theta, strict=True)},
        "covariance": covariance_list,
        "correlation": correlation_list,
        "standard_errors": std_errors,
        "confidence_intervals": conf_intervals,
        "confidence_level": float(confidence_level),
        "t_critical": t_crit,
        "degrees_of_freedom": int(dof),
        "jacobian_rank": jac_rank,
        "singular_values": [float(v) for v in singular_values],
        "condition_number": cond_num if math.isfinite(cond_num) else None,
        "identifiable": bool(identifiable),
        "active_bounds": active_bounds,
        "residual_diagnostics": {
            "n_observations": n_obs, "n_parameters": n_params, "degrees_of_freedom": int(dof),
            "rss": rss, "rmse": rmse, "mae": mae, "max_abs_residual": max_abs_res,
            "mean_residual": mean_res, "std_residual": std_res,
            "residual_variance_s2": residual_variance, "durbin_watson": durbin_watson,
        },
        "warnings": warnings,
        "raw_result": fit,
    }


__all__ = [
    "_compare_ode_trajectories",
    "calibrate_nonlinear_parameters",
    "solve_nonlinear_least_squares",
    "solve_ode_initial_value",
    "solve_ode_verified",
]
