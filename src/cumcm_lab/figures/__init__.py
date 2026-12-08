"""Reviewer-first scientific figure planning, rendering, and QA."""

from .planner import PlanningRequest, plan_figures
from .semantics import (
    DataSemantics,
    FigureIntent,
    FigureMode,
    FigurePriority,
    FigureSelectionRequest,
    FigureValueSignals,
    ResultType,
    ResultTypeEvidence,
    annotation_policy,
    assess_figure_value,
    detect_result_type,
    select_figure,
    visualization_candidate_from_structure,
)
from .spec import FigureSpecError, validate_figure_spec

__all__ = [
    "FigureSpecError",
    "PlanningRequest",
    "DataSemantics",
    "FigureIntent",
    "FigureMode",
    "FigurePriority",
    "FigureSelectionRequest",
    "FigureValueSignals",
    "ResultType",
    "ResultTypeEvidence",
    "annotation_policy",
    "assess_figure_value",
    "detect_result_type",
    "plan_figures",
    "select_figure",
    "validate_figure_spec",
    "visualization_candidate_from_structure",
]
