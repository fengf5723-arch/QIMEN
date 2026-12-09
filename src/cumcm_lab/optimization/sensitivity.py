"""Re-solve based RHS and objective-coefficient sensitivity analysis."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import math
from typing import Any, Mapping, Sequence

from .problem import OptimizationProblem


def _default_values(value: float) -> list[float]:
    if value == 0:
        return [-1.0, 0.0, 1.0]
    return [0.9 * value, value, 1.1 * value]


def _objective_change(base: float | None, current: float | None) -> float | None:
    if base is None or current is None:
        return None
    if abs(base) <= 1e-12:
        return None
    return (current - base) / abs(base)


def _solve_row(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any],
) -> tuple[dict[str, Any], float | None]:
    from .solvers import solve

    result, selection = solve(problem, solver_config)
    row = {
        "status": result.status.value,
        "solver": result.solver_name,
        "has_feasible_solution": bool(result.has_feasible_solution),
        "proven_optimal": bool(result.proven_optimal),
        "objective_value": (
            None if result.objective_value is None else float(result.objective_value)
        ),
        "best_bound": None if result.best_bound is None else float(result.best_bound),
        "relative_gap": None if result.relative_gap is None else float(result.relative_gap),
        "runtime_seconds": float(result.runtime_seconds),
        "selection_requested": str(selection["requested"]),
        "selection_selected": str(selection["selected"]),
        "fallback_used": bool(selection["fallback_used"]),
        "warnings": [str(item) for item in result.warnings],
        "values": {key: float(value) for key, value in result.values.items()},
    }
    return row, result.objective_value


def rhs_sensitivity(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any],
    constraint_name: str,
    values: Sequence[float],
    *,
    base_objective: float | None = None,
    max_workers: int = 1,
) -> list[dict[str, Any]]:
    """Re-solve explicit values of one constraint right-hand side."""
    original = next(
        (
            constraint.rhs
            for constraint in problem.constraints
            if constraint.name == constraint_name
        ),
        None,
    )
    if original is None:
        raise KeyError(f"Unknown constraint for RHS sensitivity: {constraint_name}")
    parameters: list[float] = []
    for value in values:
        parameter = float(value)
        if not math.isfinite(parameter):
            raise ValueError("Sensitivity values must be finite.")
        parameters.append(parameter)

    def _eval(parameter: float) -> dict[str, Any]:
        changed = problem.with_constraint_rhs(constraint_name, parameter)
        solve_row, objective = _solve_row(changed, solver_config)
        return {
            "analysis_type": "constraint_rhs",
            "subject": constraint_name,
            "baseline_parameter_value": float(original),
            "parameter_value": parameter,
            "absolute_change": parameter - float(original),
            "relative_parameter_change": (
                None
                if abs(float(original)) <= 1e-12
                else (parameter - float(original)) / abs(float(original))
            ),
            "objective_change_rate": _objective_change(base_objective, objective),
            **solve_row,
        }

    if max_workers > 1 and len(parameters) > 1:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(parameters))) as pool:
            return list(pool.map(_eval, parameters))
    return [_eval(parameter) for parameter in parameters]


def objective_coefficient_sensitivity(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any],
    objective_name: str,
    variable_name: str,
    values: Sequence[float],
    *,
    base_objective: float | None = None,
    max_workers: int = 1,
) -> list[dict[str, Any]]:
    """Re-solve explicit coefficients for one objective-variable pair."""
    objective = next(
        (item for item in problem.objectives if item.name == objective_name),
        None,
    )
    if objective is None:
        raise KeyError(f"Unknown objective: {objective_name}")
    original = float(objective.expression.coefficients.get(variable_name, 0.0))
    parameters: list[float] = []
    for value in values:
        parameter = float(value)
        if not math.isfinite(parameter):
            raise ValueError("Sensitivity values must be finite.")
        parameters.append(parameter)

    def _eval(parameter: float) -> dict[str, Any]:
        changed = problem.with_objective_coefficient(
            objective_name,
            variable_name,
            parameter,
        )
        solve_row, solved_objective = _solve_row(changed, solver_config)
        return {
            "analysis_type": "objective_coefficient",
            "subject": f"{objective_name}::{variable_name}",
            "objective_name": objective_name,
            "variable_name": variable_name,
            "baseline_parameter_value": original,
            "parameter_value": parameter,
            "absolute_change": parameter - original,
            "relative_parameter_change": (
                None
                if abs(original) <= 1e-12
                else (parameter - original) / abs(original)
            ),
            "objective_change_rate": _objective_change(
                base_objective,
                solved_objective,
            ),
            **solve_row,
        }

    if max_workers > 1 and len(parameters) > 1:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(parameters))) as pool:
            return list(pool.map(_eval, parameters))
    return [_eval(parameter) for parameter in parameters]


def _rhs_requests(
    problem: OptimizationProblem,
    supplied: Mapping[str, Sequence[float]] | None,
) -> dict[str, list[float]]:
    if supplied is not None:
        return {str(name): [float(value) for value in values] for name, values in supplied.items()}
    return {
        constraint.name: _default_values(float(constraint.rhs))
        for constraint in problem.constraints
    }


def _objective_requests(
    problem: OptimizationProblem,
    supplied: Mapping[str, Sequence[float]] | None,
) -> list[tuple[str, str, list[float]]]:
    if supplied is None:
        return [
            (
                objective.name,
                variable,
                _default_values(float(coefficient)),
            )
            for objective in problem.objectives
            for variable, coefficient in objective.expression.coefficients.items()
        ]
    requests: list[tuple[str, str, list[float]]] = []
    for key, values in supplied.items():
        if "::" not in key:
            raise ValueError(
                "Objective sensitivity keys must use 'objective_name::variable_name'."
            )
        objective, variable = key.split("::", 1)
        requests.append((objective, variable, [float(value) for value in values]))
    return requests


def run_sensitivity(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any],
    *,
    rhs_perturbations: Mapping[str, Sequence[float]] | None = None,
    objective_perturbations: Mapping[str, Sequence[float]] | None = None,
    max_workers: int = 1,
) -> list[dict[str, Any]]:
    """Run deterministic one-at-a-time perturbations and return JSON-safe rows."""
    _, base_objective = _solve_row(problem, solver_config)
    rows: list[dict[str, Any]] = []
    for constraint_name, values in _rhs_requests(problem, rhs_perturbations).items():
        rows.extend(
            rhs_sensitivity(
                problem,
                solver_config,
                constraint_name,
                values,
                base_objective=base_objective,
                max_workers=max_workers,
            )
        )
    for objective_name, variable_name, values in _objective_requests(
        problem,
        objective_perturbations,
    ):
        rows.extend(
            objective_coefficient_sensitivity(
                problem,
                solver_config,
                objective_name,
                variable_name,
                values,
                base_objective=base_objective,
                max_workers=max_workers,
            )
        )
    return rows


analyze_sensitivity = run_sensitivity
analyze_rhs = rhs_sensitivity
analyze_objective_coefficients = objective_coefficient_sensitivity
