"""Linear expressions independent of any solver API."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping, Sequence


@dataclass(frozen=True)
class LinearExpression:
    """A named-coefficient linear expression plus a constant."""

    coefficients: dict[str, float] = field(default_factory=dict)
    constant: float = 0.0

    def __post_init__(self) -> None:
        if not math.isfinite(float(self.constant)):
            raise ValueError("Linear-expression constant must be finite.")
        for name, coefficient in self.coefficients.items():
            if not name or not math.isfinite(float(coefficient)):
                raise ValueError(f"Invalid coefficient for {name!r}.")

    def evaluate(self, values: Mapping[str, float]) -> float:
        """Evaluate using explicit decision values."""
        missing = [name for name in self.coefficients if name not in values]
        if missing:
            raise KeyError(f"Missing decision value(s): {', '.join(sorted(missing))}")
        return float(
            self.constant
            + sum(
                float(coefficient) * float(values[name])
                for name, coefficient in self.coefficients.items()
            )
        )

    def vector(self, variable_names: Sequence[str]) -> list[float]:
        """Return coefficients aligned to a stable variable order."""
        return [float(self.coefficients.get(name, 0.0)) for name in variable_names]
