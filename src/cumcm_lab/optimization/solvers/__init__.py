"""Solver registry, exact adapters, and transparent fallback entry point."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..baselines import run_baseline
from ..problem import OptimizationProblem
from ..types import SolveResult
from .base import SolverAdapter, SolverCapability, unavailable_result
from .cvxpy_adapter import solve_convex_problem, solve_qp, solve_socp
from .enumeration import EnumerationAdapter, estimate_enumeration_size
from .highs_adapter import HighspyAdapter, solve_with_highspy
from .ortools_adapter import OrToolsAdapter, solve_cpsat_model, solve_with_ortools
from .pulp_adapter import PulpAdapter, solve_with_pulp
from .registry import (
    SolverRegistry,
    capabilities_as_dict,
    detect_solver_capabilities,
    detect_solvers,
    detected_solver_names,
    locate_matlab_executable,
)
from .scipy_adapter import (
    ScipyAdapter,
    ScipyLinprogAdapter,
    ScipyMilpAdapter,
    solve_with_scipy,
)


def solve(
    problem: OptimizationProblem,
    solver_config: Mapping[str, Any] | None = None,
    *,
    weights: Sequence[float] | None = None,
    normalized: bool = False,
) -> tuple[SolveResult, dict[str, Any]]:
    """Select and run a solver, returning result plus full selection evidence."""
    from ..selection import select_solver

    config = dict(solver_config or {})
    capabilities = detect_solver_capabilities()
    decision = select_solver(problem, config, capabilities)
    adapters: dict[str, SolverAdapter] = {
        "scipy_highs": ScipyLinprogAdapter(),
        "scipy_milp": ScipyMilpAdapter(),
        "highspy": HighspyAdapter(),
        "ortools": OrToolsAdapter(),
        "pulp": PulpAdapter(),
        "enumeration": EnumerationAdapter(),
    }
    if decision.selected == "baseline":
        baseline_config = config.get("baseline")
        if not isinstance(baseline_config, Mapping):
            baseline_config = {
                "method": config.get("baseline_method", "greedy"),
                "random_seed": config.get("random_seed", 20260726),
                "iterations": config.get("iterations", 1000),
                "values": config.get("baseline_values", {}),
            }
        result = run_baseline(
            problem,
            baseline_config,
            weights=weights,
            normalized=normalized,
        )
    elif decision.selected in adapters:
        result = adapters[decision.selected].solve(
            problem,
            config,
            weights=weights,
            normalized=normalized,
        )
    else:
        capability = capabilities.get(decision.selected)
        reason = (
            capability.reason
            if capability is not None
            else f"No adapter exists for {decision.selected}."
        )
        result = unavailable_result(decision.selected, reason)
    selection_metadata = decision.to_dict()
    selection_metadata["capabilities"] = capabilities_as_dict(capabilities)
    selection_metadata["solver_used"] = result.solver_name
    selection_metadata["status"] = result.status.value
    return result, selection_metadata


solve_problem = solve

__all__ = [
    "EnumerationAdapter",
    "HighspyAdapter",
    "OrToolsAdapter",
    "PulpAdapter",
    "ScipyAdapter",
    "ScipyLinprogAdapter",
    "ScipyMilpAdapter",
    "SolverAdapter",
    "SolverCapability",
    "SolverRegistry",
    "capabilities_as_dict",
    "detect_solver_capabilities",
    "detect_solvers",
    "detected_solver_names",
    "estimate_enumeration_size",
    "locate_matlab_executable",
    "solve",
    "solve_convex_problem",
    "solve_cpsat_model",
    "solve_problem",
    "solve_qp",
    "solve_socp",
    "solve_with_highspy",
    "solve_with_ortools",
    "solve_with_pulp",
    "solve_with_scipy",
]
