"""Compact solver-independent LP/MILP modeling primitives and spec loader."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


class VariableType(str, Enum):
    CONTINUOUS = "continuous"; INTEGER = "integer"; BINARY = "binary"


class ConstraintSense(str, Enum):
    LESS_EQUAL = "less_equal"; GREATER_EQUAL = "greater_equal"; EQUAL = "equal"


class ObjectiveSense(str, Enum):
    MINIMIZE = "minimize"; MAXIMIZE = "maximize"


class OptimizationStatus(str, Enum):
    OPTIMAL = "optimal"; FEASIBLE = "feasible"; INFEASIBLE = "infeasible"; UNBOUNDED = "unbounded"
    TIME_LIMIT = "time_limit"; ITERATION_LIMIT = "iteration_limit"; FAILED = "failed"; UNAVAILABLE = "unavailable"


_SENSE = {"<=": ConstraintSense.LESS_EQUAL, "le": ConstraintSense.LESS_EQUAL, "less_equal": ConstraintSense.LESS_EQUAL,
          ">=": ConstraintSense.GREATER_EQUAL, "ge": ConstraintSense.GREATER_EQUAL, "greater_equal": ConstraintSense.GREATER_EQUAL,
          "==": ConstraintSense.EQUAL, "=": ConstraintSense.EQUAL, "eq": ConstraintSense.EQUAL, "equal": ConstraintSense.EQUAL}
_OBJ = {"min": ObjectiveSense.MINIMIZE, "minimize": ObjectiveSense.MINIMIZE, "max": ObjectiveSense.MAXIMIZE, "maximize": ObjectiveSense.MAXIMIZE}


@dataclass(frozen=True)
class DecisionVariable:
    name: str
    variable_type: VariableType = VariableType.CONTINUOUS
    lower_bound: float | None = 0.0
    upper_bound: float | None = None
    unit: str = ""

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Variable name must be non-empty.")
        if not isinstance(self.variable_type, VariableType):
            object.__setattr__(self, "variable_type", VariableType(str(self.variable_type).lower()))
        if (self.lower_bound is not None and not math.isfinite(float(self.lower_bound))) or (self.upper_bound is not None and not math.isfinite(float(self.upper_bound))):
            raise ValueError(f"Non-finite bound on {self.name}")

    @property
    def effective_lower_bound(self) -> float:
        lb = -math.inf if self.lower_bound is None else float(self.lower_bound)
        return max(0.0, lb) if self.variable_type is VariableType.BINARY else lb

    @property
    def effective_upper_bound(self) -> float:
        ub = math.inf if self.upper_bound is None else float(self.upper_bound)
        return min(1.0, ub) if self.variable_type is VariableType.BINARY else ub


@dataclass(frozen=True)
class LinearExpression:
    coefficients: Mapping[str, float]
    constant: float = 0.0

    def __post_init__(self) -> None:
        clean = {str(k): float(v) for k, v in self.coefficients.items()}
        if any(not math.isfinite(v) for v in clean.values()) or not math.isfinite(float(self.constant)):
            raise ValueError("LinearExpression must have finite values.")
        object.__setattr__(self, "coefficients", clean)
        object.__setattr__(self, "constant", float(self.constant))

    def evaluate(self, values: Mapping[str, float]) -> float:
        return float(self.constant + sum(c * float(values[k]) for k, c in self.coefficients.items()))


@dataclass(frozen=True)
class LinearConstraint:
    name: str; expression: LinearExpression; sense: ConstraintSense; rhs: float
    hard: bool = True; penalty: float = 0.0; unit: str = ""

    def __post_init__(self) -> None:
        if not self.name or not math.isfinite(float(self.rhs)):
            raise ValueError("Constraint requires non-empty name and finite rhs.")
        if not isinstance(self.sense, ConstraintSense):
            object.__setattr__(self, "sense", _SENSE[str(self.sense).strip().lower()])
        object.__setattr__(self, "rhs", float(self.rhs))
        object.__setattr__(self, "penalty", float(self.penalty))

    def lhs(self, values: Mapping[str, float]) -> float:
        return self.expression.evaluate(values)


@dataclass(frozen=True)
class LinearObjective:
    name: str; expression: LinearExpression; sense: ObjectiveSense = ObjectiveSense.MINIMIZE
    weight: float = 1.0; unit: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.sense, ObjectiveSense):
            object.__setattr__(self, "sense", _OBJ[str(self.sense).strip().lower()])
        object.__setattr__(self, "weight", float(self.weight))

    def value(self, values: Mapping[str, float]) -> float:
        return self.expression.evaluate(values)


@dataclass
class OptimizationProblem:
    name: str; variables: list[DecisionVariable]; objectives: list[LinearObjective]; constraints: list[LinearConstraint]
    question_id: str = "Q1"; task_type: str = "linear_programming"; metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.variables or not self.objectives:
            raise ValueError("Need >= 1 variable and >= 1 objective.")
        names = [v.name for v in self.variables]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate variable names.")
        known = set(names)
        c_names = [c.name for c in self.constraints]
        if len(c_names) != len(set(c_names)):
            raise ValueError("Duplicate constraint names.")
        for item in [*self.objectives, *self.constraints]:
            unk = set(item.expression.coefficients) - known
            if unk:
                raise ValueError(f"{item.name} references unknown variable(s): {sorted(unk)}")

    @property
    def variable_names(self) -> list[str]: return [v.name for v in self.variables]
    @property
    def has_integer_variables(self) -> bool: return any(v.variable_type in {VariableType.INTEGER, VariableType.BINARY} for v in self.variables)
    @property
    def primary_objective(self) -> LinearObjective: return self.objectives[0]

    def objective_value(self, values: Mapping[str, float], *, weights: Sequence[float] | None = None) -> float:
        if weights is None and len(self.objectives) == 1:
            return self.primary_objective.value(values)
        w = [o.weight for o in self.objectives] if weights is None else [float(x) for x in weights]
        if len(w) != len(self.objectives) or any(not math.isfinite(x) or x < 0 for x in w):
            raise ValueError("Invalid objective weights.")
        ps = self.primary_objective.sense
        return float(sum(wi * (1.0 if o.sense is ps else -1.0) * o.value(values) for wi, o in zip(w, self.objectives, strict=True)))

    def objective_vector(self, *, weights: Sequence[float] | None = None) -> tuple[list[float], float, ObjectiveSense]:
        w = ([1.0] if len(self.objectives) == 1 else [o.weight for o in self.objectives]) if weights is None else [float(x) for x in weights]
        if len(w) != len(self.objectives) or any(not math.isfinite(x) or x < 0 for x in w):
            raise ValueError("Invalid objective weights.")
        cs, const = {n: 0.0 for n in self.variable_names}, 0.0
        for wi, o in zip(w, self.objectives, strict=True):
            s = 1.0 if o.sense is ObjectiveSense.MINIMIZE else -1.0
            const += wi * s * o.expression.constant
            for k, v in o.expression.coefficients.items(): cs[k] += wi * s * v
        return [cs[n] for n in self.variable_names], const, ObjectiveSense.MINIMIZE


@dataclass
class FeasibilityReport:
    feasible: bool; objective_recalculated: float | None; objective_error: float | None
    max_bound_violation: float; max_integrality_violation: float; max_constraint_violation: float
    hard_violations: list[str]; soft_violations: list[str]
    variable_checks: list[dict[str, Any]]; constraint_checks: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "feasible": self.feasible, "objective_recalculated": self.objective_recalculated, "objective_error": self.objective_error,
            "max_bound_violation": self.max_bound_violation if math.isfinite(self.max_bound_violation) else None,
            "max_integrality_violation": self.max_integrality_violation if math.isfinite(self.max_integrality_violation) else None,
            "max_constraint_violation": self.max_constraint_violation if math.isfinite(self.max_constraint_violation) else None,
            "hard_violations": list(self.hard_violations), "soft_violations": list(self.soft_violations),
            "variable_checks": self.variable_checks, "constraint_checks": self.constraint_checks,
        }


@dataclass
class SolveResult:
    status: OptimizationStatus; solver_name: str; values: dict[str, float] = field(default_factory=dict)
    objective_value: float | None = None; best_bound: float | None = None
    absolute_gap: float | None = None; relative_gap: float | None = None
    runtime_seconds: float = 0.0; feasible: bool = False; proven_optimal: bool = False
    verification: FeasibilityReport | None = None; warnings: list[str] = field(default_factory=list)
    raw_status: str = ""; metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value, "solver_name": self.solver_name, "values": dict(self.values),
            "objective_value": self.objective_value, "best_bound": self.best_bound,
            "absolute_gap": self.absolute_gap, "relative_gap": self.relative_gap,
            "runtime_seconds": self.runtime_seconds, "feasible": self.feasible, "proven_optimal": self.proven_optimal,
            "verification": None if self.verification is None else self.verification.to_dict(),
            "warnings": list(self.warnings), "raw_status": self.raw_status, "metadata": dict(self.metadata),
        }


def problem_from_spec(spec: OptimizationProblem | Mapping[str, Any]) -> OptimizationProblem:
    """Build OptimizationProblem from a compact dict/JSON specification."""
    if isinstance(spec, OptimizationProblem):
        return spec
    rv = spec.get("variables")
    items = [({"name": k, **(v if isinstance(v, Mapping) else {})}) for k, v in rv.items()] if isinstance(rv, Mapping) else list(rv or [])
    variables = [DecisionVariable(str(d["name"]), VariableType(str(d.get("type", "continuous")).lower()), d.get("lower", d.get("lower_bound", 0.0)), d.get("upper", d.get("upper_bound"))) for d in items]
    ro = spec.get("objectives") or ([spec["objective"]] if "objective" in spec else [])
    objectives = [LinearObjective(str(o.get("name", f"obj_{i}")), LinearExpression(o.get("coefficients", o.get("expression", {}).get("coefficients", {})), o.get("constant", o.get("expression", {}).get("constant", 0.0))), _OBJ[str(o.get("sense", "minimize")).strip().lower()], float(o.get("weight", 1.0))) for i, o in enumerate(ro)]
    rc = spec.get("constraints", [])
    if isinstance(rc, Mapping) and "groups" in rc: rc = rc["groups"]
    constraints = [LinearConstraint(str(c.get("name", f"c_{i}")), LinearExpression((e := c.get("expression") if isinstance(c.get("expression"), Mapping) else c).get("coefficients", {}), e.get("constant", 0.0)), _SENSE[str(c.get("sense", c.get("type", "<="))).strip().lower()], float(c.get("rhs", 0.0)), bool(c.get("hard", True)), float(c.get("penalty", 0.0))) for i, c in enumerate(rc)]
    return OptimizationProblem(str(spec.get("name", "optimization_problem")), variables, objectives, constraints, str(spec.get("question_id", "Q1")), str(spec.get("task_type", "linear_programming")), dict(spec.get("metadata", {})))
