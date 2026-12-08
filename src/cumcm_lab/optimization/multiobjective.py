"""Normalized weighted sums, epsilon constraints, and Pareto filtering."""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from typing import Any, Mapping, Sequence

from .constraints import LinearConstraint
from .problem import OptimizationProblem
from .types import ConstraintSense, ObjectiveSense


def normalize_weights(
    weights: Sequence[float] | Mapping[str, float],
) -> list[float] | dict[str, float]:
    """Normalize finite non-negative weights and reject a zero total."""
    if isinstance(weights, Mapping):
        keys = list(weights)
        values = [float(weights[key]) for key in keys]
        normalized = _normalize_weight_values(values)
        return dict(zip(keys, normalized, strict=True))
    return _normalize_weight_values([float(value) for value in weights])


def _normalize_weight_values(values: list[float]) -> list[float]:
    if not values:
        raise ValueError("At least one objective weight is required.")
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("Objective weights must be finite and non-negative.")
    total = sum(values)
    if total <= 0:
        raise ValueError("Objective weights must have a positive sum.")
    return [value / total for value in values]


def normalized_objective_values(
    problem: OptimizationProblem,
    values: Mapping[str, float],
) -> dict[str, float]:
    """Evaluate each objective on a common zero-to-one loss scale."""
    result: dict[str, float] = {}
    for objective in problem.objectives:
        low = objective.normalization_min
        high = objective.normalization_max
        if low is None or high is None or high <= low:
            raise ValueError(
                f"Objective {objective.name} requires valid normalization_min/max."
            )
        raw = objective.value(values)
        scaled = (raw - low) / (high - low)
        result[objective.name] = (
            scaled if objective.sense is ObjectiveSense.MINIMIZE else 1.0 - scaled
        )
    return result


def weighted_loss(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    weights: Sequence[float],
) -> float:
    """Calculate a normalized direction-aware weighted loss."""
    normalized = normalize_weights(weights)
    assert isinstance(normalized, list)
    losses = normalized_objective_values(problem, values)
    return float(
        sum(
            weight * losses[objective.name]
            for weight, objective in zip(normalized, problem.objectives, strict=True)
        )
    )


def weighted_sum_solve(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any],
    weight_sets: Sequence[Sequence[float]],
) -> list[dict[str, Any]]:
    """Solve multiple normalized weighted sums and return JSON-safe rows."""
    from .solvers import solve

    rows: list[dict[str, Any]] = []
    for run_index, raw_weights in enumerate(weight_sets):
        weights = normalize_weights(raw_weights)
        assert isinstance(weights, list)
        if len(weights) != len(problem.objectives):
            raise ValueError("Weight vector length must match objective count.")
        result, selection = solve(
            problem,
            solver_config,
            weights=weights,
            normalized=True,
        )
        objective_values = (
            {
                objective.name: objective.value(result.values)
                for objective in problem.objectives
            }
            if result.has_feasible_solution
            else {}
        )
        rows.append(
            {
                "run_index": run_index,
                "method": "normalized_weighted_sum",
                "weights": {
                    objective.name: weight
                    for objective, weight in zip(problem.objectives, weights, strict=True)
                },
                "status": result.status.value,
                "solver": result.solver_name,
                "has_feasible_solution": result.has_feasible_solution,
                "proven_optimal": result.proven_optimal,
                "weighted_loss": (
                    weighted_loss(problem, result.values, weights)
                    if result.has_feasible_solution
                    else None
                ),
                "objective_values": objective_values,
                "values": dict(result.values),
                "selection": {
                    "requested": selection["requested"],
                    "selected": selection["selected"],
                    "fallback_used": selection["fallback_used"],
                },
                "warnings": list(result.warnings),
            }
        )
    marked = mark_non_dominated(
        rows,
        objective_names=[objective.name for objective in problem.objectives],
        senses=[objective.sense for objective in problem.objectives],
    )
    return marked


def epsilon_constraint_problem(
    problem: OptimizationProblem,
    *,
    primary_objective: int | str,
    epsilons: Mapping[str, float],
) -> OptimizationProblem:
    """Create a single-objective epsilon-constraint formulation."""
    if isinstance(primary_objective, int):
        if not 0 <= primary_objective < len(problem.objectives):
            raise IndexError("Primary objective index is outside the objective list.")
        primary = problem.objectives[primary_objective]
    else:
        matches = [
            objective for objective in problem.objectives if objective.name == primary_objective
        ]
        if len(matches) != 1:
            raise KeyError(f"Unknown primary objective: {primary_objective}")
        primary = matches[0]
    cloned = copy.deepcopy(problem)
    cloned.objectives = [replace(primary, weight=1.0)]
    constraints = list(cloned.constraints)
    for objective in problem.objectives:
        if objective.name == primary.name:
            continue
        if objective.name not in epsilons:
            raise KeyError(f"Missing epsilon value for objective {objective.name}")
        constraints.append(
            LinearConstraint(
                name=f"epsilon_{objective.name}",
                expression=objective.expression,
                sense=(
                    ConstraintSense.LESS_EQUAL
                    if objective.sense is ObjectiveSense.MINIMIZE
                    else ConstraintSense.GREATER_EQUAL
                ),
                rhs=float(epsilons[objective.name]),
                unit=objective.unit,
                meaning=f"Epsilon bound for objective {objective.name}.",
                source="epsilon-constraint multiobjective analysis",
            )
        )
    cloned.constraints = constraints
    cloned.metadata = {
        **cloned.metadata,
        "multiobjective_method": "epsilon_constraint",
        "primary_objective": primary.name,
        "epsilons": {key: float(value) for key, value in epsilons.items()},
    }
    return cloned


def non_dominated_indices(
    points: Sequence[Sequence[float]],
    senses: Sequence[ObjectiveSense | str] | None = None,
    *,
    tolerance: float = 1e-9,
) -> list[int]:
    """Return indices not dominated under objective-specific directions."""
    if not points:
        return []
    width = len(points[0])
    if any(len(point) != width for point in points):
        raise ValueError("Pareto points must have equal dimensions.")
    directions = list(senses or [ObjectiveSense.MINIMIZE] * width)
    if len(directions) != width:
        raise ValueError("Pareto sense count must match point dimension.")
    signed: list[list[float]] = []
    for point in points:
        row: list[float] = []
        for value, sense in zip(point, directions, strict=True):
            direction = sense.value if isinstance(sense, ObjectiveSense) else str(sense)
            row.append(float(value) if direction == "minimize" else -float(value))
        signed.append(row)
    keep: list[int] = []
    for index, point in enumerate(signed):
        dominated = False
        for other_index, other in enumerate(signed):
            if index == other_index:
                continue
            weakly_better = all(
                candidate <= current + tolerance
                for candidate, current in zip(other, point, strict=True)
            )
            strictly_better = any(
                candidate < current - tolerance
                for candidate, current in zip(other, point, strict=True)
            )
            if weakly_better and strictly_better:
                dominated = True
                break
        if not dominated:
            keep.append(index)
    return keep


def mark_non_dominated(
    rows: Sequence[Mapping[str, Any]],
    *,
    objective_names: Sequence[str],
    senses: Sequence[ObjectiveSense | str],
) -> list[dict[str, Any]]:
    """Copy rows and add a non-dominated marker to feasible candidates."""
    feasible_indices: list[int] = []
    points: list[list[float]] = []
    for index, row in enumerate(rows):
        objective_values = row.get("objective_values", {})
        if (
            row.get("has_feasible_solution", True)
            and isinstance(objective_values, Mapping)
            and all(name in objective_values for name in objective_names)
        ):
            feasible_indices.append(index)
            points.append([float(objective_values[name]) for name in objective_names])
    local_keep = set(non_dominated_indices(points, senses))
    result: list[dict[str, Any]] = []
    local_by_global = {global_index: local for local, global_index in enumerate(feasible_indices)}
    for index, row in enumerate(rows):
        copied = dict(row)
        copied["non_dominated"] = (
            index in local_by_global and local_by_global[index] in local_keep
        )
        result.append(copied)
    return result


identify_non_dominated = non_dominated_indices
solve_weighted_sum = weighted_sum_solve
pareto_front_indices = non_dominated_indices
