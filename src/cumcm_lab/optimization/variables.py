"""Decision-variable definitions."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .types import VariableType


@dataclass(frozen=True)
class DecisionVariable:
    """A scalar decision variable in the solver-independent model."""

    name: str
    variable_type: VariableType = VariableType.CONTINUOUS
    lower_bound: float | None = 0.0
    upper_bound: float | None = None
    index: str | None = None
    symbol: str | None = None
    unit: str | None = None
    meaning: str = ""
    include_in_paper: bool = True
    source: str = "configuration"

    def __post_init__(self) -> None:
        if not self.name or not self.name.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"Unsafe or empty variable name: {self.name!r}")
        for label, value in (
            ("lower_bound", self.lower_bound),
            ("upper_bound", self.upper_bound),
        ):
            if value is not None and not math.isfinite(float(value)):
                raise ValueError(f"{self.name}.{label} must be finite or null.")
        if (
            self.lower_bound is not None
            and self.upper_bound is not None
            and self.lower_bound > self.upper_bound
        ):
            raise ValueError(f"{self.name} has lower_bound > upper_bound.")
        if self.variable_type is VariableType.BINARY:
            if self.lower_bound is not None and self.lower_bound < 0:
                raise ValueError(f"Binary variable {self.name} cannot have a negative lower bound.")
            if self.upper_bound is not None and self.upper_bound > 1:
                raise ValueError(f"Binary variable {self.name} cannot exceed one.")

    @property
    def effective_lower_bound(self) -> float:
        """Return a finite lower bound when the domain supplies one."""
        if self.variable_type is VariableType.BINARY:
            return max(0.0, float(self.lower_bound or 0.0))
        return -math.inf if self.lower_bound is None else float(self.lower_bound)

    @property
    def effective_upper_bound(self) -> float:
        """Return a finite or infinite upper bound."""
        if self.variable_type is VariableType.BINARY:
            return min(1.0, float(self.upper_bound if self.upper_bound is not None else 1.0))
        return math.inf if self.upper_bound is None else float(self.upper_bound)
