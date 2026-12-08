"""Optional CVXPY convex optimization (QP/SOCP/general DCP) helper adapter."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..types import OptimizationStatus, SolveResult
from .base import unavailable_result


def _package_version(module: Any) -> str | None:
    version = getattr(module, "__version__", None)
    if version:
        return str(version)
    try:
        from importlib import metadata

        return metadata.version("cvxpy")
    except Exception:
        return None


def _finite_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def _flatten_named_array(
    name: str,
    raw_value: Any,
    np: Any,
) -> tuple[dict[str, float], Any, bool]:
    arr = np.asarray(raw_value, dtype=float)
    if arr.size == 0 or not bool(np.all(np.isfinite(arr))):
        return {}, None, False
    if arr.ndim == 0:
        scalar = float(arr.item())
        return {name: scalar}, scalar, True
    flat: dict[str, float] = {}
    for index in np.ndindex(arr.shape):
        suffix = ",".join(str(i) for i in index)
        flat[f"{name}[{suffix}]"] = float(arr[index])
    return flat, arr.tolist(), True


def _extract_violation_max(constraint: Any, np: Any) -> float | None:
    try:
        raw = constraint.violation()
    except Exception:
        return None
    if raw is None:
        return None
    arr = np.asarray(raw, dtype=float)
    if arr.size == 0 or not bool(np.all(np.isfinite(arr))):
        return math.inf
    return float(np.max(np.abs(arr)))


def _extract_dual_entries(
    constraints: Sequence[Any],
    np: Any,
) -> tuple[dict[str, float], bool]:
    dual_values: dict[str, float] = {}
    any_dual = False
    for idx, constraint in enumerate(constraints):
        raw_dual = getattr(constraint, "dual_value", None)
        if raw_dual is None:
            continue
        # Conic constraints (e.g. SOC) return a list/tuple of heterogeneous arrays.
        if isinstance(raw_dual, (list, tuple)):
            for part_idx, part in enumerate(raw_dual):
                if part is None:
                    continue
                flattened, _, ok = _flatten_named_array(f"c{idx}_p{part_idx}", part, np)
                if ok:
                    dual_values.update(flattened)
                    any_dual = True
        else:
            flattened, _, ok = _flatten_named_array(f"c{idx}", raw_dual, np)
            if ok:
                dual_values.update(flattened)
                any_dual = True
    return dual_values, any_dual


def _map_cvxpy_status(cp: Any, raw_status: str) -> tuple[OptimizationStatus, str, str]:
    status_str = str(raw_status or "unknown")
    if status_str == cp.OPTIMAL:
        return OptimizationStatus.OPTIMAL, "optimal", "optimal"
    if status_str == cp.OPTIMAL_INACCURATE:
        return OptimizationStatus.FEASIBLE, "feasible_inaccurate", "inaccurate"
    if status_str == cp.INFEASIBLE:
        return OptimizationStatus.INFEASIBLE, "infeasible", "unbounded_or_infeasible"
    if status_str == cp.INFEASIBLE_INACCURATE:
        return (
            OptimizationStatus.INFEASIBLE,
            "infeasible_inaccurate",
            "infeasible_inaccurate",
        )
    if status_str == cp.UNBOUNDED:
        return OptimizationStatus.UNBOUNDED, "unbounded", "infeasible"
    if status_str == cp.UNBOUNDED_INACCURATE:
        return (
            OptimizationStatus.UNBOUNDED,
            "unbounded_inaccurate",
            "unbounded_inaccurate",
        )
    if status_str == getattr(cp, "USER_LIMIT", "user_limit"):
        return OptimizationStatus.TIME_LIMIT, "user_limit", "unknown"
    if status_str == getattr(cp, "SOLVER_ERROR", "solver_error"):
        return OptimizationStatus.FAILED, "solver_error", "unknown"
    return OptimizationStatus.UNKNOWN, status_str, "unknown"


def solve_convex_problem(
    problem: Any | None = None,
    variables: Mapping[str, Any] | None = None,
    *,
    build_problem: Callable[[Any], Any] | None = None,
    solver: str | None = None,
    feasibility_tolerance: float = 1e-6,
    variable_bounds: Mapping[str, tuple[float | None, float | None]] | None = None,
    residual_checker: Callable[[Mapping[str, float]], Mapping[str, Any]] | None = None,
    solver_options: Mapping[str, Any] | None = None,
) -> SolveResult:
    """Solve a convex CVXPY problem with honest status and independent feasibility checks.

    Callers may pass either a ``cvxpy.Problem`` or ``build_problem(cp_module)``
    (returning ``problem`` or ``(problem, variables)``) so minimal environments
    without ``cvxpy`` receive ``OptimizationStatus.SOLVER_UNAVAILABLE`` cleanly.
    """
    solver_name = "cvxpy"
    try:
        import cvxpy as cp
        import numpy as np
    except ImportError:
        return unavailable_result(solver_name, "CVXPY (cvxpy) is not installed.")

    version = _package_version(cp)
    installed_solvers = [str(item) for item in cp.installed_solvers()]
    if not installed_solvers:
        return unavailable_result(
            solver_name,
            "CVXPY is installed, but no convex solver backend is available.",
        )

    if solver is not None:
        requested = str(solver).strip().upper()
        if requested not in {s.upper() for s in installed_solvers}:
            return unavailable_result(
                solver_name,
                f"Requested CVXPY backend {solver!r} is unavailable; installed: {installed_solvers}.",
            )
        solver = requested

    if build_problem is not None:
        if problem is not None:
            raise ValueError("Specify either problem or build_problem, not both.")
        built = build_problem(cp)
        if isinstance(built, tuple) and len(built) == 2:
            problem, variables = built
        else:
            problem = built
    if problem is None:
        raise ValueError("A cvxpy.Problem instance or build_problem callback is required.")

    is_dcp = bool(problem.is_dcp()) if callable(getattr(problem, "is_dcp", None)) else True
    if not is_dcp:
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name=solver_name,
            solver_version=version,
            raw_status="non_dcp",
            warnings=[
                "CVXPY rejected the formulation because it is not Disciplined Convex "
                "Programming (DCP) compliant."
            ],
            metadata={"dcp_verified": False, "installed_solvers": installed_solvers},
        )

    solve_kwargs: dict[str, Any] = dict(solver_options or {})
    if solver is not None:
        solve_kwargs["solver"] = solver

    start = time.perf_counter()
    try:
        problem.solve(**solve_kwargs)
    except Exception as exc:
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name=solver_name,
            solver_version=version,
            raw_status=type(exc).__name__,
            runtime_seconds=time.perf_counter() - start,
            warnings=[f"CVXPY solve failed: {exc}"],
            metadata={
                "dcp_verified": True,
                "requested_solver": solver,
                "installed_solvers": installed_solvers,
            },
        )
    runtime = time.perf_counter() - start

    raw_status = str(getattr(problem, "status", "unknown"))
    status, primal_status, dual_status = _map_cvxpy_status(cp, raw_status)
    stats = getattr(problem, "solver_stats", None)
    backend_used = getattr(stats, "solver_name", None) if stats is not None else solver
    num_iters = getattr(stats, "num_iters", None) if stats is not None else None

    var_map: dict[str, Any]
    if variables is not None:
        var_map = {str(k): v for k, v in variables.items()}
    else:
        var_map = {
            str(var.name()): var
            for var in (problem.variables() if callable(getattr(problem, "variables", None)) else ())
        }

    values: dict[str, float] = {}
    array_values: dict[str, Any] = {}
    has_candidate = False
    if status in {
        OptimizationStatus.OPTIMAL,
        OptimizationStatus.FEASIBLE,
        OptimizationStatus.TIME_LIMIT,
    }:
        all_ok = bool(var_map)
        for vname, var in var_map.items():
            raw_val = getattr(var, "value", None)
            if raw_val is None:
                all_ok = False
                break
            flat, nested, ok = _flatten_named_array(vname, raw_val, np)
            if not ok:
                all_ok = False
                break
            values.update(flat)
            array_values[vname] = nested
        has_candidate = all_ok

    objective_value = (
        _finite_float(getattr(problem, "value", None)) if has_candidate else None
    )

    warnings: list[str] = []
    max_constraint_violation = 0.0
    max_bound_violation = 0.0
    constraint_violations: list[float] = []
    checker_report: dict[str, Any] | None = None
    independently_feasible = False

    if has_candidate:
        for con in getattr(problem, "constraints", ()):
            viol = _extract_violation_max(con, np)
            if viol is None:
                continue
            constraint_violations.append(viol)
            max_constraint_violation = max(max_constraint_violation, viol)

        for vname, (lb, ub) in (variable_bounds or {}).items():
            if vname in values:
                val = values[vname]
                if lb is not None:
                    max_bound_violation = max(max_bound_violation, max(0.0, float(lb) - val))
                if ub is not None:
                    max_bound_violation = max(max_bound_violation, max(0.0, val - float(ub)))

        checker_ok = True
        if residual_checker is not None:
            try:
                checker_report = dict(residual_checker(values))
                checker_ok = bool(checker_report.get("feasible", False))
                extra_viol = _finite_float(checker_report.get("max_constraint_violation"))
                if extra_viol is not None:
                    max_constraint_violation = max(max_constraint_violation, extra_viol)
                extra_bound = _finite_float(checker_report.get("max_bound_violation"))
                if extra_bound is not None:
                    max_bound_violation = max(max_bound_violation, extra_bound)
                recalc_obj = _finite_float(checker_report.get("recalculated_objective"))
                if recalc_obj is not None:
                    objective_value = recalc_obj
            except Exception as exc:
                checker_ok = False
                warnings.append(
                    f"Independent convex residual checker raised {type(exc).__name__}: {exc}"
                )

        independently_feasible = (
            math.isfinite(max_constraint_violation)
            and math.isfinite(max_bound_violation)
            and max_constraint_violation <= float(feasibility_tolerance)
            and max_bound_violation <= float(feasibility_tolerance)
            and checker_ok
        )
        if not independently_feasible:
            warnings.append(
                "CVXPY returned primal values, but independent feasibility checking "
                f"exceeded tolerance {feasibility_tolerance:g} "
                f"(max_constraint_violation={max_constraint_violation:.3e}, "
                f"max_bound_violation={max_bound_violation:.3e})."
            )

    dual_values, has_duals = (
        _extract_dual_entries(getattr(problem, "constraints", ()), np)
        if has_candidate
        else ({}, False)
    )
    if not has_duals and dual_status == "optimal":
        dual_status = "unavailable"

    if raw_status == cp.OPTIMAL_INACCURATE:
        warnings.append(
            "CVXPY returned optimal_inaccurate; result is not certified as proven optimal."
        )
        if not independently_feasible:
            status = OptimizationStatus.NUMERICAL_ISSUE
    elif status is OptimizationStatus.OPTIMAL and not independently_feasible:
        status = OptimizationStatus.NUMERICAL_ISSUE

    proven_optimal = (
        status is OptimizationStatus.OPTIMAL
        and raw_status == cp.OPTIMAL
        and independently_feasible
        and is_dcp
    )
    if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.FEASIBLE}:
        warnings.append("The returned point is not certified as proven optimal.")

    return SolveResult(
        status=status,
        solver_name=solver_name,
        solver_version=version,
        raw_status=f"{raw_status} ({backend_used or 'auto'})",
        values=values if has_candidate else {},
        objective_value=objective_value,
        best_bound=objective_value if proven_optimal else None,
        absolute_gap=0.0 if proven_optimal else None,
        relative_gap=0.0 if proven_optimal else None,
        runtime_seconds=runtime,
        iteration_count=int(num_iters) if num_iters is not None else None,
        warnings=warnings,
        has_feasible_solution=bool(
            has_candidate
            and independently_feasible
            and status
            in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
                OptimizationStatus.TIME_LIMIT,
            }
        ),
        proven_optimal=proven_optimal,
        dual_values=dual_values,
        metadata={
            "backend": backend_used,
            "installed_solvers": installed_solvers,
            "dcp_verified": is_dcp,
            "primal_status": primal_status,
            "dual_status": dual_status,
            "max_constraint_violation": max_constraint_violation if has_candidate else None,
            "max_bound_violation": max_bound_violation if has_candidate else None,
            "constraint_violations": constraint_violations,
            "array_values": array_values,
            "independent_check": checker_report,
        },
    )


def solve_qp(
    P: Any,
    q: Sequence[float],
    *,
    G: Any | None = None,
    h: Sequence[float] | None = None,
    A: Any | None = None,
    b: Sequence[float] | None = None,
    lb: Sequence[float | None] | None = None,
    ub: Sequence[float | None] | None = None,
    constant: float = 0.0,
    variable_names: Sequence[str] | None = None,
    solver: str | None = None,
    feasibility_tolerance: float = 1e-6,
    psd_tolerance: float = 1e-7,
    solver_options: Mapping[str, Any] | None = None,
) -> SolveResult:
    """Solve convex QP: min 0.5 x^T P x + q^T x + constant s.t. Gx <= h, Ax = b, lb <= x <= ub."""
    try:
        import cvxpy as cp
        import numpy as np
    except ImportError:
        return unavailable_result("cvxpy", "CVXPY (cvxpy) is not installed.")

    P_arr = np.asarray(P, dtype=float)
    q_arr = np.asarray(q, dtype=float).reshape(-1)
    n = int(q_arr.size)
    if P_arr.shape != (n, n):
        raise ValueError(f"P must have shape ({n}, {n}); got {P_arr.shape}.")
    if not (bool(np.all(np.isfinite(P_arr))) and bool(np.all(np.isfinite(q_arr)))):
        raise ValueError("P and q must contain only finite values.")

    asymmetry = float(np.max(np.abs(P_arr - P_arr.T))) if n > 0 else 0.0
    P_sym = 0.5 * (P_arr + P_arr.T)
    min_eig = float(np.min(np.linalg.eigvalsh(P_sym))) if n > 0 else 0.0
    if min_eig < -float(psd_tolerance):
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name="cvxpy",
            solver_version=_package_version(cp),
            raw_status="non_convex_qp",
            warnings=[
                f"Quadratic matrix P is not positive semidefinite (min eigenvalue={min_eig:.3e}); "
                "refused to solve as a convex QP."
            ],
            metadata={"problem_class": "QP", "min_eigenvalue": min_eig},
        )

    names = (
        [str(name) for name in variable_names]
        if variable_names is not None
        else [f"x_{i}" for i in range(n)]
    )
    if len(names) != n:
        raise ValueError("variable_names length must match dimension of q.")

    G_arr = np.asarray(G, dtype=float) if G is not None else None
    h_arr = np.asarray(h, dtype=float).reshape(-1) if h is not None else None
    A_arr = np.asarray(A, dtype=float) if A is not None else None
    b_arr = np.asarray(b, dtype=float).reshape(-1) if b is not None else None

    x = cp.Variable(n, name="x")
    constraints: list[Any] = []
    if G_arr is not None and h_arr is not None:
        constraints.append(G_arr @ x <= h_arr)
    if A_arr is not None and b_arr is not None:
        constraints.append(A_arr @ x == b_arr)
    if lb is not None:
        for i, low in enumerate(lb):
            if low is not None and math.isfinite(float(low)):
                constraints.append(x[i] >= float(low))
    if ub is not None:
        for i, high in enumerate(ub):
            if high is not None and math.isfinite(float(high)):
                constraints.append(x[i] <= float(high))

    objective = cp.Minimize(
        0.5 * cp.quad_form(x, cp.psd_wrap(P_sym)) + q_arr @ x + float(constant)
    )
    problem = cp.Problem(objective, constraints)

    def _independent_qp_check(vals: Mapping[str, float]) -> dict[str, Any]:
        x_vec = np.asarray([vals[f"x[{i}]"] for i in range(n)], dtype=float)
        recalc_obj = float(0.5 * x_vec @ P_sym @ x_vec + q_arr @ x_vec + float(constant))
        max_con = 0.0
        if G_arr is not None and h_arr is not None:
            ineq_res = G_arr @ x_vec - h_arr
            max_con = max(max_con, float(np.max(np.maximum(0.0, ineq_res))))
        if A_arr is not None and b_arr is not None:
            eq_res = np.abs(A_arr @ x_vec - b_arr)
            max_con = max(max_con, float(np.max(eq_res)))
        max_bnd = 0.0
        if lb is not None:
            for i, low in enumerate(lb):
                if low is not None and math.isfinite(float(low)):
                    max_bnd = max(max_bnd, max(0.0, float(low) - float(x_vec[i])))
        if ub is not None:
            for i, high in enumerate(ub):
                if high is not None and math.isfinite(float(high)):
                    max_bnd = max(max_bnd, max(0.0, float(x_vec[i]) - float(high)))
        return {
            "feasible": max_con <= feasibility_tolerance and max_bnd <= feasibility_tolerance,
            "max_constraint_violation": max_con,
            "max_bound_violation": max_bnd,
            "recalculated_objective": recalc_obj,
        }

    result = solve_convex_problem(
        problem,
        {"x": x},
        solver=solver,
        feasibility_tolerance=feasibility_tolerance,
        residual_checker=_independent_qp_check,
        solver_options=solver_options,
    )
    if result.values:
        result.values = {
            names[i]: result.values[f"x[{i}]"]
            for i in range(n)
            if f"x[{i}]" in result.values
        }
    if asymmetry > 1e-8:
        result.warnings.append(
            f"Input P had asymmetry {asymmetry:.3e}; symmetrized to 0.5*(P + P^T)."
        )
    result.metadata["problem_class"] = "QP"
    result.metadata["min_eigenvalue"] = min_eig
    return result


def solve_socp(
    c: Sequence[float],
    *,
    soc_constraints: Sequence[tuple[Any, Any, Any, float]] = (),
    G: Any | None = None,
    h: Sequence[float] | None = None,
    A: Any | None = None,
    b: Sequence[float] | None = None,
    lb: Sequence[float | None] | None = None,
    ub: Sequence[float | None] | None = None,
    constant: float = 0.0,
    variable_names: Sequence[str] | None = None,
    solver: str | None = None,
    feasibility_tolerance: float = 1e-6,
    solver_options: Mapping[str, Any] | None = None,
) -> SolveResult:
    """Solve convex SOCP: min c^T x + constant s.t. ||F_i x + g_i||_2 <= d_i^T x + e_i.

    Each element of ``soc_constraints`` is ``(F_i, g_i, d_i, e_i)``.
    """
    try:
        import cvxpy as cp
        import numpy as np
    except ImportError:
        return unavailable_result("cvxpy", "CVXPY (cvxpy) is not installed.")

    c_arr = np.asarray(c, dtype=float).reshape(-1)
    n = int(c_arr.size)
    if not bool(np.all(np.isfinite(c_arr))):
        raise ValueError("Objective vector c must contain only finite values.")

    names = (
        [str(name) for name in variable_names]
        if variable_names is not None
        else [f"x_{i}" for i in range(n)]
    )
    if len(names) != n:
        raise ValueError("variable_names length must match dimension of c.")

    parsed_soc: list[tuple[Any, Any, Any, float]] = []
    for F_i, g_i, d_i, e_i in soc_constraints:
        F_arr = np.atleast_2d(np.asarray(F_i, dtype=float))
        g_arr = np.asarray(g_i, dtype=float).reshape(-1)
        d_arr = np.asarray(d_i, dtype=float).reshape(-1)
        e_val = float(e_i)
        if F_arr.shape[1] != n or F_arr.shape[0] != g_arr.size or d_arr.size != n:
            raise ValueError(
                f"Inconsistent SOC block shapes: F={F_arr.shape}, g={g_arr.shape}, d={d_arr.shape}, n={n}."
            )
        parsed_soc.append((F_arr, g_arr, d_arr, e_val))

    G_arr = np.asarray(G, dtype=float) if G is not None else None
    h_arr = np.asarray(h, dtype=float).reshape(-1) if h is not None else None
    A_arr = np.asarray(A, dtype=float) if A is not None else None
    b_arr = np.asarray(b, dtype=float).reshape(-1) if b is not None else None

    x = cp.Variable(n, name="x")
    constraints: list[Any] = []
    for F_arr, g_arr, d_arr, e_val in parsed_soc:
        constraints.append(cp.SOC(d_arr @ x + e_val, F_arr @ x + g_arr))
    if G_arr is not None and h_arr is not None:
        constraints.append(G_arr @ x <= h_arr)
    if A_arr is not None and b_arr is not None:
        constraints.append(A_arr @ x == b_arr)
    if lb is not None:
        for i, low in enumerate(lb):
            if low is not None and math.isfinite(float(low)):
                constraints.append(x[i] >= float(low))
    if ub is not None:
        for i, high in enumerate(ub):
            if high is not None and math.isfinite(float(high)):
                constraints.append(x[i] <= float(high))

    problem = cp.Problem(cp.Minimize(c_arr @ x + float(constant)), constraints)

    def _independent_socp_check(vals: Mapping[str, float]) -> dict[str, Any]:
        x_vec = np.asarray([vals[f"x[{i}]"] for i in range(n)], dtype=float)
        recalc_obj = float(c_arr @ x_vec + float(constant))
        max_con = 0.0
        soc_residuals: list[float] = []
        for F_arr, g_arr, d_arr, e_val in parsed_soc:
            lhs = float(np.linalg.norm(F_arr @ x_vec + g_arr, ord=2))
            rhs = float(d_arr @ x_vec + e_val)
            viol = max(0.0, lhs - rhs)
            soc_residuals.append(viol)
            max_con = max(max_con, viol)
        if G_arr is not None and h_arr is not None:
            max_con = max(max_con, float(np.max(np.maximum(0.0, G_arr @ x_vec - h_arr))))
        if A_arr is not None and b_arr is not None:
            max_con = max(max_con, float(np.max(np.abs(A_arr @ x_vec - b_arr))))
        max_bnd = 0.0
        if lb is not None:
            for i, low in enumerate(lb):
                if low is not None and math.isfinite(float(low)):
                    max_bnd = max(max_bnd, max(0.0, float(low) - float(x_vec[i])))
        if ub is not None:
            for i, high in enumerate(ub):
                if high is not None and math.isfinite(float(high)):
                    max_bnd = max(max_bnd, max(0.0, float(x_vec[i]) - float(high)))
        return {
            "feasible": max_con <= feasibility_tolerance and max_bnd <= feasibility_tolerance,
            "max_constraint_violation": max_con,
            "max_bound_violation": max_bnd,
            "soc_residuals": soc_residuals,
            "recalculated_objective": recalc_obj,
        }

    result = solve_convex_problem(
        problem,
        {"x": x},
        solver=solver,
        feasibility_tolerance=feasibility_tolerance,
        residual_checker=_independent_socp_check,
        solver_options=solver_options,
    )
    if result.values:
        result.values = {
            names[i]: result.values[f"x[{i}]"]
            for i in range(n)
            if f"x[{i}]" in result.values
        }
    result.metadata["problem_class"] = "SOCP"
    result.metadata["soc_constraint_count"] = len(parsed_soc)
    return result


__all__ = [
    "solve_convex_problem",
    "solve_qp",
    "solve_socp",
    "unavailable_result",
]
