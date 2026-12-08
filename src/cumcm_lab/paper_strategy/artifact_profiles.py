"""Paper artifact metadata that keeps benchmark output below human approval states."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


PAPER_ARTIFACT_PROFILES = ("normal_competition", "benchmark")
DEFAULT_HUMAN_GATES = frozenset({"H1", "H3", "H4", "H5", "H6"})


def paper_artifact_metadata(
    *,
    profile: str,
    project_state: str,
    human_confirmations: Iterable[str],
    required_human_gates: Iterable[str] = DEFAULT_HUMAN_GATES,
) -> dict[str, Any]:
    """Describe what may be generated without changing the project state machine."""

    if profile not in PAPER_ARTIFACT_PROFILES:
        raise ValueError(f"unsupported paper artifact profile: {profile}")
    confirmed = frozenset(human_confirmations)
    required = frozenset(required_human_gates)
    human_complete = required.issubset(confirmed)
    benchmark = profile == "benchmark"
    return {
        "schema_version": 1,
        "profile": profile,
        "artifact_kind": (
            "BENCHMARK_TECHNICAL_PAPER" if benchmark else "TECHNICAL_PAPER"
        ),
        "complete_technical_paper_allowed": True,
        "complete_author_paper_allowed": human_complete and not benchmark,
        "human_confirmed": human_complete,
        "submission_ready": (
            not benchmark and human_complete and project_state == "SUBMISSION_READY"
        ),
        "project_state_before_generation": project_state,
        "project_state_after_generation": project_state,
        "human_confirmation_required_for_submission": True,
    }
