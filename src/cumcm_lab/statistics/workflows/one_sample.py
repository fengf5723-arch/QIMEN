"""Split statistical workflow implementation; behavior preserved from v0.5.1."""



import numpy as np
import pandas as pd
from scipy import stats

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..hypotheses import (
    one_sample_t_test,
)
from ..selection import select_primary_model


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _one_sample_comparison(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    """Run a registered one-sample mean comparison against an explicit value."""
    config = context.config
    outcome = str(config["analysis"]["outcome"])
    population_mean = float(config["analysis"]["population_mean"])
    values = (
        pd.to_numeric(prepared.analysis_frame[outcome], errors="coerce")
        .dropna()
        .to_numpy(dtype=float)
    )
    alternative = _configured_alternative(prepared, config)
    alpha = float(config["hypotheses"]["alpha"])
    result = one_sample_t_test(
        values,
        population_mean=population_mean,
        alternative=alternative,
        confidence=1 - alpha,
    )
    candidates = set(config["models"]["candidates"])
    if "one_sample_t" not in candidates:
        raise ValueError(
            "one_sample_comparison requires one_sample_t as a candidate."
        )
    interval = result.confidence_interval
    bootstrap_values = _one_sample_bootstrap(
        values,
        population_mean=population_mean,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    bootstrap_interval = np.quantile(
        bootstrap_values,
        [alpha / 2, 1 - alpha / 2],
    )
    shapiro = stats.shapiro(values) if 3 <= values.size <= 5000 else None
    coefficient_rows = [
        {
            "term": f"mean({outcome})-{population_mean:g}",
            "estimate": result.estimate,
            "standard_error": float(
                np.std(values, ddof=1) / np.sqrt(values.size)
            ),
            "statistic": result.statistic,
            "p_value": result.p_value,
            "ci_lower": interval.lower if interval else None,
            "ci_upper": interval.upper if interval else None,
            "confidence": 1 - alpha,
            "n": int(values.size),
            "source_model": "one_sample_t",
            "population_mean": population_mean,
        }
    ]
    hypothesis_rows = _test_hypothesis_rows(
        [("one_sample_t", result)],
        prepared,
        config,
    )
    effect_rows = [
        {
            "effect": result.effect_size_name,
            "term": f"mean({outcome})-{population_mean:g}",
            "estimate": result.effect_size,
            "source_model": "one_sample_t",
            "interpretation": (
                "standardized sample-mean difference from the explicit "
                "reference value"
            ),
            "direction": (
                "positive"
                if float(result.effect_size) > 0
                else "negative"
                if float(result.effect_size) < 0
                else "zero"
            ),
        }
    ]
    diagnostic_payload = {
        "sample_size": int(values.size),
        "population_mean": population_mean,
        "sample_mean": float(np.mean(values)),
        "sample_standard_deviation": float(np.std(values, ddof=1)),
        "shapiro_statistic": float(shapiro.statistic) if shapiro else None,
        "shapiro_p_value": float(shapiro.pvalue) if shapiro else None,
        "normality_is_auxiliary": True,
        "independence_requires_design_evidence": True,
    }
    warnings = list(result.warnings)
    if shapiro and shapiro.pvalue < alpha:
        warnings.append(
            "The sample departs from normality; retain the nonparametric or "
            "bootstrap sensitivity interpretation when substantively relevant."
        )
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
            "notes": (
                f"Explicit null baseline: the population mean equals "
                f"{population_mean:g}."
            ),
        },
        _test_model_row(
            "one_sample_t",
            result,
            diagnostic_high_risk=bool(
                shapiro is not None and shapiro.pvalue < alpha
            ),
        ),
    ]
    selection = select_primary_model(
        [_model_row(model_rows, "one_sample_t")],
        objective=str(config["task"]["objective"]),
        configured=config["models"].get("selected"),
    )
    return StatisticsEvidence(
        task_type="one_sample_comparison",
        selected_model="one_sample_t",
        baseline_type="zero_difference",
        estimation_method="one_sample_t",
        decision_reason=str(selection["decision_reason"]),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model="one_sample_t",
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": "one_sample_t",
            "population_mean": population_mean,
            "sample_mean": float(np.mean(values)),
            "mean_difference": result.estimate,
            "statistic": result.statistic,
            "degrees_of_freedom": result.degrees_of_freedom,
            "p_value": result.p_value,
            "effect_size": result.effect_size,
            "effect_size_name": result.effect_size_name,
            "confidence_interval": [
                interval.lower,
                interval.upper,
            ],
            "conclusion_level": "statistical_difference",
        },
        robustness={
            "percentile_bootstrap_mean_difference": {
                "estimate": float(np.mean(values) - population_mean),
                "iterations": len(bootstrap_values),
                "ci_lower": float(bootstrap_interval[0]),
                "ci_upper": float(bootstrap_interval[1]),
            },
            "normality_test_is_auxiliary": True,
            "automatic_outlier_deletion": False,
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=interval is not None,
            effect=result.effect_size is not None,
            diagnostics=True,
            multicollinearity=False,
            sample_out=False,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=str(config["hypotheses"]["multiple_testing"]),
        ),
        bootstrap_rows=[
            {
                "statistic": "mean_difference_from_population_value",
                "estimate": float(np.mean(values) - population_mean),
                "ci_lower": float(bootstrap_interval[0]),
                "ci_upper": float(bootstrap_interval[1]),
                "confidence": 1 - alpha,
                "iterations": len(bootstrap_values),
                "resampling_unit": "observation",
            }
        ],
        bootstrap_values=bootstrap_values,
        warnings=_warning_rows(
            warnings,
            code_prefix="ONE_SAMPLE_COMPARISON",
            category="one_sample_assumptions",
        ),
    )
