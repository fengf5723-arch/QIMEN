"""Translate a paper-level FigurePlan item into the existing FigureSpec."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from cumcm_lab.figures.spec import TEMPLATE_MODALITY, require_valid_figure_spec

from .plan import FigurePlanItem


class UnsupportedFigurePlan(ValueError):
    """Raised when planning intent cannot be safely bound to executable evidence."""


@dataclass(frozen=True, slots=True)
class FigureSpecBinding:
    question_id: str
    source_evidence: tuple[Mapping[str, Any], ...]
    claim_ids: tuple[str, ...]
    claim_ledger: Mapping[str, Any]
    allowed_claims: tuple[str, ...]
    required_qualifiers: tuple[str, ...]
    forbidden_claims: tuple[str, ...]
    x_axis: str
    y_axis: str
    uncertainty: str
    annotations: tuple[str, ...]
    caption_methods: str
    caption_limitations: str
    profile: str = "single_column"
    width_mm: float = 89.0
    height_mm: float = 62.0
    minimum_text_pt: float = 5.5


_ROLE_MAP = {
    "problem_setup": "process",
    "structure_certificate": "mechanism",
    "mechanism": "mechanism",
    "evidence": "conclusion",
    "validation": "diagnostic",
    "robustness": "robustness",
    "structure": "mechanism",
    "result": "conclusion",
    "process": "process",
    "auxiliary": "explanatory",
}


def figure_plan_item_to_spec(
    item: FigurePlanItem,
    binding: FigureSpecBinding,
    *,
    project: Path,
) -> dict[str, Any]:
    """Bind an eligible plan to frozen evidence and validate the executable spec."""

    if item.claim.weak:
        raise UnsupportedFigurePlan("UNSUPPORTED_FIGURE_PLAN: figure Claim is weak")
    if item.renderer != "python":
        raise UnsupportedFigurePlan(
            "UNSUPPORTED_FIGURE_PLAN: only the existing Matplotlib runner is bridged"
        )
    if not item.template_id or item.template_id not in TEMPLATE_MODALITY:
        raise UnsupportedFigurePlan(
            f"UNSUPPORTED_FIGURE_PLAN: no canonical modality for {item.template_id!r}"
        )
    if not binding.source_evidence:
        raise UnsupportedFigurePlan("UNSUPPORTED_FIGURE_PLAN: no frozen source evidence")
    if not binding.claim_ids:
        raise UnsupportedFigurePlan("UNSUPPORTED_FIGURE_PLAN: no canonical Claim binding")
    declared_refs = set(item.evidence_source)
    bound_refs = {
        str(value)
        for source in binding.source_evidence
        for value in (source.get("source_id"), source.get("path"))
        if value
    }
    if not declared_refs.issubset(bound_refs):
        missing = ", ".join(sorted(declared_refs - bound_refs))
        raise UnsupportedFigurePlan(
            f"UNSUPPORTED_FIGURE_PLAN: evidence binding does not cover {missing}"
        )
    source_ids = [str(source.get("source_id", "")) for source in binding.source_evidence]
    if any(not value for value in source_ids):
        raise UnsupportedFigurePlan("UNSUPPORTED_FIGURE_PLAN: source_id is required")
    if not binding.annotations:
        raise UnsupportedFigurePlan("UNSUPPORTED_FIGURE_PLAN: annotations are required")
    spec: dict[str, Any] = {
        "schema_version": 1,
        "figure_id": item.figure_id,
        "question_id": binding.question_id,
        "core_conclusion": item.claim.statement,
        "target_claim": item.target_claim,
        "reviewer_question": item.purpose,
        "why_figure": item.selection_rationale or item.purpose,
        "evidence_role": _ROLE_MAP.get(item.validation_role, "explanatory"),
        "modality": TEMPLATE_MODALITY[item.template_id],
        "backend": "matplotlib",
        "claim_ids": list(binding.claim_ids),
        "source_evidence": [dict(source) for source in binding.source_evidence],
        "epistemic_boundary": {
            "allowed_claims": list(binding.allowed_claims),
            "required_qualifiers": list(binding.required_qualifiers),
            "forbidden_claims": list(binding.forbidden_claims),
        },
        "panels": [
            {
                "panel_id": "a",
                "question": item.purpose,
                "visual": item.primary_chart or item.figure_type,
                "source_ids": source_ids,
                "x_axis": binding.x_axis,
                "y_axis": binding.y_axis,
                "uncertainty": binding.uncertainty,
                "annotations": list(binding.annotations),
            }
        ],
        "layout": {
            "profile": binding.profile,
            "width_mm": binding.width_mm,
            "height_mm": binding.height_mm,
            "minimum_text_pt": binding.minimum_text_pt,
        },
        "caption": {
            "lead": item.claim.statement,
            "methods": binding.caption_methods,
            "limitations": binding.caption_limitations,
        },
        "qa": {
            "required_checks": [
                "source_hash",
                "paper_scale",
                "claim_boundary",
                "annotation_legibility",
            ]
        },
        "output_requirements": ["svg", "pdf", "png"],
        "exemplar_hints": list(item.exemplar_hints),
        "status": "planned",
    }
    try:
        require_valid_figure_spec(
            spec,
            project=project,
            verify_hashes=True,
            claim_ledger=binding.claim_ledger,
        )
    except ValueError as exc:
        raise UnsupportedFigurePlan(f"UNSUPPORTED_FIGURE_PLAN: {exc}") from exc
    return spec
