"""Pure statistical modelling core for CUMCM workflows."""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    # anova
    "AnovaResult": ("anova", "AnovaResult"),
    "kruskal_wallis": ("anova", "kruskal_wallis"),
    "one_way_anova": ("anova", "one_way_anova"),
    "tukey_hsd": ("anova", "tukey_hsd"),
    "welch_anova": ("anova", "welch_anova"),
    # bootstrap
    "BootstrapResult": ("bootstrap", "BootstrapResult"),
    "bootstrap_correlation": ("bootstrap", "bootstrap_correlation"),
    "bootstrap_mean": ("bootstrap", "bootstrap_mean"),
    "bootstrap_median": ("bootstrap", "bootstrap_median"),
    "bootstrap_regression_coefficients": ("bootstrap", "bootstrap_regression_coefficients"),
    "bootstrap_statistic": ("bootstrap", "bootstrap_statistic"),
    # comparison
    "ModelComparisonRow": ("comparison", "ModelComparisonRow"),
    "compare_binary_models": ("comparison", "compare_binary_models"),
    "compare_continuous_models": ("comparison", "compare_continuous_models"),
    "continuous_metrics": ("comparison", "continuous_metrics"),
    # correlations
    "CorrelationMatrixResult": ("correlations", "CorrelationMatrixResult"),
    "correlation_matrix": ("correlations", "correlation_matrix"),
    "correlation_test": ("correlations", "correlation_test"),
    "partial_correlation": ("correlations", "partial_correlation"),
    # descriptive
    "CategoricalSummary": ("descriptive", "CategoricalSummary"),
    "GroupSummary": ("descriptive", "GroupSummary"),
    "describe_by_group": ("descriptive", "describe_by_group"),
    "describe_categorical": ("descriptive", "describe_categorical"),
    "describe_continuous": ("descriptive", "describe_continuous"),
    # diagnostics
    "RegressionDiagnostics": ("diagnostics", "RegressionDiagnostics"),
    "component_residuals": ("diagnostics", "component_residuals"),
    "diagnose_linear_model": ("diagnostics", "diagnose_linear_model"),
    # effect_sizes
    "cohen_d": ("effect_sizes", "cohen_d"),
    "cohens_d": ("effect_sizes", "cohens_d"),
    "cramers_v": ("effect_sizes", "cramers_v"),
    "eta_squared": ("effect_sizes", "eta_squared"),
    "hedges_g": ("effect_sizes", "hedges_g"),
    "odds_ratio": ("effect_sizes", "odds_ratio"),
    "omega_squared": ("effect_sizes", "omega_squared"),
    "paired_effect_size": ("effect_sizes", "paired_effect_size"),
    "partial_eta_squared": ("effect_sizes", "partial_eta_squared"),
    "risk_difference": ("effect_sizes", "risk_difference"),
    # hypotheses
    "chi_square_test": ("hypotheses", "chi_square_test"),
    "fisher_exact_test": ("hypotheses", "fisher_exact_test"),
    "independent_t_test": ("hypotheses", "independent_t_test"),
    "mann_whitney_test": ("hypotheses", "mann_whitney_test"),
    "one_sample_t_test": ("hypotheses", "one_sample_t_test"),
    "paired_t_test": ("hypotheses", "paired_t_test"),
    "run_hypothesis_test": ("hypotheses", "run_hypothesis_test"),
    "student_t_test": ("hypotheses", "student_t_test"),
    "two_proportion_test": ("hypotheses", "two_proportion_test"),
    "welch_t_test": ("hypotheses", "welch_t_test"),
    "wilcoxon_test": ("hypotheses", "wilcoxon_test"),
    # intervals
    "PredictionIntervals": ("intervals", "PredictionIntervals"),
    "mean_confidence_interval": ("intervals", "mean_confidence_interval"),
    "proportion_confidence_interval": ("intervals", "proportion_confidence_interval"),
    "regression_prediction_intervals": ("intervals", "regression_prediction_intervals"),
    # linear_regression
    "LinearRegressionFit": ("linear_regression", "LinearRegressionFit"),
    "fit_ols": ("linear_regression", "fit_ols"),
    "predict_ols": ("linear_regression", "predict_ols"),
    # logistic_regression
    "LogisticCoefficient": ("logistic_regression", "LogisticCoefficient"),
    "LogisticRegressionFit": ("logistic_regression", "LogisticRegressionFit"),
    "evaluate_binary": ("logistic_regression", "evaluate_binary"),
    "fit_logistic": ("logistic_regression", "fit_logistic"),
    "predict_logistic": ("logistic_regression", "predict_logistic"),
    # multicollinearity & multiple_testing
    "diagnose_multicollinearity": ("multicollinearity", "diagnose_multicollinearity"),
    "MultipleTestingResult": ("multiple_testing", "MultipleTestingResult"),
    "adjust_pvalues": ("multiple_testing", "adjust_pvalues"),
    # monte_carlo
    "MONTE_CARLO_CAPABILITY_CONTRACT": ("monte_carlo", "MONTE_CARLO_CAPABILITY_CONTRACT"),
    "FailureDirection": ("monte_carlo", "FailureDirection"),
    "MonteCarloPlan": ("monte_carlo", "MonteCarloPlan"),
    "MonteCarloResult": ("monte_carlo", "MonteCarloResult"),
    "MonteCarloStatus": ("monte_carlo", "MonteCarloStatus"),
    "run_controlled_monte_carlo": ("monte_carlo", "run_controlled_monte_carlo"),
    # probabilistic_feasibility
    "AdaptiveSamplingDecision": ("probabilistic_feasibility", "AdaptiveSamplingDecision"),
    "BinomialSampleSizePlan": ("probabilistic_feasibility", "BinomialSampleSizePlan"),
    "DownstreamDependencyAudit": ("probabilistic_feasibility", "DownstreamDependencyAudit"),
    "EvidenceGapDiagnosis": ("probabilistic_feasibility", "EvidenceGapDiagnosis"),
    "FreshHoldoutCheck": ("probabilistic_feasibility", "FreshHoldoutCheck"),
    "ProbabilityCertification": ("probabilistic_feasibility", "ProbabilityCertification"),
    "ProbabilityRequirement": ("probabilistic_feasibility", "ProbabilityRequirement"),
    "audit_downstream_dependency": ("probabilistic_feasibility", "audit_downstream_dependency"),
    "certify_probabilistic_feasibility": ("probabilistic_feasibility", "certify_probabilistic_feasibility"),
    "classify_probability_requirement": ("probabilistic_feasibility", "classify_probability_requirement"),
    "diagnose_evidence_gap": ("probabilistic_feasibility", "diagnose_evidence_gap"),
    "one_sided_wilson_bounds": ("probabilistic_feasibility", "one_sided_wilson_bounds"),
    "plan_binomial_sample_size": ("probabilistic_feasibility", "plan_binomial_sample_size"),
    "recommend_adaptive_sampling": ("probabilistic_feasibility", "recommend_adaptive_sampling"),
    "require_fresh_holdout": ("probabilistic_feasibility", "require_fresh_holdout"),
    # regularization
    "RegularizationResult": ("regularization", "RegularizationResult"),
    "fit_regularized": ("regularization", "fit_regularized"),
    "predict_regularized": ("regularization", "predict_regularized"),
    # tabular_ml
    "evaluate_clustering_stability": ("tabular_ml", "evaluate_clustering_stability"),
    "evaluate_tabular_classifiers": ("tabular_ml", "evaluate_tabular_classifiers"),
    # types
    "Alternative": ("types", "Alternative"),
    "BinaryMetrics": ("types", "BinaryMetrics"),
    "CategorySummary": ("types", "CategorySummary"),
    "CoefficientEstimate": ("types", "CoefficientEstimate"),
    "ConclusionLevel": ("types", "ConclusionLevel"),
    "ConfidenceInterval": ("types", "ConfidenceInterval"),
    "ContinuousSummary": ("types", "ContinuousSummary"),
    "CorrelationResult": ("types", "CorrelationResult"),
    "HypothesisSpec": ("types", "HypothesisSpec"),
    "HypothesisTestResult": ("types", "HypothesisTestResult"),
    "MulticollinearityResult": ("types", "MulticollinearityResult"),
    "TaskObjective": ("types", "TaskObjective"),
    "VariableRole": ("types", "VariableRole"),
    "VariableSpec": ("types", "VariableSpec"),
    "VariableType": ("types", "VariableType"),
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
