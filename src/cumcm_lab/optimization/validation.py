"""Independent feasibility, integrality, and objective-value verification."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any, Mapping

from .problem import OptimizationProblem
from .types import ConstraintSense, FeasibilityReport, VariableType


def validate_problem_level_residual(
    candidate: Mapping[str, float],
    residual_evaluator: Callable[[Mapping[str, float]], Sequence[float]],
    *,
    parameter_bounds: Mapping[str, tuple[float, float]] | None = None,
    residual_tolerance: float = 1e-7,
    plausibility_checks: Mapping[str, Callable[[Mapping[str, float]], bool]] | None = None,
) -> dict[str, Any]:
    """Check a candidate through a separately authored problem-level residual.

    The evaluator is intentionally supplied by the case or problem definition.
    This helper does not accept a solver constraint object and does not know how
    the candidate was produced.
    """
    normalized = {str(name): float(value) for name, value in candidate.items()}
    try:
        residuals = [float(value) for value in residual_evaluator(normalized)]
    except Exception as exc:
        return {
            "passed": False,
            "residual_count": 0,
            "residual_vector": None,
            "residual_max": None,
            "residual_l2": None,
            "parameter_checks": [],
            "plausibility_checks": [],
            "error": f"{type(exc).__name__}: {exc}",
            "information_class": "INDEPENDENT_PROBLEM_RECOMPUTATION",
        }
    finite = bool(residuals) and all(math.isfinite(value) for value in residuals)
    residual_max = max((abs(value) for value in residuals), default=math.inf)
    residual_l2 = math.sqrt(sum(value * value for value in residuals)) if finite else math.inf
    parameter_reports: list[dict[str, Any]] = []
    for name, bounds in (parameter_bounds or {}).items():
        value = normalized.get(name, math.nan)
        lower, upper = map(float, bounds)
        passed = math.isfinite(value) and lower <= value <= upper
        parameter_reports.append(
            {
                "name": name,
                "value": value,
                "lower": lower,
                "upper": upper,
                "passed": passed,
            }
        )
    plausibility_reports: list[dict[str, Any]] = []
    for name, check in (plausibility_checks or {}).items():
        try:
            passed = bool(check(normalized))
            error = None
        except Exception as exc:
            passed = False
            error = f"{type(exc).__name__}: {exc}"
        plausibility_reports.append({"name": name, "passed": passed, "error": error})
    passed = (
        finite
        and residual_max <= float(residual_tolerance)
        and all(bool(item["passed"]) for item in parameter_reports)
        and all(bool(item["passed"]) for item in plausibility_reports)
    )
    return {
        "passed": passed,
        "residual_count": len(residuals),
        "residual_vector": residuals,
        "residual_max": residual_max if finite else None,
        "residual_l2": residual_l2 if finite else None,
        "residual_tolerance": float(residual_tolerance),
        "parameter_checks": parameter_reports,
        "plausibility_checks": plausibility_reports,
        "error": None,
        "information_class": "INDEPENDENT_PROBLEM_RECOMPUTATION",
    }


def validate_solution(
    problem: OptimizationProblem,
    values: Mapping[str, float],
    *,
    reported_objective: float | None = None,
    weights: Sequence[float] | None = None,
    feasibility_tolerance: float = 1e-7,
    integrality_tolerance: float = 1e-6,
) -> FeasibilityReport:
    """Independently check a candidate solution without trusting solver status."""
    variable_checks: list[dict[str, object]] = []
    constraint_checks: list[dict[str, object]] = []
    hard_violations: list[str] = []
    maximum_bound = 0.0
    maximum_integrality = 0.0
    missing = [variable.name for variable in problem.variables if variable.name not in values]
    if missing:
        hard_violations.extend(f"missing_variable:{name}" for name in missing)
    normalized: dict[str, float] = {}
    for variable in problem.variables:
        value = float(values.get(variable.name, math.nan))
        normalized[variable.name] = value
        if not math.isfinite(value):
            bound_violation = math.inf
            integrality_violation = math.inf
        else:
            lower = variable.effective_lower_bound
            upper = variable.effective_upper_bound
            bound_violation = max(0.0, lower - value, value - upper)
            integrality_violation = (
                abs(value - round(value))
                if variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}
                else 0.0
            )
        maximum_bound = max(maximum_bound, bound_violation)
        maximum_integrality = max(maximum_integrality, integrality_violation)
        passed = (
            bound_violation <= feasibility_tolerance
            and integrality_violation <= integrality_tolerance
        )
        if not passed:
            hard_violations.append(f"variable:{variable.name}")
        variable_checks.append(
            {
                "name": variable.name,
                "value": value,
                "type": variable.variable_type.value,
                "lower_bound": variable.lower_bound,
                "upper_bound": variable.upper_bound,
                "bound_violation": bound_violation,
                "integrality_violation": integrality_violation,
                "passed": passed,
            }
        )
    maximum_constraint = 0.0
    if all(math.isfinite(value) for value in normalized.values()):
        for constraint in problem.constraints:
            lhs = constraint.lhs(normalized)
            rhs = float(constraint.rhs)
            if constraint.sense is ConstraintSense.LESS_EQUAL:
                slack = float(rhs - lhs)
                violation = max(0.0, float(lhs - rhs))
            elif constraint.sense is ConstraintSense.GREATER_EQUAL:
                slack = float(lhs - rhs)
                violation = max(0.0, float(rhs - lhs))
            else:
                violation = abs(float(lhs - rhs))
                slack = -violation
            maximum_constraint = max(maximum_constraint, violation)
            passed = violation <= feasibility_tolerance
            if constraint.hard and not passed:
                hard_violations.append(f"constraint:{constraint.name}")
            constraint_checks.append(
                {
                    "name": constraint.name,
                    "sense": constraint.sense.value,
                    "lhs": lhs,
                    "rhs": constraint.rhs,
                    "slack": slack,
                    "violation": violation,
                    "hard": constraint.hard,
                    "binding": abs(slack) <= feasibility_tolerance,
                    "passed": passed,
                    "unit": constraint.unit,
                }
            )
        recalculated = problem.objective_value(normalized, weights=weights)
    else:
        recalculated = None
        maximum_constraint = math.inf
    reported_finite = reported_objective is None or math.isfinite(float(reported_objective))
    recalculated_finite = recalculated is None or math.isfinite(recalculated)
    if not reported_finite:
        hard_violations.append("objective_nonfinite:reported")
    if not recalculated_finite:
        hard_violations.append("objective_nonfinite:recalculated")
    objective_error = (
        None
        if (reported_objective is None or recalculated is None
            or not reported_finite or not recalculated_finite)
        else abs(float(reported_objective) - recalculated)
    )
    if objective_error is not None and objective_error > feasibility_tolerance:
        hard_violations.append("objective_recalculation")
    feasible = (
        not hard_violations
        and maximum_bound <= feasibility_tolerance
        and maximum_integrality <= integrality_tolerance
        and maximum_constraint <= feasibility_tolerance
    )
    return FeasibilityReport(
        feasible=feasible,
        objective_value_recalculated=recalculated,
        objective_recalculation_error=objective_error,
        maximum_bound_violation=maximum_bound,
        maximum_integrality_violation=maximum_integrality,
        maximum_constraint_violation=maximum_constraint,
        variable_checks=variable_checks,
        constraint_checks=constraint_checks,
        hard_constraint_violations=hard_violations,
    )


def diagnose_infeasibility(problem: OptimizationProblem) -> dict[str, object]:
    """Return transparent basic diagnostics, explicitly not a strict IIS."""
    findings: list[dict[str, str]] = []
    lower_bounds = {
        variable.name: [variable.effective_lower_bound, "变量下界"]
        for variable in problem.variables
    }
    upper_bounds = {
        variable.name: [variable.effective_upper_bound, "变量上界"]
        for variable in problem.variables
    }
    for variable in problem.variables:
        if (
            variable.lower_bound is not None
            and variable.upper_bound is not None
            and variable.lower_bound > variable.upper_bound
        ):
            findings.append(
                {
                    "kind": "bound_conflict",
                    "subject": variable.name,
                    "message": "变量下界大于上界",
                }
            )
    for constraint in problem.constraints:
        if not constraint.hard:
            continue
        coefficients = [
            (name, float(value))
            for name, value in constraint.expression.coefficients.items()
            if abs(float(value)) > 1e-12
        ]
        if len(coefficients) != 1:
            continue
        variable_name, coefficient = coefficients[0]
        boundary = (
            float(constraint.rhs) - float(constraint.expression.constant)
        ) / coefficient
        lower_candidate: float | None = None
        upper_candidate: float | None = None
        if constraint.sense is ConstraintSense.EQUAL:
            lower_candidate = boundary
            upper_candidate = boundary
        elif constraint.sense is ConstraintSense.LESS_EQUAL:
            if coefficient > 0:
                upper_candidate = boundary
            else:
                lower_candidate = boundary
        elif coefficient > 0:
            lower_candidate = boundary
        else:
            upper_candidate = boundary
        if (
            lower_candidate is not None
            and lower_candidate > float(lower_bounds[variable_name][0])
        ):
            lower_bounds[variable_name] = [lower_candidate, constraint.name]
        if (
            upper_candidate is not None
            and upper_candidate < float(upper_bounds[variable_name][0])
        ):
            upper_bounds[variable_name] = [upper_candidate, constraint.name]
    for variable in problem.variables:
        lower, lower_source = lower_bounds[variable.name]
        upper, upper_source = upper_bounds[variable.name]
        if float(lower) > float(upper) + 1e-9:
            findings.append(
                {
                    "kind": "single_variable_constraint_conflict",
                    "subject": variable.name,
                    "message": (
                        f"`{lower_source}` 推导下界 {float(lower):.12g}，"
                        f"`{upper_source}` 推导上界 {float(upper):.12g}，"
                        "二者冲突"
                    ),
                }
            )
    parameters = problem.metadata.get("data_parameters", {})
    if isinstance(parameters, dict):
        supply = parameters.get("supply")
        demand = parameters.get("demand")
        if isinstance(supply, list) and isinstance(demand, list):
            try:
                if sum(map(float, demand)) > sum(map(float, supply)) + 1e-9:
                    findings.append(
                        {
                            "kind": "aggregate_capacity",
                            "subject": "supply/demand",
                            "message": "总需求超过总供应",
                        }
                    )
            except (TypeError, ValueError):
                pass
    if not findings:
        findings.append(
            {
                "kind": "constraint_conflict_candidate",
                "subject": "model",
                "message": "未发现简单聚合冲突；建议逐组启用约束或使用松弛变量定位",
            }
        )
    return {
        "diagnostic_type": "basic_non_iis",
        "strict_iis": False,
        "findings": findings,
        "limitations": [
            "当前诊断不是严格 IIS",
            "只有求解器实际支持冲突提取时才能报告 IIS",
        ],
    }
