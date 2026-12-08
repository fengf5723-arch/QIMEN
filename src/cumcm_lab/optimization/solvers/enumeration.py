"""Exact exhaustive enumeration for small finite all-integer formulations."""

from __future__ import annotations

import itertools
import math
import time
from typing import Any, Mapping, Sequence

from ..problem import OptimizationProblem
from ..types import OptimizationStatus, SolveResult, VariableType
from ..validation import validate_solution
from .base import SolverAdapter


def estimate_enumeration_size(problem: OptimizationProblem) -> int | None:
    """Return domain cardinality, or ``None`` when enumeration is unsupported."""
    size = 1
    for variable in problem.variables:
        if variable.variable_type is VariableType.CONTINUOUS:
            return None
        lower = variable.effective_lower_bound
        upper = variable.effective_upper_bound
        if not math.isfinite(lower) or not math.isfinite(upper):
            return None
        first = math.ceil(lower)
        last = math.floor(upper)
        if first > last:
            return 0
        size *= last - first + 1
    return size


class EnumerationAdapter(SolverAdapter):
    """Enumerate small integer domains and prove optimality if fully explored."""

    name = "enumeration"

    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Exhaust a supported domain or return a transparent limit status."""
        limit = int(solver_config.get("enumeration_limit", 200_000))
        size = estimate_enumeration_size(problem)
        if size is None:
            return SolveResult(
                status=OptimizationStatus.SOLVER_UNAVAILABLE,
                solver_name=self.name,
                solver_version="stdlib",
                raw_status="unsupported_domain",
                warnings=[
                    "Enumeration requires finite bounds on every variable "
                    "and no continuous variables."
                ],
                metadata={"enumeration_limit": limit},
            )
        if size > limit:
            return SolveResult(
                status=OptimizationStatus.SOLVER_UNAVAILABLE,
                solver_name=self.name,
                solver_version="stdlib",
                raw_status="domain_too_large",
                warnings=[f"Enumeration size {size} exceeds configured limit {limit}."],
                metadata={"domain_size": size, "enumeration_limit": limit},
            )
        names = problem.variable_names
        domains = [
            range(
                math.ceil(variable.effective_lower_bound),
                math.floor(variable.effective_upper_bound) + 1,
            )
            for variable in problem.variables
        ]
        c, internal_constant, _ = problem.objective_vector(
            weights=weights,
            normalized=normalized,
        )
        start = time.perf_counter()
        time_limit = float(solver_config.get("time_limit_seconds", math.inf))
        best_values: dict[str, float] = {}
        best_internal = math.inf
        checked = 0
        feasible_count = 0
        exhausted = True
        for candidate in itertools.product(*domains):
            if time.perf_counter() - start > time_limit:
                exhausted = False
                break
            checked += 1
            values = {
                name: float(value)
                for name, value in zip(names, candidate, strict=True)
            }
            report = validate_solution(problem, values, weights=weights)
            if not report.feasible:
                continue
            feasible_count += 1
            score = internal_constant + sum(
                coefficient * value
                for coefficient, value in zip(c, candidate, strict=True)
            )
            if score < best_internal - 1e-12:
                best_internal = float(score)
                best_values = values
        runtime = time.perf_counter() - start
        if not best_values:
            status = (
                OptimizationStatus.INFEASIBLE
                if exhausted
                else OptimizationStatus.TIME_LIMIT
            )
            return SolveResult(
                status=status,
                solver_name=self.name,
                solver_version="stdlib",
                raw_status="exhausted_no_feasible" if exhausted else "time_limit_no_feasible",
                runtime_seconds=runtime,
                warnings=[] if exhausted else ["Enumeration stopped before exhausting the domain."],
                metadata={
                    "domain_size": size,
                    "candidates_checked": checked,
                    "feasible_candidates": feasible_count,
                    "enumeration_limit": limit,
                },
            )
        objective = problem.objective_value(best_values, weights=weights)
        status = (
            OptimizationStatus.OPTIMAL
            if exhausted
            else OptimizationStatus.TIME_LIMIT
        )
        return SolveResult(
            status=status,
            solver_name=self.name,
            solver_version="stdlib",
            raw_status="exhausted" if exhausted else "time_limit_with_incumbent",
            values=best_values,
            objective_value=objective,
            best_bound=objective if exhausted else None,
            absolute_gap=0.0 if exhausted else None,
            relative_gap=0.0 if exhausted else None,
            runtime_seconds=runtime,
            has_feasible_solution=True,
            proven_optimal=exhausted,
            warnings=(
                []
                if exhausted
                else ["Returned incumbent is feasible but not proven optimal."]
            ),
            metadata={
                "domain_size": size,
                "candidates_checked": checked,
                "feasible_candidates": feasible_count,
                "enumeration_limit": limit,
                "internal_minimization_value": best_internal,
                "objective_weights": list(weights) if weights is not None else None,
                "objective_normalized": normalized,
            },
        )
