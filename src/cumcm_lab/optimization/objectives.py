"""Linear objective definitions."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping

from .expressions import LinearExpression
from .types import ObjectiveSense


@dataclass(frozen=True)
class LinearObjective:
    """One named optimization objective."""

    name: str
    expression: LinearExpression
    sense: ObjectiveSense
    weight: float = 1.0
    unit: str | None = None
    source: str = "configuration"
    normalization_min: float | None = None
    normalization_max: float | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.weight, bool)
            or not isinstance(self.weight, (int, float))
            or not math.isfinite(float(self.weight))
            or float(self.weight) <= 0.0
        ):
            raise ValueError("LinearObjective weight must be a finite positive number.")

    def value(self, values: Mapping[str, float]) -> float:
        """Evaluate the objective in its original unit."""
        return self.expression.evaluate(values)
