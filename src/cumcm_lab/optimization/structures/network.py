"""Shortest-path and basic minimum-cost-flow formulations and algorithms."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..constraints import LinearConstraint
from ..expressions import LinearExpression
from ..objectives import LinearObjective
from ..problem import OptimizationProblem
from ..types import ConstraintSense, ObjectiveSense, VariableType
from ..validation import validate_solution
from ..variables import DecisionVariable


Edge = tuple[str, str, float]
FlowArc = tuple[str, str, float, float]


def _validate_nodes(nodes: Sequence[str]) -> list[str]:
    result = [str(node) for node in nodes]
    if not result or len(set(result)) != len(result):
        raise ValueError("Network nodes must be non-empty and unique.")
    return result


def _expanded_edges(
    nodes: Sequence[str],
    edges: Sequence[Edge],
    *,
    directed: bool,
    forbidden: Sequence[tuple[str, str]],
) -> list[Edge]:
    known = set(nodes)
    forbidden_set = {(str(left), str(right)) for left, right in forbidden}
    result: list[Edge] = []
    for left, right, raw_weight in edges:
        left = str(left)
        right = str(right)
        weight = float(raw_weight)
        if left not in known or right not in known:
            raise ValueError(f"Edge ({left}, {right}) references an unknown node.")
        if not math.isfinite(weight):
            raise ValueError("Network edge weights must be finite.")
        if (left, right) not in forbidden_set:
            result.append((left, right, weight))
        if not directed and (right, left) not in forbidden_set:
            result.append((right, left, weight))
    return result


def shortest_path(
    nodes: Sequence[str],
    edges: Sequence[Edge],
    source: str,
    target: str,
    *,
    directed: bool = True,
    forbidden: Sequence[tuple[str, str]] = (),
) -> dict[str, object]:
    """Return an exact shortest path using Dijkstra or Bellman-Ford as required."""
    node_names = _validate_nodes(nodes)
    source = str(source)
    target = str(target)
    if source not in node_names or target not in node_names:
        raise ValueError("Shortest-path source and target must exist in nodes.")
    arcs = _expanded_edges(node_names, edges, directed=directed, forbidden=forbidden)
    has_negative = any(weight < 0 for _, _, weight in arcs)
    if has_negative:
        distances = {node: math.inf for node in node_names}
        predecessor: dict[str, str] = {}
        distances[source] = 0.0
        for _ in range(len(node_names) - 1):
            changed = False
            for left, right, weight in arcs:
                if distances[left] + weight < distances[right] - 1e-12:
                    distances[right] = distances[left] + weight
                    predecessor[right] = left
                    changed = True
            if not changed:
                break
        for left, right, weight in arcs:
            if distances[left] + weight < distances[right] - 1e-12:
                raise ValueError("A reachable negative cycle makes shortest path undefined.")
        algorithm = "bellman_ford"
    else:
        adjacency: dict[str, list[tuple[str, float]]] = {node: [] for node in node_names}
        for left, right, weight in arcs:
            adjacency[left].append((right, weight))
        distances = {node: math.inf for node in node_names}
        predecessor = {}
        distances[source] = 0.0
        queue: list[tuple[float, str]] = [(0.0, source)]
        while queue:
            distance, node = heapq.heappop(queue)
            if distance > distances[node] + 1e-12:
                continue
            if node == target:
                break
            for neighbor, weight in adjacency[node]:
                candidate = distance + weight
                if candidate < distances[neighbor] - 1e-12:
                    distances[neighbor] = candidate
                    predecessor[neighbor] = node
                    heapq.heappush(queue, (candidate, neighbor))
        algorithm = "dijkstra"
    if not math.isfinite(distances[target]):
        return {
            "reachable": False,
            "path": [],
            "cost": None,
            "algorithm": algorithm,
            "negative_edges_present": has_negative,
        }
    path = [target]
    while path[-1] != source:
        if path[-1] not in predecessor:
            return {
                "reachable": False,
                "path": [],
                "cost": None,
                "algorithm": algorithm,
                "negative_edges_present": has_negative,
            }
        path.append(predecessor[path[-1]])
    path.reverse()
    return {
        "reachable": True,
        "path": path,
        "cost": float(distances[target]),
        "algorithm": algorithm,
        "negative_edges_present": has_negative,
    }


def build_shortest_path_problem(
    nodes: Sequence[str],
    edges: Sequence[Edge],
    source: str,
    target: str,
    *,
    directed: bool = True,
    forbidden: Sequence[tuple[str, str]] = (),
    name: str = "shortest_path_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build the binary unit-flow formulation of a shortest-path problem."""
    node_names = _validate_nodes(nodes)
    source = str(source)
    target = str(target)
    if source not in node_names or target not in node_names or source == target:
        raise ValueError("Shortest-path endpoints must be distinct declared nodes.")
    arcs = _expanded_edges(node_names, edges, directed=directed, forbidden=forbidden)
    variables = [
        DecisionVariable(
            name=f"x_e{index}",
            variable_type=VariableType.BINARY,
            index=f"{left}->{right}",
            symbol="x",
            unit="edge_selection",
            meaning=f"1 when edge {left}->{right} belongs to the path.",
            source="network edge list",
        )
        for index, (left, right, _) in enumerate(arcs)
    ]
    constraints: list[LinearConstraint] = []
    for node in node_names:
        coefficients: dict[str, float] = {}
        for index, (left, right, _) in enumerate(arcs):
            if left == node:
                coefficients[f"x_e{index}"] = coefficients.get(f"x_e{index}", 0.0) + 1.0
            if right == node:
                coefficients[f"x_e{index}"] = coefficients.get(f"x_e{index}", 0.0) - 1.0
        rhs = 1.0 if node == source else -1.0 if node == target else 0.0
        constraints.append(
            LinearConstraint(
                name=f"flow_node_n{node_names.index(node)}",
                expression=LinearExpression(coefficients),
                sense=ConstraintSense.EQUAL,
                rhs=rhs,
                unit="unit_flow",
                meaning=f"Flow conservation at {node}.",
                source="shortest-path structure",
            )
        )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="shortest_path",
        variables=variables,
        objectives=[
            LinearObjective(
                name="path_cost",
                expression=LinearExpression(
                    {f"x_e{index}": weight for index, (_, _, weight) in enumerate(arcs)}
                ),
                sense=ObjectiveSense.MINIMIZE,
                unit="configured edge-weight unit",
                source="network edge weights",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "shortest_path",
            "nodes": node_names,
            "arcs": [list(arc) for arc in arcs],
            "source": source,
            "target": target,
            "directed": directed,
            "forbidden": [list(pair) for pair in forbidden],
        },
    )


def validate_shortest_path(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Check selected-edge continuity and independently recalculate path cost."""
    nodes = list(problem.metadata.get("nodes", []))
    arcs = [tuple(arc) for arc in problem.metadata.get("arcs", [])]
    source = str(problem.metadata.get("source"))
    target = str(problem.metadata.get("target"))
    selected = [
        (index, str(left), str(right), float(weight))
        for index, (left, right, weight) in enumerate(arcs)
        if float(values.get(f"x_e{index}", 0.0)) > 0.5
    ]
    balances = {node: 0.0 for node in nodes}
    adjacency: dict[str, list[str]] = {node: [] for node in nodes}
    for _, left, right, _ in selected:
        balances[left] += 1.0
        balances[right] -= 1.0
        adjacency[left].append(right)
    expected = {node: 1.0 if node == source else -1.0 if node == target else 0.0 for node in nodes}
    balance_ok = all(abs(balances[node] - expected[node]) <= tolerance for node in nodes)
    # Explicitly trace a single path and reject disconnected cycles/branches.
    path = [source]
    used_edges = 0
    visited = {source}
    while path[-1] != target and len(adjacency.get(path[-1], [])) == 1:
        nxt = adjacency[path[-1]][0]
        used_edges += 1
        path.append(nxt)
        if nxt in visited and nxt != target:
            break
        visited.add(nxt)
    continuity_ok = path[-1] == target and used_edges == len(selected)
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    return {
        "feasible": generic.feasible and balance_ok and continuity_ok,
        "path": path if continuity_ok else [],
        "selected_edge_count": len(selected),
        "flow_balances": balances,
        "path_continuous": continuity_ok,
        "objective_recalculated": sum(item[3] for item in selected),
    }


def build_min_cost_flow_problem(
    nodes: Sequence[str],
    arcs: Sequence[FlowArc],
    balances: Mapping[str, float],
    *,
    integer: bool = False,
    name: str = "min_cost_flow_problem",
    question_id: str = "Q1",
) -> OptimizationProblem:
    """Build a capacitated minimum-cost-flow formulation.

    Positive balance means supply; negative balance means demand.
    """
    node_names = _validate_nodes(nodes)
    known = set(node_names)
    node_balances = {node: float(balances.get(node, 0.0)) for node in node_names}
    if abs(sum(node_balances.values())) > 1e-9:
        raise ValueError("Minimum-cost-flow balances must sum to zero.")
    normalized_arcs: list[FlowArc] = []
    for left, right, raw_cost, raw_capacity in arcs:
        left = str(left)
        right = str(right)
        cost = float(raw_cost)
        capacity = float(raw_capacity)
        if left not in known or right not in known:
            raise ValueError("Minimum-cost-flow arc references an unknown node.")
        if not math.isfinite(cost) or not math.isfinite(capacity) or capacity < 0:
            raise ValueError("Arc costs/capacities must be finite and capacity non-negative.")
        normalized_arcs.append((left, right, cost, capacity))
    variables = [
        DecisionVariable(
            name=f"x_e{index}",
            variable_type=VariableType.INTEGER if integer else VariableType.CONTINUOUS,
            lower_bound=0.0,
            upper_bound=capacity,
            index=f"{left}->{right}",
            symbol="x",
            unit="flow",
            meaning=f"Flow on {left}->{right}.",
            source="minimum-cost-flow arcs",
        )
        for index, (left, right, _, capacity) in enumerate(normalized_arcs)
    ]
    constraints: list[LinearConstraint] = []
    for node_index, node in enumerate(node_names):
        coefficients: dict[str, float] = {}
        for edge_index, (left, right, _, _) in enumerate(normalized_arcs):
            if left == node:
                coefficients[f"x_e{edge_index}"] = 1.0
            if right == node:
                coefficients[f"x_e{edge_index}"] = (
                    coefficients.get(f"x_e{edge_index}", 0.0) - 1.0
                )
        constraints.append(
            LinearConstraint(
                name=f"balance_n{node_index}",
                expression=LinearExpression(coefficients),
                sense=ConstraintSense.EQUAL,
                rhs=node_balances[node],
                unit="flow",
                meaning=f"Net supply/demand balance at {node}.",
                source="minimum-cost-flow balances",
            )
        )
    return OptimizationProblem(
        name=name,
        question_id=question_id,
        task_type="min_cost_flow",
        variables=variables,
        objectives=[
            LinearObjective(
                name="total_flow_cost",
                expression=LinearExpression(
                    {
                        f"x_e{index}": cost
                        for index, (_, _, cost, _) in enumerate(normalized_arcs)
                    }
                ),
                sense=ObjectiveSense.MINIMIZE,
                unit="configured cost unit",
                source="minimum-cost-flow arc costs",
            )
        ],
        constraints=constraints,
        metadata={
            "structure": "min_cost_flow",
            "nodes": node_names,
            "arcs": [list(arc) for arc in normalized_arcs],
            "balances": node_balances,
        },
    )


@dataclass
class _ResidualArc:
    start: str
    end: str
    cost: float
    capacity: float
    original_index: int
    direction: int
    reverse_index: int


def min_cost_flow(
    nodes: Sequence[str],
    arcs: Sequence[FlowArc],
    balances: Mapping[str, float],
    *,
    tolerance: float = 1e-9,
) -> dict[str, object]:
    """Run a deterministic successive shortest augmenting-path algorithm.

    Negative-cost arcs are pre-saturated prior to augmentation so that the
    initial residual network has strictly non-negative arc costs (eliminating
    negative-cost residual cycles and handling pure circulations with zero node
    balances).
    """
    node_names = _validate_nodes(nodes)
    known = set(node_names)
    remaining = {node: float(balances.get(node, 0.0)) for node in node_names}
    if abs(sum(remaining.values())) > tolerance:
        raise ValueError("Minimum-cost-flow balances must sum to zero.")
    normalized: list[FlowArc] = []
    residual: list[_ResidualArc] = []
    adjacency: dict[str, list[int]] = {node: [] for node in node_names}
    flows: list[float] = []
    for original_index, (left, right, raw_cost, raw_capacity) in enumerate(arcs):
        left = str(left)
        right = str(right)
        cost = float(raw_cost)
        capacity = float(raw_capacity)
        if (
            left not in known
            or right not in known
            or not math.isfinite(cost)
            or not math.isfinite(capacity)
            or capacity < 0
        ):
            raise ValueError("Invalid minimum-cost-flow arc.")
        normalized.append((left, right, cost, capacity))
        forward_index = len(residual)
        reverse_index = forward_index + 1
        if cost < -tolerance and capacity > tolerance:
            # Pre-saturate negative-cost arc: send full capacity from left to right.
            flows.append(capacity)
            remaining[left] -= capacity
            remaining[right] += capacity
            residual.append(
                _ResidualArc(left, right, cost, 0.0, original_index, 1, reverse_index)
            )
            residual.append(
                _ResidualArc(right, left, -cost, capacity, original_index, -1, forward_index)
            )
        else:
            flows.append(0.0)
            residual.append(
                _ResidualArc(left, right, cost, capacity, original_index, 1, reverse_index)
            )
            residual.append(
                _ResidualArc(right, left, -cost, 0.0, original_index, -1, forward_index)
            )
        adjacency[left].append(forward_index)
        adjacency[right].append(reverse_index)

    augmentations: list[dict[str, object]] = []
    while True:
        supplies = [node for node in node_names if remaining[node] > tolerance]
        if not supplies:
            break
        source = supplies[0]
        distance = {node: math.inf for node in node_names}
        predecessor: dict[str, int] = {}
        distance[source] = 0.0
        for _ in range(len(node_names) - 1):
            changed = False
            for edge_index, edge in enumerate(residual):
                if (
                    edge.capacity > tolerance
                    and math.isfinite(distance[edge.start])
                    and distance[edge.start] + edge.cost < distance[edge.end] - tolerance
                ):
                    distance[edge.end] = distance[edge.start] + edge.cost
                    predecessor[edge.end] = edge_index
                    changed = True
            if not changed:
                break
        demands = [
            node
            for node in node_names
            if remaining[node] < -tolerance and math.isfinite(distance[node])
        ]
        if not demands:
            return {
                "feasible": False,
                "flows": {
                    f"x_e{index}": value for index, value in enumerate(flows)
                },
                "cost": None,
                "total_cost": None,
                "status": "infeasible",
                "unbalanced_nodes": remaining,
                "augmentations": augmentations,
                "algorithm": "successive_shortest_augmenting_path",
            }
        target = min(demands, key=lambda node: (distance[node], node_names.index(node)))
        path_edges: list[int] = []
        cursor = target
        visited_cursors: set[str] = {target}
        while cursor != source:
            if cursor not in predecessor:
                raise RuntimeError("Residual predecessor chain is incomplete.")
            edge_index = predecessor[cursor]
            path_edges.append(edge_index)
            cursor = residual[edge_index].start
            if cursor in visited_cursors:
                raise RuntimeError("Cycle detected in residual predecessor chain.")
            visited_cursors.add(cursor)
        path_edges.reverse()
        quantity = min(
            remaining[source],
            -remaining[target],
            *(residual[index].capacity for index in path_edges),
        )
        if quantity <= tolerance:
            break
        path_nodes = [source]
        for edge_index in path_edges:
            edge = residual[edge_index]
            edge.capacity -= quantity
            residual[edge.reverse_index].capacity += quantity
            flows[edge.original_index] += quantity * edge.direction
            path_nodes.append(edge.end)
        remaining[source] -= quantity
        remaining[target] += quantity
        augmentations.append(
            {
                "source": source,
                "target": target,
                "quantity": quantity,
                "unit_path_cost": distance[target],
                "path": path_nodes,
            }
        )
    flows = [0.0 if abs(value) <= tolerance else value for value in flows]
    feasible = all(abs(value) <= tolerance for value in remaining.values())
    total_cost = sum(flow * arc[2] for flow, arc in zip(flows, normalized))
    return {
        "feasible": feasible,
        "flows": {f"x_e{index}": value for index, value in enumerate(flows)},
        "cost": total_cost if feasible else None,
        "total_cost": total_cost if feasible else None,
        "status": "optimal" if feasible else "infeasible",
        "unbalanced_nodes": remaining,
        "augmentations": augmentations,
        "algorithm": "successive_shortest_augmenting_path",
    }


def validate_min_cost_flow(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    tolerance: float = 1e-7,
) -> dict[str, object]:
    """Check capacities, node balances, and independently recompute flow cost."""
    nodes = list(problem.metadata.get("nodes", []))
    arcs = [tuple(arc) for arc in problem.metadata.get("arcs", [])]
    expected = {
        str(node): float(value)
        for node, value in problem.metadata.get("balances", {}).items()
    }
    actual = {node: 0.0 for node in nodes}
    capacity_violations: list[int] = []
    total_cost = 0.0
    for index, (left, right, cost, capacity) in enumerate(arcs):
        flow = float(values.get(f"x_e{index}", 0.0))
        actual[str(left)] += flow
        actual[str(right)] -= flow
        total_cost += flow * float(cost)
        if flow < -tolerance or flow > float(capacity) + tolerance:
            capacity_violations.append(index)
    residuals = {node: actual[node] - expected.get(node, 0.0) for node in nodes}
    generic = validate_solution(
        problem,
        values,
        feasibility_tolerance=tolerance,
        integrality_tolerance=max(tolerance, 1e-6),
    )
    return {
        "feasible": (
            generic.feasible
            and not capacity_violations
            and all(abs(value) <= tolerance for value in residuals.values())
        ),
        "actual_balances": actual,
        "balance_residuals": residuals,
        "capacity_violations": capacity_violations,
        "objective_recalculated": total_cost,
    }


# Clear aliases used by callers that distinguish algorithm and formulation.
dijkstra_or_bellman_ford = shortest_path
successive_shortest_path = min_cost_flow
build_min_cost_flow = build_min_cost_flow_problem
build_shortest_path = build_shortest_path_problem
