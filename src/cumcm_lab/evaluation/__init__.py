"""Comprehensive-evaluation mathematical core for CUMCM workflows."""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "AHPConsistencyError": ("ahp", "AHPConsistencyError"),
    "AHPResult": ("ahp", "AHPResult"),
    "calculate_ahp": ("ahp", "calculate_ahp"),
    "perturb_ahp_matrix": ("ahp", "perturb_ahp_matrix"),
    "synthesize_hierarchy": ("ahp", "synthesize_hierarchy"),
    "validate_ahp_matrix": ("ahp", "validate_ahp_matrix"),
    "audit_indicator_data": ("audit", "audit_indicator_data"),
    "require_audit_pass": ("audit", "require_audit_pass"),
    "compare_rankings": ("comparison", "compare_rankings"),
    "compare_weight_vectors": ("comparison", "compare_weight_vectors"),
    "kendall_rank_correlation": ("comparison", "kendall_rank_correlation"),
    "spearman_rank_correlation": ("comparison", "spearman_rank_correlation"),
    "top_k_consistency": ("comparison", "top_k_consistency"),
    "top_k_indices": ("comparison", "top_k_indices"),
    "load_evaluation_config": ("config", "load_evaluation_config"),
    "validate_evaluation_config": ("config", "validate_evaluation_config"),
    "critic_weights": ("critic", "critic_weights"),
    "entropy_weights": ("entropy", "entropy_weights"),
    "build_relation_matrix": ("fuzzy", "build_relation_matrix"),
    "fuzzy_evaluate": ("fuzzy", "fuzzy_evaluate"),
    "fuzzy_evaluate_two_level": ("fuzzy", "fuzzy_evaluate_two_level"),
    "piecewise_linear_membership": ("fuzzy", "piecewise_linear_membership"),
    "trapezoidal_membership": ("fuzzy", "trapezoidal_membership"),
    "triangular_membership": ("fuzzy", "triangular_membership"),
    "validate_fuzzy_relation": ("fuzzy", "validate_fuzzy_relation"),
    "indicator_from_mapping": ("indicators", "indicator_from_mapping"),
    "parse_indicators": ("indicators", "parse_indicators"),
    "compare_normalizations": ("normalization", "compare_normalizations"),
    "normalize_matrix": ("normalization", "normalize_matrix"),
    "pca_composite_score": ("pca_score", "pca_composite_score"),
    "EvaluationPipelineError": ("pipeline", "EvaluationPipelineError"),
    "EvaluationRunSummary": ("pipeline", "EvaluationRunSummary"),
    "run_evaluation_pipeline": ("pipeline", "run_evaluation_pipeline"),
    "SelectionContext": ("selection", "SelectionContext"),
    "select_evaluation_methods": ("selection", "select_evaluation_methods"),
    "bootstrap_rank_stability": ("stability", "bootstrap_rank_stability"),
    "normalization_rank_stability": ("stability", "normalization_rank_stability"),
    "weight_perturbation_stability": ("stability", "weight_perturbation_stability"),
    "topsis": ("topsis", "topsis"),
    "transform_indicators": ("transforms", "transform_indicators"),
    "EvaluationMethod": ("types", "EvaluationMethod"),
    "EvaluationObject": ("types", "EvaluationObject"),
    "IndicatorDirection": ("types", "IndicatorDirection"),
    "IndicatorSpec": ("types", "IndicatorSpec"),
    "NormalizationMethod": ("types", "NormalizationMethod"),
    "WeightMethod": ("types", "WeightMethod"),
    "validate_closed_loop_evidence": ("validation", "validate_closed_loop_evidence"),
    "validate_ranking": ("validation", "validate_ranking"),
    "rank_descending": ("weighted_score", "rank_descending"),
    "weighted_score": ("weighted_score", "weighted_score"),
    "alpha_weight_path": ("weights", "alpha_weight_path"),
    "combine_weights": ("weights", "combine_weights"),
    "equal_weights": ("weights", "equal_weights"),
    "normalize_weights": ("weights", "normalize_weights"),
    "validate_weights": ("weights", "validate_weights"),
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
