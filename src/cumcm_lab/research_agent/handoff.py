"""Read-only handoff adapter from research evidence to existing paper layers."""

from __future__ import annotations

from typing import Iterable, Mapping, Any

from .types import (
    ClaimRecord,
    FigureEvidencePlan,
    ModelSpec,
    QuestionInheritance,
    ResultRecord,
    ValidationRecord,
)


def build_paper_handoff(
    *,
    model: ModelSpec,
    question_dependencies: Iterable[QuestionInheritance],
    claims: Iterable[ClaimRecord],
    results: Iterable[ResultRecord],
    figures: Iterable[FigureEvidencePlan],
    validations: Iterable[ValidationRecord],
    innovation_provenance: Mapping[str, Any],
) -> dict[str, Any]:
    """Produce the bounded payload consumed by paper strategy/delivery adapters."""

    claim_items = tuple(claims)
    result_items = tuple(results)
    figure_items = tuple(figures)
    validation_items = tuple(validations)
    result_ids = {item.result_id for item in result_items}
    unsafe_claims = sorted(
        item.claim_id
        for item in claim_items
        if item.status.value not in {"SUPPORTED", "PARTIALLY_PROVED", "PROVED", "PAPER_CANDIDATE"}
    )
    if unsafe_claims:
        raise ValueError("Paper handoff refuses unready Claim(s): " + ", ".join(unsafe_claims))
    unknown_results = sorted(
        result_id
        for claim in claim_items
        for result_id in claim.source_result_ids
        if result_id not in result_ids
    )
    if unknown_results:
        raise ValueError("Paper handoff Claim references unknown ResultRecord(s): " + ", ".join(unknown_results))
    claim_ids = {item.claim_id for item in claim_items}
    if any(item.claim_id not in claim_ids for item in figure_items):
        raise ValueError("Paper handoff FigureSpec references an unknown Claim")
    if any(item.claim_id not in claim_ids for item in validation_items):
        raise ValueError("Paper handoff validation references an unknown Claim")
    return {
        "schema_version": 1,
        "MODEL_SUMMARY": model.to_dict(),
        "QUESTION_DEPENDENCIES": [item.to_dict() for item in question_dependencies],
        "CLAIM_LEDGER": [item.to_dict() for item in claim_items],
        "RESULT_REGISTRY": [item.to_dict() for item in result_items],
        "FIGURE_REGISTRY": [item.to_dict() for item in figure_items],
        "VALIDATION_SUMMARY": [item.to_dict() for item in validation_items],
        "INNOVATION_PROVENANCE": dict(innovation_provenance),
        "PAPER_MUST_NOT_INVENT_RESULTS": True,
        "authoritative_sources": {
            "results": "outputs/results-manifest.json or explicitly frozen toy evidence",
            "claims": "existing Claim Ledger",
            "artifacts": "Artifact Index v2 when running a managed project",
        },
    }
