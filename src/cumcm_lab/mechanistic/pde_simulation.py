"""1D advection-diffusion-reaction PDE solver (MOL) and variance-reduced Monte Carlo."""

from __future__ import annotations

import inspect
import math
from collections.abc import Callable, Mapping, Sequence
from statistics import NormalDist
from typing import Any


def _eval_scalar_or_time(val: Any, t: float) -> float:
    return float(val(t)) if callable(val) else float(val)


def _normalize_bc(bc: Mapping[str, Any] | None, *, side: str) -> dict[str, Any]:
    if bc is None:
        return {"type": "neumann", "flux": 0.0, "derivative": None, "side": side}
    btype = str(bc.get("type", "neumann")).strip().lower()
    if btype == "insulated":
        return {"type": "neumann", "flux": 0.0, "derivative": None, "side": side}
    if btype == "dirichlet":
        if "value" not in bc:
            raise ValueError(f"Dirichlet {side}_bc requires a 'value' entry.")
        return {"type": "dirichlet", "value": bc["value"], "side": side}
    if btype == "neumann":
        if "derivative" in bc and bc["derivative"] is not None:
            return {"type": "neumann", "flux": None, "derivative": bc["derivative"], "side": side}
        if "outward_flux" in bc and bc["outward_flux"] is not None:
            out_f = bc["outward_flux"]
            inward = (lambda t, fn=out_f: -float(fn(t))) if callable(out_f) else -float(out_f)
            return {"type": "neumann", "flux": inward, "derivative": None, "side": side}
        raw_flux = bc.get("flux", bc.get("value", 0.0))
        return {"type": "neumann", "flux": raw_flux, "derivative": None, "side": side}
    if btype == "robin":
        h_val = bc.get("h", bc.get("alpha", bc.get("transfer_coeff", None)))
        if h_val is None:
            raise ValueError(f"Robin {side}_bc requires convective coefficient 'h'.")
        u_inf = bc.get("u_inf", bc.get("ambient", bc.get("value", 0.0)))
        return {"type": "robin", "h": h_val, "u_inf": u_inf, "side": side}
    raise ValueError(
        f"Unsupported {side}_bc type {btype!r}; expected 'dirichlet', 'neumann', 'insulated', or 'robin'."
    )


def _make_reaction_caller(reaction: Callable[..., Any] | None) -> Callable[[Any, float, Any], Any] | None:
    if reaction is None:
        return None
    try:
        n_params = len(inspect.signature(reaction).parameters)
    except (TypeError, ValueError):
        n_params = 3
    if n_params == 1:
        return lambda x, t, u: reaction(u)
    if n_params == 2:
        return lambda x, t, u: reaction(t, u)
    return lambda x, t, u: reaction(x, t, u)


def _integrate_mol_grid(
    x: Any,
    u0: Any,
    *,
    t_span: tuple[float, float],
    t_eval: Sequence[float] | None,
    diffusivity: float,
    velocity: float,
    reaction_fn: Callable[[Any, float, Any], Any] | None,
    left_spec: Mapping[str, Any],
    right_spec: Mapping[str, Any],
    method: str,
    rtol: float,
    atol: float,
) -> tuple[Any, Any, Any]:
    import numpy as np
    from scipy.integrate import solve_ivp

    m = int(x.size)
    dx = float(x[1] - x[0])
    weights = np.full(m, dx, dtype=float)
    weights[0] = 0.5 * dx
    weights[-1] = 0.5 * dx
    D = float(diffusivity)
    v = float(velocity)
    peclet = abs(v) * dx / max(D, 1e-15)
    use_upwind = abs(v) > 0.0 and peclet > 2.0

    left_dirichlet = left_spec["type"] == "dirichlet"
    right_dirichlet = right_spec["type"] == "dirichlet"
    u_init = np.asarray(u0, dtype=float).copy()
    if left_dirichlet:
        u_init[0] = _eval_scalar_or_time(left_spec["value"], float(t_span[0]))
    if right_dirichlet:
        u_init[-1] = _eval_scalar_or_time(right_spec["value"], float(t_span[0]))

    i_start = 1 if left_dirichlet else 0
    i_stop = m - 1 if right_dirichlet else m
    # State packs active nodal values plus 1 cumulative net source+boundary-flux accumulator Q(t).
    state0 = np.concatenate([u_init[i_start:i_stop], np.array([0.0], dtype=float)])

    def _dirichlet_rate(val_spec: Any, t: float) -> float:
        if not callable(val_spec):
            return 0.0
        dt_fd = 1e-7 * max(1.0, abs(t))
        return (float(val_spec(t + dt_fd)) - float(val_spec(t - dt_fd))) / (2.0 * dt_fd)

    def _rhs(t: float, state: Any) -> Any:
        u = np.empty(m, dtype=float)
        u[i_start:i_stop] = state[:-1]
        if left_dirichlet:
            u[0] = _eval_scalar_or_time(left_spec["value"], t)
        if right_dirichlet:
            u[-1] = _eval_scalar_or_time(right_spec["value"], t)

        # Interior control-volume face fluxes J_{i+1/2} = v * u_face - D * (u_{i+1} - u_i)/dx
        diff_flux = -D * (u[1:] - u[:-1]) / dx
        if v == 0.0:
            adv_flux = 0.0
        elif use_upwind:
            adv_flux = v * (u[:-1] if v > 0.0 else u[1:])
        else:
            adv_flux = 0.5 * v * (u[:-1] + u[1:])
        j_faces = adv_flux + diff_flux  # length m - 1

        r_vec = (
            np.asarray(reaction_fn(x, t, u), dtype=float).reshape(m)
            if reaction_fn is not None
            else np.zeros(m, dtype=float)
        )
        du = np.empty(m, dtype=float)
        du[1:-1] = -(j_faces[1:] - j_faces[:-1]) / dx + r_vec[1:-1]

        if left_dirichlet:
            du[0] = _dirichlet_rate(left_spec["value"], t)
            phi_left = weights[0] * du[0] + float(j_faces[0]) - weights[0] * float(r_vec[0])
        elif left_spec["type"] == "neumann":
            if left_spec["derivative"] is not None:
                ux_0 = _eval_scalar_or_time(left_spec["derivative"], t)
                # Total inward physical flux J(x_0) = v * u(x_0) - D * du/dx(x_0).
                phi_left = v * float(u[0]) - D * ux_0
            else:
                phi_left = _eval_scalar_or_time(left_spec["flux"], t)
            du[0] = (phi_left - float(j_faces[0])) / weights[0] + float(r_vec[0])
        else:  # Robin convective cooling at left boundary: inward flux = -h * (u_0 - u_inf)
            h_l = _eval_scalar_or_time(left_spec["h"], t)
            u_inf_l = _eval_scalar_or_time(left_spec["u_inf"], t)
            phi_left = -h_l * (float(u[0]) - u_inf_l)
            du[0] = (phi_left - float(j_faces[0])) / weights[0] + float(r_vec[0])

        if right_dirichlet:
            du[-1] = _dirichlet_rate(right_spec["value"], t)
            phi_right = weights[-1] * du[-1] - float(j_faces[-1]) - weights[-1] * float(r_vec[-1])
        elif right_spec["type"] == "neumann":
            if right_spec["derivative"] is not None:
                ux_l = _eval_scalar_or_time(right_spec["derivative"], t)
                # Total inward physical flux -J(x_L) = -v * u(x_L) + D * du/dx(x_L).
                phi_right = -v * float(u[-1]) + D * ux_l
            else:
                phi_right = _eval_scalar_or_time(right_spec["flux"], t)
            du[-1] = (float(j_faces[-1]) + phi_right) / weights[-1] + float(r_vec[-1])
        else:  # Robin convective cooling at right boundary: inward flux = -h * (u_{M-1} - u_inf)
            h_r = _eval_scalar_or_time(right_spec["h"], t)
            u_inf_r = _eval_scalar_or_time(right_spec["u_inf"], t)
            phi_right = -h_r * (float(u[-1]) - u_inf_r)
            du[-1] = (float(j_faces[-1]) + phi_right) / weights[-1] + float(r_vec[-1])

        net_source_rate = float(phi_left + phi_right + np.dot(weights, r_vec))
        return np.concatenate([du[i_start:i_stop], np.array([net_source_rate], dtype=float)])

    sol = solve_ivp(
        _rhs, t_span, state0, t_eval=t_eval, method=method, rtol=rtol, atol=atol
    )
    n_t = int(sol.t.size)
    u_full = np.empty((m, n_t), dtype=float)
    if n_t > 0:
        u_full[i_start:i_stop, :] = sol.y[:-1, :]
        if left_dirichlet:
            u_full[0, :] = [_eval_scalar_or_time(left_spec["value"], float(tk)) for tk in sol.t]
        if right_dirichlet:
            u_full[-1, :] = [_eval_scalar_or_time(right_spec["value"], float(tk)) for tk in sol.t]
    q_hist = sol.y[-1, :] if n_t > 0 else np.zeros(0, dtype=float)
    return sol, u_full, q_hist


def solve_1d_advection_diffusion_reaction(
    initial_condition: Callable[[Any], Any] | Sequence[float],
    *,
    x_span: tuple[float, float] = (0.0, 1.0),
    t_span: tuple[float, float] = (0.0, 1.0),
    n_grid: int = 51,
    t_eval: Sequence[float] | None = None,
    diffusivity: float = 1.0,
    velocity: float = 0.0,
    reaction: Callable[..., Any] | None = None,
    left_bc: Mapping[str, Any] | None = None,
    right_bc: Mapping[str, Any] | None = None,
    method: str = "Radau",
    rtol: float = 1e-7,
    atol: float = 1e-9,
    check_grid_convergence: bool = True,
    grid_check_metric: str = "final_l2",
    convergence_tolerance: float = 5e-2,
    conservation_tolerance: float = 1e-5,
) -> dict[str, Any]:
    """Solve 1D advection-diffusion-reaction PDE via conservative MOL (Radau/BDF) with N vs 2N & conservation checks."""
    import numpy as np

    x0, x_end = float(x_span[0]), float(x_span[1])
    if not (math.isfinite(x0) and math.isfinite(x_end)) or x_end <= x0:
        raise ValueError(f"x_span requires finite x0 < x_end; got {x_span}.")
    if float(diffusivity) < 0.0:
        raise ValueError("diffusivity must be non-negative.")
    if method not in {"Radau", "BDF", "RK45", "DOP853"}:
        raise ValueError(f"Unsupported MOL integrator {method!r}; use 'Radau' or 'BDF'.")
    grid_metric = str(grid_check_metric).strip().lower()
    if grid_metric not in {"final_l2", "full_linf", "both"}:
        raise ValueError(
            f"Unsupported grid_check_metric {grid_check_metric!r}; expected 'final_l2', 'full_linf', or 'both'."
        )

    if callable(initial_condition):
        if int(n_grid) < 5:
            raise ValueError("n_grid must be at least 5.")
        x_coarse = np.linspace(x0, x_end, int(n_grid))
        u0_coarse = np.asarray(initial_condition(x_coarse), dtype=float).reshape(x_coarse.size)
    else:
        u0_coarse = np.asarray(initial_condition, dtype=float).reshape(-1)
        if u0_coarse.size < 5:
            raise ValueError("initial_condition array must have at least 5 grid points.")
        x_coarse = np.linspace(x0, x_end, u0_coarse.size)

    t0, t_end = float(t_span[0]), float(t_span[1])
    eval_times = (
        np.asarray(t_eval, dtype=float)
        if t_eval is not None
        else np.linspace(t0, t_end, 25)
    )
    left_spec = _normalize_bc(left_bc, side="left")
    right_spec = _normalize_bc(right_bc, side="right")
    reaction_fn = _make_reaction_caller(reaction)
    warnings: list[str] = []

    sol_c, u_c, q_c = _integrate_mol_grid(
        x_coarse, u0_coarse, t_span=(t0, t_end), t_eval=eval_times,
        diffusivity=float(diffusivity), velocity=float(velocity), reaction_fn=reaction_fn,
        left_spec=left_spec, right_spec=right_spec, method=method, rtol=float(rtol), atol=float(atol),
    )
    if not bool(sol_c.success):
        warnings.append(f"Coarse MOL integration failed: {sol_c.message}")

    dx_c = float(x_coarse[1] - x_coarse[0])
    w_c = np.full(x_coarse.size, dx_c, dtype=float)
    w_c[0] = 0.5 * dx_c
    w_c[-1] = 0.5 * dx_c
    u0_eff = u0_coarse.copy()
    if left_spec["type"] == "dirichlet":
        u0_eff[0] = _eval_scalar_or_time(left_spec["value"], t0)
    if right_spec["type"] == "dirichlet":
        u0_eff[-1] = _eval_scalar_or_time(right_spec["value"], t0)
    true_init_mass = float(w_c @ u0_eff)
    masses = (w_c @ u_c) if u_c.shape[1] > 0 else np.zeros(0, dtype=float)
    init_mass = true_init_mass
    final_mass = float(masses[-1]) if masses.size else true_init_mass
    balance_residuals = np.abs((masses - true_init_mass) - q_c) if masses.size else np.array([math.inf])
    max_balance_res = float(np.max(balance_residuals))
    max_mass_drift = float(np.max(np.abs(masses - true_init_mass))) if masses.size else math.inf

    def _is_zero_total_flux(spec: Mapping[str, Any], vel: float) -> bool:
        if spec["type"] != "neumann":
            return False
        if spec["derivative"] is None:
            return not callable(spec["flux"]) and abs(float(spec["flux"])) == 0.0
        return abs(vel) == 0.0 and not callable(spec["derivative"]) and abs(float(spec["derivative"])) == 0.0

    is_insulated_zero_source = (
        reaction is None
        and _is_zero_total_flux(left_spec, float(velocity))
        and _is_zero_total_flux(right_spec, float(velocity))
    )
    cons_metric = max(max_balance_res, max_mass_drift) if is_insulated_zero_source else max_balance_res
    cons_passed = bool(sol_c.success) and math.isfinite(cons_metric) and cons_metric <= float(conservation_tolerance)
    if not cons_passed:
        warnings.append(
            f"Conservation/energy balance residual {cons_metric:.3e} exceeded tolerance {conservation_tolerance:g}."
        )
    conservation_report = {
        "checked": True,
        "insulated_zero_source": is_insulated_zero_source,
        "initial_mass": init_mass,
        "final_mass": final_mass,
        "net_boundary_and_reaction_integral": float(q_c[-1]) if q_c.size else 0.0,
        "max_balance_residual": max_balance_res,
        "max_mass_drift": max_mass_drift,
        "tolerance": float(conservation_tolerance),
        "passed": cons_passed,
    }

    grid_report: dict[str, Any] = {
        "checked": False, "status": "not_checked" if not check_grid_convergence else "skipped_solver_failed",
        "metric": grid_metric, "coarse_points": int(x_coarse.size), "fine_points": None,
        "l2_error": None, "linf_error": None, "rel_l2_error": None, "rel_linf_error": None,
        "tolerance": float(convergence_tolerance), "passed": None,
    }
    if check_grid_convergence and sol_c.success:
        n_fine = 2 * int(x_coarse.size) - 1
        x_fine = np.linspace(x0, x_end, n_fine)
        u0_fine = (
            np.asarray(initial_condition(x_fine), dtype=float).reshape(n_fine)
            if callable(initial_condition)
            else np.interp(x_fine, x_coarse, u0_coarse)
        )
        sol_f, u_f, _ = _integrate_mol_grid(
            x_fine, u0_fine, t_span=(t0, t_end), t_eval=eval_times,
            diffusivity=float(diffusivity), velocity=float(velocity), reaction_fn=reaction_fn,
            left_spec=left_spec, right_spec=right_spec, method=method,
            rtol=float(rtol) * 0.5, atol=float(atol) * 0.5,
        )
        if sol_f.success and u_f.shape[1] == u_c.shape[1] and u_c.shape[1] > 0:
            u_f_on_coarse = u_f[::2, :]
            diff = u_c - u_f_on_coarse
            l2_err = float(math.sqrt(np.mean(diff[:, -1] ** 2)))
            linf_err = float(np.max(np.abs(diff)))
            ref_l2 = max(1.0, float(math.sqrt(np.mean(u_f_on_coarse[:, -1] ** 2))))
            ref_linf = max(1.0, float(np.max(np.abs(u_f_on_coarse))))
            rel_l2 = l2_err / ref_l2
            rel_linf = linf_err / ref_linf
            if grid_metric == "final_l2":
                grid_ok = rel_l2 <= float(convergence_tolerance)
            elif grid_metric == "full_linf":
                grid_ok = rel_linf <= float(convergence_tolerance)
            else:
                grid_ok = rel_l2 <= float(convergence_tolerance) and rel_linf <= float(convergence_tolerance)
            if not grid_ok:
                warnings.append(
                    f"Grid refinement check (N={x_coarse.size - 1} vs 2N={n_fine - 1}, metric={grid_metric}) "
                    f"rel_l2={rel_l2:.3e}, rel_linf={rel_linf:.3e} exceeded {convergence_tolerance:g}."
                )
            grid_report = {
                "checked": True, "status": "passed" if grid_ok else "failed", "metric": grid_metric,
                "coarse_points": int(x_coarse.size), "fine_points": n_fine,
                "l2_error": l2_err, "linf_error": linf_err, "rel_l2_error": rel_l2,
                "rel_linf_error": rel_linf, "tolerance": float(convergence_tolerance), "passed": grid_ok,
            }
        else:
            grid_report = {
                "checked": True, "status": "failed", "metric": grid_metric,
                "coarse_points": int(x_coarse.size), "fine_points": n_fine,
                "l2_error": None, "linf_error": None, "rel_l2_error": None, "rel_linf_error": None,
                "tolerance": float(convergence_tolerance), "passed": False,
            }
            warnings.append("Fine-grid (2N) MOL integration failed during convergence verification.")

    solver_succeeded = bool(sol_c.success)
    conservation_passed = bool(conservation_report["passed"])
    grid_convergence_passed = grid_report["passed"]
    verified = bool(solver_succeeded and conservation_passed and (grid_convergence_passed is True))
    return {
        "success": solver_succeeded,
        "solver_succeeded": solver_succeeded,
        "conservation_passed": conservation_passed,
        "conservation_verified": conservation_passed,
        "grid_convergence_passed": grid_convergence_passed,
        "partial_verification": bool(solver_succeeded and conservation_passed and not check_grid_convergence),
        "verified": verified,
        "method": method,
        "x": x_coarse,
        "t": sol_c.t,
        "u": u_c,
        "mass_history": masses,
        "grid_convergence": grid_report,
        "conservation_check": conservation_report,
        "boundary_conditions": {"left": left_spec["type"], "right": right_spec["type"]},
        "warnings": warnings,
    }


def _wilson_interval(successes: int, trials: int, confidence_level: float) -> tuple[float, float]:
    if trials <= 0:
        return (0.0, 1.0)
    z = float(NormalDist().inv_cdf(0.5 + 0.5 * float(confidence_level)))
    n = float(trials)
    p_hat = float(successes) / n
    z2_n = (z * z) / n
    denom = 1.0 + z2_n
    center = (p_hat + 0.5 * z2_n) / denom
    half = (z * math.sqrt((p_hat * (1.0 - p_hat) + 0.25 * z2_n) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def run_monte_carlo_experiment(
    simulator_fn: Callable[[Any], Any],
    *,
    n_replications: int = 2000,
    dim: int = 1,
    seed: int = 20261123,
    antithetic: bool = False,
    confidence_level: float = 0.95,
    relative_half_width_target: float = 0.05,
    absolute_half_width_target: float | None = None,
    event_fn: Callable[[float], bool] | None = None,
    event_threshold: float | None = None,
    event_direction: str = "greater_equal",
) -> dict[str, Any]:
    """Run seeded Monte Carlo (with optional antithetic variates), CIs, Wilson event CI, and convergence check."""
    import numpy as np
    from scipy.stats import t as student_t

    if int(n_replications) < 10:
        raise ValueError("n_replications must be at least 10.")
    if int(dim) < 1:
        raise ValueError("dim must be at least 1.")
    if not (0.0 < float(confidence_level) < 1.0):
        raise ValueError("confidence_level must lie strictly between 0 and 1.")
    if float(relative_half_width_target) <= 0.0:
        raise ValueError("relative_half_width_target must be positive.")

    event_dir_norm: str | None = None
    event_comparison: str | None = None
    if event_fn is None and event_threshold is not None:
        thr_val = float(event_threshold)
        if not math.isfinite(thr_val):
            raise ValueError(f"event_threshold must be finite; got {event_threshold!r}.")
        dir_raw = str(event_direction).strip().lower()
        if dir_raw in {"less", "lt", "<"}:
            event_dir_norm, event_comparison = "less", f"x < {thr_val:g}"
        elif dir_raw in {"less_equal", "le", "<="}:
            event_dir_norm, event_comparison = "less_equal", f"x <= {thr_val:g}"
        elif dir_raw in {"greater", "gt", ">"}:
            event_dir_norm, event_comparison = "greater", f"x > {thr_val:g}"
        elif dir_raw in {"greater_equal", "ge", ">="}:
            event_dir_norm, event_comparison = "greater_equal", f"x >= {thr_val:g}"
        else:
            raise ValueError(
                f"Unsupported event_direction {event_direction!r}; expected one of "
                "'less'/'lt'/'<', 'less_equal'/'le'/'<=', 'greater'/'gt'/'>', 'greater_equal'/'ge'/'>='."
            )
    elif event_fn is not None:
        event_comparison = "event_fn(x)"

    eps = 1e-12
    rng = np.random.default_rng(int(seed))
    warnings: list[str] = []

    if antithetic:
        n_pairs = max(5, int(n_replications) // 2)
        if int(n_replications) % 2 != 0:
            warnings.append(f"n_replications={n_replications} rounded to {2 * n_pairs} even antithetic evaluations.")
        u_pos = np.clip(rng.random((n_pairs, int(dim))), eps, 1.0 - eps)
        u_neg = 1.0 - u_pos
        y_pos = np.asarray([float(simulator_fn(u_pos[i])) for i in range(n_pairs)], dtype=float)
        y_neg = np.asarray([float(simulator_fn(u_neg[i])) for i in range(n_pairs)], dtype=float)
        all_samples = np.concatenate([y_pos, y_neg])
        if not bool(np.all(np.isfinite(all_samples))):
            raise ValueError("simulator_fn returned NaN or infinite values.")
        pair_means = 0.5 * (y_pos + y_neg)
        mean_val = float(np.mean(pair_means))
        pair_std = float(np.std(pair_means, ddof=1))
        se_val = pair_std / math.sqrt(n_pairs)
        dof = n_pairs - 1
        sample_std = float(np.std(all_samples, ddof=1))
        crude_equiv_var = (sample_std ** 2) / float(2 * n_pairs)
        anti_var = se_val ** 2
        var_reduction_ratio = (crude_equiv_var / anti_var) if anti_var > 1e-30 else None
        if float(np.std(y_pos)) > 1e-15 and float(np.std(y_neg)) > 1e-15:
            pair_corr: float | None = float(np.corrcoef(y_pos, y_neg)[0, 1])
        else:
            pair_corr = 0.0
        n_evals = 2 * n_pairs
    else:
        n_evals = int(n_replications)
        u_all = np.clip(rng.random((n_evals, int(dim))), eps, 1.0 - eps)
        all_samples = np.asarray([float(simulator_fn(u_all[i])) for i in range(n_evals)], dtype=float)
        if not bool(np.all(np.isfinite(all_samples))):
            raise ValueError("simulator_fn returned NaN or infinite values.")
        mean_val = float(np.mean(all_samples))
        sample_std = float(np.std(all_samples, ddof=1))
        se_val = sample_std / math.sqrt(n_evals)
        dof = n_evals - 1
        var_reduction_ratio = 1.0
        pair_corr = None

    t_crit = float(student_t.ppf(0.5 + 0.5 * float(confidence_level), df=dof))
    half_width = t_crit * se_val
    ci = (mean_val - half_width, mean_val + half_width)
    rel_half_width = half_width / max(abs(mean_val), 1e-12)
    if absolute_half_width_target is not None:
        converged = half_width <= float(absolute_half_width_target)
    else:
        converged = abs(mean_val) > 1e-12 and rel_half_width <= float(relative_half_width_target)
        if abs(mean_val) <= 1e-12:
            warnings.append(
                "Sample mean is near zero; specify absolute_half_width_target for relative convergence assessment."
            )

    event_prob: float | None = None
    event_wilson_ci: tuple[float, float] | None = None
    event_count: int | None = None
    if event_fn is not None or event_threshold is not None:
        if event_fn is not None:
            indicators = np.asarray([bool(event_fn(float(v))) for v in all_samples], dtype=bool)
        elif event_dir_norm == "less":
            indicators = all_samples < float(event_threshold)  # type: ignore[arg-type]
        elif event_dir_norm == "less_equal":
            indicators = all_samples <= float(event_threshold)  # type: ignore[arg-type]
        elif event_dir_norm == "greater":
            indicators = all_samples > float(event_threshold)  # type: ignore[arg-type]
        else:
            indicators = all_samples >= float(event_threshold)  # type: ignore[arg-type]
        event_count = int(np.count_nonzero(indicators))
        event_prob = float(event_count) / float(n_evals)
        if antithetic:
            n_half = n_evals // 2
            i_pos = indicators[:n_half].astype(float)
            i_neg = indicators[n_half:].astype(float)
            rho_i = (
                float(np.corrcoef(i_pos, i_neg)[0, 1])
                if float(np.std(i_pos)) > 1e-15 and float(np.std(i_neg)) > 1e-15
                else 0.0
            )
            eff_n = n_evals if rho_i <= 0.0 else max(n_half, int(math.floor(n_evals / (1.0 + rho_i))))
            eff_k = int(round(event_prob * eff_n))
            event_wilson_ci = _wilson_interval(eff_k, eff_n, float(confidence_level))
        else:
            event_wilson_ci = _wilson_interval(event_count, n_evals, float(confidence_level))

    return {
        "seed": int(seed),
        "n_replications": n_evals,
        "antithetic": bool(antithetic),
        "mean": mean_val,
        "std": sample_std,
        "se": se_val,
        "half_width": half_width,
        "relative_half_width": rel_half_width,
        "relative_half_width_target": float(relative_half_width_target),
        "confidence_level": float(confidence_level),
        "ci_95": ci,
        "confidence_interval": ci,
        "converged": bool(converged),
        "pair_correlation": pair_corr,
        "variance_reduction_ratio": var_reduction_ratio,
        "event_count": event_count,
        "event_probability": event_prob,
        "event_wilson_ci": event_wilson_ci,
        "event_comparison": event_comparison,
        "warnings": warnings,
    }


__all__ = [
    "run_monte_carlo_experiment",
    "solve_1d_advection_diffusion_reaction",
]
