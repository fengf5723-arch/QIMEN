"""Orchestrate the traceable statistical-inference workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._workflow_context import (
    StatisticsPipelineError,
    StatisticsRunSummary,
    finalize_failure,
    initialize_workflow,
)
from ._workflow_finalize import finalize_statistics_success
from ._workflow_inputs import prepare_statistics_data
from .workflows import run_statistical_methods


def run_statistics_pipeline(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> StatisticsRunSummary:
    """Run one registered statistics experiment from inputs through validation."""
    context = initialize_workflow(
        project=project,
        config=config,
        config_path=config_path,
    )
    try:
        data = prepare_statistics_data(context)
        evidence = run_statistical_methods(context, data)
        return finalize_statistics_success(context, data, evidence)
    except Exception as exc:
        finalize_failure(context, exc)
        raise AssertionError("finalize_failure must raise") from exc


__all__ = [
    "StatisticsPipelineError",
    "StatisticsRunSummary",
    "run_statistics_pipeline",
]
