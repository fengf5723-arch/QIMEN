"""Transportation formulation and transparent greedy baseline algorithms."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..variables import DecisionVariable


def _validate(
    supply: Sequence[float],
    demand: Sequence[float],
    costs: Sequence[Sequence[float]],
) -> tuple[list[float], list[float], list[list[float]]]:
    supplies = [float(value) for value in supply]
    demands = [float(value) for value in demand]
    matrix = [[float(value) for value in row] for row in costs]
    if not supplies or not demands or len(matrix) != len(supplies):
        raise ValueError("Transportation supply, demand, and cost rows must be non-empty.")
    if any(len(row) != len(demands) for row in matrix):
        raise ValueError("Transportation cost matrix dimensions must match supply and demand.")
    if any(value < 0 or not math.isfinite(value) for value in supplies + demands):
        raise ValueError("Transportation supply and demand must be finite and non-negative.")
    if any(not math.isfinite(value) for row in matrix for value in row):
        raise ValueError("Transportation costs must be finite.")
    return supplies, demands, matrix


def build_transportation_problem(
    supply: Sequence[float],
    demand: Sequence[float],
    costs: Sequence[Sequence[float]],
    *,
    origins: Sequence[str] | None = None,
    destinations: Sequence[str] | None = None,
    forbidden: Sequence[tuple[int, int]] = (),
    route_capacities: Mapping[tuple[int, int], float] | None = None,
    integer: bool = False,
    name: str = "transportation_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a transportation LP/MILP without silently adding dummy nodes."""
    supplies, demands, matrix = _validate(supply, demand, costs)
    origin_names = (
        [str(value) for value in origins]
        if origins is not None
        else [f"origin{index}" for index in range(len(supplies))]
    )
    destination_names = (
        [str(value) for value in destinations]
        if destinations is not None
        else [f"destination{index}" for index in range(len(demands))]
    )
    if len(origin_names) != len(supplies) or len(destination_names) != len(demands):
        raise ValueError("Transportation labels must match matrix dimensions.")
    forbidden_set = {(int(i), int(j)) for i, j in forbidden}
    capacities = {
        (int(i), int(j)): float(value)
        for (i, j), value in (route_capacities or {}).items()
    }
    variables: list[DecisionVariable] = []
    objective_coefficients: dict[str, float] = {}
    for i in range(len(supplies)):
        for j in range(len(demands)):
            variable_name = f"x_o{i}_d{j}"
            upper = capacities.get((i, j))
            if (i, j) in forbidden_set:
                upper = 0.0
            variables.append(
                DecisionVariable(
                    name=variable_name,
                    variable_type=VariableType.INTEGER if integer else VariableType.CONTINUOUS,
                    lower_bound=0.0,
                    upper_bound=upper,
                    index=f"{origin_names[i]}::{destination_names[j]}",
                    symbol="x",
                    unit="shipment",
                    meaning=f"Flow from {origin_names[i]} to {destination_names[j]}.",
                    source="transportation data",
                )
            )
            objective_coefficients[variable_name] = matrix[i][j]
    constraints: list[LinearConstraint] = []
    for i, amount in enumerate(supplies):
        constraints.append(
            LinearConstraint(
                name=f"origin_o{i}_supply",
                expression=LinearExpression(
                    {f"x_o{i}_d{j}": 1.0 for j in range(len(demands))}
                ),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=amount,
                unit="shipment",
                meaning=f"Available supply at {origin_names[i]}.",
                source="transportation supply",
            )
        )
    for j, amount in enumerate(demands):
        constraints.append(
            LinearConstraint(
                name=f"destination_d{j}_demand",
                expression=LinearExpression(
                    {f"x_o{i}_d{j}": 1.0 for i in range(len(supplies))}
                ),
                sense=ConstraintSense.EQUAL,
                rhs=amount,
                unit="shipment",
                meaning=f"Demand required at {destination_names[j]}.",
                source="transportation demand",
            )
        )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="transportation",
        variables=variables,
        objectives=[
            LinearObjective(
                name="total_transportation_cost",
                expression=LinearExpression(objective_coefficients),
                sense=ObjectiveSense.MINIMIZE,
                unit="configured cost unit",
                source="transportation cost matrix",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "transportation",
            "origins": origin_names,
            "destinations": destination_names,
            "supply": supplies,
            "demand": demands,
            "costs": matrix,
            "forbidden": [list(pair) for pair in sorted(forbidden_set)],
            "route_capacities": {
                f"{i},{j}": value for (i, j), value in sorted(capacities.items())
            },
            "supply_total": sum(supplies),
            "demand_total": sum(demands),
            "balanced": abs(sum(supplies) - sum(demands)) <= 1e-9,
            "dummy_node_added": False,
        },
    )


def greedy_transportation(
    supply: Sequence[float],
    demand: Sequence[float],
    costs: Sequence[Sequence[float]],
    *,
    forbidden: Sequence[tuple[int, int]] = (),
    route_capacities: Mapping[tuple[int, int], float] | None = None,
    method: str = "least_cost",
) -> tuple[dict[str, float], dict[str, object]]:
    """Construct a northwest-corner or least-cost transportation baseline."""
    supplies, demands, matrix = _validate(supply, demand, costs)
    remaining_supply = list(supplies)
    remaining_demand = list(demands)
    forbidden_set = set(forbidden)
    capacities = dict(route_capacities or {})
    values = {
        f"x_o{i}_d{j}": 0.0
        for i in range(len(supplies))
        for j in range(len(demands))
    }
    if method not in {"least_cost", "northwest_corner"}:
        raise ValueError("Transportation baseline method must be least_cost or northwest_corner.")
    if method == "least_cost":
        order = sorted(
            (
                (matrix[i][j], i, j)
                for i in range(len(supplies))
                for j in range(len(demands))
                if (i, j) not in forbidden_set
            ),
            key=lambda item: (item[0], item[1], item[2]),
        )
    else:
        order = [
            (matrix[i][j], i, j)
            for i in range(len(supplies))
            for j in range(len(demands))
            if (i, j) not in forbidden_set
        ]
    for _, i, j in order:
        route_capacity = float(capacities.get((i, j), math.inf))
        quantity = min(remaining_supply[i], remaining_demand[j], route_capacity)
        if quantity <= 0:
            continue
        values[f"x_o{i}_d{j}"] = quantity
        remaining_supply[i] -= quantity
        remaining_demand[j] -= quantity
    feasible = all(value <= 1e-9 for value in remaining_demand)
    return values, {
        "method": method,
        "rule": (
            "allocate on routes in ascending unit-cost order"
            if method == "least_cost"
            else "scan origin-destination cells in row-major northwest order"
        ),
        "feasible": feasible,
        "unmet_demand": remaining_demand,
        "unused_supply": remaining_supply,
        "dummy_node_added": False,
    }


def validate_transportation(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Recalculate flow balance, route bounds, and total transportation cost."""
    from ..validation import validate_solution

    metadata = problem.metadata
    supply = [float(value) for value in metadata.get("supply", [])]
    demand = [float(value) for value in metadata.get("demand", [])]
    sent = [
        sum(float(values.get(f"x_o{i}_d{j}", 0.0)) for j in range(len(demand)))
        for i in range(len(supply))
    ]
    received = [
        sum(float(values.get(f"x_o{i}_d{j}", 0.0)) for i in range(len(supply)))
        for j in range(len(demand))
    ]
    forbidden = {tuple(pair) for pair in metadata.get("forbidden", [])}
    forbidden_used = [
        [i, j]
        for i, j in sorted(forbidden)
        if float(values.get(f"x_o{i}_d{j}", 0.0)) > tolerance
    ]
    raw_capacities = metadata.get("route_capacities", {})
    route_capacity_violations: list[list[int]] = []
    for key, raw_limit in sorted(raw_capacities.items()):
        if isinstance(key, str):
            parts = key.split(",")
            i, j = int(parts[0]), int(parts[1])
        else:
            i, j = int(key[0]), int(key[1])
        flow = float(values.get(f"x_o{i}_d{j}", 0.0))
        if flow > float(raw_limit) + tolerance or flow < -tolerance:
            route_capacity_violations.append([i, j])
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    feasible = (
        generic.feasible
        and all(total <= capacity + tolerance for total, capacity in zip(sent, supply))
        and all(abs(total - required) <= tolerance for total, required in zip(received, demand))
        and not forbidden_used
        and not route_capacity_violations
    )
    return {
        "feasible": feasible,
        "sent_by_origin": sent,
        "received_by_destination": received,
        "unused_supply": [capacity - total for total, capacity in zip(sent, supply)],
        "demand_residual": [required - total for total, required in zip(received, demand)],
        "forbidden_routes_used": forbidden_used,
        "route_capacity_violations": route_capacity_violations,
        "hard_constraint_violations": generic.hard_constraint_violations,
        "objective_recalculated": problem.primary_objective.value(values),
    }


build_transportation = build_transportation_problem


def northwest_corner(
    supply: Sequence[float],
    demand: Sequence[float],
    costs: Sequence[Sequence[float]],
    *,
    forbidden: Sequence[tuple[int, int]] = (),
    route_capacities: Mapping[tuple[int, int], float] | None = None,
) -> tuple[dict[str, float], dict[str, object]]:
    """Run the explicit row-major northwest-corner baseline."""
    return greedy_transportation(
        supply,
        demand,
        costs,
        forbidden=forbidden,
        route_capacities=route_capacities,
        method="northwest_corner",
    )


def least_cost_transportation(
    supply: Sequence[float],
    demand: Sequence[float],
    costs: Sequence[Sequence[float]],
    *,
    forbidden: Sequence[tuple[int, int]] = (),
    route_capacities: Mapping[tuple[int, int], float] | None = None,
) -> tuple[dict[str, float], dict[str, object]]:
    """Run the explicit least-cost-route baseline."""
    return greedy_transportation(
        supply,
        demand,
        costs,
        forbidden=forbidden,
        route_capacities=route_capacities,
        method="least_cost",
    )
