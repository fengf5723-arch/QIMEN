"""Evidence gates for statistics results and the VALIDATED state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StatisticsValidation:
    """Explicit gate results rather than a single opaque success flag."""

    gates: dict[str, bool]
    details: dict[str, Any]

    @property
    def passed(self) -> bool:
        return bool(self.gates) and all(self.gates.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "passed" if self.passed else "failed",
            "gates": dict(self.gates),
            "details": dict(self.details),
        }


def validate_statistics_evidence(
    *,
    task_type: str,
    baseline_present: bool,
    interval_present: bool,
    effect_size_present: bool,
    diagnostics_present: bool,
    multicollinearity_checked: bool,
    sample_out_validation: bool,
    robustness_present: bool,
    multiple_testing_required: bool,
    multiple_testing_completed: bool,
    unresolved_high_count: int,
    artifact_paths: list[str],
) -> StatisticsValidation:
    """Apply task-matched minimum validation gates."""
    regression = task_type in {"linear_relationship", "binary_relationship"}
    relationship = task_type in {
        "linear_relationship",
        "binary_relationship",
        "correlation",
    }
    gates = {
        "baseline_present": baseline_present,
        "interval_present": interval_present,
        "effect_size_present": effect_size_present,
        "diagnostics_present": diagnostics_present if regression else True,
        "multicollinearity_checked": (
            multicollinearity_checked if relationship else True
        ),
        "sample_out_validation": sample_out_validation if regression else True,
        "robustness_present": robustness_present,
        "multiple_testing_completed": (
            multiple_testing_completed if multiple_testing_required else True
        ),
        "no_unresolved_high_warnings": unresolved_high_count == 0,
        "artifacts_registered": bool(artifact_paths),
    }
    return StatisticsValidation(
        gates=gates,
        details={
            "task_type": task_type,
            "unresolved_high_warning_count": int(unresolved_high_count),
            "registered_artifact_count": len(artifact_paths),
            "multiple_testing_required": multiple_testing_required,
        },
    )
