"""Split statistical workflow implementation; behavior preserved from v0.5.1."""



import numpy as np
import pandas as pd
from scipy import stats

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..hypotheses import (
    chi_square_test,
    fisher_exact_test,
)
from ..types import HypothesisTestResult


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _contingency_task(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    left, right = _categorical_columns(config)
    frame = prepared.analysis_frame[[left, right]].dropna()
    table_frame = pd.crosstab(frame[left], frame[right], dropna=False)
    observed = table_frame.to_numpy(dtype=int)
    chi = chi_square_test(observed, correction=True)
    tests: list[tuple[str, HypothesisTestResult]] = [("chi_square", chi)]
    fisher: HypothesisTestResult | None = None
    if observed.shape == (2, 2):
        fisher = fisher_exact_test(
            observed,
            alternative=_configured_alternative(prepared, config),
        )
        tests.append(("fisher_exact", fisher))
    configured_candidates = set(config["models"]["candidates"])
    available = [name for name, _ in tests if name in configured_candidates]
    if not available:
        raise ValueError("No configured contingency-table candidate was executed.")
    selected = str(config["models"].get("selected") or available[0])
    selected_result = dict(tests)[selected]
    hypothesis_rows = _test_hypothesis_rows(tests, prepared, config)
    effect_rows = [
        {
            "effect": "cramers_v",
            "term": f"{left}~{right}",
            "estimate": chi.effect_size,
            "source_model": "chi_square",
            "interpretation": "categorical association strength; not causation",
        }
    ]
    if fisher is not None:
        effect_rows.append(
            {
                "effect": "odds_ratio",
                "term": f"{left}~{right}",
                "estimate": fisher.effect_size,
                "source_model": "fisher_exact",
                "interpretation": "odds ratio; not a probability difference",
            }
        )
    bootstrap_values = _contingency_bootstrap_values(
        frame,
        left,
        right,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=int(config["validation"]["random_seed"]),
    )
    alpha = float(config["hypotheses"]["alpha"])
    cramer_interval = np.quantile(
        bootstrap_values,
        [alpha / 2, 1 - alpha / 2],
    )
    selected_estimate = chi.effect_size
    selected_interval: tuple[float | None, float | None] = (
        float(cramer_interval[0]),
        float(cramer_interval[1]),
    )
    selected_effect_name = "cramers_v"
    interval_method = "paired_row_percentile_bootstrap"
    if selected == "fisher_exact":
        selected_estimate = fisher.effect_size if fisher is not None else None
        selected_effect_name = "odds_ratio"
        interval_method = "woolf_log_odds_approximation"
        if fisher is not None and np.all(observed > 0):
            log_standard_error = float(np.sqrt(np.sum(1 / observed)))
            critical = float(stats.norm.ppf(1 - alpha / 2))
            log_estimate = float(np.log(fisher.effect_size))
            selected_interval = (
                float(np.exp(log_estimate - critical * log_standard_error)),
                float(np.exp(log_estimate + critical * log_standard_error)),
            )
        else:
            selected_interval = (None, None)
    coefficient_rows = [
        {
            "term": f"{left}~{right}",
            "estimate": selected_estimate,
            "standard_error": None,
            "statistic": selected_result.statistic,
            "p_value": selected_result.p_value,
            "ci_lower": selected_interval[0],
            "ci_upper": selected_interval[1],
            "confidence": 1 - alpha,
            "n": int(observed.sum()),
            "source_model": selected,
            "effect_size_name": selected_effect_name,
            "interval_method": interval_method,
        }
    ]
    effect_rows[0]["ci_lower"] = float(cramer_interval[0])
    effect_rows[0]["ci_upper"] = float(cramer_interval[1])
    expected = np.asarray(chi.details["expected_counts"], dtype=float)
    diagnostic_payload = {
        "row_levels": [str(item) for item in table_frame.index],
        "column_levels": [str(item) for item in table_frame.columns],
        "observed_counts": observed.tolist(),
        "expected_counts": expected.tolist(),
        "minimum_expected_count": float(np.min(expected)),
        "expected_count_below_five": int(np.sum(expected < 5)),
    }
    model_rows = [
        {
            "model": "zero_difference",
            "role": "baseline",
            "status": "succeeded",
            "validation_status": "passed",
            "statistic": 0.0,
            "p_value": None,
            "effect_size": 0.0,
            "effect_size_name": "cramers_v",
            "notes": "Null independence baseline.",
        },
        *[
            _test_model_row(name, result, diagnostic_high_risk=False)
            for name, result in tests
        ],
    ]
    warnings = _warning_rows(
        [warning for _, result in tests for warning in result.warnings],
        code_prefix="CONTINGENCY_DIAGNOSTIC",
        category="contingency_assumptions",
    )
    return StatisticsEvidence(
        task_type="contingency",
        selected_model=selected,
        baseline_type="zero_difference",
        estimation_method=selected,
        decision_reason=(
            "The configured categorical association test was used; Fisher exact "
            "is retained only for a 2x2 table."
        ),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model=selected,
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected,
            "statistic": selected_result.statistic,
            "p_value": selected_result.p_value,
            "effect_size": selected_result.effect_size,
            "effect_size_name": selected_result.effect_size_name,
            "conclusion_level": "sample_association",
        },
        robustness={
            "chi_square": chi.to_dict(),
            "fisher_exact": fisher.to_dict() if fisher else None,
            "small_expected_cells_reported": True,
            "bootstrap_cramers_v": {
                "iterations": len(bootstrap_values),
                "ci_lower": float(cramer_interval[0]),
                "ci_upper": float(cramer_interval[1]),
            },
        },
        validation_flags=_validation_flags(
            baseline=True,
            interval=True,
            effect=True,
            diagnostics=True,
            multicollinearity=False,
            sample_out=False,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=str(config["hypotheses"]["multiple_testing"]),
        ),
        bootstrap_rows=[
            {
                "statistic": "cramers_v",
                "estimate": chi.effect_size,
                "ci_lower": float(cramer_interval[0]),
                "ci_upper": float(cramer_interval[1]),
                "confidence": 1 - alpha,
                "iterations": len(bootstrap_values),
                "resampling_unit": "paired_row",
            }
        ],
        bootstrap_values=bootstrap_values,
        warnings=warnings,
    )
