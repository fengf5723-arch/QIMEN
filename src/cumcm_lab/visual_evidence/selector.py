"""Figure Type Selector: from figure claim and mathematical object to chart type.

Chart choice is driven by the mathematical information structure, never by how
advanced a chart looks.  This module is a thin layer over the existing
reviewer-first selection in :mod:`cumcm_lab.figures.semantics`.
"""

from __future__ import annotations

from dataclasses import dataclass

from cumcm_lab.figures.semantics import (
    DataSemantics,
    FigureMode,
    FigureSelectionRequest,
    ResultType,
    select_figure,
)

MATH_OBJECT_TO_SEMANTICS: dict[str, DataSemantics] = {
    "trend": DataSemantics.TIME,
    "monotonicity": DataSemantics.TIME,
    "threshold": DataSemantics.TIME,
    "first_passage": DataSemantics.TIME,
    "piecewise": DataSemantics.TIME,
    "saturation": DataSemantics.TIME,
    "forecast": DataSemantics.TIME,
    "temporal": DataSemantics.TIME,
    "association": DataSemantics.BIVARIATE,
    "correlation": DataSemantics.BIVARIATE,
    "fit": DataSemantics.BIVARIATE,
    "prediction": DataSemantics.BIVARIATE,
    "validation": DataSemantics.BIVARIATE,
    "distribution": DataSemantics.DISTRIBUTION,
    "uncertainty": DataSemantics.DISTRIBUTION,
    "repeated_simulation": DataSemantics.DISTRIBUTION,
    "parameter_grid": DataSemantics.PARAMETER_GRID,
    "parameter_scan": DataSemantics.PARAMETER_GRID,
    "landscape": DataSemantics.PARAMETER_GRID,
    "sensitivity": DataSemantics.PARAMETER_GRID,
    "spatial": DataSemantics.SPATIAL,
    "geometry": DataSemantics.SPATIAL,
    "trajectory": DataSemantics.SPATIAL,
    "optimum": DataSemantics.OPTIMIZATION,
    "feasible_region": DataSemantics.OPTIMIZATION,
    "pareto": DataSemantics.OPTIMIZATION,
    "binding_constraint": DataSemantics.OPTIMIZATION,
    "comparison": DataSemantics.CATEGORY,
    "ranking": DataSemantics.CATEGORY,
    "evaluation": DataSemantics.CATEGORY,
    "stability": DataSemantics.CATEGORY,
    "mechanism": DataSemantics.WORKFLOW,
    "procedure": DataSemantics.WORKFLOW,
    "state_compression": DataSemantics.OPTIMIZATION,
    "dimension_reduction": DataSemantics.OPTIMIZATION,
    "pruning": DataSemantics.OPTIMIZATION,
}

# Chart primitives to reviewer-first render templates.  ``None`` means the
# primitive has no matplotlib template and must be produced through the
# declared drawio/academic-svg/matlab backend or a richer registered template.
CHART_TO_TEMPLATE: dict[str, str | None] = {
    "line": "threshold-phase",
    "step": "threshold-phase",
    "interval_plot": "trend-uncertainty",
    "small_multiples": None,
    "dot_plot": "model-comparison",
    "sorted_bar": None,
    "lollipop": None,
    "scatter": "scatter-fit",
    "regression": "scatter-fit",
    "residual_plot": "residual-diagnostic",
    "heatmap": "heatmap-ranking-stability",
    "contour": "parameter-contour",
    "surface_if_geometry_requires": None,
    "trajectory": "structure-path-2d3d",
    "map": None,
    "geometry_diagram": "structure-path-2d3d",
    "spatial_heatmap": "heatmap-ranking-stability",
    "feasible_region": "pareto-feasible-region",
    "pareto_frontier": "pareto-feasible-region",
    "objective_landscape": "parameter-contour",
    "convergence_curve": "threshold-phase",
    "dot_matrix": None,
    "parallel_coordinates": None,
    "grouped_bar": None,
    "radar_if_axes_are_comparable": None,
    "distribution": "distribution",
    "ecdf": None,
    "box_or_violin": "distribution",
    "mechanism_diagram": "mechanism-strategy",
    "annotated_monotonic_curve": "threshold-phase",
    "state_transition_diagram": "mechanism-strategy",
    "search_space_compression": "search-space-compression",
}


@dataclass(frozen=True)
class FigureTypeRecommendation:
    primary_chart: str
    alternatives: tuple[str, ...]
    template_id: str | None
    rationale: str
    preserves_chart_type: bool


def select_figure_type(
    *,
    claim: str,
    mathematical_object: str,
    result_type: ResultType | str = ResultType.EMPIRICAL,
    data_semantics: DataSemantics | str | None = None,
    figure_mode: FigureMode | str = FigureMode.REDESIGN,
    current_chart_type: str | None = None,
) -> FigureTypeRecommendation:
    """Pick the primary chart, alternatives, and render template for one claim."""

    if not claim.strip():
        raise ValueError("A figure claim is required before selecting a chart type")
    object_key = mathematical_object.strip().lower()
    if data_semantics is not None:
        semantics = (
            data_semantics
            if isinstance(data_semantics, DataSemantics)
            else DataSemantics(str(data_semantics).strip().lower())
        )
    elif object_key in MATH_OBJECT_TO_SEMANTICS:
        semantics = MATH_OBJECT_TO_SEMANTICS[object_key]
    else:
        supported = ", ".join(sorted(MATH_OBJECT_TO_SEMANTICS))
        raise ValueError(
            f"Unknown mathematical_object: {mathematical_object}; supported: {supported}"
        )
    mode = figure_mode if isinstance(figure_mode, FigureMode) else FigureMode(str(figure_mode).strip().upper())
    selection = select_figure(
        FigureSelectionRequest(
            mode=mode,
            data_semantics=semantics,
            result_type=(
                result_type
                if isinstance(result_type, ResultType)
                else ResultType(str(result_type).strip().upper())
            ),
            current_chart_type=current_chart_type,
        )
    )
    template = CHART_TO_TEMPLATE.get(selection.primary)
    return FigureTypeRecommendation(
        primary_chart=selection.primary,
        alternatives=selection.alternatives,
        template_id=template,
        rationale=selection.rationale,
        preserves_chart_type=selection.preserves_chart_type,
    )
