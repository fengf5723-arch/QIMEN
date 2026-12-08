"""Capacitated facility-location formulation, baseline, and structural checks."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..variables import DecisionVariable


def _inputs(
    fixed_costs: Sequence[float],
    assignment_costs: Sequence[Sequence[float]],
    demands: Sequence[float] | None,
    capacities: Sequence[float] | None,
) -> tuple[list[float], list[list[float]], list[float], list[float]]:
    fixed = [float(value) for value in fixed_costs]
    matrix = [[float(value) for value in row] for row in assignment_costs]
    if not fixed or len(matrix) != len(fixed) or not matrix[0]:
        raise ValueError(
            "Facility fixed costs and assignment-cost rows must be non-empty and aligned."
        )
    client_count = len(matrix[0])
    if any(len(row) != client_count for row in matrix):
        raise ValueError("Facility assignment-cost matrix must be rectangular.")
    demand = (
        [1.0] * client_count
        if demands is None
        else [float(value) for value in demands]
    )
    capacity = (
        [sum(demand)] * len(fixed)
        if capacities is None
        else [float(value) for value in capacities]
    )
    if len(demand) != client_count or len(capacity) != len(fixed):
        raise ValueError("Facility demand/capacity dimensions do not match the cost data.")
    numeric = [*fixed, *demand, *capacity, *(item for row in matrix for item in row)]
    if any(not math.isfinite(value) for value in numeric):
        raise ValueError("Facility parameters must be finite.")
    if any(value < 0 for value in [*demand, *capacity]):
        raise ValueError("Facility demands and capacities cannot be negative.")
    return fixed, matrix, demand, capacity


def build_facility_location_problem(
    fixed_costs: Sequence[float],
    assignment_costs: Sequence[Sequence[float]],
    *,
    demands: Sequence[float] | None = None,
    capacities: Sequence[float] | None = None,
    facilities: Sequence[str] | None = None,
    clients: Sequence[str] | None = None,
    required_open: Sequence[int | str] = (),
    forbidden_assignments: Sequence[tuple[int, int]] = (),
    max_open: int | None = None,
    name: str = "facility_location_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a capacitated fixed-charge facility-location MILP."""
    fixed, matrix, demand, capacity = _inputs(
        fixed_costs,
        assignment_costs,
        demands,
        capacities,
    )
    facility_names = (
        [str(item) for item in facilities]
        if facilities is not None
        else [f"facility{index}" for index in range(len(fixed))]
    )
    client_names = (
        [str(item) for item in clients]
        if clients is not None
        else [f"client{index}" for index in range(len(demand))]
    )
    if len(facility_names) != len(fixed) or len(client_names) != len(demand):
        raise ValueError("Facility/client labels must match parameter dimensions.")
    required_indices: set[int] = set()
    for item in required_open:
        index = item if isinstance(item, int) else facility_names.index(str(item))
        if not 0 <= index < len(fixed):
            raise ValueError(f"Required facility index is outside its set: {item}")
        required_indices.add(index)
    forbidden = {(int(i), int(j)) for i, j in forbidden_assignments}

    variables: list[DecisionVariable] = []
    objective: dict[str, float] = {}
    for i, fixed_cost in enumerate(fixed):
        open_name = f"y_f{i}"
        variables.append(
            DecisionVariable(
                name=open_name,
                variable_type=VariableType.BINARY,
                lower_bound=1.0 if i in required_indices else 0.0,
                upper_bound=1.0,
                index=facility_names[i],
                symbol="y",
                unit="facility_selection",
                meaning=f"1 when {facility_names[i]} is opened.",
                source="facility fixed-cost data",
            )
        )
        objective[open_name] = fixed_cost
        for j, amount in enumerate(demand):
            assignment_name = f"x_f{i}_c{j}"
            variables.append(
                DecisionVariable(
                    name=assignment_name,
                    variable_type=VariableType.CONTINUOUS,
                    lower_bound=0.0,
                    upper_bound=0.0 if (i, j) in forbidden else amount,
                    index=f"{facility_names[i]}::{client_names[j]}",
                    symbol="x",
                    unit="demand_quantity",
                    meaning=(
                        f"Quantity of {client_names[j]} served by {facility_names[i]}."
                    ),
                    source="facility assignment-cost data",
                )
            )
            objective[assignment_name] = matrix[i][j]

    constraints: list[LinearConstraint] = []
    for j, amount in enumerate(demand):
        constraints.append(
            LinearConstraint(
                name=f"client_c{j}_demand",
                expression=LinearExpression(
                    {
                        f"x_f{i}_c{j}": 1.0
                        for i in range(len(facility_names))
                    }
                ),
                sense=ConstraintSense.EQUAL,
                rhs=amount,
                unit="demand_quantity",
                meaning=f"Demand of {client_names[j]} must be fully served.",
                source="client demand data",
            )
        )
    for i, amount in enumerate(capacity):
        coefficients = {
            f"x_f{i}_c{j}": 1.0 for j in range(len(client_names))
        }
        coefficients[f"y_f{i}"] = -amount
        constraints.append(
            LinearConstraint(
                name=f"facility_f{i}_activated_capacity",
                expression=LinearExpression(coefficients),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=0.0,
                unit="demand_quantity",
                meaning=(
                    f"{facility_names[i]} can serve demand only when opened and "
                    "within capacity."
                ),
                source="facility capacity data",
                big_m=amount,
                big_m_basis="tight facility capacity bound",
            )
        )
    if max_open is not None:
        if max_open < 0:
            raise ValueError("max_open cannot be negative.")
        constraints.append(
            LinearConstraint(
                name="maximum_open_facilities",
                expression=LinearExpression(
                    {f"y_f{i}": 1.0 for i in range(len(facility_names))}
                ),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=float(max_open),
                unit="facility_selection",
                meaning="Limit on the number of opened facilities.",
                source="facility policy",
            )
        )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="facility_location",
        variables=variables,
        objectives=[
            LinearObjective(
                name="total_facility_and_assignment_cost",
                expression=LinearExpression(objective),
                sense=ObjectiveSense.MINIMIZE,
                unit="configured cost unit",
                source="facility fixed and assignment costs",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "facility_location",
            "facilities": facility_names,
            "clients": client_names,
            "fixed_costs": fixed,
            "assignment_costs": matrix,
            "demands": demand,
            "capacities": capacity,
            "required_open": sorted(required_indices),
            "forbidden_assignments": [list(pair) for pair in sorted(forbidden)],
            "max_open": max_open,
        },
    )


def greedy_facility_location(
    fixed_costs: Sequence[float],
    assignment_costs: Sequence[Sequence[float]],
    *,
    demands: Sequence[float] | None = None,
    capacities: Sequence[float] | None = None,
    required_open: Sequence[int] = (),
    forbidden_assignments: Sequence[tuple[int, int]] = (),
    max_open: int | None = None,
) -> tuple[dict[str, float], dict[str, object]]:
    """Open low estimated-cost facilities and greedily allocate client demand."""
    fixed, matrix, demand, capacity = _inputs(
        fixed_costs,
        assignment_costs,
        demands,
        capacities,
    )
    required = {int(item) for item in required_open}
    forbidden = {(int(i), int(j)) for i, j in forbidden_assignments}
    scores = [
        fixed[i] + sum(matrix[i][j] * demand[j] for j in range(len(demand)))
        for i in range(len(fixed))
    ]
    order = sorted(range(len(fixed)), key=lambda i: (i not in required, scores[i], i))
    opened: list[int] = []
    total_capacity = 0.0
    for i in order:
        if max_open is not None and len(opened) >= max_open:
            break
        opened.append(i)
        total_capacity += capacity[i]
        if required.issubset(opened) and total_capacity + 1e-9 >= sum(demand):
            break
    values = {f"y_f{i}": float(i in opened) for i in range(len(fixed))}
    values.update(
        {
            f"x_f{i}_c{j}": 0.0
            for i in range(len(fixed))
            for j in range(len(demand))
        }
    )
    remaining_capacity = list(capacity)
    unmet = list(demand)
    for j in range(len(demand)):
        for i in sorted(opened, key=lambda candidate: (matrix[candidate][j], candidate)):
            if (i, j) in forbidden:
                continue
            quantity = min(unmet[j], remaining_capacity[i])
            values[f"x_f{i}_c{j}"] += quantity
            unmet[j] -= quantity
            remaining_capacity[i] -= quantity
            if unmet[j] <= 1e-9:
                break
    feasible = all(value <= 1e-9 for value in unmet) and required.issubset(opened)
    return values, {
        "method": "greedy_facility_open_and_allocate",
        "rule": (
            "open facilities by fixed-plus-full-assignment score, then allocate each "
            "client to the cheapest open facility with remaining capacity"
        ),
        "feasible": feasible,
        "opened_facilities": opened,
        "unmet_demand": unmet,
        "unused_capacity": remaining_capacity,
    }


def validate_facility_location(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Check demand coverage, activation, capacity, forbidden pairs, and cost."""
    from ..validation import validate_solution

    metadata = problem.metadata
    facilities = list(metadata.get("facilities", []))
    clients = list(metadata.get("clients", []))
    demand = [float(item) for item in metadata.get("demands", [])]
    capacity = [float(item) for item in metadata.get("capacities", [])]
    served = [
        sum(float(values.get(f"x_f{i}_c{j}", 0.0)) for i in range(len(facilities)))
        for j in range(len(clients))
    ]
    used = [
        sum(float(values.get(f"x_f{i}_c{j}", 0.0)) for j in range(len(clients)))
        for i in range(len(facilities))
    ]
    open_values = [
        float(values.get(f"y_f{i}", 0.0)) for i in range(len(facilities))
    ]
    forbidden = {
        tuple(pair) for pair in metadata.get("forbidden_assignments", [])
    }
    forbidden_used = [
        [i, j]
        for i, j in sorted(forbidden)
        if float(values.get(f"x_f{i}_c{j}", 0.0)) > tolerance
    ]
    required_open = [int(idx) for idx in metadata.get("required_open", [])]
    missing_required_open = [
        idx
        for idx in required_open
        if idx < 0 or idx >= len(open_values) or abs(open_values[idx] - 1.0) > tolerance
    ]
    max_open = metadata.get("max_open")
    max_open_violated = (
        max_open is not None and sum(open_values) > float(max_open) + tolerance
    )
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    feasible = (
        generic.feasible
        and all(
            abs(actual - required) <= tolerance
            for actual, required in zip(served, demand)
        )
        and all(
            actual <= limit * opened + tolerance
            for actual, limit, opened in zip(used, capacity, open_values)
        )
        and not forbidden_used
        and not missing_required_open
        and not max_open_violated
    )
    return {
        "feasible": feasible,
        "opened_facilities": open_values,
        "served_by_client": served,
        "used_capacity": used,
        "capacity_utilization": [
            0.0 if limit <= tolerance else actual / limit
            for actual, limit in zip(used, capacity)
        ],
        "forbidden_assignments_used": forbidden_used,
        "missing_required_open": missing_required_open,
        "max_open_violated": max_open_violated,
        "hard_constraint_violations": generic.hard_constraint_violations,
        "objective_recalculated": problem.primary_objective.value(values),
    }
