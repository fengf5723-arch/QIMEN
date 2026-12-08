"""Real PuLP LP/MILP solver adapter (HiGHS/CBC) with independent validation."""

from __future__ import annotations

import inspect
import math
import time
from collections.abc import Mapping, Sequence
from typing import Any

from ..problem import OptimizationProblem
from ..types import (
    ConstraintSense,
    ObjectiveSense,
    OptimizationStatus,
    SolveResult,
    VariableType,
)
from ..validation import validate_solution
from .base import SolverAdapter, unavailable_result

_PREFERRED_PULP_BACKENDS: tuple[str, ...] = (
    "HiGHS",
    "PULP_CBC_CMD",
    "CBC_CMD",
    "COIN_CMD",
    "CPSAT",
    "GLOP",
    "CLARABEL",
    "GLPK_CMD",
)

_FALLBACK_PULP_STATUS_LABELS: dict[int, str] = {
    1: "Optimal",
    0: "Not Solved",
    -1: "Infeasible",
    -2: "Unbounded",
    -3: "Undefined",
    -4: "TimeLimit",
    -5: "MemoryLimit",
    -6: "NodeLimit",
    -7: "GapLimit",
    -8: "IterationLimit",
    -9: "SolutionLimit",
    -10: "Interrupted",
    -11: "Stopped",
    -12: "NumericalError",
}


def _package_version(module: Any) -> str | None:
    version = getattr(module, "__version__", None)
    if version:
        return str(version)
    try:
        from importlib import metadata

        return metadata.version("PuLP")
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


def _build_pulp_solver(
    pulp: Any,
    backend_name: str,
    *,
    is_mip: bool,
    time_limit: float | None,
    mip_gap: float | None,
    threads: int | None,
    verbose: bool,
) -> Any:
    candidate_kwargs: dict[str, Any] = {"msg": bool(verbose)}
    if time_limit is not None:
        candidate_kwargs["timeLimit"] = float(time_limit)
    if is_mip:
        # Default to exact zero-gap solve unless caller explicitly allows a positive gap.
        candidate_kwargs["gapRel"] = 0.0 if mip_gap is None else float(mip_gap)
    if threads is not None:
        candidate_kwargs["threads"] = int(threads)

    try:
        solver_cls = pulp.getSolver(backend_name).__class__
        sig = inspect.signature(solver_cls.__init__)
        accepts_var_kw = any(
            param.kind == inspect.Parameter.VAR_KEYWORD
            for param in sig.parameters.values()
        )
        if accepts_var_kw:
            filtered = candidate_kwargs
        else:
            filtered = {
                key: value
                for key, value in candidate_kwargs.items()
                if key in sig.parameters
            }
        return pulp.getSolver(backend_name, **filtered)
    except Exception:
        return pulp.getSolver(backend_name, msg=bool(verbose))


def _select_pulp_backend(
    pulp: Any,
    requested: str | None,
) -> tuple[str | None, list[str], str]:
    available = [str(name) for name in pulp.listSolvers(onlyAvailable=True)]
    if not available:
        return None, [], "PuLP is installed, but no executable PuLP solver backend is available."
    if requested:
        if requested in available:
            return requested, available, ""
        # Case-insensitive lookup for convenience (e.g. "highs" -> "HiGHS")
        lowered = {name.lower(): name for name in available}
        matched = lowered.get(requested.strip().lower())
        if matched is not None:
            return matched, available, ""
        return (
            None,
            available,
            f"Requested PuLP backend {requested!r} is unavailable; available: {available}.",
        )
    for preferred in _PREFERRED_PULP_BACKENDS:
        if preferred in available:
            return preferred, available, ""
    return available[0], available, ""


def _map_pulp_status(
    pulp: Any,
    status_code: int,
    sol_status: int | None,
    *,
    status_name_hint: str | None = None,
    time_limit_seconds: float | None,
    runtime_seconds: float,
) -> tuple[OptimizationStatus, str]:
    lp_status_map = getattr(pulp, "LpStatus", None)
    if isinstance(lp_status_map, Mapping):
        status_label = str(lp_status_map.get(status_code, status_name_hint or f"STATUS({status_code})"))
    else:
        status_label = str(
            _FALLBACK_PULP_STATUS_LABELS.get(status_code, status_name_hint or f"STATUS({status_code})")
        )
    if status_label == "NotSolved":
        status_label = "Not Solved"
    sol_optimal = getattr(pulp, "LpSolutionOptimal", 1)
    sol_int_feasible = getattr(pulp, "LpSolutionIntegerFeasible", 2)
    sol_infeasible = getattr(pulp, "LpSolutionInfeasible", -1)
    sol_unbounded = getattr(pulp, "LpSolutionUnbounded", -2)
    hit_time_limit = (
        time_limit_seconds is not None
        and time_limit_seconds > 0.0
        and runtime_seconds >= 0.85 * float(time_limit_seconds)
    )

    if status_label == "Infeasible" or sol_status == sol_infeasible:
        return OptimizationStatus.INFEASIBLE, status_label
    if status_label == "Unbounded" or sol_status == sol_unbounded:
        return OptimizationStatus.UNBOUNDED, status_label
    if status_label == "TimeLimit":
        return OptimizationStatus.TIME_LIMIT, status_label
    if status_label == "IterationLimit":
        return OptimizationStatus.ITERATION_LIMIT, status_label
    if status_label == "NumericalError":
        return OptimizationStatus.NUMERICAL_ISSUE, status_label
    if status_label in {"GapLimit", "NodeLimit", "SolutionLimit", "Interrupted", "Stopped"}:
        return OptimizationStatus.FEASIBLE, status_label
    if status_label == "Optimal":
        if sol_status == sol_int_feasible:
            return (
                OptimizationStatus.TIME_LIMIT
                if hit_time_limit
                else OptimizationStatus.FEASIBLE
            ), f"{status_label}:IntegerFeasible"
        return OptimizationStatus.OPTIMAL, status_label
    if sol_status == sol_int_feasible:
        return (
            OptimizationStatus.TIME_LIMIT
            if hit_time_limit
            else OptimizationStatus.FEASIBLE
        ), f"{status_label}:IntegerFeasible"
    if sol_status == sol_optimal:
        return OptimizationStatus.OPTIMAL, f"{status_label}:SolutionOptimal"
    if status_label == "Not Solved":
        if hit_time_limit:
            return OptimizationStatus.TIME_LIMIT, f"{status_label}:TimeLimit"
        return OptimizationStatus.UNKNOWN, status_label
    return OptimizationStatus.FAILED, status_label


class PulpAdapter(SolverAdapter):
    """Solve linear and mixed-integer programs through PuLP (HiGHS/CBC)."""

    name = "pulp"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Translate and solve one LP or MILP through PuLP with independent checks."""
        try:
            import pulp
        except ImportError:
            return unavailable_result(self.name, "PuLP (pulp) is not installed.")

        version = _package_version(pulp)
        is_mip = problem.has_integer_variables
        requested_backend = solver_config.get("backend") or solver_config.get(
            "pulp_backend"
        )
        backend_name, available_backends, err_msg = _select_pulp_backend(
            pulp,
            str(requested_backend) if requested_backend else None,
        )
        if backend_name is None:
            return unavailable_result(self.name, err_msg)

        lp_problem = pulp.LpProblem(problem.name, pulp.LpMinimize)
        add_var = getattr(lp_problem, "add_variable", None)

        def _make_var(name: str, low: float | None, high: float | None, cat: Any) -> Any:
            if callable(add_var):
                return add_var(name, lowBound=low, upBound=high, cat=cat)
            return pulp.LpVariable(name, lowBound=low, upBound=high, cat=cat)

        var_map: dict[str, Any] = {}
        for variable in problem.variables:
            if variable.variable_type is VariableType.BINARY:
                low = variable.effective_lower_bound
                high = variable.effective_upper_bound
                if low == 0.0 and high == 1.0:
                    var_map[variable.name] = _make_var(variable.name, 0, 1, pulp.LpBinary)
                else:
                    var_map[variable.name] = _make_var(
                        variable.name, low, high, pulp.LpInteger
                    )
            elif variable.variable_type is VariableType.INTEGER:
                var_map[variable.name] = _make_var(
                    variable.name,
                    variable.lower_bound,
                    variable.upper_bound,
                    pulp.LpInteger,
                )
            else:
                var_map[variable.name] = _make_var(
                    variable.name,
                    variable.lower_bound,
                    variable.upper_bound,
                    pulp.LpContinuous,
                )

        c_vec, internal_constant, _ = problem.objective_vector(
            weights=weights,
            normalized=normalized,
        )
        objective_expr = pulp.lpSum(
            float(coeff) * var_map[var_name]
            for var_name, coeff in zip(problem.variable_names, c_vec, strict=True)
            if float(coeff) != 0.0
        ) + float(internal_constant)
        lp_problem += objective_expr

        soft_names: list[str] = []
        nonzero_count = 0
        for constraint in problem.constraints:
            if not constraint.hard:
                soft_names.append(constraint.name)
            terms = []
            for var_name, coeff in constraint.expression.coefficients.items():
                val = float(coeff)
                if val != 0.0:
                    terms.append(val * var_map[var_name])
                    nonzero_count += 1
            lhs = pulp.lpSum(terms) if terms else 0.0
            rhs = float(constraint.rhs - constraint.expression.constant)
            if constraint.sense is ConstraintSense.LESS_EQUAL:
                lp_problem += (lhs <= rhs, constraint.name)
            elif constraint.sense is ConstraintSense.GREATER_EQUAL:
                lp_problem += (lhs >= rhs, constraint.name)
            else:
                lp_problem += (lhs == rhs, constraint.name)

        time_limit = (
            float(solver_config["time_limit_seconds"])
            if solver_config.get("time_limit_seconds") is not None
            else None
        )
        configured_mip_gap = (
            float(solver_config["mip_gap"])
            if solver_config.get("mip_gap") is not None
            else None
        )
        threads = (
            int(solver_config["threads"])
            if solver_config.get("threads") is not None
            else None
        )
        pulp_solver = _build_pulp_solver(
            pulp,
            backend_name,
            is_mip=is_mip,
            time_limit=time_limit,
            mip_gap=configured_mip_gap,
            threads=threads,
            verbose=bool(solver_config.get("verbose", False)),
        )

        start = time.perf_counter()
        try:
            raw_solve_ret = lp_problem.solve(pulp_solver)
        except Exception as exc:
            return SolveResult(
                status=OptimizationStatus.FAILED,
                solver_name=self.name,
                solver_version=version,
                raw_status=type(exc).__name__,
                runtime_seconds=time.perf_counter() - start,
                warnings=[f"PuLP {backend_name} solve failed: {exc}"],
                metadata={
                    "backend": backend_name,
                    "available_backends": available_backends,
                },
            )
        runtime = time.perf_counter() - start
        if hasattr(raw_solve_ret, "status"):
            raw_st = getattr(raw_solve_ret, "status")
            status_code = int(raw_st)
            status_name_hint = getattr(raw_st, "name", None)
        else:
            status_code = int(raw_solve_ret)
            status_name_hint = None
        sol_status = getattr(lp_problem, "sol_status", None)
        status, raw_status_label = _map_pulp_status(
            pulp,
            status_code,
            int(sol_status) if sol_status is not None else None,
            status_name_hint=str(status_name_hint) if status_name_hint else None,
            time_limit_seconds=time_limit,
            runtime_seconds=runtime,
        )

        has_candidate = False
        values: dict[str, float] = {}
        if status in {
            OptimizationStatus.OPTIMAL,
            OptimizationStatus.FEASIBLE,
            OptimizationStatus.TIME_LIMIT,
        }:
            extracted: dict[str, float] = {}
            all_finite = True
            for name in problem.variable_names:
                val = _finite_float(pulp.value(var_map[name]))
                if val is None:
                    all_finite = False
                    break
                extracted[name] = val
            if all_finite:
                values = extracted
                has_candidate = True

        objective_value = (
            problem.objective_value(values, weights=weights) if has_candidate else None
        )
        independently_feasible = (
            validate_solution(
                problem,
                values,
                feasibility_tolerance=1e-6,
                integrality_tolerance=1e-5 if is_mip else 1e-6,
                weights=weights,
            ).feasible
            if has_candidate
            else False
        )

        warnings: list[str] = []
        best_bound: float | None = None
        absolute_gap: float | None = None
        relative_gap: float | None = None
        single_unnormalized = len(problem.objectives) == 1 and not normalized

        if is_mip:
            nonzero_gap_requested = (
                configured_mip_gap is not None and configured_mip_gap > 0.0
            )
            if status is OptimizationStatus.OPTIMAL and independently_feasible:
                if nonzero_gap_requested:
                    # PuLP does not expose a guaranteed dual-bound certificate across backends.
                    status = OptimizationStatus.FEASIBLE
                    proven_optimal = False
                    warnings.append(
                        f"PuLP {backend_name} terminated with mip_gap={configured_mip_gap:g} "
                        "without exposing a zero-gap dual bound; reported as feasible only."
                    )
                else:
                    proven_optimal = True
                    relative_gap = 0.0
                    absolute_gap = 0.0
                    if single_unnormalized:
                        best_bound = objective_value
            else:
                proven_optimal = False
        else:
            proven_optimal = (
                status is OptimizationStatus.OPTIMAL and independently_feasible
            )
            if proven_optimal:
                relative_gap = 0.0
                absolute_gap = 0.0
                if single_unnormalized:
                    best_bound = objective_value

        dual_values: dict[str, float] = {}
        reduced_costs: dict[str, float] = {}
        if not is_mip and proven_optimal:
            objective_sign = (
                -1.0
                if len(problem.objectives) == 1
                and problem.primary_objective.sense is ObjectiveSense.MAXIMIZE
                else 1.0
            )
            get_ct = getattr(lp_problem, "get_constraint_by_name", None)
            for constraint in problem.constraints:
                pulp_ct = (
                    get_ct(constraint.name)
                    if callable(get_ct)
                    else lp_problem.constraints.get(constraint.name)
                )
                if pulp_ct is not None:
                    pi = _finite_float(getattr(pulp_ct, "pi", None))
                    if pi is not None:
                        dual_values[constraint.name] = pi * objective_sign
            for name in problem.variable_names:
                dj = _finite_float(getattr(var_map[name], "dj", None))
                if dj is not None:
                    reduced_costs[name] = dj * objective_sign

        if soft_names:
            warnings.append(
                "Soft constraints were enforced as hard constraints because no explicit "
                f"penalty variables were formulated: {', '.join(soft_names)}"
            )
        if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.FEASIBLE}:
            warnings.append("The returned point is not proven globally optimal.")
        if has_candidate and not independently_feasible:
            warnings.append(
                "PuLP returned finite decision values, but independent feasibility "
                "or integrality checking rejected the candidate."
            )

        internal_val = _finite_float(pulp.value(lp_problem.objective)) if has_candidate else None
        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version=version,
            raw_status=f"{int(status_code)}: {raw_status_label} ({backend_name})",
            values=values,
            objective_value=objective_value,
            best_bound=best_bound,
            absolute_gap=absolute_gap,
            relative_gap=relative_gap,
            runtime_seconds=runtime,
            warnings=warnings,
            has_feasible_solution=independently_feasible
            and status
            in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
                OptimizationStatus.TIME_LIMIT,
            },
            proven_optimal=proven_optimal,
            dual_values=dual_values,
            reduced_costs=reduced_costs,
            metadata={
                "backend": backend_name,
                "available_backends": available_backends,
                "is_mip": is_mip,
                "nonzero_count": nonzero_count,
                "configured_mip_gap": configured_mip_gap,
                "sol_status": sol_status,
                "internal_minimization_value": internal_val,
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )


def solve_with_pulp(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    """Convenience wrapper around :class:`PulpAdapter`."""
    return PulpAdapter().solve(
        problem,
        dict(solver_config or {}),
        weights=weights,
        normalized=normalized,
    )


__all__ = ["PulpAdapter", "solve_with_pulp", "unavailable_result"]
