"""Zero-one knapsack formulation and value-density baseline."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..variables import DecisionVariable


def build_knapsack_problem(
    values: Sequence[float],
    weights: Sequence[float],
    capacity: float,
    *,
    item_names: Sequence[str] | None = None,
    mutually_exclusive: Sequence[tuple[int, int]] = (),
    dependencies: Sequence[tuple[int, int]] = (),
    name: str = "knapsack_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a binary knapsack model with optional exclusion and dependency rules."""
    item_values = [float(value) for value in values]
    item_weights = [float(value) for value in weights]
    if not item_values or len(item_values) != len(item_weights):
        raise ValueError("Knapsack values and weights must be non-empty and equal in length.")
    if not math.isfinite(float(capacity)) or capacity < 0:
        raise ValueError("Knapsack capacity must be finite and non-negative.")
    if any(not math.isfinite(value) for value in item_values):
        raise ValueError("Knapsack values must be finite.")
    if any(not math.isfinite(weight) or weight < 0 for weight in item_weights):
        raise ValueError("Knapsack weights must be finite and non-negative.")
    names = (
        [str(value) for value in item_names]
        if item_names is not None
        else [f"item{index}" for index in range(len(item_values))]
    )
    if len(names) != len(item_values) or len(set(names)) != len(names):
        raise ValueError("Knapsack item names must be unique and match item count.")
    variables = [
        DecisionVariable(
            name=f"x_i{index}",
            variable_type=VariableType.BINARY,
            lower_bound=0.0,
            upper_bound=1.0,
            index=names[index],
            symbol="x",
            unit="selection",
            meaning=f"1 when {names[index]} is selected.",
            source="knapsack item list",
        )
        for index in range(len(names))
    ]
    constraints = [
        LinearConstraint(
            name="capacity",
            expression=LinearExpression(
                {f"x_i{index}": weight for index, weight in enumerate(item_weights)}
            ),
            sense=ConstraintSense.LESS_EQUAL,
            rhs=float(capacity),
            unit="configured resource unit",
            meaning="Total selected weight cannot exceed capacity.",
            source="knapsack capacity",
        )
    ]
    for pair_index, (left, right) in enumerate(mutually_exclusive):
        constraints.append(
            LinearConstraint(
                name=f"mutual_exclusion_{pair_index}",
                expression=LinearExpression({f"x_i{left}": 1.0, f"x_i{right}": 1.0}),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=1.0,
                unit="selection",
                meaning=f"Items {left} and {right} cannot both be selected.",
                source="knapsack relationship",
            )
        )
    for relation_index, (dependent, prerequisite) in enumerate(dependencies):
        constraints.append(
            LinearConstraint(
                name=f"dependency_{relation_index}",
                expression=LinearExpression(
                    {f"x_i{dependent}": 1.0, f"x_i{prerequisite}": -1.0}
                ),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=0.0,
                unit="selection",
                meaning=f"Selecting item {dependent} requires item {prerequisite}.",
                source="knapsack relationship",
            )
        )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="knapsack",
        variables=variables,
        objectives=[
            LinearObjective(
                name="total_value",
                expression=LinearExpression(
                    {
                        f"x_i{index}": value
                        for index, value in enumerate(item_values)
                    }
                ),
                sense=ObjectiveSense.MAXIMIZE,
                unit="configured value unit",
                source="knapsack item values",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "knapsack",
            "item_names": names,
            "values": item_values,
            "weights": item_weights,
            "capacity": float(capacity),
            "mutually_exclusive": [list(pair) for pair in mutually_exclusive],
            "dependencies": [list(pair) for pair in dependencies],
        },
    )


def greedy_knapsack(
    values: Sequence[float],
    weights: Sequence[float],
    capacity: float,
    *,
    mutually_exclusive: Sequence[tuple[int, int]] = (),
    dependencies: Sequence[tuple[int, int]] = (),
) -> tuple[dict[str, float], dict[str, object]]:
    """Select items by descending value density using deterministic tie breaks."""
    item_values = [float(value) for value in values]
    item_weights = [float(value) for value in weights]
    if len(item_values) != len(item_weights):
        raise ValueError("Knapsack values and weights must have equal length.")
    exclusions = {frozenset(pair) for pair in mutually_exclusive}
    prerequisite = {int(item): int(required) for item, required in dependencies}
    order = sorted(
        range(len(item_values)),
        key=lambda index: (
            -(
                math.inf
                if item_weights[index] == 0 and item_values[index] > 0
                else item_values[index] / item_weights[index]
                if item_weights[index] > 0
                else -math.inf
            ),
            -item_values[index],
            index,
        ),
    )
    selected: set[int] = set()
    remaining = float(capacity)
    for index in order:
        closure: list[int] = []
        cursor = index
        seen: set[int] = set()
        while cursor not in selected:
            if cursor in seen:
                closure = []
                break
            seen.add(cursor)
            closure.append(cursor)
            if cursor not in prerequisite:
                break
            cursor = prerequisite[cursor]
        if not closure:
            continue
        additions = set(closure) - selected
        if any(
            pair <= additions | selected and len(pair & additions) > 0
            for pair in exclusions
        ):
            continue
        weight = sum(item_weights[item] for item in additions)
        if weight <= remaining + 1e-12:
            selected.update(additions)
            remaining -= weight
    result = {
        f"x_i{index}": float(index in selected)
        for index in range(len(item_values))
    }
    return result, {
        "method": "value_density_greedy",
        "rule": "descending value/weight ratio with value and index tie breaks",
        "selected_indices": sorted(selected),
        "remaining_capacity": remaining,
        "feasible": True,
    }


def validate_knapsack(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Recalculate capacity use, binary selection, relations, and value."""
    metadata = problem.metadata
    item_weights = [float(value) for value in metadata.get("weights", [])]
    capacity = float(metadata.get("capacity", 0.0))
    selected = [
        index
        for index in range(len(item_weights))
        if float(values.get(f"x_i{index}", 0.0)) > 0.5
    ]
    total_weight = sum(item_weights[index] for index in selected)
    exclusions = [
        pair
        for pair in metadata.get("mutually_exclusive", [])
        if all(int(item) in selected for item in pair)
    ]
    broken_dependencies = [
        pair
        for pair in metadata.get("dependencies", [])
        if int(pair[0]) in selected and int(pair[1]) not in selected
    ]
    integrality_ok = all(
        abs(float(values.get(f"x_i{index}", 0.0)) - round(float(values.get(f"x_i{index}", 0.0))))
        <= tolerance
        for index in range(len(item_weights))
    )
    return {
        "feasible": (
            total_weight <= capacity + tolerance
            and not exclusions
            and not broken_dependencies
            and integrality_ok
        ),
        "selected_indices": selected,
        "total_weight": total_weight,
        "remaining_capacity": capacity - total_weight,
        "mutual_exclusion_violations": exclusions,
        "dependency_violations": broken_dependencies,
        "objective_recalculated": problem.primary_objective.value(values),
    }


build_knapsack = build_knapsack_problem
density_greedy_knapsack = greedy_knapsack
