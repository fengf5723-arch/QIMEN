"""Compatibility facade for the pre-v0.5.2 statistics workflow import path.

New code should import task executors from :mod:`cumcm_lab.statistics.workflows`.
This facade deliberately contains no implementation and remains available for
existing callers throughout the v0.5.x compatibility window.
"""

from .workflows.common import (
    _apply_evidence_to_context,
    _finite_max,
    _metric_payload,
    _model_row,
    _validation_flags,
    _warning_rows,
)
from .workflows.contingency import _contingency_task
from .workflows.contracts import StatisticsEvidence
from .workflows.correlation import _correlation_task
from .workflows.data import (
    _add_interactions,
    _binary_baseline_oof,
    _binary_oof_raw,
    _continuous_oof,
    _encoded_columns,
    _fold_design,
    _full_regression_data,
    _linear_oof_raw,
    _mean_baseline_oof,
    _regression_split,
    _regularized_nested_cv_raw,
    _robust_covariance,
    _safe_folds,
    _safe_stratified_folds,
    _transform_frames,
)
from .workflows.descriptive import _descriptive_task
from .workflows.dispatcher import run_statistical_methods
from .workflows.evidence import (
    _adjust_hypothesis_rows,
    _anova_hypothesis_rows,
    _binary_levels,
    _binary_prediction_rows,
    _categorical_columns,
    _coefficient_hypotheses,
    _configured_alternative,
    _continuous_model_row,
    _correlation_rows,
    _diagnostic_rows,
    _directional_p_value,
    _encode_binary,
    _linear_coefficient_rows,
    _logistic_coefficient_rows,
    _prediction_rows,
    _test_hypothesis_rows,
    _test_model_row,
    _vif_rows,
)
from .workflows.group_comparison import (
    _group_comparison,
    _two_group_comparison,
)
from .workflows.logistic import _binary_relationship
from .workflows.one_sample import _one_sample_comparison
from .workflows.paired_comparison import _paired_comparison
from .workflows.posthoc import (
    _pairwise_rank_evidence,
    _pairwise_welch_evidence,
    _tukey_posthoc_evidence,
)
from .workflows.proportion import _proportion_comparison
from .workflows.regression import _linear_relationship
from .workflows.robustness import (
    _contingency_bootstrap_values,
    _correlation_bootstrap_draws,
    _independent_group_bootstrap,
    _independent_group_statistic_bootstrap,
    _one_sample_bootstrap,
    _paired_difference_bootstrap,
    _paired_statistic_bootstrap,
    _regression_bootstrap_draws,
)


__all__ = [
    name
    for name in globals()
    if name == "StatisticsEvidence"
    or name == "run_statistical_methods"
    or name.startswith("_")
]
