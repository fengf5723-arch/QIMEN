"""Decision-relevant experiment budget and deterministic stop rules."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class DecisionRelevance(str, Enum):
    REQUIRED = "REQUIRED"
    MATERIAL = "MATERIAL"
    SUPPORTING = "SUPPORTING"
    NONE = "NONE"


class InformationGain(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


class DeadlineRelevance(str, Enum):
    IMMEDIATE = "IMMEDIATE"
    BEFORE_FREEZE = "BEFORE_FREEZE"
    POST_COMPETITION = "POST_COMPETITION"


class EvidenceAction(str, Enum):
    RUN = "RUN"
    STOP = "STOP"
    DEFER = "DEFER"


@dataclass(frozen=True, slots=True)
class EvidenceProposal:
    proposal_id: str
    decision_relevance: DecisionRelevance
    expected_information_gain: InformationGain
    deadline_relevance: DeadlineRelevance
    estimated_compute_seconds: int
    estimated_wall_seconds: int
    can_change_decision: bool
    closes_required_gate: bool
    duplicates_existing_evidence: bool = False

    def __post_init__(self) -> None:
        if not self.proposal_id:
            raise ValueError("proposal_id must be non-empty")
        if self.estimated_compute_seconds < 0 or self.estimated_wall_seconds < 0:
            raise ValueError("estimated costs must be non-negative")


@dataclass(frozen=True, slots=True)
class EvidenceBudgetState:
    remaining_compute_seconds: int | None
    remaining_wall_seconds: int | None
    remaining_experiment_slots: int | None

    def __post_init__(self) -> None:
        for name in (
            "remaining_compute_seconds",
            "remaining_wall_seconds",
            "remaining_experiment_slots",
        ):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} must be non-negative or None")

    @property
    def specified(self) -> bool:
        return all(
            value is not None
            for value in (
                self.remaining_compute_seconds,
                self.remaining_wall_seconds,
                self.remaining_experiment_slots,
            )
        )


@dataclass(frozen=True, slots=True)
class EvidenceDecision:
    proposal_id: str
    action: EvidenceAction
    reason_code: str
    blocks_freeze: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "action": self.action.value,
            "reason_code": self.reason_code,
            "blocks_freeze": self.blocks_freeze,
        }


def decide_evidence_action(
    proposal: EvidenceProposal,
    budget: EvidenceBudgetState,
) -> EvidenceDecision:
    """Choose RUN/STOP/DEFER; unspecified budgets are never treated as infinite."""

    required = proposal.decision_relevance is DecisionRelevance.REQUIRED or proposal.closes_required_gate
    if proposal.duplicates_existing_evidence:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.STOP, "DUPLICATE_EVIDENCE", False)
    if proposal.decision_relevance is DecisionRelevance.NONE:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.STOP, "NO_DECISION_RELEVANCE", False)
    if not proposal.can_change_decision and not proposal.closes_required_gate:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.STOP, "NO_DECISION_IMPACT", False)
    if proposal.expected_information_gain is InformationGain.NONE and not proposal.closes_required_gate:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.STOP, "NO_INFORMATION_GAIN", False)
    if proposal.deadline_relevance is DeadlineRelevance.POST_COMPETITION:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.DEFER, "POST_COMPETITION", required)
    if not budget.specified:
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.DEFER, "BUDGET_UNSPECIFIED", required)
    assert budget.remaining_compute_seconds is not None
    assert budget.remaining_wall_seconds is not None
    assert budget.remaining_experiment_slots is not None
    if (
        proposal.estimated_compute_seconds > budget.remaining_compute_seconds
        or proposal.estimated_wall_seconds > budget.remaining_wall_seconds
        or budget.remaining_experiment_slots < 1
    ):
        return EvidenceDecision(proposal.proposal_id, EvidenceAction.DEFER, "INSUFFICIENT_BUDGET", required)
    return EvidenceDecision(proposal.proposal_id, EvidenceAction.RUN, "DECISION_RELEVANT", False)
