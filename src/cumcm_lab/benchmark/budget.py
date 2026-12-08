"""Competition-mode resource budget container (FAST / STANDARD / DEEP).

This module only defines the parameter container. All default values are
deliberately left as TBD_BY_ARCHITECT: the final numbers are an architecture
decision for the v0.8.0 core designer, not for engineering preparation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

TBD_BY_ARCHITECT = "TBD_BY_ARCHITECT"

BUDGET_LEVELS = ("FAST", "STANDARD", "DEEP")

_BUDGET_FIELDS = (
    "max_experiments",
    "max_solver_retries",
    "max_route_switches",
    "max_local_restarts",
    "max_validation_runs",
)


@dataclass(frozen=True)
class CompetitionBudget:
    """Resource budget parameters for one competition-mode level.

    Every parameter is ``None`` until the architect assigns a concrete
    value; ``None`` serializes as the string ``TBD_BY_ARCHITECT`` so that
    undecided budgets can never be mistaken for real limits.
    """

    level: str
    max_experiments: int | None = None
    max_solver_retries: int | None = None
    max_route_switches: int | None = None
    max_local_restarts: int | None = None
    max_validation_runs: int | None = None

    def __post_init__(self) -> None:
        if self.level not in BUDGET_LEVELS:
            raise ValueError(f"level must be one of {BUDGET_LEVELS}, got {self.level!r}")
        for name in _BUDGET_FIELDS:
            value = getattr(self, name)
            if value is not None and (not isinstance(value, int) or value < 0):
                raise ValueError(f"{name} must be a non-negative integer or None")

    @property
    def is_fully_specified(self) -> bool:
        """True only when the architect has assigned every parameter."""
        return all(getattr(self, name) is not None for name in _BUDGET_FIELDS)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"level": self.level}
        for name in _BUDGET_FIELDS:
            value = getattr(self, name)
            payload[name] = value if value is not None else TBD_BY_ARCHITECT
        return payload
