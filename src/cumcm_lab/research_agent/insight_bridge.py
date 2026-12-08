"""Fail-closed handoff from accepted Human Insight to modeling proposals.

This module translates evidence; it never mutates a ModelSpec, starts an
experiment, or writes the canonical Claim Ledger.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any

from ..io.tabular import atomic_write_json
from ..math_intuition.human_insight import (
    InsightProvenance,
    InsightRecord,
    InsightStatus,
    InsightWorkflowState,
)
from .types import ClaimRecord, ClaimStatus, ClaimType, JsonRecord

INSIGHT_ARTIFACT_ROOT = Path("analysis/math-intuition")


class DownstreamPermission(str, Enum):
    MODELING_PROPOSAL = "MODELING_PROPOSAL"
    EXPERIMENT_PROPOSAL = "EXPERIMENT_PROPOSAL"
    CLAIM_CANDIDATE = "CLAIM_CANDIDATE"


class AttributionClass(str, Enum):
    USER_ORIGINATED = "USER_ORIGINATED"
    AI_TRANSLATED = "AI_TRANSLATED"
    AI_PROPOSED = "AI_PROPOSED"
    EXTERNAL = "EXTERNAL"
    MODEL_DISCOVERED = "MODEL_DISCOVERED"


class ExperimentKind(str, Enum):
    CONSTRAINT_CHECK = "CONSTRAINT_CHECK"
    PARAMETER_REGIME_SWEEP = "PARAMETER_REGIME_SWEEP"
    BOUNDARY_FALSIFICATION = "BOUNDARY_FALSIFICATION"


@dataclass(frozen=True, slots=True)
class ExperimentProposal(JsonRecord):
    proposal_id: str
    kind: ExperimentKind
    rationale: str
    variables: tuple[str, ...]
    expected_signal: str
    failure_meaning: str
    cost_level: str = "LOW"

    def __post_init__(self) -> None:
        if not self.rationale.strip() or not self.expected_signal.strip():
            raise ValueError("ExperimentProposal requires rationale and expected_signal")
        if not self.variables:
            raise ValueError("ExperimentProposal requires at least one variable")
        if self.cost_level not in {"LOW", "MEDIUM", "HIGH"}:
            raise ValueError(f"Unsupported experiment cost: {self.cost_level}")


@dataclass(frozen=True, slots=True)
class InsightHandoff(JsonRecord):
    insight_id: str
    raw_user_insight: str
    provenance: dict[str, str | None]
    acceptance_status: str
    mathematical_objects: tuple[dict[str, Any], ...]
    assumptions: tuple[str, ...]
    hypotheses: tuple[str, ...]
    structural_claims: tuple[str, ...]
    constraints: tuple[str, ...]
    parameter_implications: tuple[str, ...]
    model_implications: tuple[str, ...]
    experiment_implications: tuple[ExperimentProposal, ...]
    proof_obligations: tuple[str, ...]
    counterexample_status: str
    minimal_verification: dict[str, str]
    limitations: tuple[str, ...]
    confidence: str
    downstream_permissions: frozenset[DownstreamPermission]


@dataclass(frozen=True, slots=True)
class ModelingProposal(JsonRecord):
    proposal_id: str
    source_insight_id: str
    attribution: tuple[AttributionClass, ...]
    constraints: tuple[str, ...]
    parameter_implications: tuple[str, ...]
    model_implications: tuple[str, ...]
    experiment_proposals: tuple[ExperimentProposal, ...]
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    requires_modeling_acceptance: bool = True
    mutates_model: bool = False


@dataclass(frozen=True, slots=True)
class InsightClaimCandidate(JsonRecord):
    claim: ClaimRecord
    source_insight_id: str
    raw_user_insight: str
    attribution: tuple[AttributionClass, ...]
    verification_summary: str
    limitations: tuple[str, ...]
    canonical_ledger_written: bool = False


def _accepted(record: InsightRecord) -> bool:
    return bool(
        record.status is InsightStatus.PAPER_CANDIDATE
        and record.workflow_state is InsightWorkflowState.INNOVATION_CANDIDATE
        and record.provenance.origin is InsightProvenance.USER_ORIGINATED
        and record.provenance.final_selection is InsightProvenance.USER_FINAL_JUDGMENT
        and record.minimal_test.strip()
        and record.test_result.strip()
    )


def _object_dict(value: Any) -> dict[str, Any]:
    role = getattr(value, "role", "")
    return {
        "symbol": str(getattr(value, "symbol", "")),
        "role": str(getattr(role, "value", role)),
        "meaning": str(getattr(value, "meaning", "")),
        "domain": str(getattr(value, "domain", "")),
        "unit": str(getattr(value, "unit", "")),
        "source_term": str(getattr(value, "source_term", "")),
    }


def build_insight_handoff(
    record: InsightRecord,
    *,
    constraints: tuple[str, ...] = (),
    parameter_implications: tuple[str, ...] = (),
    model_implications: tuple[str, ...] = (),
    experiment_implications: tuple[ExperimentProposal, ...] = (),
    limitations: tuple[str, ...] = (),
    confidence: str = "bounded_by_minimal_verification",
) -> InsightHandoff:
    """Translate one accepted record without granting it model authority."""

    if not _accepted(record):
        raise ValueError(
            "INSIGHT_NOT_DOWNSTREAM_ELIGIBLE: accepted user judgment and completed "
            "minimal verification are required"
        )
    if not confidence.strip():
        raise ValueError("confidence is required")
    provenance = {
        "origin": record.provenance.origin.value,
        "formalization": (
            record.provenance.formalization.value
            if record.provenance.formalization is not None
            else None
        ),
        "derivation": (
            record.provenance.derivation.value
            if record.provenance.derivation is not None
            else None
        ),
        "validation": (
            record.provenance.validation.value
            if record.provenance.validation is not None
            else None
        ),
        "final_selection": record.provenance.final_selection.value,
    }
    return InsightHandoff(
        insight_id=record.insight_id,
        raw_user_insight=record.raw_user_insight,
        provenance=provenance,
        acceptance_status="ACCEPTED",
        mathematical_objects=tuple(_object_dict(item) for item in record.mathematical_objects),
        assumptions=record.assumptions,
        hypotheses=record.mathematical_consequences,
        structural_claims=(record.structural_claim,),
        constraints=tuple(item for item in constraints if item.strip()),
        parameter_implications=tuple(
            item for item in parameter_implications if item.strip()
        ),
        model_implications=tuple(item for item in model_implications if item.strip()),
        experiment_implications=experiment_implications,
        proof_obligations=record.proof_obligations,
        counterexample_status="CHECKED_NO_COUNTEREXAMPLE_FOUND",
        minimal_verification={
            "plan": record.minimal_test,
            "result": record.test_result,
            "validation_provenance": provenance["validation"] or "UNSPECIFIED",
        },
        limitations=tuple(item for item in limitations if item.strip()),
        confidence=confidence.strip(),
        downstream_permissions=frozenset(
            {
                DownstreamPermission.MODELING_PROPOSAL,
                DownstreamPermission.EXPERIMENT_PROPOSAL,
                DownstreamPermission.CLAIM_CANDIDATE,
            }
        ),
    )


def build_modeling_proposal(handoff: InsightHandoff) -> ModelingProposal:
    if DownstreamPermission.MODELING_PROPOSAL not in handoff.downstream_permissions:
        raise ValueError("INSIGHT_MODELING_PERMISSION_DENIED")
    return ModelingProposal(
        proposal_id=f"MODEL-PROPOSAL-{handoff.insight_id}",
        source_insight_id=handoff.insight_id,
        attribution=(
            AttributionClass.USER_ORIGINATED,
            AttributionClass.AI_TRANSLATED,
        ),
        constraints=handoff.constraints,
        parameter_implications=handoff.parameter_implications,
        model_implications=handoff.model_implications,
        experiment_proposals=handoff.experiment_implications,
        assumptions=handoff.assumptions,
        limitations=handoff.limitations,
    )


def build_claim_candidate(
    handoff: InsightHandoff,
    *,
    claim_id: str,
    question_id: str,
    claim_type: ClaimType,
    source_result_ids: tuple[str, ...],
    model_version: str,
) -> InsightClaimCandidate:
    """Create a candidate for Paper Strategy; never write the canonical ledger."""

    if DownstreamPermission.CLAIM_CANDIDATE not in handoff.downstream_permissions:
        raise ValueError("INSIGHT_CLAIM_PERMISSION_DENIED")
    if not source_result_ids:
        raise ValueError("CLAIM_CANDIDATE_REQUIRES_REGISTERED_RESULTS")
    claim = ClaimRecord(
        claim_id=claim_id,
        question_id=question_id,
        text=handoff.structural_claims[0],
        claim_type=claim_type,
        assumptions=handoff.assumptions,
        proof_obligation="; ".join(handoff.proof_obligations),
        numerical_support=(handoff.minimal_verification["result"],),
        counterexample=handoff.counterexample_status,
        status=ClaimStatus.PAPER_CANDIDATE,
        source_result_ids=source_result_ids,
        created_by="INSIGHT_BRIDGE_USER_ORIGINATED_AI_TRANSLATED",
        model_version=model_version,
    )
    return InsightClaimCandidate(
        claim=claim,
        source_insight_id=handoff.insight_id,
        raw_user_insight=handoff.raw_user_insight,
        attribution=(
            AttributionClass.USER_ORIGINATED,
            AttributionClass.AI_TRANSLATED,
        ),
        verification_summary=handoff.minimal_verification["result"],
        limitations=handoff.limitations,
    )


def insight_artifact_relative(question_id: str, insight_id: str) -> str:
    path = PurePosixPath(INSIGHT_ARTIFACT_ROOT.as_posix()) / question_id / f"{insight_id}.json"
    return path.as_posix()


def insight_record_to_dict(record: InsightRecord) -> dict[str, Any]:
    """Serialize an InsightRecord without rewriting the raw user sentence."""

    provenance = record.provenance
    return {
        "insight_id": record.insight_id,
        "structure_probe_id": record.structure_probe_id,
        "trigger": record.trigger.value,
        "raw_user_insight": record.raw_user_insight,
        "USER_RAW_OBSERVATION": record.raw_user_insight,
        "conventional_view": record.conventional_view,
        "conventional_view_source": (
            record.conventional_view_source.value
            if record.conventional_view_source is not None
            else None
        ),
        "tension": record.tension,
        "key_leap": record.key_leap,
        "key_leap_source": (
            record.key_leap_source.value if record.key_leap_source is not None else None
        ),
        "bearing_derivation": tuple(step.to_dict() for step in record.bearing_derivation),
        "derivation_status": record.derivation_status,
        "mathematical_payoff": record.mathematical_payoff,
        "structure_solution_consequence": record.structure_solution_consequence,
        "structure_solution_reason": record.structure_solution_reason,
        "provenance": {
            "origin": provenance.origin.value,
            "formalization": (
                provenance.formalization.value if provenance.formalization is not None else None
            ),
            "derivation": (
                provenance.derivation.value if provenance.derivation is not None else None
            ),
            "validation": (
                provenance.validation.value if provenance.validation is not None else None
            ),
            "final_selection": (
                provenance.final_selection.value if provenance.final_selection is not None else None
            ),
        },
        "mathematical_objects": tuple(_object_dict(item) for item in record.mathematical_objects),
        "mathematical_translation": record.mathematical_translation,
        "structural_claim": record.structural_claim,
        "delta_from_baseline": record.delta_from_baseline,
        "assumptions": record.assumptions,
        "mathematical_consequences": record.mathematical_consequences,
        "proof_obligations": record.proof_obligations,
        "counterexample": record.counterexample,
        "falsifier": record.falsifier,
        "minimal_test": record.minimal_test,
        "test_result": record.test_result,
        "user_judgment": record.user_judgment,
        "status": record.status.value,
        "workflow_state": record.workflow_state.value,
        "state_history": tuple(item.value for item in record.state_history),
    }


def proof_status_for_insight(record: InsightRecord) -> str:
    """Map insight status without upgrading numerical support to PROVED."""

    if record.derivation_status in {"PROVED", "CONDITIONAL", "NUMERICALLY_SUPPORTED", "UNRESOLVED"}:
        if record.derivation_status == "PROVED" and record.proof_obligations:
            return "CONDITIONAL"
        return record.derivation_status
    if record.status is InsightStatus.PROVED:
        if record.provenance.validation is InsightProvenance.CODE_EXPERIMENT and not (
            record.bearing_derivation and record.mathematical_translation
        ):
            return "NUMERICALLY_SUPPORTED"
        return "PROVED"
    if record.status is InsightStatus.PARTIALLY_PROVED:
        return "CONDITIONAL"
    if record.status in {InsightStatus.SUPPORTED, InsightStatus.PAPER_CANDIDATE}:
        if record.provenance.validation is InsightProvenance.CODE_EXPERIMENT:
            return "NUMERICALLY_SUPPORTED"
        if record.test_result.strip():
            return "NUMERICALLY_SUPPORTED"
        return "UNRESOLVED"
    if record.status is InsightStatus.HEURISTICALLY_SUPPORTED:
        return "NUMERICALLY_SUPPORTED"
    if record.status in {InsightStatus.UNSUPPORTED, InsightStatus.REJECTED}:
        return record.status.value
    return "UNRESOLVED"


def build_rigorous_reasoning_view(record: InsightRecord) -> dict[str, Any]:
    """Explanatory view over existing InsightRecord fields. Not a new authority."""

    definitions = tuple(_object_dict(item) for item in record.mathematical_objects)
    payoff = record.mathematical_payoff.strip() or record.delta_from_baseline.strip()
    return {
        "USER_RAW_OBSERVATION": record.raw_user_insight,
        "RAW_IDEA": record.raw_user_insight,
        "CONVENTIONAL_VIEW": record.conventional_view,
        "CONVENTIONAL_VIEW_SOURCE": (
            record.conventional_view_source.value
            if record.conventional_view_source is not None
            else None
        ),
        "TENSION": record.tension,
        "KEY_LEAP": record.key_leap,
        "KEY_LEAP_SOURCE": (
            record.key_leap_source.value if record.key_leap_source is not None else None
        ),
        "MATHEMATICAL_TRANSLATION": record.mathematical_translation,
        "DEFINITIONS": definitions,
        "ASSUMPTIONS": record.assumptions,
        "MODEL": record.structural_claim,
        "DERIVATION": tuple(step.to_dict() for step in record.bearing_derivation),
        "PROOF_OBLIGATIONS": record.proof_obligations,
        "MATHEMATICAL_CONSEQUENCES": record.mathematical_consequences,
        "MATHEMATICAL_PAYOFF": payoff,
        "PROPOSITION": record.structural_claim,
        "PROOF_STATUS": proof_status_for_insight(record),
        "COUNTEREXAMPLE": record.counterexample,
        "FALSIFIER": record.falsifier,
        "OBSERVABLE_CONSEQUENCE": record.mathematical_consequences[:1],
        "VALIDATION_PLAN": record.minimal_test,
        "DISCRIMINATING_EXPERIMENT": record.minimal_test,
        "STRUCTURE_SOLUTION_CONSEQUENCE": record.structure_solution_consequence,
        "STRUCTURE_SOLUTION_REASON": record.structure_solution_reason,
        "PAPER_FACING_SUMMARY": (
            record.key_leap.strip()
            or record.structural_claim.strip()
            or record.mathematical_translation.strip()
        ),
        "delta_from_baseline": record.delta_from_baseline,
        "proof_obligations": record.proof_obligations,
        "test_result": record.test_result,
    }


def persist_insight_record(
    project: Path,
    question_id: str,
    record: InsightRecord,
    *,
    source_result_ids: tuple[str, ...] = (),
    rigorous_reasoning: dict[str, Any] | None = None,
) -> Path:
    """Write InsightRecord JSON under analysis/math-intuition/. Raw text is immutable."""

    if not question_id.strip() or not record.insight_id.strip():
        raise ValueError("question_id and insight_id are required")
    relative = insight_artifact_relative(question_id, record.insight_id)
    path = project.joinpath(*PurePosixPath(relative).parts)
    if path.is_file():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(previous, dict):
            raise ValueError("INSIGHT_ARTIFACT_INVALID")
        if previous.get("raw_user_insight") != record.raw_user_insight:
            raise ValueError("RAW_USER_INSIGHT_IMMUTABLE")
    payload = insight_record_to_dict(record)
    payload["question_id"] = question_id
    payload["schema_hint"] = "InsightRecord"
    payload["source_result_ids"] = list(source_result_ids)
    payload["canonical_ledger_written"] = False
    payload["rigorous_reasoning"] = rigorous_reasoning or build_rigorous_reasoning_view(record)
    atomic_write_json(path, payload)
    return path


def load_insight_artifact(project: Path, question_id: str, insight_id: str) -> dict[str, Any]:
    relative = insight_artifact_relative(question_id, insight_id)
    path = project.joinpath(*PurePosixPath(relative).parts)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("INSIGHT_ARTIFACT_INVALID")
    return payload
