"""Human-reasoning and evidence-gated paper quality workflows."""

from .authority import (
    CANONICAL_PAPER_AUTHORITY,
    PAPER_AUTHORITY_MATRIX,
    assert_realization_backend_config,
    evaluate_claim_candidate,
    validate_approved_artifact_hashes,
    validate_paper_strategy_approval,
)
from .types import HumanEntry, PaperStrategySummary

__all__ = [
    "CANONICAL_PAPER_AUTHORITY",
    "PAPER_AUTHORITY_MATRIX",
    "HumanEntry",
    "PaperStrategySummary",
    "assert_realization_backend_config",
    "evaluate_claim_candidate",
    "validate_approved_artifact_hashes",
    "validate_paper_strategy_approval",
]
