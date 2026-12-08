"""Thin, named calls into high-value SciPy numerical families.

The module deliberately has no universal engine or solver state machine. Model
judgment stays in :mod:`cumcm_lab.optimization.selection`; ODE and nonlinear
calibration routines live in :mod:`cumcm_lab.mechanistic.ode_calibration` and
are re-exported here for 100% backward compatibility.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..mechanistic.discrete_verification import (
    select_discrete_optimum,
    verify_discrete_optimum_neighborhood,
)
from ..mechanistic.ode_calibration import (
    _compare_ode_trajectories,
    calibrate_nonlinear_parameters,
    solve_nonlinear_least_squares,
    solve_ode_initial_value,
    solve_ode_verified,
)


def solve_root_system(
    equations: Callable[[Any], Any],
    x0: Sequence[float],
    *,
    method: str | None = None,
) -> Any:
    """Find a root candidate and attach a direct residual-norm recomputation."""
    import numpy as np
    from scipy.optimize import root

    result = root(equations, x0) if method is None else root(equations, x0, method=method)
    recomputed = np.asarray(equations(result.x), dtype=float).reshape(-1)
    result["recomputed_residual_norm"] = float(np.linalg.norm(recomputed))
    return result


def solve_nonlinear_smooth(
    objective: Callable[[Any], float],
    x0: Sequence[float],
    *,
    bounds: Any = None,
    constraints: Any = (),
    method: str | None = None,
) -> Any:
    """Return a local smooth nonlinear optimization candidate."""
    from scipy.optimize import minimize

    return minimize(objective, x0, bounds=bounds, constraints=constraints, method=method)


def solve_bounded_black_box(
    objective: Callable[[Any], float],
    bounds: Sequence[tuple[float, float]],
    *,
    seed: int = 20260726,
    maxiter: int = 1000,
) -> Any:
    """Search a finite continuous box without claiming a global proof."""
    from scipy.optimize import differential_evolution

    return differential_evolution(objective, bounds, seed=seed, maxiter=maxiter, polish=True)


def solve_assignment(cost_matrix: Any, *, maximize: bool = False) -> tuple[Any, Any]:
    """Solve a pure linear assignment without inflating it into a MIP."""
    from scipy.optimize import linear_sum_assignment

    return linear_sum_assignment(cost_matrix, maximize=maximize)


def build_interpolator(x: Any, y: Any, *, goal: str) -> Any:
    """Choose a shape-preserving or smooth-derivative interpolant explicitly."""
    from scipy.interpolate import CubicSpline, PchipInterpolator

    if goal == "shape_preserving":
        return PchipInterpolator(x, y)
    if goal == "smooth_derivative":
        return CubicSpline(x, y)
    raise ValueError("goal must be 'shape_preserving' or 'smooth_derivative'")


def _normalize_bounds(
    bounds: Any,
    dim: int | None,
) -> list[tuple[float | None, float | None]] | None:
    if bounds is None:
        return None
    if hasattr(bounds, "lb") and hasattr(bounds, "ub"):
        import numpy as np

        lb_arr = np.broadcast_to(np.asarray(bounds.lb, dtype=float), (dim or len(bounds.lb),))
        ub_arr = np.broadcast_to(np.asarray(bounds.ub, dtype=float), (dim or len(bounds.ub),))
        return [
            (
                None if not math.isfinite(float(low)) else float(low),
                None if not math.isfinite(float(high)) else float(high),
            )
            for low, high in zip(lb_arr, ub_arr, strict=True)
        ]
    normalized: list[tuple[float | None, float | None]] = []
    for low, high in bounds:
        low_val = None if low is None or not math.isfinite(float(low)) else float(low)
        high_val = None if high is None or not math.isfinite(float(high)) else float(high)
        if low_val is not None and high_val is not None and low_val > high_val:
            raise ValueError(f"Invalid bound pair ({low_val}, {high_val}): lower > upper.")
        normalized.append((low_val, high_val))
    return normalized


def _normalize_constraints(constraints: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    """Return (scipy_constraints, evaluation_specs) preserving names and types."""
    if not constraints:
        return [], []
    if isinstance(constraints, Mapping) or hasattr(constraints, "fun") or hasattr(constraints, "A"):
        raw_items: list[Any] = [constraints]
    else:
        raw_items = list(constraints)

    scipy_items: list[Any] = []
    specs: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        if isinstance(item, Mapping):
            ctype = str(item.get("type", "")).strip().lower()
            if ctype not in {"ineq", "eq"}:
                raise ValueError(f"Constraint dict at index {idx} must have type 'ineq' or 'eq'.")
            fun = item.get("fun")
            if not callable(fun):
                raise ValueError(f"Constraint dict at index {idx} must provide callable 'fun'.")
            name = str(item.get("name") or f"constraint_{idx}")
            scipy_items.append({k: v for k, v in item.items() if k != "name"})
            specs.append(
                {"kind": "dict", "name": name, "type": ctype, "fun": fun, "args": tuple(item.get("args", ()))}
            )
        elif hasattr(item, "A") and hasattr(item, "lb") and hasattr(item, "ub"):
            scipy_items.append(item)
            specs.append({"kind": "linear", "name": getattr(item, "name", f"linear_constraint_{idx}"), "obj": item})
        elif hasattr(item, "fun") and hasattr(item, "lb") and hasattr(item, "ub"):
            scipy_items.append(item)
            specs.append(
                {"kind": "nonlinear", "name": getattr(item, "name", f"nonlinear_constraint_{idx}"), "obj": item}
            )
        else:
            raise ValueError(f"Unsupported constraint specification at index {idx}: {type(item).__name__}")
    return scipy_items, specs


def _evaluate_nonlinear_feasibility(
    x: Any,
    norm_bounds: list[tuple[float | None, float | None]] | None,
    constraint_specs: Sequence[Mapping[str, Any]],
    var_names: Sequence[str],
    *,
    feasibility_tolerance: float,
    active_tolerance: float,
) -> dict[str, Any]:
    import numpy as np

    x_arr = np.asarray(x, dtype=float).reshape(-1)
    if not bool(np.all(np.isfinite(x_arr))):
        return {
            "feasible": False, "max_bound_violation": math.inf,
            "max_constraint_violation": math.inf, "active_constraints": [], "constraint_checks": [],
        }

    max_bound_viol = 0.0
    active: list[dict[str, Any]] = []
    if norm_bounds is not None:
        for idx, (lb, ub) in enumerate(norm_bounds):
            val, vname = float(x_arr[idx]), var_names[idx]
            if lb is not None:
                viol = max(0.0, lb - val)
                max_bound_viol = max(max_bound_viol, viol)
                if viol <= feasibility_tolerance and abs(val - lb) <= active_tolerance:
                    active.append(
                        {"name": f"bound:{vname}:lower", "kind": "bound_lower", "variable": vname, "slack": val - lb, "bound": lb}
                    )
            if ub is not None:
                viol = max(0.0, val - ub)
                max_bound_viol = max(max_bound_viol, viol)
                if viol <= feasibility_tolerance and abs(ub - val) <= active_tolerance:
                    active.append(
                        {"name": f"bound:{vname}:upper", "kind": "bound_upper", "variable": vname, "slack": ub - val, "bound": ub}
                    )

    max_con_viol = 0.0
    checks: list[dict[str, Any]] = []
    for spec in constraint_specs:
        name, kind = str(spec["name"]), spec["kind"]
        if kind == "dict":
            vals = np.asarray(spec["fun"](x_arr, *spec["args"]), dtype=float).reshape(-1)
            if not bool(np.all(np.isfinite(vals))):
                return {
                    "feasible": False, "max_bound_violation": max_bound_viol,
                    "max_constraint_violation": math.inf, "active_constraints": active, "constraint_checks": checks,
                }
            if spec["type"] == "ineq":
                viol = float(np.max(np.maximum(0.0, -vals)))
                min_slack = float(np.min(vals))
                max_con_viol = max(max_con_viol, viol)
                is_active = viol <= feasibility_tolerance and abs(min_slack) <= active_tolerance
                checks.append({"name": name, "type": "ineq", "min_slack": min_slack, "violation": viol, "active": is_active})
                if is_active:
                    active.append({"name": name, "kind": "ineq", "slack": min_slack, "violation": viol})
            else:
                viol = float(np.max(np.abs(vals)))
                max_con_viol = max(max_con_viol, viol)
                is_active = viol <= max(active_tolerance, feasibility_tolerance)
                checks.append({"name": name, "type": "eq", "residual_max": viol, "violation": viol, "active": is_active})
                if is_active:
                    active.append({"name": name, "kind": "eq", "slack": -viol, "violation": viol})
        else:
            obj = spec["obj"]
            vals = (
                np.asarray(np.asarray(obj.A, dtype=float) @ x_arr, dtype=float).reshape(-1)
                if kind == "linear"
                else np.asarray(obj.fun(x_arr), dtype=float).reshape(-1)
            )
            if not bool(np.all(np.isfinite(vals))):
                return {
                    "feasible": False, "max_bound_violation": max_bound_viol,
                    "max_constraint_violation": math.inf, "active_constraints": active, "constraint_checks": checks,
                }
            lb_arr = np.broadcast_to(np.asarray(obj.lb, dtype=float), vals.shape)
            ub_arr = np.broadcast_to(np.asarray(obj.ub, dtype=float), vals.shape)
            low_viol = np.where(np.isfinite(lb_arr), np.maximum(0.0, lb_arr - vals), 0.0)
            high_viol = np.where(np.isfinite(ub_arr), np.maximum(0.0, vals - ub_arr), 0.0)
            viol = float(np.max(np.maximum(low_viol, high_viol)))
            max_con_viol = max(max_con_viol, viol)
            low_slack = np.where(np.isfinite(lb_arr), vals - lb_arr, math.inf)
            high_slack = np.where(np.isfinite(ub_arr), ub_arr - vals, math.inf)
            min_slack = float(min(np.min(low_slack), np.min(high_slack)))
            is_active = viol <= feasibility_tolerance and abs(min_slack) <= active_tolerance
            checks.append({"name": name, "type": kind, "min_slack": min_slack, "violation": viol, "active": is_active})
            if is_active:
                active.append({"name": name, "kind": kind, "slack": min_slack, "violation": viol})

    feasible = max_bound_viol <= feasibility_tolerance and max_con_viol <= feasibility_tolerance
    return {
        "feasible": feasible, "max_bound_violation": max_bound_viol,
        "max_constraint_violation": max_con_viol, "active_constraints": active, "constraint_checks": checks,
    }


def _generate_deterministic_starts(
    norm_bounds: Sequence[tuple[float | None, float | None]],
    n_starts: int,
    seed: int,
) -> list[Any]:
    import numpy as np

    if n_starts < 1:
        raise ValueError("n_starts must be at least 1.")
    lows, highs = [], []
    for idx, (lb, ub) in enumerate(norm_bounds):
        if lb is None or ub is None or not (math.isfinite(lb) and math.isfinite(ub)):
            raise ValueError(
                f"Cannot sample deterministic starts because dimension {idx} has an infinite bound; "
                "pass explicit x0_list or finite bounds."
            )
        lows.append(lb)
        highs.append(ub)
    low_arr = np.asarray(lows, dtype=float)
    high_arr = np.asarray(highs, dtype=float)
    starts: list[Any] = [0.5 * (low_arr + high_arr)]
    if n_starts == 1:
        return starts

    rng = np.random.default_rng(int(seed))
    n_samples = n_starts - 1
    u = np.empty((n_samples, len(lows)), dtype=float)
    for j in range(len(lows)):
        strata = (np.arange(n_samples, dtype=float) + rng.random(n_samples)) / float(n_samples)
        rng.shuffle(strata)
        u[:, j] = strata
    starts.extend(low_arr + row * (high_arr - low_arr) for row in u)
    return starts


def solve_nonlinear_multistart(
    objective: Callable[[Any], float],
    bounds: Any = None,
    *,
    x0_list: Sequence[Sequence[float]] | None = None,
    n_starts: int = 8,
    seed: int = 20260726,
    constraints: Any = (),
    method: str | None = None,
    feasibility_tolerance: float = 1e-6,
    active_tolerance: float = 1e-5,
    consistency_tolerance: float = 1e-4,
    options: Mapping[str, Any] | None = None,
    variable_names: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Deterministic multi-start nonlinear local optimization with independent checks."""
    import numpy as np
    from scipy.optimize import minimize

    if x0_list is not None:
        starts = [np.asarray(point, dtype=float).reshape(-1) for point in x0_list]
        if not starts:
            raise ValueError("x0_list must be non-empty when provided.")
        dim = int(starts[0].size)
        if any(int(point.size) != dim for point in starts):
            raise ValueError("All initial points in x0_list must share the same dimension.")
        norm_bounds = _normalize_bounds(bounds, dim)
        if norm_bounds is not None and len(norm_bounds) != dim:
            raise ValueError("bounds length must match x0 dimension.")
    else:
        if bounds is None:
            raise ValueError("Provide either finite bounds or explicit x0_list.")
        norm_bounds = _normalize_bounds(bounds, None)
        assert norm_bounds is not None
        dim = len(norm_bounds)
        starts = _generate_deterministic_starts(norm_bounds, int(n_starts), int(seed))

    var_names = [str(n) for n in variable_names] if variable_names is not None else [f"x_{i}" for i in range(dim)]
    if len(var_names) != dim:
        raise ValueError("variable_names length must match decision dimension.")

    scipy_constraints, constraint_specs = _normalize_constraints(constraints)
    chosen_method = method or ("SLSQP" if scipy_constraints else ("L-BFGS-B" if norm_bounds is not None else "BFGS"))
    scipy_bounds = (
        [(lb, ub) for lb, ub in norm_bounds]
        if norm_bounds is not None and chosen_method not in {"BFGS", "CG", "Newton-CG"}
        else None
    )

    start_records: list[dict[str, Any]] = []
    warnings: list[str] = []
    n_solver_success = 0
    n_rejected_despite_success = 0
    n_errors = 0

    for idx, x0 in enumerate(starts):
        try:
            minimize_kwargs: dict[str, Any] = {"method": chosen_method}
            if scipy_bounds is not None:
                minimize_kwargs["bounds"] = scipy_bounds
            if scipy_constraints:
                minimize_kwargs["constraints"] = scipy_constraints
            if options:
                minimize_kwargs["options"] = dict(options)
            raw = minimize(objective, x0, **minimize_kwargs)
            cand_x = np.asarray(raw.x, dtype=float).reshape(-1)
            recomputed_obj = float(objective(cand_x))
            obj_finite = math.isfinite(recomputed_obj)
            feas = _evaluate_nonlinear_feasibility(
                cand_x, norm_bounds, constraint_specs, var_names,
                feasibility_tolerance=float(feasibility_tolerance), active_tolerance=float(active_tolerance),
            )
            independently_feasible = bool(feas["feasible"]) and obj_finite
            solver_success = bool(raw.success)
            if solver_success:
                n_solver_success += 1
                if not independently_feasible:
                    n_rejected_despite_success += 1
            start_records.append(
                {
                    "start_index": idx, "x0": [float(v) for v in x0],
                    "x": [float(v) for v in cand_x] if bool(np.all(np.isfinite(cand_x))) else None,
                    "objective_value": recomputed_obj if obj_finite else None,
                    "solver_reported_success": solver_success,
                    "solver_message": str(getattr(raw, "message", "")),
                    "nit": int(raw.nit) if getattr(raw, "nit", None) is not None else None,
                    "nfev": int(raw.nfev) if getattr(raw, "nfev", None) is not None else None,
                    "independently_feasible": independently_feasible,
                    "max_bound_violation": feas["max_bound_violation"],
                    "max_constraint_violation": feas["max_constraint_violation"],
                    "active_constraints": feas["active_constraints"],
                    "constraint_checks": feas["constraint_checks"], "error": None,
                }
            )
        except Exception as exc:
            n_errors += 1
            start_records.append(
                {
                    "start_index": idx, "x0": [float(v) for v in x0], "x": None, "objective_value": None,
                    "solver_reported_success": False, "solver_message": "", "nit": None, "nfev": None,
                    "independently_feasible": False, "max_bound_violation": math.inf,
                    "max_constraint_violation": math.inf, "active_constraints": [],
                    "constraint_checks": [], "error": f"{type(exc).__name__}: {exc}",
                }
            )

    feasible_starts = [rec for rec in start_records if rec["independently_feasible"]]
    if n_rejected_despite_success > 0:
        warnings.append(
            f"{n_rejected_despite_success} start(s) reported solver success but failed "
            "independent bound/constraint feasibility checking and were rejected."
        )

    if not feasible_starts:
        status = "failed" if n_errors == len(start_records) else "infeasible"
        warnings.append("No multi-start run produced an independently feasible candidate; returning no solution values.")
        return {
            "success": False, "status": status, "method": chosen_method, "seed": int(seed),
            "x": None, "values": {}, "objective_value": None, "independently_feasible": False,
            "global_optimum_claimed": False, "proven_global_optimal": False,
            "max_bound_violation": min((r["max_bound_violation"] for r in start_records), default=math.inf),
            "max_constraint_violation": min((r["max_constraint_violation"] for r in start_records), default=math.inf),
            "active_constraints": [], "active_constraint_names": [], "constraint_checks": [],
            "convergence_diagnostics": {
                "n_starts_total": len(start_records), "n_solver_success": n_solver_success, "n_feasible": 0,
                "n_rejected_despite_solver_success": n_rejected_despite_success, "n_errors": n_errors,
                "best_objective_cluster_size": 0, "best_solution_cluster_size": 0,
                "distinct_local_minima_count": 0, "objective_spread": None, "consistent_across_starts": False,
            },
            "starts": start_records, "warnings": warnings,
        }

    best = min(feasible_starts, key=lambda rec: float(rec["objective_value"]))
    best_obj = float(best["objective_value"])
    best_x = np.asarray(best["x"], dtype=float)
    obj_scale = max(1.0, abs(best_obj))
    x_scale = max(1.0, float(np.linalg.norm(best_x, ord=np.inf)))

    obj_cluster, x_cluster = 0, 0
    distinct_clusters: list[tuple[float, Any]] = []
    for rec in feasible_starts:
        rec_obj = float(rec["objective_value"])
        rec_x = np.asarray(rec["x"], dtype=float)
        if abs(rec_obj - best_obj) <= float(consistency_tolerance) * obj_scale:
            obj_cluster += 1
            if float(np.linalg.norm(rec_x - best_x, ord=np.inf)) <= float(consistency_tolerance) * x_scale:
                x_cluster += 1
        if not any(
            abs(rec_obj - c_obj) <= float(consistency_tolerance) * max(1.0, abs(c_obj))
            and float(np.linalg.norm(rec_x - c_x, ord=np.inf))
            <= float(consistency_tolerance) * max(1.0, float(np.linalg.norm(c_x, ord=np.inf)))
            for c_obj, c_x in distinct_clusters
        ):
            distinct_clusters.append((rec_obj, rec_x))

    feasible_objs = [float(rec["objective_value"]) for rec in feasible_starts]
    obj_spread = float(max(feasible_objs) - min(feasible_objs))
    consistent = obj_cluster >= 2 if len(starts) >= 2 else (obj_cluster == 1)
    if len(distinct_clusters) > 1:
        warnings.append(
            f"Multi-start search found {len(distinct_clusters)} distinct feasible local "
            f"stationary candidates (objective spread={obj_spread:.3e}); problem may be multimodal."
        )
    if len(starts) >= 2 and obj_cluster < 2:
        warnings.append(
            "Best feasible objective was reached by only one start; multi-start convergence consistency is not established."
        )
    warnings.append("Multi-start local optimization does not certify global optimality (global_optimum_claimed=False).")

    return {
        "success": True, "status": "feasible", "method": chosen_method, "seed": int(seed),
        "x": [float(v) for v in best_x],
        "values": {name: float(val) for name, val in zip(var_names, best_x, strict=True)},
        "objective_value": best_obj, "independently_feasible": True,
        "global_optimum_claimed": False, "proven_global_optimal": False,
        "max_bound_violation": float(best["max_bound_violation"]),
        "max_constraint_violation": float(best["max_constraint_violation"]),
        "active_constraints": list(best["active_constraints"]),
        "active_constraint_names": [str(item["name"]) for item in best["active_constraints"]],
        "constraint_checks": list(best["constraint_checks"]),
        "convergence_diagnostics": {
            "n_starts_total": len(start_records), "n_solver_success": n_solver_success,
            "n_feasible": len(feasible_starts), "n_rejected_despite_solver_success": n_rejected_despite_success,
            "n_errors": n_errors, "best_start_index": int(best["start_index"]),
            "best_objective_cluster_size": obj_cluster, "best_solution_cluster_size": x_cluster,
            "distinct_local_minima_count": len(distinct_clusters),
            "objective_spread": obj_spread, "consistent_across_starts": consistent,
        },
        "starts": start_records, "warnings": warnings,
    }


def scipy_family_api_availability() -> dict[str, bool]:
    """Detect the exact APIs used here without assuming that SciPy is present."""
    try:
        from scipy import integrate, interpolate, optimize
    except ImportError:
        return {
            name: False
            for name in (
                "least_squares", "root", "solve_ivp", "solve_bvp",
                "linear_sum_assignment", "interpolation", "differential_evolution",
            )
        }
    return {
        "least_squares": callable(getattr(optimize, "least_squares", None)),
        "root": callable(getattr(optimize, "root", None)),
        "solve_ivp": callable(getattr(integrate, "solve_ivp", None)),
        "solve_bvp": callable(getattr(integrate, "solve_bvp", None)),
        "linear_sum_assignment": callable(getattr(optimize, "linear_sum_assignment", None)),
        "interpolation": all(callable(getattr(interpolate, n, None)) for n in ("PchipInterpolator", "CubicSpline")),
        "differential_evolution": callable(getattr(optimize, "differential_evolution", None)),
    }


__all__ = [
    "_compare_ode_trajectories",
    "build_interpolator",
    "calibrate_nonlinear_parameters",
    "scipy_family_api_availability",
    "select_discrete_optimum",
    "solve_assignment",
    "solve_bounded_black_box",
    "solve_nonlinear_least_squares",
    "solve_nonlinear_multistart",
    "solve_nonlinear_smooth",
    "solve_ode_initial_value",
    "solve_ode_verified",
    "solve_root_system",
    "verify_discrete_optimum_neighborhood",
]
