"""Competition-figure semantics before rendering or visual styling.

This module decides whether a figure is useful, what result semantics permit,
and how a mathematical structure can become an advisory visualization
candidate.  It never reads model caches or manufactures scientific evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class FigureMode(str, Enum):
    BEAUTIFY = "BEAUTIFY"
    REDESIGN = "REDESIGN"


class ResultType(str, Enum):
    DETERMINISTIC = "DETERMINISTIC"
    STOCHASTIC = "STOCHASTIC"
    EMPIRICAL = "EMPIRICAL"
    SIMULATION = "SIMULATION"
    STATISTICAL_INFERENCE = "STATISTICAL_INFERENCE"
    OPTIMIZATION = "OPTIMIZATION"


class FigureRole(str, Enum):
    STRUCTURE = "structure"
    MECHANISM = "mechanism"
    RESULT = "result"
    COMPARISON = "comparison"
    UNCERTAINTY = "uncertainty"
    SENSITIVITY = "sensitivity"
    OPTIMIZATION = "optimization"
    DIAGNOSTIC = "diagnostic"
    WORKFLOW = "workflow"


class FigureImportance(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FigurePriority(str, Enum):
    S = "S"
    A = "A"
    B = "B"
    C = "C"


class DataSemantics(str, Enum):
    TIME = "time"
    CATEGORY = "category"
    BIVARIATE = "bivariate"
    PARAMETER_GRID = "parameter_grid"
    SPATIAL = "spatial"
    OPTIMIZATION = "optimization"
    MULTI_CRITERIA = "multi_criteria"
    DISTRIBUTION = "distribution"
    WORKFLOW = "workflow"


@dataclass(frozen=True, slots=True)
class FigureValueSignals:
    information_compression: bool = False
    structure_discovery: bool = False
    mechanism_explanation: bool = False
    evidence: bool = False
    innovation_visibility: bool = False

    @property
    def has_value(self) -> bool:
        return any(
            (
                self.information_compression,
                self.structure_discovery,
                self.mechanism_explanation,
                self.evidence,
                self.innovation_visibility,
            )
        )


@dataclass(frozen=True, slots=True)
class FigureValueDecision:
    decision: str
    satisfied_dimensions: tuple[str, ...]
    reason: str


@dataclass(frozen=True, slots=True)
class FigureIntent:
    figure_id: str
    question_answered: str
    reader_takeaway: str
    evidence_source: tuple[str, ...]
    figure_role: FigureRole
    importance: FigureImportance

    def __post_init__(self) -> None:
        if not self.figure_id.strip() or not self.question_answered.strip():
            raise ValueError("FigureIntent needs a figure id and question")
        if not self.reader_takeaway.strip():
            raise ValueError("FigureIntent without a reader takeaway should not proceed")
        if not self.evidence_source:
            raise ValueError("FigureIntent needs at least one registered evidence source")


@dataclass(frozen=True, slots=True)
class ResultTypeEvidence:
    source_kind: str
    deterministic_model: bool = False
    optimization_problem: bool = False
    inference_performed: bool = False
    repeated_runs: int = 0
    sampled_observations: bool = False

    def __post_init__(self) -> None:
        if self.repeated_runs < 0:
            raise ValueError("repeated_runs cannot be negative")


@dataclass(frozen=True, slots=True)
class AnnotationPolicy:
    uncertainty_allowed: bool
    significance_allowed: bool
    effect_size_allowed: bool
    requirements: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VisualizationCandidate:
    candidate_type: str
    message: str
    source_refs: tuple[str, ...]
    structure_status: str
    user_original_idea: str | None = None
    advisory_only: bool = True


@dataclass(frozen=True, slots=True)
class FigureSelectionRequest:
    mode: FigureMode
    data_semantics: DataSemantics
    result_type: ResultType
    current_chart_type: str | None = None
    visualization_candidate: VisualizationCandidate | None = None


@dataclass(frozen=True, slots=True)
class FigureSelection:
    primary: str
    alternatives: tuple[str, ...]
    rationale: str
    preserves_chart_type: bool


def assess_figure_value(signals: FigureValueSignals) -> FigureValueDecision:
    names = (
        ("information_compression", signals.information_compression),
        ("structure_discovery", signals.structure_discovery),
        ("mechanism_explanation", signals.mechanism_explanation),
        ("evidence", signals.evidence),
        ("innovation_visibility", signals.innovation_visibility),
    )
    satisfied = tuple(name for name, enabled in names if enabled)
    if not satisfied:
        return FigureValueDecision(
            decision="NO_FIGURE_NEEDED",
            satisfied_dimensions=(),
            reason="Prose or a table communicates the registered content without material loss.",
        )
    return FigureValueDecision(
        decision="FIGURE_CANDIDATE",
        satisfied_dimensions=satisfied,
        reason="The figure has at least one declared reviewer-facing information value.",
    )


def detect_result_type(evidence: ResultTypeEvidence | ResultType | str) -> ResultType:
    """Classify from explicit provenance, never from persuasive wording."""

    if isinstance(evidence, ResultType):
        return evidence
    if isinstance(evidence, str):
        try:
            return ResultType(evidence.strip().upper())
        except ValueError as exc:
            raise ValueError(f"Unsupported result type: {evidence}") from exc
    kind = evidence.source_kind.strip().lower().replace("-", "_").replace(" ", "_")
    if evidence.inference_performed:
        return ResultType.STATISTICAL_INFERENCE
    if evidence.optimization_problem:
        return ResultType.OPTIMIZATION
    if kind in {"monte_carlo", "simulation", "discrete_event_simulation"}:
        return ResultType.SIMULATION
    if kind in {"stochastic_process", "randomized_algorithm"}:
        return ResultType.STOCHASTIC
    if evidence.deterministic_model:
        return ResultType.DETERMINISTIC
    if evidence.sampled_observations:
        return ResultType.EMPIRICAL
    raise ValueError("Result type needs explicit generation-mechanism evidence")


def annotation_policy(
    result_type: ResultType, *, registered_repeats: int = 0
) -> AnnotationPolicy:
    if result_type in {ResultType.DETERMINISTIC, ResultType.OPTIMIZATION}:
        return AnnotationPolicy(
            False,
            False,
            False,
            ("Do not add error bars, confidence intervals, p-values, or significance stars.",),
        )
    if result_type in {ResultType.STOCHASTIC, ResultType.SIMULATION}:
        allowed = registered_repeats > 1
        return AnnotationPolicy(
            allowed,
            False,
            False,
            (
                "Uncertainty must be computed from registered repeated runs; name SD, SE, CI, quantile, or distribution.",
            )
            if allowed
            else ("Register repeated runs before showing uncertainty.",),
        )
    if result_type is ResultType.STATISTICAL_INFERENCE:
        return AnnotationPolicy(
            True,
            True,
            True,
            (
                "Intervals, tests, multiplicity handling, and effect sizes must reference registered inference outputs.",
            ),
        )
    return AnnotationPolicy(
        False,
        False,
        False,
        ("Empirical observations alone do not authorize inferential annotations.",),
    )


_STRUCTURE_TO_VISUAL = {
    "MONOTONICITY": "monotonicity",
    "THRESHOLD": "threshold_phase",
    "FIRST_PASSAGE": "threshold_phase",
    "PIECEWISE": "threshold_phase",
    "STATE_COMPRESSION": "search_space_compression",
    "DIMENSION_REDUCTION": "search_space_compression",
    "SPARSITY": "search_space_compression",
    "GEOMETRIC_EQUIVALENCE": "geometry",
    "FRONTIER": "feasible_region",
    "EVENT_ORDERING": "state_transition",
    "RECURRENCE": "state_transition",
    "NESTED_EVENTS": "state_transition",
    "CONVEXITY": "optimization_landscape",
}


def visualization_candidate_from_structure(
    *,
    structure_type: str,
    structure_status: str,
    message: str,
    source_refs: Iterable[str],
    user_original_idea: str | None = None,
) -> VisualizationCandidate | None:
    """Translate a retained structure into a non-gate visual interface object."""

    status = structure_status.strip().upper()
    if status in {"REJECTED", "NOT_APPLICABLE"}:
        return None
    candidate_type = _STRUCTURE_TO_VISUAL.get(structure_type.strip().upper())
    if candidate_type is None:
        return None
    sources = tuple(dict.fromkeys(item.strip() for item in source_refs if item.strip()))
    if not message.strip() or not sources:
        raise ValueError("VisualizationCandidate needs a reviewer message and source references")
    original = user_original_idea.strip() if user_original_idea else None
    return VisualizationCandidate(
        candidate_type=candidate_type,
        message=message.strip(),
        source_refs=sources,
        structure_status=status,
        user_original_idea=original or None,
    )


def figure_priority(
    role: FigureRole, importance: FigureImportance, *, innovation_visible: bool = False
) -> FigurePriority:
    if importance is FigureImportance.HIGH and (
        innovation_visible or role in {FigureRole.STRUCTURE, FigureRole.MECHANISM}
    ):
        return FigurePriority.S
    if importance is FigureImportance.HIGH or role in {
        FigureRole.RESULT,
        FigureRole.COMPARISON,
        FigureRole.OPTIMIZATION,
    }:
        return FigurePriority.A
    if role in {FigureRole.DIAGNOSTIC, FigureRole.SENSITIVITY, FigureRole.UNCERTAINTY}:
        return FigurePriority.B
    return FigurePriority.C


_REDESIGN_CHOICES: dict[DataSemantics, tuple[str, ...]] = {
    DataSemantics.TIME: ("line", "step", "interval_plot", "small_multiples"),
    DataSemantics.CATEGORY: ("dot_plot", "sorted_bar", "lollipop"),
    DataSemantics.BIVARIATE: ("scatter", "regression", "residual_plot"),
    DataSemantics.PARAMETER_GRID: ("heatmap", "contour", "surface_if_geometry_requires"),
    DataSemantics.SPATIAL: ("trajectory", "map", "geometry_diagram", "spatial_heatmap"),
    DataSemantics.OPTIMIZATION: (
        "feasible_region",
        "pareto_frontier",
        "objective_landscape",
        "convergence_curve",
    ),
    DataSemantics.MULTI_CRITERIA: (
        "dot_matrix",
        "heatmap",
        "parallel_coordinates",
        "grouped_bar",
        "radar_if_axes_are_comparable",
    ),
    DataSemantics.DISTRIBUTION: ("distribution", "ecdf", "box_or_violin"),
    DataSemantics.WORKFLOW: ("mechanism_diagram",),
}

_INNOVATION_PRIMARY = {
    "search_space_compression": "search_space_compression",
    "pruning": "search_space_compression",
    "threshold_phase": "threshold_phase",
    "monotonicity": "annotated_monotonic_curve",
    "geometry": "geometry_diagram",
    "feasible_region": "feasible_region",
    "state_transition": "state_transition_diagram",
    "optimization_landscape": "objective_landscape",
}


def select_figure(request: FigureSelectionRequest) -> FigureSelection:
    if request.mode is FigureMode.BEAUTIFY:
        if not request.current_chart_type or not request.current_chart_type.strip():
            raise ValueError("Beautify Mode requires the existing chart type")
        return FigureSelection(
            primary=request.current_chart_type.strip(),
            alternatives=(),
            rationale="Beautify Mode preserves data, chart type, and semantics.",
            preserves_chart_type=True,
        )
    choices = _REDESIGN_CHOICES[request.data_semantics]
    primary = choices[0]
    if request.visualization_candidate is not None:
        primary = _INNOVATION_PRIMARY.get(
            request.visualization_candidate.candidate_type, primary
        )
    alternatives = tuple(item for item in choices if item != primary)
    return FigureSelection(
        primary=primary,
        alternatives=alternatives,
        rationale="Redesign Mode selects by data and mathematical semantics; 3D and radar remain conditional.",
        preserves_chart_type=False,
    )
