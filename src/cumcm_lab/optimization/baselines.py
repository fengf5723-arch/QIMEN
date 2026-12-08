"""Interpretable feasible baselines for general and structured models."""

from __future__ import annotations

import itertools
import math
import random
import time
from typing import Any, Mapping, Sequence

from .problem import OptimizationProblem
from .structures import (
    greedy_assignment,
    greedy_facility_location,
    greedy_knapsack,
    greedy_set_cover,
    greedy_transportation,
    min_cost_flow,
    shortest_path,
)
from .types import OptimizationStatus, SolveResult, VariableType
from .validation import validate_solution
from .variables import DecisionVariable


def _default_variable_value(variable: DecisionVariable) -> float:
    """Return a finite fallback value respecting known bounds and discrete domains."""
    lower = variable.effective_lower_bound
    upper = variable.effective_upper_bound
    if variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}:
        if math.isfinite(lower):
            return float(math.ceil(lower))
        if math.isfinite(upper):
            return float(math.floor(min(0.0, upper)))
        return 0.0
    if math.isfinite(lower):
        return float(lower)
    if math.isfinite(upper):
        return float(min(0.0, upper))
    return 0.0


def _finish(
    problem: OptimizationProblem,
    values: dict[str, float],
    *,
    method: str,
    rule: str,
    started: float,
    metadata: dict[str, Any] | None = None,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    report = validate_solution(problem, values, weights=weights)
    feasible = report.feasible
    return SolveResult(
        status=OptimizationStatus.FEASIBLE if feasible else OptimizationStatus.FAILED,
        solver_name=f"baseline:{method}",
        solver_version="stdlib",
        raw_status="feasible_heuristic" if feasible else "baseline_not_feasible",
        values=values if feasible else values,
        objective_value=(
            problem.objective_value(values, weights=weights)
            if feasible
            else None
        ),
        runtime_seconds=time.perf_counter() - started,
        warnings=(
            ["Baseline is feasible but does not prove global optimality."]
            if feasible
            else ["The configured baseline did not construct a feasible solution."]
        ),
        has_feasible_solution=feasible,
        proven_optimal=False,
        metadata={
            "baseline_method": method,
            "greedy_rule": rule,
            "feasibility_report": report.to_dict(),
            "objective_weights": list(weights) if weights is not None else None,
            "objective_normalized": normalized,
            **(metadata or {}),
        },
    )


def _explicit(
    problem: OptimizationProblem,
    configured: Mapping[str, Any],
) -> dict[str, float]:
    unknown = set(configured) - set(problem.variable_names)
    if unknown:
        raise ValueError(f"Explicit baseline contains unknown variables: {sorted(unknown)}")
    return {
        variable.name: float(
            configured.get(variable.name, _default_variable_value(variable))
        )
        for variable in problem.variables
    }


def _bounded_enumeration(
    problem: OptimizationProblem,
    *,
    limit: int = 4096,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> tuple[dict[str, float], dict[str, object]]:
    fallback = {
        variable.name: _default_variable_value(variable)
        for variable in problem.variables
    }
    domains: list[range] = []
    size = 1
    for variable in problem.variables:
        if variable.variable_type is VariableType.CONTINUOUS:
            return fallback, {
                "feasible": False,
                "supported": False,
                "reason": (
                    f"Enumeration baseline does not support continuous variable {variable.name}."
                ),
                "rule": "bounded discrete enumeration",
            }
        lower = variable.effective_lower_bound
        upper = variable.effective_upper_bound
        if not math.isfinite(lower) or not math.isfinite(upper):
            return fallback, {
                "feasible": False,
                "supported": False,
                "reason": (
                    f"Variable {variable.name} lacks finite bounds for enumeration."
                ),
                "rule": "bounded discrete enumeration",
            }
        first = math.ceil(lower)
        last = math.floor(upper)
        if first > last:
            return fallback, {
                "feasible": False,
                "supported": True,
                "domain_size": 0,
                "reason": f"Variable {variable.name} has an empty integer domain.",
                "rule": "bounded discrete enumeration",
            }
        size *= last - first + 1
        if size > limit:
            return fallback, {
                "feasible": False,
                "supported": False,
                "domain_size": size,
                "enumeration_limit": limit,
                "reason": (
                    f"Discrete domain size {size} exceeds baseline enumeration limit {limit}."
                ),
                "rule": "bounded discrete enumeration",
            }
        domains.append(range(first, last + 1))

    c, constant, _ = problem.objective_vector(weights=weights, normalized=normalized)
    best: dict[str, float] = {}
    best_score = math.inf
    feasible_count = 0
    checked = 0
    for candidate in itertools.product(*domains):
        checked += 1
        values = {
            variable.name: float(value)
            for variable, value in zip(problem.variables, candidate, strict=True)
        }
        if not validate_solution(problem, values, weights=weights).feasible:
            continue
        feasible_count += 1
        score = constant + sum(
            coefficient * value
            for coefficient, value in zip(c, candidate, strict=True)
        )
        if score < best_score - 1e-12:
            best = values
            best_score = float(score)
    return (best if best else fallback), {
        "feasible": bool(best),
        "supported": True,
        "domain_size": size,
        "candidates_checked": checked,
        "feasible_count": feasible_count,
        "enumeration_limit": limit,
        "rule": "bounded exhaustive discrete enumeration; retain best feasible point",
    }


def _bounded_random_search(
    problem: OptimizationProblem,
    *,
    seed: int,
    iterations: int,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> tuple[dict[str, float], dict[str, object]]:
    randomizer = random.Random(seed)
    fallback = {
        variable.name: _default_variable_value(variable)
        for variable in problem.variables
    }
    ranges: list[tuple[float, float]] = []
    for variable in problem.variables:
        lower = variable.effective_lower_bound
        upper = variable.effective_upper_bound
        if not math.isfinite(lower) or not math.isfinite(upper):
            return fallback, {
                "feasible": False,
                "reason": f"Variable {variable.name} lacks finite search bounds.",
                "feasible_rate": 0.0,
            }
        ranges.append((lower, upper))
    c, constant, _ = problem.objective_vector(weights=weights, normalized=normalized)
    best: dict[str, float] = {}
    best_score = math.inf
    feasible_count = 0
    # Always check both bound corners before random candidates.
    candidates: list[list[float]] = [
        [lower for lower, _ in ranges],
        [upper for _, upper in ranges],
    ]
    for _ in range(max(0, iterations - len(candidates))):
        candidate: list[float] = []
        for variable, (lower, upper) in zip(problem.variables, ranges, strict=True):
            if variable.variable_type is VariableType.CONTINUOUS:
                candidate.append(randomizer.uniform(lower, upper))
            else:
                candidate.append(float(randomizer.randint(math.ceil(lower), math.floor(upper))))
        candidates.append(candidate)
    for candidate in candidates:
        values = {
            variable.name: value
            for variable, value in zip(problem.variables, candidate, strict=True)
        }
        if not validate_solution(problem, values).feasible:
            continue
        feasible_count += 1
        score = constant + sum(
            coefficient * value
            for coefficient, value in zip(c, candidate, strict=True)
        )
        if score < best_score:
            best = values
            best_score = score
    return (best if best else fallback), {
        "feasible": bool(best),
        "seed": seed,
        "iterations": len(candidates),
        "feasible_count": feasible_count,
        "feasible_rate": feasible_count / len(candidates) if candidates else 0.0,
        "rule": "uniform bounded random candidates; retain best independently feasible point",
    }


def _structured_baseline(
    problem: OptimizationProblem,
    method: str,
) -> tuple[dict[str, float], dict[str, object]]:
    metadata = problem.metadata
    structure = str(metadata.get("structure", problem.task_type))
    if structure == "assignment":
        forbidden = [tuple(pair) for pair in metadata.get("forbidden", [])]
        return greedy_assignment(
            metadata["costs"],
            agents=metadata.get("agents"),
            tasks=metadata.get("tasks"),
            forbidden=forbidden,
            agent_capacities=metadata.get("agent_capacities"),
            maximize=problem.primary_objective.sense.value == "maximize",
        )
    if structure == "transportation":
        forbidden = [tuple(pair) for pair in metadata.get("forbidden", [])]
        capacities = {
            tuple(int(part) for part in key.split(",")): float(value)
            for key, value in metadata.get("route_capacities", {}).items()
        }
        transport_method = (
            "northwest_corner" if method in {"sequential", "northwest_corner"} else "least_cost"
        )
        return greedy_transportation(
            metadata["supply"],
            metadata["demand"],
            metadata["costs"],
            forbidden=forbidden,
            route_capacities=capacities,
            method=transport_method,
        )
    if structure == "knapsack":
        return greedy_knapsack(
            metadata["values"],
            metadata["weights"],
            metadata["capacity"],
            mutually_exclusive=[tuple(pair) for pair in metadata.get("mutually_exclusive", [])],
            dependencies=[tuple(pair) for pair in metadata.get("dependencies", [])],
        )
    if structure == "facility_location":
        return greedy_facility_location(
            metadata["fixed_costs"],
            metadata["assignment_costs"],
            demands=metadata.get("demands"),
            capacities=metadata.get("capacities"),
            required_open=metadata.get("required_open", []),
            forbidden_assignments=[
                tuple(pair)
                for pair in metadata.get("forbidden_assignments", [])
            ],
            max_open=metadata.get("max_open"),
        )
    if structure == "set_covering":
        return greedy_set_cover(
            metadata["coverage"],
            metadata["costs"],
            requirements=metadata.get("requirements"),
        )
    if structure == "shortest_path":
        result = shortest_path(
            metadata["nodes"],
            [tuple(edge) for edge in metadata["arcs"]],
            metadata["source"],
            metadata["target"],
            directed=True,
        )
        values = {name: 0.0 for name in problem.variable_names}
        if result["reachable"]:
            for u, v in zip(result["path"][:-1], result["path"][1:]):
                matching = [
                    (float(weight), index)
                    for index, (left, right, weight) in enumerate(metadata["arcs"])
                    if str(left) == str(u) and str(right) == str(v)
                ]
                if matching:
                    _, best_index = min(matching, key=lambda item: (item[0], item[1]))
                    values[f"x_e{best_index}"] = 1.0
        return values, {
            "method": result["algorithm"],
            "rule": "exact graph shortest-path algorithm selected by edge signs",
            "feasible": result["reachable"],
            **result,
        }
    if structure == "min_cost_flow":
        result = min_cost_flow(
            metadata["nodes"],
            [tuple(arc) for arc in metadata["arcs"]],
            metadata["balances"],
        )
        return dict(result["flows"]), {
            "method": result["algorithm"],
            "rule": "successive minimum-cost residual augmenting paths",
            **result,
        }
    return {}, {
        "feasible": False,
        "reason": f"No structured baseline is registered for task type {structure}.",
        "rule": "none",
    }


def run_baseline(
    problem: OptimizationProblem,
    baseline_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> SolveResult:
    """Run an explicit, structured, sequential, or seeded random baseline."""
    config = dict(baseline_config or {})
    method = str(config.get("method", "greedy"))
    started = time.perf_counter()
    try:
        if method == "explicit":
            values = _explicit(problem, config.get("values", {}))
            details: dict[str, object] = {
                "rule": "use explicitly configured decision values",
                "feasible": True,
            }
        elif method == "random_search":
            values, details = _bounded_random_search(
                problem,
                seed=int(config.get("random_seed", 20260726)),
                iterations=int(config.get("iterations", 1000)),
                weights=weights,
                normalized=normalized,
            )
        elif method == "enumeration":
            limit = int(
                config.get(
                    "enumeration_limit",
                    max(4096, int(config.get("iterations", 4096))),
                )
            )
            values, details = _bounded_enumeration(
                problem,
                limit=limit,
                weights=weights,
                normalized=normalized,
            )
            if details.get("supported") is False:
                report = validate_solution(problem, values, weights=weights)
                return SolveResult(
                    status=OptimizationStatus.FAILED,
                    solver_name=f"baseline:{method}",
                    solver_version="stdlib",
                    raw_status="enumeration_unsupported",
                    values=values,
                    objective_value=None,
                    runtime_seconds=time.perf_counter() - started,
                    warnings=[str(details.get("reason", "Enumeration baseline unsupported."))],
                    has_feasible_solution=False,
                    proven_optimal=False,
                    metadata={
                        "baseline_method": method,
                        "greedy_rule": str(details.get("rule", method)),
                        "feasibility_report": report.to_dict(),
                        "objective_weights": list(weights) if weights is not None else None,
                        "objective_normalized": normalized,
                        **details,
                    },
                )
        elif method in {
            "greedy",
            "structure",
            "sequential",
            "northwest_corner",
        }:
            values, details = _structured_baseline(problem, method)
            if not values and problem.task_type not in {
                "assignment",
                "transportation",
                "knapsack",
                "facility_location",
                "set_covering",
                "shortest_path",
                "min_cost_flow",
            }:
                values = {
                    variable.name: _default_variable_value(variable)
                    for variable in problem.variables
                }
                details = {
                    "rule": "set each variable to its finite lower bound or 0.0 fallback",
                    "feasible": validate_solution(problem, values, weights=weights).feasible,
                    "method": "lower_bound_corner",
                }
        else:
            raise ValueError(f"Unsupported baseline method: {method}")
        rule = str(details.get("rule", method))
        return _finish(
            problem,
            values,
            method=method,
            rule=rule,
            started=started,
            metadata=details,
            weights=weights,
            normalized=normalized,
        )
    except Exception as exc:
        return SolveResult(
            status=OptimizationStatus.FAILED,
            solver_name=f"baseline:{method}",
            solver_version="stdlib",
            raw_status=type(exc).__name__,
            runtime_seconds=time.perf_counter() - started,
            warnings=[f"Baseline construction failed: {exc}"],
            metadata={"baseline_method": method},
        )


construct_baseline = run_baseline
greedy_baseline = run_baseline
