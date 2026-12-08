"""Prediction models, backtesting, selection, and pipeline."""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "PredictionRunSummary": ("pipeline", "PredictionRunSummary"),
    "run_prediction_pipeline": ("pipeline", "run_prediction_pipeline"),
}

__all__ = ["PredictionRunSummary", "run_prediction_pipeline"]

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
