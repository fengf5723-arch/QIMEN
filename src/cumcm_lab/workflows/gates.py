"""Composable common evidence gates; domain gates remain outside this module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from .context import WorkflowContext
from .evidence import EvidenceRegistry


@dataclass(frozen=True, slots=True)
class GateResult:
    """One common or domain gate decision."""

    name: str
    passed: bool
    messages: tuple[str, ...] = ()


class EvidenceGate(Protocol):
    """Evaluate a domain-neutral evidence condition."""

    def evaluate(
        self,
        context: WorkflowContext,
        evidence: EvidenceRegistry,
    ) -> GateResult:
        """Return a deterministic gate result."""


@dataclass(frozen=True, slots=True)
class FileIntegrityGate:
    """Require every registered evidence file to exist and match its hash."""

    name: str = "file_integrity"

    def evaluate(
        self,
        context: WorkflowContext,
        evidence: EvidenceRegistry,
    ) -> GateResult:
        failures = evidence.verify(context.project_path)
        return GateResult(self.name, not failures, tuple(failures))


@dataclass(frozen=True, slots=True)
class CompositeEvidenceGate:
    """Combine independent gates without knowing domain semantics."""

    gates: Sequence[EvidenceGate]
    name: str = "common_evidence"

    def evaluate(
        self,
        context: WorkflowContext,
        evidence: EvidenceRegistry,
    ) -> GateResult:
        results = [gate.evaluate(context, evidence) for gate in self.gates]
        messages = tuple(
            f"{result.name}:{message}"
            for result in results
            for message in result.messages
        )
        return GateResult(
            self.name,
            all(result.passed for result in results),
            messages,
        )
