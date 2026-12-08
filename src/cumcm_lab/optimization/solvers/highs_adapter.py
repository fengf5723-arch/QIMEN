"""Native HiGHSpy LP/MILP solver adapter with backward-compatible SciPy re-exports."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from importlib import metadata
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
from .scipy_adapter import ScipyLinprogAdapter, ScipyMilpAdapter

_ZERO_GAP_TOL: float = 1e-9


def _highspy_version(highspy_mod: Any, highs_instance: Any | None = None) -> str | None:
    try:
        return metadata.version("highspy")
    except metadata.PackageNotFoundError:
        pass
    ver = getattr(highspy_mod, "__version__", None)
    if ver:
        return str(ver)
    if highs_instance is not None:
        try:
            return (
                f"{highs_instance.versionMajor()}."
                f"{highs_instance.versionMinor()}."
                f"{highs_instance.versionPatch()}"
            )
        except Exception:
            return None
    return None


def _finite_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def _restore_reported_bound(
    raw_bound: float | None,
    *,
    problem: OptimizationProblem,
    weights: Sequence[float] | None,
    normalized: bool,
) -> float | None:
    if raw_bound is None or len(problem.objectives) != 1 or normalized:
        return None
    weight = 1.0 if weights is None else float(weights[0])
    if not math.isfinite(weight) or weight <= 0.0:
        return None
    scaled = raw_bound / weight
    if problem.primary_objective.sense is ObjectiveSense.MAXIMIZE:
        return -scaled
    return scaled


def _map_highs_status(highspy_mod: Any, model_status: Any, *, has_candidate: bool) -> OptimizationStatus:
    ms = highspy_mod.HighsModelStatus
    if model_status == ms.kOptimal:
        return OptimizationStatus.OPTIMAL
    if model_status == ms.kInfeasible:
        return OptimizationStatus.INFEASIBLE
    if model_status == ms.kUnbounded:
        return OptimizationStatus.UNBOUNDED
    if model_status == ms.kTimeLimit:
        return OptimizationStatus.TIME_LIMIT
    if model_status == ms.kIterationLimit:
        return OptimizationStatus.ITERATION_LIMIT
    if model_status in {
        getattr(ms, "kObjectiveBound", None),
        getattr(ms, "kObjectiveTarget", None),
        getattr(ms, "kSolutionLimit", None),
        getattr(ms, "kInterrupt", None),
        getattr(ms, "kHighsInterrupt", None),
    }:
        return OptimizationStatus.FEASIBLE if has_candidate else OptimizationStatus.UNKNOWN
    if model_status in {
        getattr(ms, "kSolveError", None),
        getattr(ms, "kPresolveError", None),
        getattr(ms, "kPostsolveError", None),
        getattr(ms, "kModelError", None),
        getattr(ms, "kLoadError", None),
        getattr(ms, "kMemoryLimit", None),
    }:
        return OptimizationStatus.NUMERICAL_ISSUE if has_candidate else OptimizationStatus.FAILED
    if model_status == getattr(ms, "kModelEmpty", None):
        return OptimizationStatus.OPTIMAL if has_candidate else OptimizationStatus.UNKNOWN
    return OptimizationStatus.FEASIBLE if has_candidate else OptimizationStatus.UNKNOWN


def _build_highs_model(
    highspy_mod: Any,
    problem: OptimizationProblem,
    *,
    c_vec: Sequence[float],
    internal_constant: float,
    solver_config: Mapping[str, Any],
    override_presolve: bool | None = None,
) -> tuple[Any, list[str], int]:
    h = highspy_mod.Highs()
    if not bool(solver_config.get("verbose", False)):
        h.silent()

    presolve_val = (
        override_presolve
        if override_presolve is not None
        else solver_config.get("presolve")
    )
    if presolve_val is not None:
        h.setOptionValue("presolve", "on" if bool(presolve_val) else "off")

    if solver_config.get("time_limit_seconds") is not None:
        h.setOptionValue("time_limit", float(solver_config["time_limit_seconds"]))

    raw_gap = (
        solver_config["mip_rel_gap"]
        if solver_config.get("mip_rel_gap") is not None
        else solver_config.get("mip_gap")
    )
    if problem.has_integer_variables:
        h.setOptionValue("mip_rel_gap", float(raw_gap) if raw_gap is not None else 0.0)

    if solver_config.get("max_iterations") is not None:
        max_iter = int(solver_config["max_iterations"])
        h.setOptionValue("simplex_iteration_limit", max_iter)
        h.setOptionValue("ipm_iteration_limit", max_iter)
    if solver_config.get("node_limit") is not None:
        h.setOptionValue("mip_max_nodes", int(solver_config["node_limit"]))
    if solver_config.get("threads") is not None:
        h.setOptionValue("threads", int(solver_config["threads"]))

    inf = float(highspy_mod.kHighsInf)
    col_index: dict[str, int] = {}
    for idx, (variable, coeff) in enumerate(zip(problem.variables, c_vec, strict=True)):
        eff_lb = variable.effective_lower_bound
        eff_ub = variable.effective_upper_bound
        lb = -inf if math.isinf(eff_lb) else float(eff_lb)
        ub = inf if math.isinf(eff_ub) else float(eff_ub)
        h.addCol(float(coeff), lb, ub, 0, [], [])
        h.passColName(idx, variable.name)
        if variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}:
            h.changeColIntegrality(idx, highspy_mod.HighsVarType.kInteger)
        col_index[variable.name] = idx

    h.changeObjectiveSense(highspy_mod.ObjSense.kMinimize)
    h.changeObjectiveOffset(float(internal_constant))

    soft_names: list[str] = []
    nonzero_count = 0
    for row_idx, constraint in enumerate(problem.constraints):
        rhs = float(constraint.rhs - constraint.expression.constant)
        if not constraint.hard:
            soft_names.append(constraint.name)
        if constraint.sense is ConstraintSense.LESS_EQUAL:
            row_lb, row_ub = -inf, rhs
        elif constraint.sense is ConstraintSense.GREATER_EQUAL:
            row_lb, row_ub = rhs, inf
        else:
            row_lb, row_ub = rhs, rhs

        entries = sorted(
            (col_index[var_name], float(val))
            for var_name, val in constraint.expression.coefficients.items()
            if float(val) != 0.0
        )
        indices = [item[0] for item in entries]
        vals = [item[1] for item in entries]
        nonzero_count += len(indices)
        h.addRow(row_lb, row_ub, len(indices), indices, vals)
        h.passRowName(row_idx, constraint.name)

    return h, soft_names, nonzero_count


class HighspyAdapter(SolverAdapter):
    """Solve continuous LP and mixed-integer LP via native ``highspy.Highs``."""

    name = "highspy"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Translate and solve one LP or MILP with native HiGHS and independent checks."""
        try:
            import highspy
        except ImportError:
            return unavailable_result(self.name, "highspy is not installed.")

        is_mip = problem.has_integer_variables
        c_vec, internal_constant, _ = problem.objective_vector(
            weights=weights,
            normalized=normalized,
        )

        start = time.perf_counter()
        try:
            h, soft_names, nonzero_count = _build_highs_model(
                highspy,
                problem,
                c_vec=c_vec,
                internal_constant=internal_constant,
                solver_config=solver_config,
            )
            version = _highspy_version(highspy, h)
            run_status = h.run()
            model_status = h.getModelStatus()
            # Presolve may report kUnboundedOrInfeasible; disambiguate with presolve off.
            if (
                model_status == highspy.HighsModelStatus.kUnboundedOrInfeasible
                and solver_config.get("presolve") is None
            ):
                h, soft_names, nonzero_count = _build_highs_model(
                    highspy,
                    problem,
                    c_vec=c_vec,
                    internal_constant=internal_constant,
                    solver_config=solver_config,
                    override_presolve=False,
                )
                run_status = h.run()
                model_status = h.getModelStatus()
        except Exception as exc:
            return SolveResult(
                status=OptimizationStatus.FAILED,
                solver_name=self.name,
                solver_version=_highspy_version(highspy),
                raw_status=type(exc).__name__,
                runtime_seconds=time.perf_counter() - start,
                warnings=[f"highspy solve failed: {exc}"],
            )
        runtime = time.perf_counter() - start

        sol = h.getSolution()
        info = h.getInfo()
        status_str = str(h.modelStatusToString(model_status))
        primal_feasible_flag = (
            getattr(info, "primal_solution_status", 0)
            == int(highspy.SolutionStatus.kSolutionStatusFeasible)
            or bool(getattr(sol, "value_valid", False))
        )
        col_values = list(getattr(sol, "col_value", ()))
        names = problem.variable_names
        has_candidate = (
            primal_feasible_flag
            and len(col_values) == len(names)
            and all(math.isfinite(float(v)) for v in col_values)
        )

        status = _map_highs_status(highspy, model_status, has_candidate=has_candidate)
        if status in {OptimizationStatus.INFEASIBLE, OptimizationStatus.UNBOUNDED}:
            has_candidate = False

        values = (
            {name: float(val) for name, val in zip(names, col_values, strict=True)}
            if has_candidate
            else {}
        )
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

        internal_obj = _finite_float(getattr(info, "objective_function_value", None))
        raw_dual_bound: float | None = None
        relative_gap: float | None = None
        if is_mip:
            raw_dual_bound = _finite_float(getattr(info, "mip_dual_bound", None))
            raw_mip_gap = _finite_float(getattr(info, "mip_gap", None))
            if raw_mip_gap is not None and raw_mip_gap >= 0.0:
                relative_gap = 0.0 if raw_mip_gap <= _ZERO_GAP_TOL else raw_mip_gap
            elif internal_obj is not None and raw_dual_bound is not None:
                diff = abs(internal_obj - raw_dual_bound)
                scale = max(1.0, abs(internal_obj))
                relative_gap = 0.0 if diff <= _ZERO_GAP_TOL * scale else diff / scale
        elif status is OptimizationStatus.OPTIMAL and independently_feasible:
            raw_dual_bound = internal_obj
            relative_gap = 0.0

        best_bound = _restore_reported_bound(
            raw_dual_bound,
            problem=problem,
            weights=weights,
            normalized=normalized,
        )
        absolute_gap: float | None = None
        if objective_value is not None and best_bound is not None:
            gap_abs = abs(float(objective_value) - float(best_bound))
            absolute_gap = (
                0.0
                if gap_abs <= _ZERO_GAP_TOL * max(1.0, abs(float(objective_value)))
                else gap_abs
            )

        warnings: list[str] = []
        if run_status == getattr(highspy.HighsStatus, "kError", None) and status is not OptimizationStatus.FAILED:
            warnings.append("HiGHS returned HighsStatus.kError during solve.")

        if is_mip:
            strict_optimal = (
                status is OptimizationStatus.OPTIMAL
                and independently_feasible
                and relative_gap is not None
                and relative_gap <= _ZERO_GAP_TOL
            )
            if status is OptimizationStatus.OPTIMAL and not strict_optimal:
                status = (
                    OptimizationStatus.FEASIBLE
                    if independently_feasible
                    else OptimizationStatus.FAILED
                )
                warnings.append(
                    "Native HiGHS reported kOptimal within MIP gap tolerance rather than "
                    "zero gap; the point is reported as feasible only."
                )
        else:
            strict_optimal = status is OptimizationStatus.OPTIMAL and independently_feasible
            if status is OptimizationStatus.OPTIMAL and not independently_feasible:
                status = OptimizationStatus.FAILED

        if soft_names:
            warnings.append(
                "Soft constraints were enforced as hard constraints because no explicit "
                f"penalty variables were formulated: {', '.join(soft_names)}"
            )
        if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.ITERATION_LIMIT}:
            warnings.append("A time/iteration-limited result is not proven globally optimal.")
        if has_candidate and not independently_feasible:
            warnings.append(
                "Native HiGHS returned finite decision values, but independent feasibility "
                "or integrality checking rejected the candidate."
            )

        dual_values: dict[str, float] = {}
        reduced_costs: dict[str, float] = {}
        dual_feasible = (
            getattr(info, "dual_solution_status", 0)
            == int(highspy.SolutionStatus.kSolutionStatusFeasible)
            or bool(getattr(sol, "dual_valid", False))
        )
        if not is_mip and dual_feasible:
            objective_sign = (
                -1.0
                if len(problem.objectives) == 1
                and problem.primary_objective.sense is ObjectiveSense.MAXIMIZE
                else 1.0
            )
            row_duals = list(getattr(sol, "row_dual", ()))
            col_duals = list(getattr(sol, "col_dual", ()))
            if len(row_duals) == len(problem.constraints):
                for constraint, r_dual in zip(problem.constraints, row_duals, strict=True):
                    if math.isfinite(float(r_dual)):
                        dual_values[constraint.name] = float(r_dual) * objective_sign
            if len(col_duals) == len(names):
                for name, c_dual in zip(names, col_duals, strict=True):
                    if math.isfinite(float(c_dual)):
                        reduced_costs[name] = float(c_dual) * objective_sign

        raw_nodes = getattr(info, "mip_node_count", None)
        node_count = int(raw_nodes) if is_mip and raw_nodes is not None and int(raw_nodes) >= 0 else None
        simplex_it = int(getattr(info, "simplex_iteration_count", 0) or 0)
        ipm_it = int(getattr(info, "ipm_iteration_count", 0) or 0)
        iteration_count = max(simplex_it, ipm_it) if (simplex_it >= 0 or ipm_it >= 0) else None

        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version=version,
            raw_status=status_str,
            values=values,
            objective_value=objective_value,
            best_bound=best_bound,
            absolute_gap=absolute_gap,
            relative_gap=relative_gap,
            runtime_seconds=runtime,
            node_count=node_count,
            iteration_count=iteration_count,
            warnings=warnings,
            has_feasible_solution=independently_feasible
            and status
            in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
                OptimizationStatus.TIME_LIMIT,
                OptimizationStatus.ITERATION_LIMIT,
            },
            proven_optimal=strict_optimal,
            dual_values=dual_values,
            reduced_costs=reduced_costs,
            metadata={
                "method": "highspy.Highs",
                "nonzero_count": nonzero_count,
                "internal_minimization_value": internal_obj if has_candidate else None,
                "internal_best_bound": raw_dual_bound,
                "best_bound_source": "highspy.mip_dual_bound" if is_mip else "highspy.lp_dual",
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )


def solve_with_highspy(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    """Convenience wrapper around the native ``highspy`` LP/MILP adapter."""
    return HighspyAdapter().solve(
        problem,
        dict(solver_config or {}),
        weights=weights,
        normalized=normalized,
    )


__all__ = [
    "HighspyAdapter",
    "ScipyLinprogAdapter",
    "ScipyMilpAdapter",
    "solve_with_highspy",
]
