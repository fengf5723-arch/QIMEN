"""Linear constraint definitions and residual calculations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .expressions import LinearExpression
from .types import ConstraintSense


@dataclass(frozen=True)
class LinearConstraint:
    """A labelled hard or soft linear constraint."""

    name: str
    expression: LinearExpression
    sense: ConstraintSense
    rhs: float
    hard: bool = True
    unit: str | None = None
    meaning: str = ""
    source: str = "configuration"
    big_m: float | None = None
    big_m_basis: str | None = None

    def lhs(self, values: Mapping[str, float]) -> float:
        """Evaluate the left-hand side."""
        return self.expression.evaluate(values)

    def slack(self, values: Mapping[str, float]) -> float:
        """Return signed slack; non-negative means satisfied for inequalities."""
        lhs = self.lhs(values)
        if self.sense is ConstraintSense.LESS_EQUAL:
            return float(self.rhs - lhs)
        if self.sense is ConstraintSense.GREATER_EQUAL:
            return float(lhs - self.rhs)
        return float(-abs(lhs - self.rhs))

    def violation(self, values: Mapping[str, float]) -> float:
        """Return non-negative violation magnitude."""
        lhs = self.lhs(values)
        if self.sense is ConstraintSense.LESS_EQUAL:
            return max(0.0, float(lhs - self.rhs))
        if self.sense is ConstraintSense.GREATER_EQUAL:
            return max(0.0, float(self.rhs - lhs))
        return abs(float(lhs - self.rhs))
