"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..anova import kruskal_wallis, one_way_anova, welch_anova
from ..descriptive import describe_by_group
from ..effect_sizes import hedges_g
from ..hypotheses import (
    independent_t_test,
    mann_whitney_test,
)
from ..selection import select_primary_model
from ..types import HypothesisTestResult


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _two_group_comparison(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
    *,
    outcome: str,
    group: str,
    values: np.ndarray,
    groups: np.ndarray,
) -> StatisticsEvidence:
    """Compare exactly two independent groups with registered alternatives."""
    config = context.config
    alpha = float(config["hypotheses"]["alpha"])
    alternative = _configured_alternative(prepared, config)
    levels = sorted(set(groups.tolist()), key=str)
    if len(levels) != 2:
        raise ValueError("Two-group comparison requires exactly two groups.")
    first = values[np.asarray([item == levels[0] for item in groups], dtype=bool)]
    second = values[np.asarray([item == levels[1] for item in groups], dtype=bool)]
    student = independent_t_test(
        first,
        second,
        equal_var=True,
        alternative=alternative,
        confidence=1 - alpha,
    )
    welch = independent_t_test(
        first,
        second,
        equal_var=False,
        alternative=alternative,
        confidence=1 - alpha,
    )
    rank = mann_whitney_test(first, second, alternative=alternative)
    results: dict[str, HypothesisTestResult] = {
        "independent_t": student,
        "welch_t": welch,
        "mann_whitney": rank,
    }
    candidates = [
        name for name in config["models"]["candidates"] if name in results
    ]
    if not candidates:
        raise ValueError(
            "A two-group comparison requires independent_t, welch_t, or "
            "mann_whitney as a configured candidate."
        )
    levene = stats.levene(first, second, center="median")
    shapiro_first = stats.shapiro(first) if 3 <= first.size <= 5000 else None
    shapiro_second = stats.shapiro(second) if 3 <= second.size <= 5000 else None
    model_rows = [
        {
            "model": "zero_difference",
            "role": "baseline",
            "status": "succeeded",
            "validation_status": "passed",
            "statistic": 0.0,
            "p_value": None,
            "effect_size": 0.0,
            "effect_size_name": "zero_difference",
            "diagnostic_high_risk": False,
            "notes": "Pre-specified null baseline: the group difference is zero.",
        }
    ]
    for name, result in results.items():
        diagnostic_high_risk = bool(
            name == "independent_t" and levene.pvalue < alpha
        )
        row = _test_model_row(
            name,
            result,
            diagnostic_high_risk=diagnostic_high_risk,
        )
        row["role"] = "candidate" if name in candidates else "robustness"
        model_rows.append(row)
    selection = select_primary_model(
        [_model_row(model_rows, name) for name in candidates],
        objective=str(config["task"]["objective"]),
        configured=config["models"].get("selected"),
    )
    selected_model = str(selection["selected_model"])
    selected_result = results[selected_model]
    summaries = describe_by_group(values, groups, confidence=1 - alpha)
    coefficient_rows: list[dict[str, Any]] = []
    for item in summaries:
        interval = item.summary.mean_confidence_interval
        coefficient_rows.append(
            {
                "term": f"group_mean[{item.group}]",
                "group": item.group,
                "estimate": item.summary.mean,
                "standard_error": (
                    item.summary.standard_deviation / np.sqrt(item.summary.n)
                    if item.summary.n > 1
                    else None
                ),
                "statistic": None,
                "p_value": None,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "confidence": 1 - alpha,
                "n": item.summary.n,
                "source_model": "descriptive_group_means",
            }
        )
    for name, result in (
        ("independent_t", student),
        ("welch_t", welch),
    ):
        interval = result.confidence_interval
        coefficient_rows.append(
            {
                "term": f"{levels[0]}-{levels[1]}",
                "group": f"{levels[0]}|{levels[1]}",
                "estimate": result.estimate,
                "standard_error": None,
                "statistic": result.statistic,
                "p_value": result.p_value,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "confidence": 1 - alpha,
                "n": result.n,
                "source_model": name,
            }
        )
    mean_bootstrap = _independent_group_bootstrap(
        values,
        groups,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    median_bootstrap = _independent_group_statistic_bootstrap(
        first,
        second,
        statistic=np.median,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]) + 1,
    )
    mean_interval = np.quantile(mean_bootstrap, [alpha / 2, 1 - alpha / 2])
    median_interval = np.quantile(
        median_bootstrap,
        [alpha / 2, 1 - alpha / 2],
    )
    median_difference = float(np.median(first) - np.median(second))
    coefficient_rows.append(
        {
            "term": f"median({levels[0]})-median({levels[1]})",
            "group": f"{levels[0]}|{levels[1]}",
            "estimate": median_difference,
            "standard_error": None,
            "statistic": rank.statistic,
            "p_value": rank.p_value,
            "ci_lower": float(median_interval[0]),
            "ci_upper": float(median_interval[1]),
            "confidence": 1 - alpha,
            "n": rank.n,
            "source_model": "mann_whitney_with_independent_bootstrap_interval",
        }
    )
    hypothesis_rows = _test_hypothesis_rows(
        list(results.items()),
        prepared,
        config,
    )
    effect_rows = [
        {
            "effect": student.effect_size_name,
            "term": f"{levels[0]}-{levels[1]}",
            "estimate": student.effect_size,
            "source_model": "independent_t",
            "interpretation": "standardized independent-group mean difference",
        },
        {
            "effect": "hedges_g",
            "term": f"{levels[0]}-{levels[1]}",
            "estimate": hedges_g(first, second),
            "source_model": "welch_t",
            "interpretation": "small-sample corrected standardized mean difference",
        },
        {
            "effect": rank.effect_size_name,
            "term": f"{levels[0]}-{levels[1]}",
            "estimate": rank.effect_size,
            "source_model": "mann_whitney",
            "interpretation": (
                "rank-biserial direction and magnitude; a location-shift "
                "interpretation also requires similarly shaped distributions"
            ),
        },
    ]
    selected_interval = (
        [
            selected_result.confidence_interval.lower,
            selected_result.confidence_interval.upper,
        ]
        if selected_result.confidence_interval is not None
        else [float(median_interval[0]), float(median_interval[1])]
    )
    diagnostic_payload = {
        "group_count": 2,
        "group_sizes": {
            str(levels[0]): int(first.size),
            str(levels[1]): int(second.size),
        },
        "group_means": {
            str(levels[0]): float(np.mean(first)),
            str(levels[1]): float(np.mean(second)),
        },
        "group_standard_deviations": {
            str(levels[0]): float(np.std(first, ddof=1)),
            str(levels[1]): float(np.std(second, ddof=1)),
        },
        "levene_statistic": float(levene.statistic),
        "levene_p_value": float(levene.pvalue),
        "shapiro_p_values": {
            str(levels[0]): (
                float(shapiro_first.pvalue) if shapiro_first else None
            ),
            str(levels[1]): (
                float(shapiro_second.pvalue) if shapiro_second else None
            ),
        },
        "normality_and_variance_tests_are_auxiliary": True,
        "automatic_outlier_deletion": False,
    }
    warnings = [
        warning for result in results.values() for warning in result.warnings
    ]
    if levene.pvalue < alpha:
        warnings.append(
            "Group variances differ; the Welch and rank-based sensitivity "
            "results are retained and the equal-variance t result is flagged."
        )
    return StatisticsEvidence(
        task_type="group_comparison",
        selected_model=selected_model,
        baseline_type="zero_difference",
        estimation_method=selected_model,
        decision_reason=str(selection["decision_reason"]),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model=selected_model,
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected_model,
            "groups": [str(levels[0]), str(levels[1])],
            "statistic": selected_result.statistic,
            "p_value": selected_result.p_value,
            "estimate": (
                selected_result.estimate
                if selected_result.estimate is not None
                else median_difference
            ),
            "effect_size": selected_result.effect_size,
            "effect_size_name": selected_result.effect_size_name,
            "confidence_interval": selected_interval,
            "conclusion_level": "statistical_difference",
        },
        robustness={
            "independent_t": student.to_dict(),
            "welch_t": welch.to_dict(),
            "mann_whitney": rank.to_dict(),
            "bootstrap_mean_difference": {
                "iterations": len(mean_bootstrap),
                "ci_lower": float(mean_interval[0]),
                "ci_upper": float(mean_interval[1]),
            },
            "bootstrap_median_difference": {
                "iterations": len(median_bootstrap),
                "ci_lower": float(median_interval[0]),
                "ci_upper": float(median_interval[1]),
            },
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=True,
            effect=selected_result.effect_size is not None,
            diagnostics=True,
            multicollinearity=False,
            sample_out=False,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=str(config["hypotheses"]["multiple_testing"]),
        ),
        bootstrap_rows=[
            {
                "statistic": "independent_group_mean_difference",
                "estimate": float(np.mean(first) - np.mean(second)),
                "ci_lower": float(mean_interval[0]),
                "ci_upper": float(mean_interval[1]),
                "confidence": 1 - alpha,
                "iterations": len(mean_bootstrap),
                "resampling_unit": "independent_within_group",
            },
            {
                "statistic": "independent_group_median_difference",
                "estimate": median_difference,
                "ci_lower": float(median_interval[0]),
                "ci_upper": float(median_interval[1]),
                "confidence": 1 - alpha,
                "iterations": len(median_bootstrap),
                "resampling_unit": "independent_within_group",
            },
        ],
        bootstrap_values=mean_bootstrap,
        warnings=_warning_rows(
            warnings,
            code_prefix="TWO_GROUP_COMPARISON",
            category="independent_group_assumptions",
        ),
    )


def _group_comparison(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    outcome = str(config["analysis"]["outcome"])
    group = str(config["analysis"]["group"])
    frame = prepared.analysis_frame[[outcome, group]].copy()
    frame[outcome] = pd.to_numeric(frame[outcome], errors="coerce")
    frame = frame.dropna()
    values = frame[outcome].to_numpy(dtype=float)
    groups = frame[group].to_numpy(dtype=object)
    if len(set(groups.tolist())) == 2:
        return _two_group_comparison(
            context,
            prepared,
            outcome=outcome,
            group=group,
            values=values,
            groups=groups,
        )
    alpha = float(config["hypotheses"]["alpha"])
    ordinary = one_way_anova(values, groups, alpha=alpha, include_posthoc=True)
    welch = welch_anova(values, groups)
    rank = kruskal_wallis(values, groups)
    results = {
        "one_way_anova": ordinary,
        "welch_anova": welch,
        "kruskal_wallis": rank,
    }
    candidates = [
        name for name in config["models"]["candidates"] if name in results
    ]
    if not candidates:
        raise ValueError("No configured group-comparison candidate was executed.")
    model_rows = [
        {
            "model": "zero_difference",
            "role": "baseline",
            "status": "succeeded",
            "validation_status": "passed",
            "statistic": 0.0,
            "p_value": None,
            "effect_size": 0.0,
            "effect_size_name": "zero_difference",
            "diagnostic_high_risk": False,
            "notes": "Pre-specified null baseline: all group location differences are zero.",
        }
    ]
    for name, result in results.items():
        model_rows.append(
            {
                "model": name,
                "role": "candidate" if name in candidates else "robustness",
                "status": "succeeded",
                "validation_status": "passed",
                "statistic": result.statistic,
                "p_value": result.p_value,
                "degrees_of_freedom": list(result.degrees_of_freedom),
                "effect_size": result.effect_size,
                "effect_size_name": result.effect_size_name,
                "diagnostic_high_risk": bool(
                    name == "one_way_anova"
                    and ordinary.variance_homogeneity_p_value is not None
                    and ordinary.variance_homogeneity_p_value < alpha
                ),
                "notes": "; ".join(result.warnings),
            }
        )
    selection = select_primary_model(
        [_model_row(model_rows, name) for name in candidates],
        objective=str(config["task"]["objective"]),
        configured=config["models"].get("selected"),
    )
    selected_model = str(selection["selected_model"])
    selected_result = results[selected_model]

    summaries = describe_by_group(values, groups, confidence=1 - alpha)
    coefficient_rows: list[dict[str, Any]] = []
    for item in summaries:
        interval = item.summary.mean_confidence_interval
        coefficient_rows.append(
            {
                "term": f"group_mean[{item.group}]",
                "group": item.group,
                "estimate": item.summary.mean,
                "standard_error": (
                    item.summary.standard_deviation / np.sqrt(item.summary.n)
                    if item.summary.n > 1
                    else None
                ),
                "statistic": None,
                "p_value": None,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "confidence": 1 - alpha,
                "n": item.summary.n,
                "source_model": "descriptive_group_means",
            }
        )
    if selected_model == "one_way_anova":
        pairwise_coefficients, pairwise_hypotheses, pairwise_effects = (
            _tukey_posthoc_evidence(
                ordinary.posthoc,
                values,
                groups,
                alpha=alpha,
                family_id=f"{config['hypotheses']['family_id']}:posthoc",
                hypothesis_prefix=prepared.hypotheses[0].hypothesis_id,
            )
        )
        posthoc_method = "tukey_hsd_simultaneous"
    elif selected_model == "kruskal_wallis":
        pairwise_coefficients, pairwise_hypotheses, pairwise_effects = (
            _pairwise_rank_evidence(
                values,
                groups,
                alpha=alpha,
                correction=str(config["hypotheses"]["multiple_testing"]),
                family_id=f"{config['hypotheses']['family_id']}:posthoc",
                hypothesis_prefix=prepared.hypotheses[0].hypothesis_id,
                iterations=int(config["validation"]["bootstrap_iterations"]),
                random_seed=int(config["validation"]["random_seed"]),
            )
        )
        posthoc_method = "pairwise_mann_whitney_with_declared_correction"
    else:
        pairwise_coefficients, pairwise_hypotheses, pairwise_effects = (
            _pairwise_welch_evidence(
            values,
            groups,
            alpha=alpha,
            correction=str(config["hypotheses"]["multiple_testing"]),
            family_id=f"{config['hypotheses']['family_id']}:posthoc",
            hypothesis_prefix=prepared.hypotheses[0].hypothesis_id,
        )
        )
        posthoc_method = (
            "pairwise_welch_with_declared_p_correction_and_"
            "bonferroni_simultaneous_intervals"
        )
    coefficient_rows.extend(pairwise_coefficients)
    hypothesis_rows = [
        *_anova_hypothesis_rows(results, prepared, config),
        *pairwise_hypotheses,
    ]
    effect_rows = [
        {
            "effect": result.effect_size_name,
            "term": "group",
            "estimate": result.effect_size,
            "source_model": name,
            "interpretation": (
                "variance share for ANOVA"
                if result.effect_size_name == "eta_squared"
                else "rank-based omnibus effect"
            ),
        }
        for name, result in results.items()
        if result.effect_size is not None
    ]
    effect_rows.extend(pairwise_effects)
    selected_effect = selected_result.effect_size
    selected_effect_name = selected_result.effect_size_name
    selected_effect_source = selected_model
    if selected_effect is None and selected_model == "welch_anova":
        selected_effect = ordinary.effect_size
        selected_effect_name = "eta_squared_descriptive"
        selected_effect_source = "raw_between_total_sum_of_squares"
    bootstrap_values = _independent_group_bootstrap(
        values,
        groups,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    interval = np.quantile(bootstrap_values, [alpha / 2, 1 - alpha / 2])
    bootstrap_rows = [
        {
            "statistic": "difference_in_means_first_two_groups",
            "estimate": float(np.mean(bootstrap_values)),
            "ci_lower": float(interval[0]),
            "ci_upper": float(interval[1]),
            "confidence": 1 - alpha,
            "iterations": len(bootstrap_values),
            "resampling_unit": "independent_within_group",
        }
    ]
    diagnostic_payload = {
        "variance_homogeneity_statistic": ordinary.variance_homogeneity_statistic,
        "variance_homogeneity_p_value": ordinary.variance_homogeneity_p_value,
        "group_count": len(summaries),
        "group_sizes": {
            str(item.group): item.summary.n for item in summaries
        },
        "normality_is_auxiliary": True,
        "automatic_group_exclusion": False,
    }
    method_warnings = _warning_rows(
        [*ordinary.warnings, *welch.warnings, *rank.warnings],
        code_prefix="GROUP_COMPARISON",
        category="group_assumptions",
    )
    return StatisticsEvidence(
        task_type="group_comparison",
        selected_model=selected_model,
        baseline_type="zero_difference",
        estimation_method=selected_model,
        decision_reason=str(selection["decision_reason"]),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model=selected_model,
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected_model,
            "statistic": selected_result.statistic,
            "p_value": selected_result.p_value,
            "degrees_of_freedom": list(selected_result.degrees_of_freedom),
            "effect_size": selected_effect,
            "effect_size_name": selected_effect_name,
            "effect_size_source": selected_effect_source,
            "posthoc_method": posthoc_method,
            "conclusion_level": "statistical_difference",
        },
        robustness={
            "ordinary_anova": ordinary.to_dict(),
            "welch_anova": welch.to_dict(),
            "kruskal_wallis": rank.to_dict(),
            "bootstrap_iterations": len(bootstrap_values),
            "automatic_outlier_deletion": False,
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=bool(pairwise_coefficients),
            effect=selected_effect is not None,
            diagnostics=True,
            multicollinearity=False,
            sample_out=False,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=str(config["hypotheses"]["multiple_testing"]),
        ),
        bootstrap_rows=bootstrap_rows,
        bootstrap_values=bootstrap_values,
        warnings=method_warnings,
    )
