"""Formulation, baseline construction, and checks for assignment problems."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..variables import DecisionVariable


def _matrix(values: Sequence[Sequence[float]]) -> list[list[float]]:
    rows = [[float(item) for item in row] for row in values]
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("Assignment cost matrix must be non-empty and rectangular.")
    if any(not math.isfinite(item) for row in rows for item in row):
        raise ValueError("Assignment costs must be finite.")
    return rows


def _labels(labels: Sequence[str] | None, size: int, prefix: str) -> list[str]:
    result = list(labels) if labels is not None else [f"{prefix}{index}" for index in range(size)]
    if len(result) != size or len(set(result)) != size:
        raise ValueError(f"{prefix} labels must be unique and match the matrix dimension.")
    return [str(item) for item in result]


def _index(value: int | str, labels: Sequence[str], label: str) -> int:
    if isinstance(value, int):
        if 0 <= value < len(labels):
            return value
        raise ValueError(f"{label} index is outside its declared set: {value}")
    try:
        return labels.index(str(value))
    except ValueError as exc:
        raise ValueError(f"Unknown {label} label: {value}") from exc


def build_assignment_problem(
    costs: Sequence[Sequence[float]],
    *,
    agents: Sequence[str] | None = None,
    tasks: Sequence[str] | None = None,
    forbidden: Sequence[tuple[int | str, int | str]] = (),
    agent_capacities: Sequence[int] | Mapping[str, int] | None = None,
    maximize: bool = False,
    name: str = "assignment_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a binary assignment formulation with explicit forbidden matches."""
    matrix = _matrix(costs)
    agent_names = _labels(agents, len(matrix), "agent")
    task_names = _labels(tasks, len(matrix[0]), "task")
    forbidden_indices = {
        (_index(agent, agent_names, "agent"), _index(task, task_names, "task"))
        for agent, task in forbidden
    }
    if agent_capacities is None:
        capacities = [1] * len(agent_names)
    elif isinstance(agent_capacities, Mapping):
        capacities = [int(agent_capacities.get(agent, 1)) for agent in agent_names]
    else:
        capacities = [int(value) for value in agent_capacities]
        if len(capacities) != len(agent_names):
            raise ValueError("agent_capacities must match the number of agents.")
    if any(value < 0 for value in capacities):
        raise ValueError("Assignment capacities cannot be negative.")
    if sum(capacities) < len(task_names):
        # Keep the formulation so the exact solver can return infeasible.
        capacity_warning = "aggregate_agent_capacity_below_task_count"
    else:
        capacity_warning = ""

    variables: list[DecisionVariable] = []
    coefficients: dict[str, float] = {}
    for agent_index, row in enumerate(matrix):
        for task_index, cost in enumerate(row):
            variable_name = f"x_a{agent_index}_t{task_index}"
            variables.append(
                DecisionVariable(
                    name=variable_name,
                    variable_type=VariableType.BINARY,
                    lower_bound=0.0,
                    upper_bound=(
                        0.0 if (agent_index, task_index) in forbidden_indices else 1.0
                    ),
                    index=f"{agent_names[agent_index]}::{task_names[task_index]}",
                    symbol="x",
                    unit="assignment",
                    meaning=(
                        f"1 when {agent_names[agent_index]} is assigned to "
                        f"{task_names[task_index]}"
                    ),
                    source="assignment cost matrix",
                )
            )
            coefficients[variable_name] = cost
    constraints: list[LinearConstraint] = []
    for task_index, task in enumerate(task_names):
        constraints.append(
            LinearConstraint(
                name=f"task_t{task_index}_exactly_once",
                expression=LinearExpression(
                    {
                        f"x_a{agent_index}_t{task_index}": 1.0
                        for agent_index in range(len(agent_names))
                    }
                ),
                sense=ConstraintSense.EQUAL,
                rhs=1.0,
                unit="assignment",
                meaning=f"Task {task} must be assigned exactly once.",
                source="assignment structure",
            )
        )
    for agent_index, agent in enumerate(agent_names):
        constraints.append(
            LinearConstraint(
                name=f"agent_a{agent_index}_capacity",
                expression=LinearExpression(
                    {
                        f"x_a{agent_index}_t{task_index}": 1.0
                        for task_index in range(len(task_names))
                    }
                ),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=float(capacities[agent_index]),
                unit="assignment",
                meaning=f"Assignment capacity of {agent}.",
                source="assignment structure",
            )
        )
    objective = LinearObjective(
        name="total_benefit" if maximize else "total_cost",
        expression=LinearExpression(coefficients),
        sense=ObjectiveSense.MAXIMIZE if maximize else ObjectiveSense.MINIMIZE,
        unit="configured objective unit",
        source="assignment matrix",
    )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="assignment",
        variables=variables,
        objectives=[objective],
        constraints=constraints,
        metadata={
            "structure": "assignment",
            "agents": agent_names,
            "tasks": task_names,
            "costs": matrix,
            "forbidden": [list(pair) for pair in sorted(forbidden_indices)],
            "agent_capacities": capacities,
            "construction_warning": capacity_warning,
        },
    )


def greedy_assignment(
    costs: Sequence[Sequence[float]],
    *,
    agents: Sequence[str] | None = None,
    tasks: Sequence[str] | None = None,
    forbidden: Sequence[tuple[int | str, int | str]] = (),
    agent_capacities: Sequence[int] | Mapping[str, int] | None = None,
    maximize: bool = False,
) -> tuple[dict[str, float], dict[str, object]]:
    """Construct a deterministic local-best feasible assignment when possible."""
    matrix = _matrix(costs)
    agent_names = _labels(agents, len(matrix), "agent")
    task_names = _labels(tasks, len(matrix[0]), "task")
    forbidden_indices = {
        (_index(agent, agent_names, "agent"), _index(task, task_names, "task"))
        for agent, task in forbidden
    }
    if agent_capacities is None:
        remaining = [1] * len(agent_names)
    elif isinstance(agent_capacities, Mapping):
        remaining = [int(agent_capacities.get(agent, 1)) for agent in agent_names]
    else:
        remaining = [int(value) for value in agent_capacities]
        if len(remaining) != len(agent_names):
            raise ValueError("agent_capacities must match the number of agents.")
    values = {
        f"x_a{agent_index}_t{task_index}": 0.0
        for agent_index in range(len(agent_names))
        for task_index in range(len(task_names))
    }
    assignments: list[dict[str, object]] = []
    # Process constrained tasks first, then preserve task index for determinism.
    order = sorted(
        range(len(task_names)),
        key=lambda task_index: (
            sum(
                (agent_index, task_index) not in forbidden_indices
                and remaining[agent_index] > 0
                for agent_index in range(len(agent_names))
            ),
            task_index,
        ),
    )
    for task_index in order:
        candidates = [
            agent_index
            for agent_index in range(len(agent_names))
            if remaining[agent_index] > 0
            and (agent_index, task_index) not in forbidden_indices
        ]
        if not candidates:
            return values, {
                "method": "greedy_local_best",
                "rule": "fewest-options task first, then minimum local cost"
                if not maximize
                else "fewest-options task first, then maximum local benefit",
                "feasible": False,
                "unassigned_task": task_names[task_index],
                "assignments": assignments,
            }
        best = min(
            candidates,
            key=lambda agent_index: (
                -matrix[agent_index][task_index]
                if maximize
                else matrix[agent_index][task_index],
                agent_index,
            ),
        )
        values[f"x_a{best}_t{task_index}"] = 1.0
        remaining[best] -= 1
        assignments.append(
            {
                "agent": agent_names[best],
                "task": task_names[task_index],
                "value": matrix[best][task_index],
            }
        )
    return values, {
        "method": "greedy_local_best",
        "rule": "fewest-options task first, then minimum local cost"
        if not maximize
        else "fewest-options task first, then maximum local benefit",
        "feasible": True,
        "assignments": assignments,
    }


def validate_assignment(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Check assignment uniqueness, capacities, forbidden matches, and objective."""
    from ..validation import validate_solution

    metadata = problem.metadata
    agents = list(metadata.get("agents", []))
    tasks = list(metadata.get("tasks", []))
    capacities = list(metadata.get("agent_capacities", [1] * len(agents)))
    forbidden = {tuple(pair) for pair in metadata.get("forbidden", [])}
    task_totals = [
        sum(float(values.get(f"x_a{a}_t{t}", 0.0)) for a in range(len(agents)))
        for t in range(len(tasks))
    ]
    agent_totals = [
        sum(float(values.get(f"x_a{a}_t{t}", 0.0)) for t in range(len(tasks)))
        for a in range(len(agents))
    ]
    forbidden_used = [
        [a, t]
        for a, t in sorted(forbidden)
        if float(values.get(f"x_a{a}_t{t}", 0.0)) > tolerance
    ]
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    feasible = (
        generic.feasible
        and all(abs(total - 1.0) <= tolerance for total in task_totals)
        and all(total <= capacity + tolerance for total, capacity in zip(agent_totals, capacities))
        and not forbidden_used
    )
    return {
        "feasible": feasible,
        "task_assignment_counts": task_totals,
        "agent_assignment_counts": agent_totals,
        "forbidden_matches_used": forbidden_used,
        "hard_constraint_violations": generic.hard_constraint_violations,
        "objective_recalculated": problem.primary_objective.value(values),
    }


build_assignment = build_assignment_problem
