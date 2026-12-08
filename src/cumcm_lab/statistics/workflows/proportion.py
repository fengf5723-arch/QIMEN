"""Split statistical workflow implementation; behavior preserved from v0.5.1."""



import numpy as np
from scipy import stats

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..hypotheses import (
    fisher_exact_test,
    two_proportion_test,
)


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _proportion_comparison(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    outcome = config["analysis"].get("outcome")
    group = config["analysis"].get("group")
    if not outcome or not group:
        outcome, group = _categorical_columns(config)
    frame = prepared.analysis_frame[[outcome, group]].dropna()
    group_levels = sorted(frame[group].unique().tolist(), key=str)
    if len(group_levels) != 2:
        raise ValueError(
            "proportion_comparison requires exactly two groups and a binary outcome."
        )
    outcome_spec = prepared.spec_map[outcome]
    negative, positive = _binary_levels(
        frame[outcome],
        outcome_spec.reference_level,
    )
    totals = np.asarray(
        [int((frame[group] == level).sum()) for level in group_levels],
        dtype=int,
    )
    successes = np.asarray(
        [
            int(((frame[group] == level) & (frame[outcome] == positive)).sum())
            for level in group_levels
        ],
        dtype=int,
    )
    alternative = _configured_alternative(prepared, config)
    primary = two_proportion_test(
        successes.tolist(),
        totals.tolist(),
        alternative=alternative,
    )
    observed = np.column_stack([successes, totals - successes])
    fisher = fisher_exact_test(observed, alternative=alternative)
    tests = [("two_proportion", primary), ("fisher_exact", fisher)]
    hypothesis_rows = _test_hypothesis_rows(tests, prepared, config)
    risk_difference = float(successes[0] / totals[0] - successes[1] / totals[1])
    variance = float(
        (successes[0] / totals[0])
        * (1 - successes[0] / totals[0])
        / totals[0]
        + (successes[1] / totals[1])
        * (1 - successes[1] / totals[1])
        / totals[1]
    )
    alpha = float(config["hypotheses"]["alpha"])
    critical = float(stats.norm.ppf(1 - alpha / 2))
    margin = critical * np.sqrt(variance)
    coefficient_rows = [
        {
            "term": f"P({positive}|{group_levels[0]})-P({positive}|{group_levels[1]})",
            "estimate": risk_difference,
            "standard_error": np.sqrt(variance),
            "statistic": primary.statistic,
            "p_value": primary.p_value,
            "ci_lower": risk_difference - margin,
            "ci_upper": risk_difference + margin,
            "confidence": 1 - alpha,
            "n": int(totals.sum()),
            "source_model": "two_proportion",
        }
    ]
    effect_rows = [
        {
            "effect": "risk_difference",
            "term": f"{group_levels[0]}-{group_levels[1]}",
            "estimate": risk_difference,
            "ci_lower": risk_difference - margin,
            "ci_upper": risk_difference + margin,
            "source_model": "two_proportion",
            "interpretation": f"difference in observed probability of level {positive}",
        },
        {
            "effect": "odds_ratio",
            "term": f"{group_levels[0]}:{group_levels[1]}",
            "estimate": fisher.effect_size,
            "source_model": "fisher_exact",
            "interpretation": "odds ratio; not a risk difference",
        },
    ]
    diagnostic_payload = {
        "groups": [str(item) for item in group_levels],
        "reference_level": str(negative),
        "positive_level": str(positive),
        "successes": successes.tolist(),
        "totals": totals.tolist(),
        "normal_approximation_minimum_cell": int(np.min(observed)),
        "fisher_exact_executed": True,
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
            "effect_size_name": "risk_difference",
            "notes": "Null equal-proportion baseline.",
        },
        _test_model_row("two_proportion", primary, diagnostic_high_risk=False),
        _test_model_row("fisher_exact", fisher, diagnostic_high_risk=False),
    ]
    return StatisticsEvidence(
        task_type="proportion_comparison",
        selected_model="two_proportion",
        baseline_type="zero_difference",
        estimation_method="two_sample_proportion_z_with_fisher_robustness",
        decision_reason=(
            "The pre-specified two-proportion test is primary; the 2x2 Fisher "
            "exact result is a small-cell robustness comparison."
        ),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=_diagnostic_rows(
            diagnostic_payload,
            model="two_proportion",
        ),
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": "two_proportion",
            "statistic": primary.statistic,
            "p_value": primary.p_value,
            "risk_difference": risk_difference,
            "level_mapping": {str(negative): 0, str(positive): 1},
            "confidence_interval": [
                risk_difference - margin,
                risk_difference + margin,
            ],
            "conclusion_level": "statistical_difference",
        },
        robustness={
            "two_proportion": primary.to_dict(),
            "fisher_exact": fisher.to_dict(),
            "normal_approximation_reported": True,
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
    )
