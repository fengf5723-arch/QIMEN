"""Set-cover formulation, greedy baseline, and coverage checks."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..variables import DecisionVariable


def build_set_cover_problem(
    coverage: Sequence[Sequence[int | bool | float]],
    costs: Sequence[float],
    *,
    requirements: Sequence[int] | None = None,
    facility_names: Sequence[str] | None = None,
    object_names: Sequence[str] | None = None,
    name: str = "set_cover_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a binary minimum-cost set-covering formulation."""
    matrix = [[float(value) for value in row] for row in coverage]
    facility_costs = [float(value) for value in costs]
    if not matrix or not matrix[0] or len(matrix) != len(facility_costs):
        raise ValueError("Coverage rows must correspond to facility costs.")
    object_count = len(matrix[0])
    if any(len(row) != object_count for row in matrix):
        raise ValueError("Coverage matrix must be rectangular.")
    if any(value < 0 or not math.isfinite(value) for row in matrix for value in row):
        raise ValueError("Coverage coefficients must be finite and non-negative.")
    if any(not math.isfinite(value) for value in facility_costs):
        raise ValueError("Facility costs must be finite.")
    required = [int(value) for value in (requirements or [1] * object_count)]
    if len(required) != object_count or any(value < 0 for value in required):
        raise ValueError("Coverage requirements must match objects and be non-negative.")
    facilities = (
        [str(value) for value in facility_names]
        if facility_names is not None
        else [f"facility{index}" for index in range(len(matrix))]
    )
    objects = (
        [str(value) for value in object_names]
        if object_names is not None
        else [f"object{index}" for index in range(object_count)]
    )
    if len(facilities) != len(matrix) or len(objects) != object_count:
        raise ValueError("Set-cover labels must match the matrix dimensions.")
    variables = [
        DecisionVariable(
            name=f"x_f{index}",
            variable_type=VariableType.BINARY,
            index=facility,
            symbol="x",
            unit="selection",
            meaning=f"1 when {facility} is opened/selected.",
            source="set-cover candidates",
        )
        for index, facility in enumerate(facilities)
    ]
    constraints = [
        LinearConstraint(
            name=f"cover_object_o{object_index}",
            expression=LinearExpression(
                {
                    f"x_f{facility_index}": matrix[facility_index][object_index]
                    for facility_index in range(len(facilities))
                    if matrix[facility_index][object_index] != 0
                }
            ),
            sense=ConstraintSense.GREATER_EQUAL,
            rhs=float(required[object_index]),
            unit="coverage",
            meaning=f"Coverage requirement for {objects[object_index]}.",
            source="coverage matrix",
        )
        for object_index in range(object_count)
    ]
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="set_covering",
        variables=variables,
        objectives=[
            LinearObjective(
                name="total_facility_cost",
                expression=LinearExpression(
                    {
                        f"x_f{index}": cost
                        for index, cost in enumerate(facility_costs)
                    }
                ),
                sense=ObjectiveSense.MINIMIZE,
                unit="configured cost unit",
                source="facility costs",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "set_covering",
            "coverage": matrix,
            "costs": facility_costs,
            "requirements": required,
            "facility_names": facilities,
            "object_names": objects,
        },
    )


def greedy_set_cover(
    coverage: Sequence[Sequence[int | bool | float]],
    costs: Sequence[float],
    *,
    requirements: Sequence[int] | None = None,
) -> tuple[dict[str, float], dict[str, object]]:
    """Greedily minimize cost per unit of currently unmet coverage."""
    matrix = [[float(value) for value in row] for row in coverage]
    facility_costs = [float(value) for value in costs]
    if not matrix or len(matrix) != len(facility_costs):
        raise ValueError("Coverage rows must correspond to facility costs.")
    object_count = len(matrix[0])
    required = [float(value) for value in (requirements or [1] * object_count)]
    remaining = list(required)
    selected: list[int] = []
    candidates = set(range(len(matrix)))
    while any(value > 1e-12 for value in remaining):
        scored: list[tuple[float, float, int]] = []
        for facility in candidates:
            gain = sum(
                min(max(remaining[obj], 0.0), matrix[facility][obj])
                for obj in range(object_count)
            )
            if gain > 0:
                scored.append((facility_costs[facility] / gain, facility_costs[facility], facility))
        if not scored:
            break
        _, _, chosen = min(scored)
        selected.append(chosen)
        candidates.remove(chosen)
        remaining = [
            max(0.0, remaining[obj] - matrix[chosen][obj])
            for obj in range(object_count)
        ]
    values = {
        f"x_f{index}": float(index in selected)
        for index in range(len(matrix))
    }
    return values, {
        "method": "cost_per_unmet_coverage_greedy",
        "rule": "minimum facility cost divided by newly satisfied coverage units",
        "selected_indices": selected,
        "remaining_requirements": remaining,
        "feasible": all(value <= 1e-12 for value in remaining),
    }


def validate_set_cover(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Check each coverage requirement and recalculate cost."""
    from ..validation import validate_solution

    matrix = problem.metadata.get("coverage", [])
    requirements = problem.metadata.get("requirements", [])
    totals = [
        sum(
            float(values.get(f"x_f{facility}", 0.0)) * float(matrix[facility][obj])
            for facility in range(len(matrix))
        )
        for obj in range(len(requirements))
    ]
    residuals = [
        total - float(required)
        for total, required in zip(totals, requirements)
    ]
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    return {
        "feasible": generic.feasible and all(value >= -tolerance for value in residuals),
        "coverage_totals": totals,
        "coverage_slacks": residuals,
        "hard_constraint_violations": generic.hard_constraint_violations,
        "objective_recalculated": problem.primary_objective.value(values),
    }


build_covering_problem = build_set_cover_problem
greedy_cover = greedy_set_cover
