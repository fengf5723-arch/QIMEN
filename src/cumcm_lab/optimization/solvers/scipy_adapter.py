"""Real SciPy HiGHS adapters for continuous LP and mixed-integer LP."""

from __future__ import annotations

import math
import time
from typing import Any, Mapping, Sequence

from ..problem import OptimizationProblem
from ..solver_evidence import extract_scipy_milp_evidence
from ..types import ConstraintSense, OptimizationStatus, SolveResult, VariableType
from ..validation import validate_solution
from .base import SolverAdapter, unavailable_result


def _objective(
    problem: OptimizationProblem,
    weights: Sequence[float] | None,
    normalized: bool,
) -> tuple[list[float], float]:
    coefficients, constant, _ = problem.objective_vector(
        weights=weights,
        normalized=normalized,
    )
    return coefficients, constant


def _reported_objective(
    problem: OptimizationProblem,
    values: dict[str, float],
    weights: Sequence[float] | None,
) -> float:
    return problem.objective_value(values, weights=weights)


def _linprog_status(status: int, message: str) -> OptimizationStatus:
    if status == 0:
        return OptimizationStatus.OPTIMAL
    if status == 1:
        return (
            OptimizationStatus.TIME_LIMIT
            if "time" in message.lower()
            else OptimizationStatus.ITERATION_LIMIT
        )
    if status == 2:
        return OptimizationStatus.INFEASIBLE
    if status == 3:
        return OptimizationStatus.UNBOUNDED
    if status == 4:
        return OptimizationStatus.NUMERICAL_ISSUE
    return OptimizationStatus.UNKNOWN


def _milp_status(status: int, message: str, has_solution: bool) -> OptimizationStatus:
    if status == 0:
        return OptimizationStatus.OPTIMAL
    if status == 1:
        if "time" in message.lower():
            return OptimizationStatus.TIME_LIMIT
        return OptimizationStatus.ITERATION_LIMIT
    if status == 2:
        return OptimizationStatus.INFEASIBLE
    if status == 3:
        return OptimizationStatus.UNBOUNDED
    if status == 4:
        return OptimizationStatus.FEASIBLE if has_solution else OptimizationStatus.FAILED
    return OptimizationStatus.UNKNOWN


class ScipyLinprogAdapter(SolverAdapter):
    """Solve continuous linear programs through scipy.optimize.linprog."""

    name = "scipy_highs"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Translate and solve one continuous linear program."""
        if problem.has_integer_variables:
            return unavailable_result(self.name, "linprog cannot enforce integer variables.")
        try:
            import scipy
            from scipy.optimize import linprog
            from scipy.sparse import csc_matrix
        except ImportError:
            return unavailable_result(self.name, "SciPy is not installed.")

        names = problem.variable_names
        col_index = {name: idx for idx, name in enumerate(names)}
        n_vars = len(names)
        c, internal_constant = _objective(problem, weights, normalized)
        ub_rows: list[int] = []
        ub_cols: list[int] = []
        ub_data: list[float] = []
        b_ub: list[float] = []
        ub_names: list[tuple[str, float]] = []
        eq_rows: list[int] = []
        eq_cols: list[int] = []
        eq_data: list[float] = []
        b_eq: list[float] = []
        eq_names: list[str] = []
        soft_names: list[str] = []
        for constraint in problem.constraints:
            rhs = float(constraint.rhs - constraint.expression.constant)
            if not constraint.hard:
                soft_names.append(constraint.name)
            if constraint.sense is ConstraintSense.LESS_EQUAL:
                row_idx = len(b_ub)
                for var_name, coeff in constraint.expression.coefficients.items():
                    val = float(coeff)
                    if val != 0.0:
                        ub_rows.append(row_idx)
                        ub_cols.append(col_index[var_name])
                        ub_data.append(val)
                b_ub.append(rhs)
                ub_names.append((constraint.name, 1.0))
            elif constraint.sense is ConstraintSense.GREATER_EQUAL:
                row_idx = len(b_ub)
                for var_name, coeff in constraint.expression.coefficients.items():
                    val = -float(coeff)
                    if val != 0.0:
                        ub_rows.append(row_idx)
                        ub_cols.append(col_index[var_name])
                        ub_data.append(val)
                b_ub.append(-rhs)
                ub_names.append((constraint.name, -1.0))
            else:
                row_idx = len(b_eq)
                for var_name, coeff in constraint.expression.coefficients.items():
                    val = float(coeff)
                    if val != 0.0:
                        eq_rows.append(row_idx)
                        eq_cols.append(col_index[var_name])
                        eq_data.append(val)
                b_eq.append(rhs)
                eq_names.append(constraint.name)
        a_ub_mat = (
            csc_matrix((ub_data, (ub_rows, ub_cols)), shape=(len(b_ub), n_vars), dtype=float)
            if b_ub
            else None
        )
        a_eq_mat = (
            csc_matrix((eq_data, (eq_rows, eq_cols)), shape=(len(b_eq), n_vars), dtype=float)
            if b_eq
            else None
        )
        bounds = [
            (variable.effective_lower_bound, variable.effective_upper_bound)
            for variable in problem.variables
        ]
        options: dict[str, Any] = {}
        if solver_config.get("time_limit_seconds") is not None:
            options["time_limit"] = float(solver_config["time_limit_seconds"])
        if solver_config.get("max_iterations") is not None:
            options["maxiter"] = int(solver_config["max_iterations"])
        if solver_config.get("presolve") is not None:
            options["presolve"] = bool(solver_config["presolve"])
        start = time.perf_counter()
        try:
            raw = linprog(
                c,
                A_ub=a_ub_mat,
                b_ub=b_ub or None,
                A_eq=a_eq_mat,
                b_eq=b_eq or None,
                bounds=bounds,
                method="highs",
                options=options,
            )
        except Exception as exc:
            return SolveResult(
                status=OptimizationStatus.FAILED,
                solver_name=self.name,
                solver_version=scipy.__version__,
                raw_status=type(exc).__name__,
                runtime_seconds=time.perf_counter() - start,
                warnings=[f"SciPy linprog failed: {exc}"],
            )
        runtime = time.perf_counter() - start
        has_candidate = raw.x is not None and all(
            math.isfinite(float(item)) for item in raw.x
        )
        values = (
            {name: float(value) for name, value in zip(names, raw.x, strict=True)}
            if has_candidate
            else {}
        )
        status = _linprog_status(int(raw.status), str(raw.message))
        objective_value = (
            _reported_objective(problem, values, weights) if has_candidate else None
        )
        independently_feasible = (
            validate_solution(
                problem,
                values,
                feasibility_tolerance=1e-6,
                integrality_tolerance=1e-6,
                weights=weights,
            ).feasible
            if has_candidate
            else False
        )
        dual_values: dict[str, float] = {}
        reduced_costs: dict[str, float] = {}
        objective_sign = (
            -1.0
            if len(problem.objectives) == 1
            and problem.primary_objective.sense.value == "maximize"
            else 1.0
        )
        try:
            for (name, sign), marginal in zip(
                ub_names,
                raw.ineqlin.marginals,
                strict=True,
            ):
                dual_values[name] = float(marginal) * sign * objective_sign
            for name, marginal in zip(eq_names, raw.eqlin.marginals, strict=True):
                dual_values[name] = float(marginal) * objective_sign
            for index, name in enumerate(names):
                reduced_costs[name] = float(
                    raw.lower.marginals[index] + raw.upper.marginals[index]
                ) * objective_sign
        except (AttributeError, TypeError, ValueError):
            dual_values = {}
            reduced_costs = {}
        warnings: list[str] = []
        if soft_names:
            warnings.append(
                "Soft constraints were enforced as hard constraints because no explicit "
                f"penalty variables were formulated: {', '.join(soft_names)}"
            )
        if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.ITERATION_LIMIT}:
            warnings.append("The returned point is not reported as proven optimal.")
        if has_candidate and not independently_feasible:
            warnings.append(
                "SciPy returned finite decision values, but independent feasibility "
                "checking rejected the candidate."
            )
        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version=scipy.__version__,
            raw_status=f"{raw.status}: {raw.message}",
            values=values,
            objective_value=objective_value,
            runtime_seconds=runtime,
            iteration_count=(
                int(raw.nit) if getattr(raw, "nit", None) is not None else None
            ),
            warnings=warnings,
            has_feasible_solution=independently_feasible
            and status
            in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
                OptimizationStatus.TIME_LIMIT,
                OptimizationStatus.ITERATION_LIMIT,
            },
            proven_optimal=(
                status is OptimizationStatus.OPTIMAL and independently_feasible
            ),
            dual_values=dual_values,
            reduced_costs=reduced_costs,
            metadata={
                "method": "highs",
                "matrix_format": "csc_sparse",
                "nonzero_count": len(ub_data) + len(eq_data),
                "internal_minimization_value": (
                    None
                    if getattr(raw, "fun", None) is None
                    else float(raw.fun) + internal_constant
                ),
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )


class ScipyMilpAdapter(SolverAdapter):
    """Solve linear mixed-integer programs through scipy.optimize.milp."""

    name = "scipy_milp"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Translate and solve one linear mixed-integer program."""
        try:
            import numpy as np
            import scipy
            from scipy.optimize import Bounds, LinearConstraint as ScipyConstraint, milp
            from scipy.sparse import csc_matrix
        except ImportError:
            return unavailable_result(self.name, "SciPy milp is not installed.")

        names = problem.variable_names
        col_index = {name: idx for idx, name in enumerate(names)}
        n_vars = len(names)
        c, internal_constant = _objective(problem, weights, normalized)
        row_indices: list[int] = []
        col_indices: list[int] = []
        data_values: list[float] = []
        lower: list[float] = []
        upper: list[float] = []
        soft_names: list[str] = []
        for row_idx, constraint in enumerate(problem.constraints):
            for var_name, coeff in constraint.expression.coefficients.items():
                val = float(coeff)
                if val != 0.0:
                    row_indices.append(row_idx)
                    col_indices.append(col_index[var_name])
                    data_values.append(val)
            rhs = float(constraint.rhs - constraint.expression.constant)
            if not constraint.hard:
                soft_names.append(constraint.name)
            if constraint.sense is ConstraintSense.LESS_EQUAL:
                lower.append(-math.inf)
                upper.append(rhs)
            elif constraint.sense is ConstraintSense.GREATER_EQUAL:
                lower.append(rhs)
                upper.append(math.inf)
            else:
                lower.append(rhs)
                upper.append(rhs)
        integrality = [
            0 if variable.variable_type is VariableType.CONTINUOUS else 1
            for variable in problem.variables
        ]
        n_constraints = len(problem.constraints)
        sparse_matrix = (
            csc_matrix(
                (data_values, (row_indices, col_indices)),
                shape=(n_constraints, n_vars),
                dtype=float,
            )
            if n_constraints
            else None
        )
        constraints = (
            ScipyConstraint(sparse_matrix, lower, upper)
            if sparse_matrix is not None
            else None
        )
        bounds = Bounds(
            [variable.effective_lower_bound for variable in problem.variables],
            [variable.effective_upper_bound for variable in problem.variables],
        )
        options: dict[str, Any] = {}
        if solver_config.get("time_limit_seconds") is not None:
            options["time_limit"] = float(solver_config["time_limit_seconds"])
        if solver_config.get("mip_gap") is not None:
            options["mip_rel_gap"] = float(solver_config["mip_gap"])
        if solver_config.get("node_limit") is not None:
            options["node_limit"] = int(solver_config["node_limit"])
        if solver_config.get("presolve") is not None:
            options["presolve"] = bool(solver_config["presolve"])
        start = time.perf_counter()
        try:
            raw = milp(
                c=np.asarray(c, dtype=float),
                integrality=np.asarray(integrality, dtype=int),
                bounds=bounds,
                constraints=constraints,
                options=options,
            )
        except Exception as exc:
            return SolveResult(
                status=OptimizationStatus.FAILED,
                solver_name=self.name,
                solver_version=scipy.__version__,
                raw_status=type(exc).__name__,
                runtime_seconds=time.perf_counter() - start,
                warnings=[f"SciPy milp failed: {exc}"],
            )
        runtime = time.perf_counter() - start
        has_candidate = raw.x is not None and all(
            math.isfinite(float(item)) for item in raw.x
        )
        status = _milp_status(int(raw.status), str(raw.message), has_candidate)
        values = (
            {name: float(value) for name, value in zip(names, raw.x, strict=True)}
            if has_candidate
            else {}
        )
        objective_value = (
            _reported_objective(problem, values, weights) if has_candidate else None
        )
        independently_feasible = (
            validate_solution(
                problem,
                values,
                feasibility_tolerance=1e-6,
                integrality_tolerance=1e-5,
                weights=weights,
            ).feasible
            if has_candidate
            else False
        )
        bound_evidence = extract_scipy_milp_evidence(
            raw,
            objective_sense=problem.primary_objective.sense,
            internal_constant=internal_constant,
            single_objective=len(problem.objectives) == 1,
            normalized=normalized,
        )
        # HiGHS success can mean optimal only within the configured MIP gap.
        # Keep its bound/gap evidence and avoid claiming exact optimality.
        strict_optimal = (status is OptimizationStatus.OPTIMAL
                          and independently_feasible
                          and bound_evidence.relative_gap == 0.0)
        tolerance_success = status is OptimizationStatus.OPTIMAL and not strict_optimal
        if tolerance_success:
            status = OptimizationStatus.FEASIBLE if independently_feasible else OptimizationStatus.FAILED
        best_bound = bound_evidence.best_bound
        absolute_gap = (
            None
            if objective_value is None or best_bound is None
            else abs(float(objective_value) - float(best_bound))
        )
        warnings: list[str] = []
        if tolerance_success:
            warnings.append("MILP solver success did not establish zero gap; the point is reported as feasible only.")
        if soft_names:
            warnings.append(
                "Soft constraints were enforced as hard constraints because no explicit "
                f"penalty variables were formulated: {', '.join(soft_names)}"
            )
        if status in {OptimizationStatus.TIME_LIMIT, OptimizationStatus.ITERATION_LIMIT}:
            warnings.append(
                "A time/iteration-limited result is not described as globally optimal."
            )
        if has_candidate and not independently_feasible:
            warnings.append(
                "SciPy returned finite decision values, but independent feasibility "
                "or integrality checking rejected the candidate."
            )
        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version=scipy.__version__,
            raw_status=f"{raw.status}: {raw.message}",
            values=values,
            objective_value=objective_value,
            best_bound=best_bound,
            absolute_gap=absolute_gap,
            relative_gap=bound_evidence.relative_gap,
            runtime_seconds=runtime,
            node_count=(
                int(raw.mip_node_count)
                if getattr(raw, "mip_node_count", None) is not None
                else None
            ),
            warnings=warnings,
            has_feasible_solution=independently_feasible,
            proven_optimal=strict_optimal,
            metadata={
                "method": "scipy.optimize.milp",
                "matrix_format": "csc_sparse",
                "nonzero_count": len(data_values),
                "internal_minimization_value": (
                    None
                    if getattr(raw, "fun", None) is None
                    else float(raw.fun) + internal_constant
                ),
                "internal_best_bound": (
                    None
                    if bound_evidence.raw_dual_bound is None
                    else bound_evidence.raw_dual_bound + internal_constant
                ),
                "best_bound_source": bound_evidence.bound_source,
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )


class ScipyAdapter(SolverAdapter):
    """Dispatch to linprog or milp according to the variable domains."""

    name = "scipy"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Dispatch the problem to the matching tested SciPy routine."""
        adapter: SolverAdapter = (
            ScipyMilpAdapter() if problem.has_integer_variables else ScipyLinprogAdapter()
        )
        return adapter.solve(
            problem,
            solver_config,
            weights=weights,
            normalized=normalized,
        )


def solve_with_scipy(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    """Convenience wrapper around the domain-aware SciPy adapter."""
    return ScipyAdapter().solve(
        problem,
        dict(solver_config or {}),
        weights=weights,
        normalized=normalized,
    )
