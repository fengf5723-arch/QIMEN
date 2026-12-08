"""Keep conjecture, proof status, and numerical verification distinct."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from cumcm_lab.innovation_reasoning import Hypothesis


class TheoreticalStatus(str, Enum):
    PROVED = "PROVED"
    CONDITIONALLY_PROVED = "CONDITIONALLY_PROVED"
    PLAUSIBLE = "PLAUSIBLE"
    EMPIRICAL_ONLY = "EMPIRICAL_ONLY"


@dataclass(frozen=True, slots=True)
class BaselinePlan:
    method: str
    why_correct: str
    shared_inputs: str
    comparison_metrics: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VerificationCheck:
    check_type: str
    design: str
    falsifies_when: str
    executed: bool = False
    result: str = ""
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GuessProveVerifyRecord:
    hypothesis: Hypothesis
    structure_probe_id: str
    proposition: str
    conditions: tuple[str, ...]
    theoretical_status: TheoreticalStatus
    derivation: str
    counterexample_analysis: str
    baseline: BaselinePlan
    verification_checks: tuple[VerificationCheck, ...]

    @property
    def may_be_called_theorem(self) -> bool:
        return self.theoretical_status in {
            TheoreticalStatus.PROVED,
            TheoreticalStatus.CONDITIONALLY_PROVED,
        }


def build_guess_prove_verify(
    *,
    hypothesis: Hypothesis,
    structure_probe_id: str,
    proposition: str,
    theoretical_status: TheoreticalStatus,
    baseline: BaselinePlan,
    verification_checks: Iterable[VerificationCheck],
    conditions: Iterable[str] = (),
    derivation: str = "",
    counterexample_analysis: str = "",
) -> GuessProveVerifyRecord:
    """Build a baseline-first record without upgrading empirical evidence to proof."""

    normalized_conditions = tuple(value.strip() for value in conditions if value.strip())
    if not structure_probe_id.strip() or not proposition.strip():
        raise ValueError("structure_probe_id and proposition are required")
    if not baseline.method.strip() or not baseline.why_correct.strip():
        raise ValueError("a simple correct baseline is required")
    if not baseline.comparison_metrics:
        raise ValueError("baseline comparison metrics are required")
    if theoretical_status is TheoreticalStatus.PROVED and not derivation.strip():
        raise ValueError("PROVED requires a derivation or proof outline")
    if theoretical_status is TheoreticalStatus.CONDITIONALLY_PROVED and (
        not derivation.strip() or not normalized_conditions
    ):
        raise ValueError("CONDITIONALLY_PROVED requires conditions and a derivation")
    checks = tuple(verification_checks)
    if not checks:
        raise ValueError("at least one falsifiable verification check is required")
    if any(not item.design.strip() or not item.falsifies_when.strip() for item in checks):
        raise ValueError("each verification check needs a design and falsification rule")
    return GuessProveVerifyRecord(
        hypothesis=hypothesis,
        structure_probe_id=structure_probe_id.strip(),
        proposition=proposition.strip(),
        conditions=normalized_conditions,
        theoretical_status=theoretical_status,
        derivation=derivation.strip(),
        counterexample_analysis=counterexample_analysis.strip(),
        baseline=baseline,
        verification_checks=checks,
    )
