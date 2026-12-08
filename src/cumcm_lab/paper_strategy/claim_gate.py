"""Persistent opt-in marker for the existing Claim semantics gate."""
from __future__ import annotations
from pathlib import Path
from typing import Any
from .config import atomic_write_object, load_json_object, semantic_gate_enabled

CLAIM_SEMANTICS_GATE_MARKER = Path("state/claim-semantics-gate.json")


def claim_semantics_gate_enabled(
    project: Path, ledger: dict[str, Any] | None = None
) -> bool:
    """Keep new epistemic projects managed without upgrading legacy artifacts."""

    # Semantic-Core management predates the epistemic Claim contract.  It is
    # deliberately not an implicit Claim-Gate opt-in: new writers persist the
    # dedicated marker, while historical semantic projects remain readable.
    initialized_semantic_project = (
        semantic_gate_enabled(project)
        and (project / "state" / "project-status.json").is_file()
    )
    if (
        (project / CLAIM_SEMANTICS_GATE_MARKER).is_file()
        or initialized_semantic_project
    ):
        return True
    candidates: list[dict[str, Any]] = []
    if ledger is not None:
        candidates.append(ledger)
    strategy = project / "paper" / "strategy"
    if strategy.is_dir():
        for path in strategy.glob("*-claim-ledger.json"):
            try:
                candidates.append(load_json_object(path))
            except (OSError, ValueError):
                return True
    return any(
        any(
            isinstance(claim, dict) and "epistemic_contract" in claim
            for claim in candidate.get("claims", [])
        )
        for candidate in candidates
    )


def enable_claim_semantics_gate(project: Path) -> Path:
    """Persist the paper-level epistemic opt-in outside the Claim Ledger."""

    marker = project / CLAIM_SEMANTICS_GATE_MARKER
    expected = {"schema_version": 1, "enabled": True}
    if marker.is_file():
        if load_json_object(marker) != expected:
            raise ValueError("Claim Semantics Gate marker is invalid")
        return marker
    atomic_write_object(marker, expected)
    return marker


