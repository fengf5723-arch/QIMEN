"""Explicit hypothesis-test helpers and a controlled dispatcher."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest

from .effect_sizes import cohens_d, cramers_v, paired_effect_size
from .intervals import mean_confidence_interval
from .types import ConfidenceInterval, HypothesisTestResult, as_numeric_matrix, as_numeric_vector


ALTERNATIVES = {"two-sided", "less", "greater"}


def one_sample_t_test(
    sample: Sequence[float] | np.ndarray,
    *,
    population_mean: float = 0.0,
    alternative: str = "two-sided",
    confidence: float = 0.95,
) -> HypothesisTestResult:
    """One-sample Student t-test."""
    values = as_numeric_vector(sample, label="sample", minimum=2)
    _validate_alternative(alternative)
    result = stats.ttest_1samp(values, population_mean, alternative=alternative)
    difference = float(np.mean(values) - population_mean)
    standard_deviation = float(np.std(values, ddof=1))
    if standard_deviation <= np.finfo(float).eps:
        raise ValueError(
            "One-sample t-test requires non-zero sample standard deviation."
        )
    mean_interval = mean_confidence_interval(values, confidence=confidence)
    interval = ConfidenceInterval(
        mean_interval.lower - population_mean,
        mean_interval.upper - population_mean,
        confidence,
        "one_sample_t_mean_difference",
    )
    return HypothesisTestResult(
        "one_sample_t",
        float(result.statistic),
        float(result.pvalue),
        alternative,
        int(values.size),
        float(values.size - 1),
        difference,
        interval,
        difference / standard_deviation,
        "cohens_d_one_sample",
        assumptions=["independent observations", "approximately normal sample mean"],
    )


def independent_t_test(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    *,
    equal_var: bool = True,
    alternative: str = "two-sided",
    confidence: float = 0.95,
) -> HypothesisTestResult:
    """Student or Welch independent-samples t-test."""
    left = as_numeric_vector(first, label="first", minimum=2)
    right = as_numeric_vector(second, label="second", minimum=2)
    _validate_alternative(alternative)
    result = stats.ttest_ind(
        left,
        right,
        equal_var=equal_var,
        alternative=alternative,
    )
    first_variance = float(np.var(left, ddof=1))
    second_variance = float(np.var(right, ddof=1))
    if equal_var:
        degrees = float(left.size + right.size - 2)
        pooled = (
            (left.size - 1) * first_variance
            + (right.size - 1) * second_variance
        ) / degrees
        standard_error = float(np.sqrt(pooled * (1 / left.size + 1 / right.size)))
        name = "student_t"
    else:
        first_term = first_variance / left.size
        second_term = second_variance / right.size
        standard_error = float(np.sqrt(first_term + second_term))
        degrees = float(
            (first_term + second_term) ** 2
            / (
                first_term**2 / (left.size - 1)
                + second_term**2 / (right.size - 1)
            )
        )
        name = "welch_t"
    difference = float(np.mean(left) - np.mean(right))
    critical = float(stats.t.ppf(0.5 + confidence / 2, degrees))
    interval = ConfidenceInterval(
        difference - critical * standard_error,
        difference + critical * standard_error,
        confidence,
        f"{name}_mean_difference",
    )
    return HypothesisTestResult(
        name,
        float(result.statistic),
        float(result.pvalue),
        alternative,
        int(left.size + right.size),
        degrees,
        difference,
        interval,
        cohens_d(left, right),
        "cohens_d",
        assumptions=[
            "independent groups",
            "approximately normal group means",
            *(
                ["equal variances"]
                if equal_var
                else ["unequal variances allowed by Welch correction"]
            ),
        ],
    )


def student_t_test(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> HypothesisTestResult:
    """Equal-variance independent t-test."""
    return independent_t_test(first, second, equal_var=True, **kwargs)


def welch_t_test(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> HypothesisTestResult:
    """Unequal-variance independent t-test."""
    return independent_t_test(first, second, equal_var=False, **kwargs)


def paired_t_test(
    before: Sequence[float] | np.ndarray,
    after: Sequence[float] | np.ndarray,
    *,
    alternative: str = "two-sided",
    confidence: float = 0.95,
) -> HypothesisTestResult:
    """Paired t-test, oriented as after minus before."""
    baseline = as_numeric_vector(before, label="before", minimum=2)
    followup = as_numeric_vector(after, label="after", minimum=2)
    if baseline.size != followup.size:
        raise ValueError("Paired t-test requires aligned observations.")
    _validate_alternative(alternative)
    difference = followup - baseline
    result = stats.ttest_1samp(difference, 0.0, alternative=alternative)
    return HypothesisTestResult(
        "paired_t",
        float(result.statistic),
        float(result.pvalue),
        alternative,
        int(difference.size),
        float(difference.size - 1),
        float(np.mean(difference)),
        mean_confidence_interval(difference, confidence=confidence),
        paired_effect_size(baseline, followup),
        "paired_dz",
        assumptions=["aligned pairs", "independent pairs", "approximately normal differences"],
    )


def mann_whitney_test(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    *,
    alternative: str = "two-sided",
) -> HypothesisTestResult:
    """Mann-Whitney U test for independent observations."""
    left = as_numeric_vector(first, label="first", minimum=1)
    right = as_numeric_vector(second, label="second", minimum=1)
    _validate_alternative(alternative)
    result = stats.mannwhitneyu(left, right, alternative=alternative, method="auto")
    rank_biserial = 2 * float(result.statistic) / (left.size * right.size) - 1
    return HypothesisTestResult(
        "mann_whitney_u",
        float(result.statistic),
        float(result.pvalue),
        alternative,
        int(left.size + right.size),
        effect_size=rank_biserial,
        effect_size_name="rank_biserial",
        assumptions=["independent observations", "ordinal or continuous outcome"],
        warnings=[
            "A location-shift interpretation additionally requires similarly shaped distributions."
        ],
    )


def wilcoxon_test(
    before: Sequence[float] | np.ndarray,
    after: Sequence[float] | np.ndarray,
    *,
    alternative: str = "two-sided",
) -> HypothesisTestResult:
    """Wilcoxon signed-rank test for aligned pairs."""
    baseline = as_numeric_vector(before, label="before", minimum=2)
    followup = as_numeric_vector(after, label="after", minimum=2)
    if baseline.size != followup.size:
        raise ValueError("Wilcoxon test requires aligned observations.")
    _validate_alternative(alternative)
    difference = followup - baseline
    if np.all(difference == 0):
        raise ValueError("Wilcoxon test is undefined when every paired difference is zero.")
    result = stats.wilcoxon(
        difference,
        alternative=alternative,
        zero_method="wilcox",
        method="auto",
    )
    nonzero = difference[difference != 0]
    ranks = stats.rankdata(np.abs(nonzero))
    positive = float(np.sum(ranks[nonzero > 0]))
    negative = float(np.sum(ranks[nonzero < 0]))
    rank_biserial = (positive - negative) / (positive + negative)
    return HypothesisTestResult(
        "wilcoxon_signed_rank",
        float(result.statistic),
        float(result.pvalue),
        alternative,
        int(difference.size),
        estimate=float(np.median(difference)),
        effect_size=float(rank_biserial),
        effect_size_name="matched_pairs_rank_biserial",
        assumptions=["aligned pairs", "independent pairs", "symmetric differences for shift inference"],
    )


def chi_square_test(
    table: Sequence[Sequence[float]] | np.ndarray,
    *,
    correction: bool = True,
) -> HypothesisTestResult:
    """Pearson chi-square independence test."""
    observed = _contingency_table(table)
    statistic, p_value, degrees, expected = stats.chi2_contingency(
        observed,
        correction=correction,
    )
    warnings = []
    if np.any(expected < 5):
        warnings.append("Some expected counts are below five; inspect exact alternatives.")
    return HypothesisTestResult(
        "chi_square",
        float(statistic),
        float(p_value),
        "two-sided",
        int(np.sum(observed)),
        float(degrees),
        effect_size=cramers_v(observed),
        effect_size_name="cramers_v",
        assumptions=["independent counts", "mutually exclusive categories"],
        warnings=warnings,
        details={"expected_counts": expected.tolist()},
    )


def fisher_exact_test(
    table: Sequence[Sequence[float]] | np.ndarray,
    *,
    alternative: str = "two-sided",
) -> HypothesisTestResult:
    """Fisher exact test, intentionally restricted to portable 2x2 behavior."""
    observed = _contingency_table(table)
    if observed.shape != (2, 2):
        raise ValueError("Fisher exact test currently supports only 2x2 tables.")
    _validate_alternative(alternative)
    result = stats.fisher_exact(observed, alternative=alternative)
    exact_odds_ratio = float(result.statistic)
    zero_cell = bool(np.any(observed == 0))
    if zero_cell:
        corrected = observed.astype(float) + 0.5
        reported_odds_ratio = float(
            corrected[0, 0]
            * corrected[1, 1]
            / (corrected[0, 1] * corrected[1, 0])
        )
        correction_warning = (
            "At least one cell is zero; the reported finite odds ratio uses "
            "the Haldane-Anscombe 0.5 correction while the p-value remains exact."
        )
    else:
        reported_odds_ratio = exact_odds_ratio
        correction_warning = None
    exact_odds_ratio_detail: float | str
    if np.isposinf(exact_odds_ratio):
        exact_odds_ratio_detail = "infinite"
    elif np.isneginf(exact_odds_ratio):
        exact_odds_ratio_detail = "-infinite"
    else:
        exact_odds_ratio_detail = exact_odds_ratio
    warnings = [
        "An odds ratio is neither a probability difference nor a risk ratio."
    ]
    if correction_warning is not None:
        warnings.append(correction_warning)
    return HypothesisTestResult(
        "fisher_exact",
        reported_odds_ratio,
        float(result.pvalue),
        alternative,
        int(np.sum(observed)),
        estimate=reported_odds_ratio,
        effect_size=reported_odds_ratio,
        effect_size_name="odds_ratio",
        assumptions=["fixed margins or exact conditional interpretation", "independent counts"],
        warnings=warnings,
        details={
            "exact_sample_odds_ratio": exact_odds_ratio_detail,
            "reported_odds_ratio": reported_odds_ratio,
            "haldane_anscombe_correction": 0.5 if zero_cell else 0.0,
            "exact_p_value_preserved": True,
        },
    )


def two_proportion_test(
    successes: Sequence[int],
    totals: Sequence[int],
    *,
    alternative: str = "two-sided",
) -> HypothesisTestResult:
    """Two-sample z-test for equality of independent proportions."""
    count = np.asarray(successes)
    nobs = np.asarray(totals)
    if count.shape != (2,) or nobs.shape != (2,):
        raise ValueError("Two-proportion test requires exactly two success and total counts.")
    if not np.issubdtype(count.dtype, np.integer) or not np.issubdtype(nobs.dtype, np.integer):
        raise ValueError("Successes and totals must be integer counts.")
    if np.any(nobs < 1) or np.any(count < 0) or np.any(count > nobs):
        raise ValueError("Counts must satisfy 0 <= successes <= totals.")
    _validate_alternative(alternative)
    difference = float(count[0] / nobs[0] - count[1] / nobs[1])
    total_successes = int(np.sum(count))
    total_nobs = int(np.sum(nobs))
    if total_successes == 0 or total_successes == total_nobs:
        return HypothesisTestResult(
            "two_proportion_z",
            0.0,
            1.0,
            alternative,
            total_nobs,
            estimate=difference,
            effect_size=difference,
            effect_size_name="risk_difference",
            assumptions=["independent binomial groups", "normal approximation is adequate"],
            warnings=[
                "Pooled proportion is on the {0, 1} boundary with zero variance; "
                "normal-approximation z-test is degenerate (z=0, p=1)."
            ],
        )
    test_alternative = {"greater": "larger", "less": "smaller"}.get(alternative, alternative)
    statistic, p_value = proportions_ztest(count, nobs, alternative=test_alternative)
    return HypothesisTestResult(
        "two_proportion_z",
        float(statistic),
        float(p_value),
        alternative,
        total_nobs,
        estimate=difference,
        effect_size=difference,
        effect_size_name="risk_difference",
        assumptions=["independent binomial groups", "normal approximation is adequate"],
    )


def run_hypothesis_test(test: str, **kwargs: Any) -> HypothesisTestResult:
    """Dispatch only an allowlisted test name; no configured code is executed."""
    functions = {
        "one_sample_t": one_sample_t_test,
        "student_t": student_t_test,
        "welch_t": welch_t_test,
        "paired_t": paired_t_test,
        "mann_whitney": mann_whitney_test,
        "mann_whitney_u": mann_whitney_test,
        "wilcoxon": wilcoxon_test,
        "wilcoxon_signed_rank": wilcoxon_test,
        "chi_square": chi_square_test,
        "fisher_exact": fisher_exact_test,
        "two_proportion": two_proportion_test,
        "two_proportion_z": two_proportion_test,
    }
    try:
        function = functions[test]
    except KeyError as exc:
        raise ValueError(f"Unsupported hypothesis test: {test!r}") from exc
    return function(**kwargs)


def _contingency_table(table: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    observed = as_numeric_matrix(table, label="table", minimum_rows=2, minimum_columns=2)
    if np.any(observed < 0) or not np.allclose(observed, np.round(observed)):
        raise ValueError("Contingency tables require nonnegative integer counts.")
    if np.any(np.sum(observed, axis=0) == 0) or np.any(np.sum(observed, axis=1) == 0):
        raise ValueError("Contingency table cannot have an empty marginal category.")
    return observed.astype(int)


def _validate_alternative(alternative: str) -> None:
    if alternative not in ALTERNATIVES:
        raise ValueError("alternative must be two-sided, less, or greater.")
