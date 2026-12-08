"""Compatibility composition for the cross-layer hard-constraint pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from ..figures.spec import validate_figure_spec
from ..paper_strategy.claim_ledger_validation import audit_claim_promotion
from ..research_agent.model_closure import ModelClosureEngine
from ..research_agent.types import ClaimRecord, ModelSpec
from ..semantics.requirements import (
    load_bearing_assumptions_missing_from_mathematics,
    unclassified_load_bearing_requirements,
)
from .evaluator import evaluate_reasoning_contract
from .physical_consistency import validate_hard_constraints_from_primitives


def evaluate_default_hard_constraint_pipeline(
    *,
    project: Path,
    requirement_records: Sequence[Mapping[str, Any]] = (),
    model: ModelSpec | None = None,
    closure_claims: Sequence[ClaimRecord] = (),
    reasoning_contract: Mapping[str, Any] | None = None,
    independent_constraint: Mapping[str, Any] | None = None,
    primitive_states: Sequence[Mapping[str, float]] = (),
    claim_ledger: Mapping[str, Any] | None = None,
    figure_specs: Sequence[Mapping[str, Any]] = (),
    failed_hard_constraint_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Compose existing validators without making reasoning depend downstream."""

    unclassified = unclassified_load_bearing_requirements(requirement_records)
    unbound_assumptions = load_bearing_assumptions_missing_from_mathematics(
        requirement_records
    )
    closure = None
    if model is not None:
        closure = ModelClosureEngine().close(
            model,
            closure_claims,
            requirement_records=requirement_records,
        )
    contract_report = (
        evaluate_reasoning_contract(dict(reasoning_contract))
        if reasoning_contract is not None
        else None
    )
    independent = None
    if independent_constraint is not None:
        independent = validate_hard_constraints_from_primitives(
            independent_constraint,
            primitive_states,
        )
    failed_ids = list(failed_hard_constraint_ids)
    if independent is not None and not independent.get("passed"):
        failed_ids.append(
            str(independent.get("constraint_id") or "UNNAMED_HARD_CONSTRAINT")
        )
    promotion = None
    if claim_ledger is not None:
        promotion = audit_claim_promotion(
            project,
            dict(claim_ledger),
            figure_specs=list(figure_specs),
            failed_hard_constraint_ids=failed_ids,
            enforce_project_gate=False,
        )
    figure_errors: list[str] = []
    for spec in figure_specs:
        figure_errors.extend(
            validate_figure_spec(
                spec,
                project=project,
                verify_hashes=False,
                claim_ledger=claim_ledger,
            )
        )
    passed = (
        not unclassified
        and not unbound_assumptions
        and (closure is None or closure.complete)
        and (contract_report is None or contract_report.get("status") != "BLOCK")
        and (independent is None or bool(independent.get("passed")))
        and (promotion is None or bool(promotion.get("passed")))
        and not figure_errors
    )
    return {
        "passed": passed,
        "unclassified_load_bearing": [dict(item) for item in unclassified],
        "unbound_load_bearing_assumptions": [dict(item) for item in unbound_assumptions],
        "closure": None if closure is None else closure.to_dict(),
        "reasoning": contract_report,
        "independent_validation": independent,
        "claim_promotion": promotion,
        "figure_errors": figure_errors,
        "failed_hard_constraint_ids": failed_ids,
    }
