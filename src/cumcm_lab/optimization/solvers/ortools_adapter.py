"""Real OR-Tools LP/MILP and CP-SAT solver adapters with independent checks."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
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

_LP_BACKEND_ORDER: tuple[str, ...] = ("GLOP", "HIGHS", "CLP", "SCIP", "CBC")
_MIP_BACKEND_ORDER: tuple[str, ...] = ("SCIP", "CBC", "HIGHS", "SAT")
_DUAL_BACKENDS: frozenset[str] = frozenset({"GLOP", "HIGHS", "CLP"})
_ZERO_GAP_TOL: float = 1e-9


def _package_version(module: Any) -> str | None:
    version = getattr(module, "__version__", None)
    if version:
        return str(version)
    try:
        from importlib import metadata

        return metadata.version("ortools")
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


def _select_linear_backend(
    pywraplp: Any,
    *,
    requires_mip: bool,
    requested: str | None,
) -> tuple[str | None, Any | None, str]:
    if requested:
        backend_id = str(requested).strip().upper()
        solver = pywraplp.Solver.CreateSolver(backend_id)
        if solver is None:
            return (
                None,
                None,
                f"Requested OR-Tools backend {requested!r} is unavailable.",
            )
        return backend_id, solver, ""
    order = _MIP_BACKEND_ORDER if requires_mip else _LP_BACKEND_ORDER
    for backend_id in order:
        solver = pywraplp.Solver.CreateSolver(backend_id)
        if solver is not None:
            return backend_id, solver, ""
    return None, None, "No usable OR-Tools pywraplp backend could be created."


def _map_pywraplp_status(
    pywraplp: Any,
    status_code: int,
    *,
    time_limit_seconds: float | None,
    wall_time_seconds: float,
) -> tuple[OptimizationStatus, str]:
    solver_cls = pywraplp.Solver
    hit_time_limit = (
        time_limit_seconds is not None
        and time_limit_seconds > 0.0
        and wall_time_seconds >= 0.9 * float(time_limit_seconds)
    )
    if status_code == solver_cls.OPTIMAL:
        return OptimizationStatus.OPTIMAL, "OPTIMAL"
    if status_code == solver_cls.FEASIBLE:
        if hit_time_limit:
            return OptimizationStatus.TIME_LIMIT, "FEASIBLE_TIME_LIMIT"
        return OptimizationStatus.FEASIBLE, "FEASIBLE"
    if status_code == solver_cls.INFEASIBLE:
        return OptimizationStatus.INFEASIBLE, "INFEASIBLE"
    if status_code == solver_cls.UNBOUNDED:
        return OptimizationStatus.UNBOUNDED, "UNBOUNDED"
    if status_code == solver_cls.ABNORMAL:
        return OptimizationStatus.NUMERICAL_ISSUE, "ABNORMAL"
    if status_code == solver_cls.MODEL_INVALID:
        return OptimizationStatus.FAILED, "MODEL_INVALID"
    if status_code == solver_cls.NOT_SOLVED:
        if hit_time_limit:
            return OptimizationStatus.TIME_LIMIT, "NOT_SOLVED_TIME_LIMIT"
        return OptimizationStatus.UNKNOWN, "NOT_SOLVED"
    return OptimizationStatus.UNKNOWN, f"UNKNOWN({status_code})"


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


class OrToolsAdapter(SolverAdapter):
    """Solve linear and mixed-integer programs via ``ortools.linear_solver.pywraplp``."""

    name = "ortools"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Translate and solve one LP or MILP through OR-Tools with independent validation."""
        try:
            import ortools
            from ortools.linear_solver import pywraplp
        except ImportError:
            return unavailable_result(self.name, "OR-Tools (ortools) is not installed.")

        version = _package_version(ortools)
        is_mip = problem.has_integer_variables
        requested_backend = solver_config.get("backend") or solver_config.get(
            "ortools_backend"
        )
        backend_id, solver, err_msg = _select_linear_backend(
            pywraplp,
            requires_mip=is_mip,
            requested=str(requested_backend) if requested_backend else None,
        )
        if solver is None or backend_id is None:
            return unavailable_result(self.name, err_msg)

        if not solver_config.get("verbose", False):
            try:
                solver.SuppressOutput()
            except Exception:
                pass

        infinity = solver.infinity()
        var_map: dict[str, Any] = {}
        for variable in problem.variables:
            eff_lb = variable.effective_lower_bound
            eff_ub = variable.effective_upper_bound
            lb = -infinity if math.isinf(eff_lb) else float(eff_lb)
            ub = infinity if math.isinf(eff_ub) else float(eff_ub)
            if variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}:
                var_map[variable.name] = solver.IntVar(lb, ub, variable.name)
            else:
                var_map[variable.name] = solver.NumVar(lb, ub, variable.name)

        soft_names: list[str] = []
        constraint_handles: list[tuple[str, Any]] = []
        nonzero_count = 0
        for constraint in problem.constraints:
            rhs = float(constraint.rhs - constraint.expression.constant)
            if not constraint.hard:
                soft_names.append(constraint.name)
            if constraint.sense is ConstraintSense.LESS_EQUAL:
                c_lb, c_ub = -infinity, rhs
            elif constraint.sense is ConstraintSense.GREATER_EQUAL:
                c_lb, c_ub = rhs, infinity
            else:
                c_lb, c_ub = rhs, rhs
            ct = solver.Constraint(c_lb, c_ub, constraint.name)
            for var_name, coeff in constraint.expression.coefficients.items():
                val = float(coeff)
                if val != 0.0:
                    ct.SetCoefficient(var_map[var_name], val)
                    nonzero_count += 1
            constraint_handles.append((constraint.name, ct))

        c_vec, internal_constant, _ = problem.objective_vector(
            weights=weights,
            normalized=normalized,
        )
        objective = solver.Objective()
        for var_name, coeff in zip(problem.variable_names, c_vec, strict=True):
            val = float(coeff)
            if val != 0.0:
                objective.SetCoefficient(var_map[var_name], val)
        objective.SetOffset(float(internal_constant))
        objective.SetMinimization()

        time_limit = (
            float(solver_config["time_limit_seconds"])
            if solver_config.get("time_limit_seconds") is not None
            else None
        )
        if time_limit is not None:
            solver.SetTimeLimit(int(max(1, round(time_limit * 1000.0))))

        if solver_config.get("threads") is not None:
            try:
                solver.SetNumThreads(int(solver_config["threads"]))
            except Exception:
                pass

        params = pywraplp.MPSolverParameters()
        configured_mip_gap: float | None = None
        if is_mip and solver_config.get("mip_gap") is not None:
            configured_mip_gap = float(solver_config["mip_gap"])
            params.SetDoubleParam(
                pywraplp.MPSolverParameters.RELATIVE_MIP_GAP,
                configured_mip_gap,
            )
        presolve_cfg = solver_config.get("presolve")
        if presolve_cfg is not None:
            params.SetIntegerParam(
                pywraplp.MPSolverParameters.PRESOLVE,
                pywraplp.MPSolverParameters.PRESOLVE_ON
                if bool(presolve_cfg)
                else pywraplp.MPSolverParameters.PRESOLVE_OFF,
            )

        start = time.perf_counter()
        try:
            status_code = solver.Solve(params)
            # GLOP presolve collapses unbounded LPs with no constraints into INFEASIBLE;
            # disambiguate with presolve disabled when caller did not force presolve=True.
            if (
                backend_id == "GLOP"
                and status_code == pywraplp.Solver.INFEASIBLE
                and presolve_cfg is None
            ):
                disambig_params = pywraplp.MPSolverParameters()
                disambig_params.SetIntegerParam(
                    pywraplp.MPSolverParameters.PRESOLVE,
                    pywraplp.MPSolverParameters.PRESOLVE_OFF,
                )
                status_code = solver.Solve(disambig_params)
        except Exception as exc:
            return SolveResult(
                status=OptimizationStatus.FAILED,
                solver_name=self.name,
                solver_version=version,
                raw_status=type(exc).__name__,
                runtime_seconds=time.perf_counter() - start,
                warnings=[f"OR-Tools {backend_id} solve failed: {exc}"],
                metadata={"backend": backend_id},
            )
        runtime = time.perf_counter() - start
        wall_time = max(runtime, float(solver.wall_time()) / 1000.0)
        status, raw_status_name = _map_pywraplp_status(
            pywraplp,
            int(status_code),
            time_limit_seconds=time_limit,
            wall_time_seconds=wall_time,
        )

        has_candidate = False
        values: dict[str, float] = {}
        if status in {
            OptimizationStatus.OPTIMAL,
            OptimizationStatus.FEASIBLE,
            OptimizationStatus.TIME_LIMIT,
        }:
            try:
                extracted = {
                    name: float(var_map[name].solution_value())
                    for name in problem.variable_names
                }
                if all(math.isfinite(val) for val in extracted.values()):
                    values = extracted
                    has_candidate = True
            except Exception:
                values = {}
                has_candidate = False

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

        internal_val = _finite_float(objective.Value()) if has_candidate else None
        raw_best_bound: float | None = None
        if is_mip and status in {
            OptimizationStatus.OPTIMAL,
            OptimizationStatus.FEASIBLE,
            OptimizationStatus.TIME_LIMIT,
        }:
            try:
                raw_best_bound = _finite_float(objective.BestBound())
            except Exception:
                raw_best_bound = None
        elif (
            not is_mip
            and status is OptimizationStatus.OPTIMAL
            and internal_val is not None
        ):
            raw_best_bound = internal_val

        best_bound = _restore_reported_bound(
            raw_best_bound,
            problem=problem,
            weights=weights,
            normalized=normalized,
        )
        absolute_gap: float | None = None
        relative_gap: float | None = None
        if internal_val is not None and raw_best_bound is not None:
            internal_gap = abs(internal_val - raw_best_bound)
            scale = max(1.0, abs(internal_val))
            relative_gap = (
                0.0 if internal_gap <= _ZERO_GAP_TOL * scale else internal_gap / scale
            )
            if objective_value is not None and best_bound is not None:
                absolute_gap = abs(float(objective_value) - float(best_bound))
                if absolute_gap <= _ZERO_GAP_TOL * max(1.0, abs(float(objective_value))):
                    absolute_gap = 0.0

        warnings: list[str] = []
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
                    "OR-Tools MILP terminated within MIP gap tolerance without proving "
                    "zero gap; result is reported as feasible rather than proven optimal."
                )
        else:
            strict_optimal = (
                status is OptimizationStatus.OPTIMAL and independently_feasible
            )

        dual_values: dict[str, float] = {}
        reduced_costs: dict[str, float] = {}
        if (
            not is_mip
            and status is OptimizationStatus.OPTIMAL
            and independently_feasible
            and backend_id in _DUAL_BACKENDS
        ):
            objective_sign = (
                -1.0
                if len(problem.objectives) == 1
                and problem.primary_objective.sense is ObjectiveSense.MAXIMIZE
                else 1.0
            )
            try:
                for cname, ct in constraint_handles:
                    dual = _finite_float(ct.dual_value())
                    if dual is not None:
                        dual_values[cname] = dual * objective_sign
                for vname in problem.variable_names:
                    rc = _finite_float(var_map[vname].reduced_cost())
                    if rc is not None:
                        reduced_costs[vname] = rc * objective_sign
            except Exception:
                dual_values = {}
                reduced_costs = {}

        if soft_names:
            warnings.append(
                "Soft constraints were enforced as hard constraints because no explicit "
                f"penalty variables were formulated: {', '.join(soft_names)}"
            )
        if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.FEASIBLE}:
            warnings.append("The returned point is not proven globally optimal.")
        if has_candidate and not independently_feasible:
            warnings.append(
                "OR-Tools returned finite decision values, but independent feasibility "
                "or integrality checking rejected the candidate."
            )

        node_count: int | None = None
        iteration_count: int | None = None
        try:
            if is_mip:
                node_count = int(solver.nodes())
            else:
                iteration_count = int(solver.iterations())
        except Exception:
            pass

        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version=version,
            raw_status=f"{int(status_code)}: {raw_status_name} ({backend_id})",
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
            },
            proven_optimal=strict_optimal,
            dual_values=dual_values,
            reduced_costs=reduced_costs,
            metadata={
                "backend": backend_id,
                "is_mip": is_mip,
                "nonzero_count": nonzero_count,
                "configured_mip_gap": configured_mip_gap,
                "internal_minimization_value": internal_val,
                "internal_best_bound": raw_best_bound,
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )


def solve_with_ortools(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    """Convenience wrapper around :class:`OrToolsAdapter`."""
    return OrToolsAdapter().solve(
        problem,
        dict(solver_config or {}),
        weights=weights,
        normalized=normalized,
    )


def solve_cpsat_model(
    model: Any | None = None,
    variables: Mapping[str, Any] | Sequence[Any] | None = None,
    *,
    build_model: Callable[[Any], tuple[Any, Mapping[str, Any] | Sequence[Any]]] | None = None,
    time_limit_seconds: float | None = 30.0,
    num_search_workers: int | None = None,
    relative_gap_limit: float | None = None,
    random_seed: int | None = None,
    objective_scale: float = 1.0,
    objective_offset: float = 0.0,
    validator: Callable[[Mapping[str, int]], bool] | None = None,
    log_search_progress: bool = False,
) -> SolveResult:
    """Solve a discrete CP-SAT scheduling/routing/assignment model with honest status.

    Callers may pass either a pre-built ``(model, variables)`` pair or a
    ``build_model(cp_model_module)`` callback so callers do not crash on import
    when ``ortools`` is absent in minimal installations.
    """
    solver_name = "ortools_cpsat"
    try:
        import ortools
        from ortools.sat.python import cp_model
    except ImportError:
        return unavailable_result(
            solver_name,
            "OR-Tools CP-SAT (ortools) is not installed.",
        )

    version = _package_version(ortools)
    if build_model is not None:
        if model is not None:
            raise ValueError("Specify either model or build_model, not both.")
        built_model, built_vars = build_model(cp_model)
        model = built_model
        variables = built_vars
    if model is None:
        raise ValueError("A CpModel instance or build_model callback is required.")

    var_dict: dict[str, Any] = {}
    if isinstance(variables, Mapping):
        var_dict = {str(key): var for key, var in variables.items()}
    elif variables is not None:
        for idx, var in enumerate(variables):
            vname = var.Name() if callable(getattr(var, "Name", None)) else f"v_{idx}"
            var_dict[str(vname)] = var

    validation_msg = ""
    if callable(getattr(model, "Validate", None)):
        validation_msg = str(model.Validate() or "")
    if validation_msg:
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name=solver_name,
            solver_version=version,
            raw_status="MODEL_INVALID",
            warnings=[f"CP-SAT model validation failed: {validation_msg}"],
            metadata={"backend": "CP-SAT", "validation_message": validation_msg},
        )

    solver = cp_model.CpSolver()
    if time_limit_seconds is not None:
        if float(time_limit_seconds) <= 0.0:
            raise ValueError("time_limit_seconds must be positive.")
        solver.parameters.max_time_in_seconds = float(time_limit_seconds)
    if num_search_workers is not None:
        solver.parameters.num_search_workers = int(num_search_workers)
    if relative_gap_limit is not None:
        if float(relative_gap_limit) < 0.0:
            raise ValueError("relative_gap_limit must be non-negative.")
        solver.parameters.relative_gap_limit = float(relative_gap_limit)
    if random_seed is not None:
        solver.parameters.random_seed = int(random_seed)
    solver.parameters.log_search_progress = bool(log_search_progress)

    start = time.perf_counter()
    try:
        status_code = solver.Solve(model)
    except Exception as exc:
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name=solver_name,
            solver_version=version,
            raw_status=type(exc).__name__,
            runtime_seconds=time.perf_counter() - start,
            warnings=[f"OR-Tools CP-SAT solve failed: {exc}"],
            metadata={"backend": "CP-SAT"},
        )
    runtime = time.perf_counter() - start
    wall_time = max(runtime, float(solver.WallTime()))
    raw_name = str(solver.StatusName(status_code))
    has_objective = bool(
        model.HasObjective() if callable(getattr(model, "HasObjective", None)) else False
    )
    hit_time_limit = (
        time_limit_seconds is not None and wall_time >= 0.9 * float(time_limit_seconds)
    )

    warnings: list[str] = []
    values: dict[str, float] = {}
    int_values: dict[str, int] = {}
    objective_value: float | None = None
    best_bound: float | None = None
    absolute_gap: float | None = None
    relative_gap: float | None = None
    independently_valid = False

    has_solution = status_code in {cp_model.OPTIMAL, cp_model.FEASIBLE}
    if has_solution:
        for name, var in var_dict.items():
            ival = int(solver.Value(var))
            int_values[name] = ival
            values[name] = float(ival)
        independently_valid = True
        if validator is not None:
            try:
                independently_valid = bool(validator(int_values))
            except Exception as exc:
                independently_valid = False
                warnings.append(f"Independent CP-SAT validator raised {type(exc).__name__}: {exc}")
            if not independently_valid:
                warnings.append(
                    "CP-SAT returned a candidate assignment, but independent validation rejected it."
                )
        if has_objective:
            raw_obj = _finite_float(solver.ObjectiveValue())
            raw_bnd = _finite_float(solver.BestObjectiveBound())
            if raw_obj is not None:
                objective_value = raw_obj * float(objective_scale) + float(objective_offset)
            if raw_bnd is not None:
                best_bound = raw_bnd * float(objective_scale) + float(objective_offset)
            if objective_value is not None and best_bound is not None:
                absolute_gap = abs(objective_value - best_bound)
                scale = max(1.0, abs(objective_value))
                relative_gap = (
                    0.0 if absolute_gap <= _ZERO_GAP_TOL * scale else absolute_gap / scale
                )
                if relative_gap == 0.0:
                    absolute_gap = 0.0

    proven_optimal = False
    if status_code == cp_model.OPTIMAL:
        if not independently_valid:
            status = OptimizationStatus.FAILED
        elif not has_objective:
            status = OptimizationStatus.FEASIBLE
            warnings.append(
                "CP-SAT solved a pure feasibility/satisfaction model with no objective; "
                "reported as feasible rather than optimal."
            )
        elif relative_gap is not None and relative_gap <= _ZERO_GAP_TOL:
            status = OptimizationStatus.OPTIMAL
            proven_optimal = True
        else:
            status = OptimizationStatus.FEASIBLE
            warnings.append(
                "CP-SAT stopped within relative_gap_limit without proving zero gap; "
                "reported as feasible only."
            )
    elif status_code == cp_model.FEASIBLE:
        if not independently_valid:
            status = OptimizationStatus.FAILED
        else:
            status = (
                OptimizationStatus.TIME_LIMIT
                if hit_time_limit
                else OptimizationStatus.FEASIBLE
            )
            warnings.append("CP-SAT returned an incumbent without proving optimality.")
    elif status_code == cp_model.INFEASIBLE:
        status = OptimizationStatus.INFEASIBLE
    elif status_code == cp_model.MODEL_INVALID:
        status = OptimizationStatus.FAILED
        warnings.append("CP-SAT reported MODEL_INVALID.")
    else:
        status = (
            OptimizationStatus.TIME_LIMIT
            if hit_time_limit
            else OptimizationStatus.UNKNOWN
        )
        if status is OptimizationStatus.TIME_LIMIT:
            warnings.append("CP-SAT reached the time limit without finding a feasible solution.")

    return SolveResult(
        status=status,
        solver_name=solver_name,
        solver_version=version,
        raw_status=f"{int(status_code)}: {raw_name}",
        values=values,
        objective_value=objective_value,
        best_bound=best_bound,
        absolute_gap=absolute_gap,
        relative_gap=relative_gap,
        runtime_seconds=wall_time,
        node_count=int(solver.NumBranches()),
        warnings=warnings,
        has_feasible_solution=bool(has_solution and independently_valid),
        proven_optimal=proven_optimal,
        metadata={
            "backend": "CP-SAT",
            "has_objective": has_objective,
            "problem_kind": "optimization" if has_objective else "satisfaction",
            "num_conflicts": int(solver.NumConflicts()),
            "num_booleans": int(solver.NumBooleans()),
            "wall_time_seconds": wall_time,
            "relative_gap_limit": relative_gap_limit,
            "integer_values": int_values,
        },
    )


__all__ = [
    "OrToolsAdapter",
    "solve_cpsat_model",
    "solve_with_ortools",
    "unavailable_result",
]
