"""Solver-independent linear optimization problem representation."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from .constraints import LinearConstraint
from .expressions import LinearExpression
from .objectives import LinearObjective
from .types import ObjectiveSense, VariableType
from .variables import DecisionVariable


@dataclass
class OptimizationProblem:
    """A linear, integer, binary, or mixed-integer optimization problem."""

    name: str
    question_id: str
    task_type: str
    variables: list[DecisionVariable]
    objectives: list[LinearObjective]
    constraints: list[LinearConstraint]
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.variables:
            raise ValueError("Optimization problem requires at least one decision variable.")
        if not self.objectives:
            raise ValueError("Optimization problem requires at least one objective.")
        names = self.variable_names
        if len(names) != len(set(names)):
            raise ValueError("Decision variable names must be unique.")
        known = set(names)
        for objective in self.objectives:
            unknown = set(objective.expression.coefficients) - known
            if unknown:
                raise ValueError(
                    f"Objective {objective.name} references unknown variables: "
                    f"{', '.join(sorted(unknown))}"
                )
        constraint_names = [constraint.name for constraint in self.constraints]
        if len(constraint_names) != len(set(constraint_names)):
            raise ValueError("Constraint names must be unique.")
        for constraint in self.constraints:
            unknown = set(constraint.expression.coefficients) - known
            if unknown:
                raise ValueError(
                    f"Constraint {constraint.name} references unknown variables: "
                    f"{', '.join(sorted(unknown))}"
                )

    @property
    def variable_names(self) -> list[str]:
        """Return the stable solver column order."""
        return [variable.name for variable in self.variables]

    @property
    def has_integer_variables(self) -> bool:
        """Return whether integer-domain solving is required."""
        return any(
            variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}
            for variable in self.variables
        )

    @property
    def integer_variable_count(self) -> int:
        """Count integer and binary variables."""
        return sum(
            variable.variable_type in {VariableType.INTEGER, VariableType.BINARY}
            for variable in self.variables
        )

    @property
    def binary_variable_count(self) -> int:
        """Count binary variables."""
        return sum(variable.variable_type is VariableType.BINARY for variable in self.variables)

    @property
    def nonzero_count(self) -> int:
        """Count non-zero objective and constraint coefficients."""
        return sum(
            coefficient != 0.0
            for objective in self.objectives
            for coefficient in objective.expression.coefficients.values()
        ) + sum(
            coefficient != 0.0
            for constraint in self.constraints
            for coefficient in constraint.expression.coefficients.values()
        )

    @property
    def primary_objective(self) -> LinearObjective:
        """Return the first objective, used for single-objective reporting."""
        return self.objectives[0]

    def objective_value(
        self,
        values: Mapping[str, float],
        *,
        weights: Sequence[float] | None = None,
    ) -> float:
        """Evaluate the configured single or weighted objective."""
        if weights is None:
            if len(self.objectives) == 1:
                return self.primary_objective.value(values)
            weights = [objective.weight for objective in self.objectives]
        if len(weights) != len(self.objectives):
            raise ValueError("Objective weight count does not match objective count.")
        for weight in weights:
            if isinstance(weight, bool) or not math.isfinite(float(weight)) or float(weight) < 0.0:
                raise ValueError("Objective scalarization weights must be finite and non-negative.")
        primary_sense = self.primary_objective.sense
        return float(
            sum(
                weight
                * (1.0 if objective.sense is primary_sense else -1.0)
                * objective.value(values)
                for weight, objective in zip(weights, self.objectives, strict=True)
            )
        )

    def objective_vector(
        self,
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> tuple[list[float], float, ObjectiveSense]:
        """Return a combined coefficient vector, constant, and minimization direction."""
        if weights is None:
            weights = (
                [1.0]
                if len(self.objectives) == 1
                else [objective.weight for objective in self.objectives]
            )
        if len(weights) != len(self.objectives):
            raise ValueError("Objective weight count does not match objective count.")
        for weight in weights:
            if isinstance(weight, bool) or not math.isfinite(float(weight)) or float(weight) < 0.0:
                raise ValueError("Objective scalarization weights must be finite and non-negative.")
        coefficients = {name: 0.0 for name in self.variable_names}
        constant = 0.0
        for weight, objective in zip(weights, self.objectives, strict=True):
            scale = 1.0
            if normalized:
                low = objective.normalization_min
                high = objective.normalization_max
                if low is None or high is None or high <= low:
                    raise ValueError(
                        f"Objective {objective.name} needs valid normalization_min/max."
                    )
                scale = high - low
            direction = 1.0 if objective.sense is ObjectiveSense.MINIMIZE else -1.0
            factor = float(weight) * direction / scale
            constant += factor * objective.expression.constant
            for name, value in objective.expression.coefficients.items():
                coefficients[name] += factor * float(value)
        return (
            [coefficients[name] for name in self.variable_names],
            constant,
            ObjectiveSense.MINIMIZE,
        )

    def _shallow_clone(
        self,
        *,
        variables: list[DecisionVariable] | None = None,
        objectives: list[LinearObjective] | None = None,
        constraints: list[LinearConstraint] | None = None,
    ) -> "OptimizationProblem":
        """Clone problem container without re-validating or copying unchanged frozen items."""
        cloned = object.__new__(OptimizationProblem)
        cloned.name = self.name
        cloned.question_id = self.question_id
        cloned.task_type = self.task_type
        cloned.variables = list(self.variables) if variables is None else variables
        cloned.objectives = list(self.objectives) if objectives is None else objectives
        cloned.constraints = list(self.constraints) if constraints is None else constraints
        cloned.metadata = copy.deepcopy(self.metadata)
        return cloned

    def with_constraint_rhs(self, name: str, rhs: float) -> "OptimizationProblem":
        """Return a copy with one RHS replaced without deep-copying unchanged constraints."""
        found = False
        new_constraints: list[LinearConstraint] = []
        for constraint in self.constraints:
            if constraint.name == name:
                new_constraints.append(replace(constraint, rhs=float(rhs)))
                found = True
            else:
                new_constraints.append(constraint)
        if not found:
            raise KeyError(f"Unknown constraint for sensitivity analysis: {name}")
        return self._shallow_clone(constraints=new_constraints)

    def with_objective_coefficient(
        self,
        objective_name: str,
        variable_name: str,
        coefficient: float,
    ) -> "OptimizationProblem":
        """Return a copy with one objective coefficient replaced."""
        known_vars = {variable.name for variable in self.variables}
        updated: list[LinearObjective] = []
        found = False
        for objective in self.objectives:
            if objective.name != objective_name:
                updated.append(objective)
                continue
            if variable_name not in known_vars:
                raise KeyError(f"Unknown variable for sensitivity analysis: {variable_name}")
            values = dict(objective.expression.coefficients)
            values[variable_name] = float(coefficient)
            updated.append(
                replace(
                    objective,
                    expression=LinearExpression(
                        values,
                        objective.expression.constant,
                    ),
                )
            )
            found = True
        if not found:
            raise KeyError(f"Unknown objective for sensitivity analysis: {objective_name}")
        return self._shallow_clone(objectives=updated)

    def with_perturbations(
        self,
        *,
        constraint_rhs: Mapping[str, float] | None = None,
        objective_coefficients: Mapping[str, Mapping[str, float]] | None = None,
    ) -> "OptimizationProblem":
        """Apply batch RHS and objective-coefficient perturbations in a single pass."""
        rhs_map = {str(k): float(v) for k, v in (constraint_rhs or {}).items()}
        obj_map = {
            str(obj_name): {str(var_name): float(coeff) for var_name, coeff in var_dict.items()}
            for obj_name, var_dict in (objective_coefficients or {}).items()
        }
        known_constraints = {c.name for c in self.constraints}
        for name in rhs_map:
            if name not in known_constraints:
                raise KeyError(f"Unknown constraint for sensitivity analysis: {name}")
        known_vars = {v.name for v in self.variables}
        known_objs = {o.name for o in self.objectives}
        for obj_name, var_dict in obj_map.items():
            if obj_name not in known_objs:
                raise KeyError(f"Unknown objective for sensitivity analysis: {obj_name}")
            for var_name in var_dict:
                if var_name not in known_vars:
                    raise KeyError(f"Unknown variable for sensitivity analysis: {var_name}")
        new_constraints = (
            [replace(c, rhs=rhs_map[c.name]) if c.name in rhs_map else c for c in self.constraints]
            if rhs_map
            else list(self.constraints)
        )
        new_objectives: list[LinearObjective] = []
        for obj in self.objectives:
            if obj.name not in obj_map:
                new_objectives.append(obj)
                continue
            values = dict(obj.expression.coefficients)
            values.update(obj_map[obj.name])
            new_objectives.append(
                replace(
                    obj,
                    expression=LinearExpression(values, obj.expression.constant),
                )
            )
        return self._shallow_clone(objectives=new_objectives, constraints=new_constraints)
