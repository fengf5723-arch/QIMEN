"""Split statistical workflow implementation; behavior preserved from v0.5.1."""



import numpy as np
import pandas as pd
from scipy import stats

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..hypotheses import (
    paired_t_test,
    wilcoxon_test,
)
from ..selection import select_primary_model


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _paired_comparison(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    before_name, after_name = config["analysis"]["paired_columns"]
    frame = (
        prepared.analysis_frame[[before_name, after_name]]
        .apply(pd.to_numeric, errors="coerce")
        .dropna()
    )
    before = frame[before_name].to_numpy(dtype=float)
    after = frame[after_name].to_numpy(dtype=float)
    alternative = _configured_alternative(prepared, config)
    alpha = float(config["hypotheses"]["alpha"])
    paired = paired_t_test(
        before,
        after,
        alternative=alternative,
        confidence=1 - alpha,
    )
    rank = wilcoxon_test(before, after, alternative=alternative)
    difference = after - before
    shapiro = stats.shapiro(difference) if 3 <= difference.size <= 5000 else None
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
            "notes": "Pre-specified null baseline: the paired difference is zero.",
        },
        _test_model_row(
            "paired_t",
            paired,
            diagnostic_high_risk=bool(shapiro and shapiro.pvalue < alpha),
        ),
        _test_model_row("wilcoxon", rank, diagnostic_high_risk=False),
    ]
    candidates = set(config["models"]["candidates"])
    selectable = [row for row in model_rows if row["model"] in candidates]
    if not selectable:
        raise ValueError("No configured paired-comparison candidate was executed.")
    selection = select_primary_model(
        selectable,
        objective=str(config["task"]["objective"]),
        configured=config["models"].get("selected"),
    )
    selected_model = str(selection["selected_model"])
    selected_result = paired if selected_model == "paired_t" else rank
    interval = paired.confidence_interval
    coefficient_rows = [
        {
            "term": f"{after_name}-{before_name}",
            "estimate": float(np.mean(difference)),
            "median": float(np.median(difference)),
            "standard_error": float(
                np.std(difference, ddof=1) / np.sqrt(difference.size)
            ),
            "statistic": paired.statistic,
            "p_value": paired.p_value,
            "ci_lower": interval.lower if interval else None,
            "ci_upper": interval.upper if interval else None,
            "confidence": 1 - alpha,
            "n": int(difference.size),
            "source_model": "paired_t",
        }
    ]
    hypothesis_rows = _test_hypothesis_rows(
        [("paired_t", paired), ("wilcoxon", rank)],
        prepared,
        config,
    )
    effect_rows = [
        {
            "effect": "paired_dz",
            "term": f"{after_name}-{before_name}",
            "estimate": paired.effect_size,
            "source_model": "paired_t",
            "interpretation": "mean paired change in SD units of the paired differences",
        },
        {
            "effect": rank.effect_size_name,
            "term": f"{after_name}-{before_name}",
            "estimate": rank.effect_size,
            "source_model": "wilcoxon",
            "interpretation": (
                "matched-pairs rank-biserial direction and magnitude; "
                "not automatically a causal effect"
            ),
        },
    ]
    bootstrap_values = _paired_difference_bootstrap(
        difference,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    bootstrap_interval = np.quantile(
        bootstrap_values,
        [alpha / 2, 1 - alpha / 2],
    )
    median_bootstrap_values = _paired_statistic_bootstrap(
        difference,
        statistic=np.median,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]) + 1,
    )
    median_bootstrap_interval = np.quantile(
        median_bootstrap_values,
        [alpha / 2, 1 - alpha / 2],
    )
    coefficient_rows.append(
        {
            "term": f"median({after_name}-{before_name})",
            "estimate": float(np.median(difference)),
            "median": float(np.median(difference)),
            "standard_error": None,
            "statistic": rank.statistic,
            "p_value": rank.p_value,
            "ci_lower": float(median_bootstrap_interval[0]),
            "ci_upper": float(median_bootstrap_interval[1]),
            "confidence": 1 - alpha,
            "n": int(difference.size),
            "source_model": "wilcoxon_with_paired_bootstrap_interval",
        }
    )
    bootstrap_rows = [
        {
            "statistic": "mean_paired_difference",
            "estimate": float(np.mean(difference)),
            "ci_lower": float(bootstrap_interval[0]),
            "ci_upper": float(bootstrap_interval[1]),
            "confidence": 1 - alpha,
            "iterations": len(bootstrap_values),
            "resampling_unit": "paired_row",
        },
        {
            "statistic": "median_paired_difference",
            "estimate": float(np.median(difference)),
            "ci_lower": float(median_bootstrap_interval[0]),
            "ci_upper": float(median_bootstrap_interval[1]),
            "confidence": 1 - alpha,
            "iterations": len(median_bootstrap_values),
            "resampling_unit": "paired_row",
        },
    ]
    selected_interval = (
        [interval.lower, interval.upper]
        if selected_model == "paired_t" and interval is not None
        else [
            float(median_bootstrap_interval[0]),
            float(median_bootstrap_interval[1]),
        ]
    )
    diagnostic_payload = {
        "pair_count": int(difference.size),
        "difference_mean": float(np.mean(difference)),
        "difference_standard_deviation": float(np.std(difference, ddof=1)),
        "difference_median": float(np.median(difference)),
        "shapiro_statistic": float(shapiro.statistic) if shapiro else None,
        "shapiro_p_value": float(shapiro.pvalue) if shapiro else None,
        "pairs_aligned_by_row_and_validated_identifier": True,
    }
    warnings: list[str] = list(rank.warnings)
    if shapiro and shapiro.pvalue < alpha:
        warnings.append(
            "Paired differences depart from normality; the Wilcoxon comparison "
            "and paired bootstrap are retained as robustness evidence."
        )
    method_warnings = _warning_rows(
        warnings,
        code_prefix="PAIRED_COMPARISON",
        category="paired_assumptions",
    )
    return StatisticsEvidence(
        task_type="paired_comparison",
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
            "estimate": selected_result.estimate,
            "effect_size": selected_result.effect_size,
            "effect_size_name": selected_result.effect_size_name,
            "confidence_interval": selected_interval,
            "conclusion_level": "statistical_difference",
        },
        robustness={
            "paired_t": paired.to_dict(),
            "wilcoxon": rank.to_dict(),
            "bootstrap_mean_difference": bootstrap_rows[0],
            "pair_identifier_checked": True,
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=bool(selected_interval),
            effect=selected_result.effect_size is not None,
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
