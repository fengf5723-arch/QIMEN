"""Failure-driven semantic checks for optimization formulations.

These checks do not choose objectives or capacity models. They expose when a
program silently drops a requested objective, narrows the decision domain, or
upgrades an empirical frontier into an unconditional extremal claim.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from .physical_consistency import PhysicalCheck


ClaimScope = Literal["MODEL_CONDITIONAL", "EMPIRICAL", "REAL_WORLD"]
FrontierSemantics = Literal[
    "SOURCE_LIMIT",
    "PROVEN_BOUND",
    "EMPIRICAL_MAXIMUM",
    "EMPIRICAL_QUANTILE",
    "POINT_FORECAST",
]


def check_formulation_coverage(
    required_objective_terms: Iterable[str],
    modeled_objective_terms: Iterable[str],
    *,
    source_candidate_ids: Iterable[str] = (),
    modeled_candidate_ids: Iterable[str] = (),
    restriction_evidence_refs: Iterable[str] = (),
) -> dict[str, PhysicalCheck]:
    """Check objective-term and decision-domain coverage against the question."""
    required = {str(item) for item in required_objective_terms}
    modeled = {str(item) for item in modeled_objective_terms}
    missing_terms = sorted(required - modeled)

    source_domain = {str(item) for item in source_candidate_ids}
    model_domain = {str(item) for item in modeled_candidate_ids}
    omitted_candidates = sorted(source_domain - model_domain)
    evidence = [str(item) for item in restriction_evidence_refs if str(item)]
    unjustified_omissions = omitted_candidates if omitted_candidates and not evidence else []

    return {
        "objective_terms": PhysicalCheck(
            "PASS" if not missing_terms else "FAIL",
            float(len(missing_terms)),
            0.0,
            "every requested objective term must be represented; missing="
            + ",".join(missing_terms),
            "SEMANTIC_CONSISTENCY",
        ),
        "candidate_domain": PhysicalCheck(
            "PASS" if not unjustified_omissions else "FAIL",
            float(len(unjustified_omissions)),
            0.0,
            "a narrowed decision domain requires source, dominance, or sensitivity evidence; omitted="
            + ",".join(unjustified_omissions),
            "SEMANTIC_CONSISTENCY",
        ),
    }


def check_extremal_frontier_support(
    frontier_semantics: FrontierSemantics,
    claim_scope: ClaimScope,
    *,
    boundary_evidence_refs: Iterable[str] = (),
) -> PhysicalCheck:
    """Check whether a supply/capacity frontier supports the claimed extreme."""
    evidence = [str(item) for item in boundary_evidence_refs if str(item)]
    empirical_frontier = frontier_semantics not in {"SOURCE_LIMIT", "PROVEN_BOUND"}

    if claim_scope == "REAL_WORLD" and empirical_frontier:
        return PhysicalCheck(
            "FAIL",
            1.0,
            0.0,
            "an empirical frontier cannot certify an unconditional real-world minimum or maximum",
            "SEMANTIC_CONSISTENCY",
        )
    if claim_scope == "MODEL_CONDITIONAL" and empirical_frontier and not evidence:
        return PhysicalCheck(
            "DIAGNOSTIC",
            1.0,
            0.0,
            "the conditional extreme is calibrated, but frontier validation or sensitivity is still missing",
            "SEMANTIC_CONSISTENCY",
        )
    return PhysicalCheck(
        "PASS",
        0.0,
        0.0,
        "extremal claim scope is supported by the declared frontier and boundary evidence",
        "SEMANTIC_CONSISTENCY",
    )
