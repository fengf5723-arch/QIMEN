"""Common contracts for optimization solver adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

from ..problem import OptimizationProblem
from ..types import OptimizationStatus, SolveResult


@dataclass(frozen=True)
class SolverCapability:
    """A conservative, machine-readable solver capability record."""

    name: str
    available: bool
    installed: bool
    version: str | None
    supports_lp: bool
    supports_mip: bool
    supports_duals: bool = False
    supports_native_sensitivity: bool = False
    commercial: bool = False
    adapter_implemented: bool = False
    reason: str = ""
    backends: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe capability payload."""
        payload = asdict(self)
        payload["backends"] = list(self.backends)
        return payload


class SolverAdapter(ABC):
    """Abstract boundary that prevents vendor objects leaking into the model."""

    name: str

    @abstractmethod
    def solve(
        self,
        problem: OptimizationProblem,
        solver_config: Mapping[str, Any],
        *,
        weights: Sequence[float] | None = None,
        normalized: bool = False,
    ) -> SolveResult:
        """Solve a problem and return only solver-neutral data."""


def unavailable_result(name: str, reason: str) -> SolveResult:
    """Build an explicit unavailable result without pretending a solve ran."""
    return SolveResult(
        status=OptimizationStatus.SOLVER_UNAVAILABLE,
        solver_name=name,
        solver_version=None,
        raw_status="solver_unavailable",
        warnings=[reason],
        metadata={"unavailable_reason": reason},
    )

