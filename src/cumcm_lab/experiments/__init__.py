"""Experiment, result-manifest, and project-state persistence."""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "ExperimentRegistry": ("registry", "ExperimentRegistry"),
    "SEVERITIES": ("warnings", "SEVERITIES"),
    "UnresolvedHighWarningsError": ("warnings", "UnresolvedHighWarningsError"),
    "WarningRegistry": ("warnings", "WarningRegistry"),
    "advance_state": ("state", "advance_state"),
    "record_warning": ("warnings", "record_warning"),
    "update_evaluation_manifest": ("manifest", "update_evaluation_manifest"),
    "update_optimization_manifest": ("manifest", "update_optimization_manifest"),
    "update_prediction_manifest": ("manifest", "update_prediction_manifest"),
    "update_statistics_manifest": ("manifest", "update_statistics_manifest"),
}

__all__ = [
    "ExperimentRegistry",
    "SEVERITIES",
    "UnresolvedHighWarningsError",
    "WarningRegistry",
    "advance_state",
    "record_warning",
    "update_evaluation_manifest",
    "update_optimization_manifest",
    "update_prediction_manifest",
    "update_statistics_manifest",
]

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
