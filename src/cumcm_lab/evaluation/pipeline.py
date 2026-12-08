"""Orchestrate the traceable comprehensive-evaluation workflow.

The numerical, audit, stability, persistence, and reporting responsibilities
live in focused workflow modules.  This module deliberately remains a small
public entry point so the CLI does not turn into a monolithic model script.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._workflow_context import (
    EvaluationPipelineError,
    EvaluationRunSummary,
    initialize_workflow,
)
from ._workflow_finalize import finalize_failure, finalize_success
from ._workflow_inputs import prepare_evaluation_data
from ._workflow_methods import (
    _load_fuzzy_relations,
    build_selection_context,
    execute_evaluation_methods,
    resolve_evaluation_selection,
)
from ._workflow_stability import analyze_ranking_stability
from ._workflow_weights import compute_candidate_weights
from .selection import MethodSelection, SelectionContext, select_evaluation_methods


def run_evaluation_pipeline(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> EvaluationRunSummary:
    """Run one registered evaluation experiment from inputs through validation."""
    resolved_config, selection_meta = resolve_evaluation_selection(
        project=project,
        config=config,
    )
    context = initialize_workflow(
        project=project,
        config=resolved_config,
        config_path=config_path,
    )
    try:
        data = prepare_evaluation_data(context)
        weights = compute_candidate_weights(context, data)
        methods = execute_evaluation_methods(
            context,
            data,
            weights,
            pre_selection_metadata=selection_meta,
        )
        stability = analyze_ranking_stability(context, data, weights, methods)
        return finalize_success(context, data, weights, methods, stability)
    except Exception as exc:
        finalize_failure(context, exc)
        raise AssertionError("finalize_failure must raise") from exc


__all__ = [
    "EvaluationPipelineError",
    "EvaluationRunSummary",
    "MethodSelection",
    "SelectionContext",
    "build_selection_context",
    "resolve_evaluation_selection",
    "run_evaluation_pipeline",
    "select_evaluation_methods",
]
