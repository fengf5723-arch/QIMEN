"""Recover a feasible initializer without changing the scientific model."""

from __future__ import annotations

import copy
import math
import time
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from enum import Enum
from numbers import Real
from typing import Any

from .expressions import LinearExpression
from .objectives import LinearObjective
from .problem import OptimizationProblem
from .selection import select_solver
from .solvers import detect_solver_capabilities, solve
from .types import ObjectiveSense, OptimizationStatus, SolveResult
from .validation import validate_solution


def _serialize(value: Any) -> Any:
    """Keep evidence JSON-safe, including failed solver receipts."""
    if is_dataclass(value) and not isinstance(value, type):
        return _serialize(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _serialize(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_serialize(item) for item in value]
    if isinstance(value, Real):
        return value if math.isfinite(float(value)) else None
    return value


def _complete_finite_values(
    problem: OptimizationProblem, values: Mapping[str, Any]
) -> bool:
    return set(values) == set(problem.variable_names) and all(
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        for value in values.values()
    )


def recover_feasible_initialization(
    problem: OptimizationProblem,
    configured_baseline: SolveResult,
    solver_config: Mapping[str, Any],
    *,
    time_limit_seconds: float | None = None,
) -> tuple[SolveResult, dict[str, Any]]:
    """Find one independently checked point by solving a zero-objective copy.

    This is initialization, not an optimization result or a new scientific
    baseline. The rejected configured baseline and the unchanged original
    model are retained in the returned record. Malformed configured baselines
    raise ``ValueError``; actual solver failures return a failed initializer
    together with their evidence.
    """
    if len(problem.objectives) != 1:
        raise ValueError("Feasibility initialization requires a single original objective.")
    recorded_report = configured_baseline.metadata.get("feasibility_report")
    if not isinstance(recorded_report, Mapping) or recorded_report.get("feasible") is not False:
        raise ValueError("Recovery requires an explicitly infeasible configured baseline report.")
    if not _complete_finite_values(problem, configured_baseline.values):
        raise ValueError("Configured baseline must contain exactly all finite numeric decision values.")
    baseline_report = validate_solution(problem, configured_baseline.values)
    if baseline_report.feasible:
        raise ValueError("Configured baseline infeasibility record disagrees with independent validation.")
    baseline_objective = baseline_report.objective_value_recalculated
    if baseline_objective is None or not math.isfinite(baseline_objective):
        raise ValueError("Configured baseline objective cannot be independently evaluated as finite.")

    feasibility_problem = copy.deepcopy(problem)
    feasibility_problem.objectives = [
        LinearObjective(
            name="feasibility_initialization",
            expression=LinearExpression({}, 0.0),
            sense=ObjectiveSense.MINIMIZE,
            source="zero_objective_feasibility_initialization",
        )
    ]
    effective_config = copy.deepcopy(dict(solver_config))
    if str(effective_config.get("preferred", "auto")) == "baseline":
        effective_config["preferred"] = "auto"
    limits: list[float] = []
    for label, value in (
        ("solver.time_limit_seconds", effective_config.get("time_limit_seconds")),
        ("time_limit_seconds", time_limit_seconds),
    ):
        if value is None:
            continue
        if not isinstance(value, Real) or isinstance(value, bool) or not math.isfinite(float(value)):
            raise ValueError(f"{label} must be finite and numeric when supplied.")
        limits.append(float(value))
    if limits:
        effective_config["time_limit_seconds"] = min(limits)
    record: dict[str, Any] = {
        "schema_version": "1.0",
        "role": "feasible_initialization",
        "configured_method": configured_baseline.metadata.get("baseline_method"),
        "configured_baseline": {
            "result": _serialize(configured_baseline),
            "complete_finite_values": True,
            "objective_arithmetic_value": baseline_objective,
            "feasible": False,
            "valid_for_comparison": False,
            "validation": _serialize(baseline_report),
            "violations": list(baseline_report.hard_constraint_violations),
        },
        "original_problem": _serialize(problem),
        "feasibility_problem": _serialize(feasibility_problem),
        "requested_solver_config": _serialize(solver_config),
        "solver_config": _serialize(effective_config),
        "preflight_selection": None,
        "selection": None,
        "solver_result": None,
        "feasibility_validation": None,
        "initialization_validation": None,
        "initialization_result": None,
        "solve_invocations": 0,
        "success": False,
        "failure_reason": None,
    }
    started = time.perf_counter()

    def finish_failure(status: OptimizationStatus, reason: str) -> tuple[SolveResult, dict[str, Any]]:
        result = SolveResult(
            status=status,
            solver_name="initialization:feasibility",
            solver_version=None,
            raw_status=reason,
            runtime_seconds=time.perf_counter() - started,
            warnings=[f"Feasible initialization failed: {reason}"],
            metadata={
                "role": "feasible_initialization",
                "baseline_method": "feasibility_initialization",
                "failure_reason": reason,
                "solve_invocations": record["solve_invocations"],
            },
        )
        record["failure_reason"] = reason
        record["initialization_result"] = _serialize(result)
        return result, record

    if limits and effective_config["time_limit_seconds"] <= 0.0:
        return finish_failure(OptimizationStatus.TIME_LIMIT, "initialization_time_budget_exhausted")
    try:
        preflight = select_solver(
            feasibility_problem, effective_config, detect_solver_capabilities()
        ).to_dict()
        record["preflight_selection"] = _serialize(preflight)
        if preflight["selected"] == "baseline":
            record["selection"] = _serialize(preflight)
            return finish_failure(OptimizationStatus.SOLVER_UNAVAILABLE, "baseline_fallback_forbidden")
        # Lock the independently selected exact adapter. A subsequent detection
        # change may return unavailable, but can never execute the old baseline.
        effective_config["preferred"] = preflight["selected"]
        effective_config["allow_fallback"] = False
        record["solver_config"] = _serialize(effective_config)
        record["solve_invocations"] = 1
        solver_result, selection = solve(feasibility_problem, effective_config)
        record["selection"] = _serialize(selection)
        if not isinstance(solver_result, SolveResult):
            record["solver_result"] = {"invalid_type": type(solver_result).__name__}
            return finish_failure(OptimizationStatus.FAILED, "invalid_solver_result_type")
        record["solver_result"] = _serialize(solver_result)
        if solver_result.solver_name == "baseline" or solver_result.solver_name.startswith("baseline:") or selection.get("selected") == "baseline":
            return finish_failure(OptimizationStatus.SOLVER_UNAVAILABLE, "baseline_fallback_forbidden")
        if not _complete_finite_values(problem, solver_result.values):
            status = solver_result.status
            if status not in {OptimizationStatus.INFEASIBLE, OptimizationStatus.TIME_LIMIT, OptimizationStatus.ITERATION_LIMIT, OptimizationStatus.SOLVER_UNAVAILABLE}:
                status = OptimizationStatus.FAILED
            return finish_failure(status, "solver_returned_no_complete_finite_point")
        original_validation = validate_solution(problem, solver_result.values)
        zero_validation = validate_solution(
            feasibility_problem, solver_result.values,
            reported_objective=solver_result.objective_value,
        )
        record["initialization_validation"] = _serialize(original_validation)
        record["feasibility_validation"] = _serialize(zero_validation)
        if solver_result.status not in {
            OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE,
            OptimizationStatus.TIME_LIMIT, OptimizationStatus.ITERATION_LIMIT,
        }:
            return finish_failure(OptimizationStatus.FAILED, "solver_status_cannot_supply_initializer")
        if not original_validation.feasible:
            return finish_failure(OptimizationStatus.FAILED, "initializer_failed_original_model_validation")
        if not zero_validation.feasible:
            return finish_failure(OptimizationStatus.FAILED, "invalid_zero_objective_solver_receipt")
        result = SolveResult(
            status=OptimizationStatus.FEASIBLE,
            solver_name="initialization:feasibility",
            solver_version=solver_result.solver_version,
            raw_status="independently_verified_feasible_initialization",
            values={name: float(solver_result.values[name]) for name in problem.variable_names},
            objective_value=original_validation.objective_value_recalculated,
            runtime_seconds=time.perf_counter() - started,
            warnings=list(solver_result.warnings) + [
                "Feasibility initialization is not an optimum of the original objective."
            ],
            has_feasible_solution=True,
            proven_optimal=False,
            metadata={
                "role": "feasible_initialization",
                "baseline_method": "feasibility_initialization",
                "greedy_rule": "solve an unchanged-constraint copy with a constant zero objective; independently validate the point against the original model",
                "feasibility_report": _serialize(original_validation),
                "solve_invocations": record["solve_invocations"],
                "initialization_solver": solver_result.solver_name,
                "initialization_solver_status": solver_result.status.value,
                "configured_baseline_feasible": False,
                "configured_baseline_valid_for_comparison": False,
            },
        )
        record["success"] = True
        record["initialization_result"] = _serialize(result)
        return result, record
    except Exception as exc:
        record["exception"] = {"type": type(exc).__name__, "message": str(exc)}
        return finish_failure(OptimizationStatus.FAILED, "feasibility_solver_exception")
