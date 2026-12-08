"""V1 figure taxonomy shared by planning, selection, and audit.

Each taxonomy entry is the single registration point for one figure category.
It maps to the existing reviewer-first semantics instead of introducing a
parallel selection system.  V1 stays coarse; new categories are added as
entries, never as new call-site branches.
"""

from __future__ import annotations

from dataclasses import dataclass

from cumcm_lab.figures.semantics import DataSemantics, FigureRole


@dataclass(frozen=True)
class TaxonomyEntry:
    taxonomy_id: str
    title_zh: str
    data_semantics: DataSemantics
    figure_role: FigureRole
    typical_claim_kind: str
    default_template: str | None
    validation_role: str


FIGURE_TAXONOMY: tuple[TaxonomyEntry, ...] = (
    TaxonomyEntry("problem_schematic", "问题示意图", DataSemantics.WORKFLOW, FigureRole.MECHANISM, "abstraction", "mechanism-strategy", "problem_setup"),
    TaxonomyEntry("geometry_illustration", "几何示意图", DataSemantics.SPATIAL, FigureRole.STRUCTURE, "geometric_relation", "structure-path-2d3d", "structure_certificate"),
    TaxonomyEntry("mechanism", "机制图", DataSemantics.WORKFLOW, FigureRole.MECHANISM, "why_it_works", "mechanism-strategy", "mechanism"),
    TaxonomyEntry("variable_relationship", "变量关系图", DataSemantics.BIVARIATE, FigureRole.RESULT, "association", None, "evidence"),
    TaxonomyEntry("distribution", "分布图", DataSemantics.DISTRIBUTION, FigureRole.UNCERTAINTY, "distribution_shape", "distribution", "evidence"),
    TaxonomyEntry("model_fit", "拟合图", DataSemantics.BIVARIATE, FigureRole.RESULT, "fit_quality", "scatter-fit", "evidence"),
    TaxonomyEntry("model_validation", "模型验证图", DataSemantics.BIVARIATE, FigureRole.DIAGNOSTIC, "adequacy", "residual-diagnostic", "validation"),
    TaxonomyEntry("error_analysis", "误差分析图", DataSemantics.BIVARIATE, FigureRole.DIAGNOSTIC, "error_structure", "residual-diagnostic", "validation"),
    TaxonomyEntry("sensitivity", "敏感性分析图", DataSemantics.PARAMETER_GRID, FigureRole.SENSITIVITY, "decision_stability", "sensitivity-robustness", "robustness"),
    TaxonomyEntry("optimization_landscape", "优化景观图", DataSemantics.PARAMETER_GRID, FigureRole.STRUCTURE, "search_structure", "parameter-contour", "structure"),
    TaxonomyEntry("pareto_frontier", "Pareto前沿图", DataSemantics.OPTIMIZATION, FigureRole.OPTIMIZATION, "tradeoff", "pareto-feasible-region", "result"),
    TaxonomyEntry("parameter_scan", "参数扫描图", DataSemantics.PARAMETER_GRID, FigureRole.RESULT, "parameter_response", "parameter-contour", "evidence"),
    TaxonomyEntry("spatial_distribution", "空间分布图", DataSemantics.SPATIAL, FigureRole.RESULT, "spatial_pattern", "structure-path-2d3d", "evidence"),
    TaxonomyEntry("temporal_evolution", "时间演化图", DataSemantics.TIME, FigureRole.RESULT, "trajectory", "threshold-phase", "evidence"),
    TaxonomyEntry("algorithm_flow", "算法流程图", DataSemantics.WORKFLOW, FigureRole.WORKFLOW, "procedure", "mechanism-strategy", "process"),
    TaxonomyEntry("comparison", "对比图", DataSemantics.CATEGORY, FigureRole.COMPARISON, "relative_performance", "model-comparison", "evidence"),
    TaxonomyEntry("robustness", "稳健性图", DataSemantics.CATEGORY, FigureRole.SENSITIVITY, "stability", "heatmap-ranking-stability", "robustness"),
    TaxonomyEntry("final_strategy", "最终方案图", DataSemantics.OPTIMIZATION, FigureRole.RESULT, "decision", None, "result"),
    TaxonomyEntry("supplementary", "补充图", DataSemantics.CATEGORY, FigureRole.RESULT, "auxiliary_context", None, "auxiliary"),
)

TAXONOMY_BY_ID: dict[str, TaxonomyEntry] = {entry.taxonomy_id: entry for entry in FIGURE_TAXONOMY}

TAXONOMY_VERSION = 1


def taxonomy_entry(taxonomy_id: str) -> TaxonomyEntry:
    try:
        return TAXONOMY_BY_ID[taxonomy_id.strip().lower()]
    except KeyError as exc:
        supported = ", ".join(item.taxonomy_id for item in FIGURE_TAXONOMY)
        raise ValueError(f"Unknown figure taxonomy id: {taxonomy_id}; supported: {supported}") from exc
