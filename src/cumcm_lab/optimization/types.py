"""Shared optimization enums and solver-neutral result records."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class VariableType(str, Enum):
    """Supported decision-variable domains."""

    CONTINUOUS = "continuous"
    INTEGER = "integer"
    BINARY = "binary"


class ObjectiveSense(str, Enum):
    """Optimization direction."""

    MINIMIZE = "minimize"
    MAXIMIZE = "maximize"


class ConstraintSense(str, Enum):
    """Supported linear constraint relations."""

    LESS_EQUAL = "less_equal"
    EQUAL = "equal"
    GREATER_EQUAL = "greater_equal"


class OptimizationStatus(str, Enum):
    """Normalized statuses shared across solver adapters."""

    NOT_STARTED = "not_started"
    RUNNING = "running"
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    UNBOUNDED = "unbounded"
    TIME_LIMIT = "time_limit"
    ITERATION_LIMIT = "iteration_limit"
    NUMERICAL_ISSUE = "numerical_issue"
    SOLVER_UNAVAILABLE = "solver_unavailable"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass
class SolveResult:
    """A solver-neutral optimization result."""

    status: OptimizationStatus
    solver_name: str
    solver_version: str | None
    raw_status: str
    values: dict[str, float] = field(default_factory=dict)
    objective_value: float | None = None
    best_bound: float | None = None
    absolute_gap: float | None = None
    relative_gap: float | None = None
    runtime_seconds: float = 0.0
    node_count: int | None = None
    iteration_count: int | None = None
    warnings: list[str] = field(default_factory=list)
    has_feasible_solution: bool = False
    proven_optimal: bool = False
    dual_values: dict[str, float] = field(default_factory=dict)
    reduced_costs: dict[str, float] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload


@dataclass
class FeasibilityReport:
    """Independent checks over a candidate solution."""

    feasible: bool
    objective_value_recalculated: float | None
    objective_recalculation_error: float | None
    maximum_bound_violation: float
    maximum_integrality_violation: float
    maximum_constraint_violation: float
    variable_checks: list[dict[str, Any]]
    constraint_checks: list[dict[str, Any]]
    hard_constraint_violations: list[str]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return asdict(self)
