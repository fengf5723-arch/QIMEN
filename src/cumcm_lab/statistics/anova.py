"""One-way ANOVA, Welch ANOVA, Kruskal-Wallis, and Tukey comparisons."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from itertools import combinations
from typing import Any, Sequence

import numpy as np
from scipy import stats
from statsmodels.stats.multicomp import pairwise_tukeyhsd
from statsmodels.stats.oneway import anova_oneway as statsmodels_anova_oneway

from .effect_sizes import eta_squared
from .types import _json_safe, as_numeric_vector


@dataclass(frozen=True)
class GroupStatistics:
    """Sample size and location/dispersion for one ANOVA group."""

    group: Any
    n: int
    mean: float
    standard_deviation: float
    median: float


@dataclass(frozen=True)
class PostHocComparison:
    """One multiplicity-adjusted pairwise group comparison."""

    first_group: Any
    second_group: Any
    mean_difference: float
    adjusted_p_value: float
    confidence_lower: float
    confidence_upper: float
    rejected: bool
    method: str = "tukey_hsd"


@dataclass
class AnovaResult:
    """Unified omnibus analysis with group and post-hoc evidence."""

    method: str
    statistic: float
    p_value: float
    degrees_of_freedom: tuple[float, float] | tuple[float]
    group_statistics: list[GroupStatistics]
    effect_size: float | None = None
    effect_size_name: str | None = None
    between_sum_squares: float | None = None
    within_sum_squares: float | None = None
    total_sum_squares: float | None = None
    between_mean_square: float | None = None
    within_mean_square: float | None = None
    variance_homogeneity_statistic: float | None = None
    variance_homogeneity_p_value: float | None = None
    posthoc: list[PostHocComparison] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


def one_way_anova(
    values: Sequence[float] | Sequence[Sequence[float]] | np.ndarray,
    groups: Sequence[Any] | np.ndarray | None = None,
    *,
    alpha: float = 0.05,
    include_posthoc: bool = True,
) -> AnovaResult:
    """Classical fixed-effect one-way ANOVA with an auditable SS table."""
    samples, labels, flat_values, flat_groups = _group_samples(values, groups)
    if not 0 < float(alpha) < 1:
        raise ValueError("alpha must be between zero and one.")
    omnibus = stats.f_oneway(*samples)
    group_count = len(samples)
    total_count = sum(item.size for item in samples)
    grand_mean = float(np.mean(flat_values))
    between = float(
        sum(item.size * (float(np.mean(item)) - grand_mean) ** 2 for item in samples)
    )
    within = float(sum(np.sum((item - np.mean(item)) ** 2) for item in samples))
    total = between + within
    between_df = group_count - 1
    within_df = total_count - group_count
    between_mean = between / between_df
    within_mean = within / within_df
    levene = stats.levene(*samples, center="median")
    warnings: list[str] = []
    if float(levene.pvalue) < alpha:
        warnings.append(
            "Variance homogeneity is doubtful; compare Welch ANOVA and robust post-hoc analysis."
        )
    posthoc = (
        tukey_hsd(flat_values, flat_groups, alpha=alpha)
        if include_posthoc
        else []
    )
    return AnovaResult(
        "one_way_anova",
        float(omnibus.statistic),
        float(omnibus.pvalue),
        (float(between_df), float(within_df)),
        _group_statistics(samples, labels),
        eta_squared(between, total),
        "eta_squared",
        between,
        within,
        total,
        between_mean,
        within_mean,
        float(levene.statistic),
        float(levene.pvalue),
        posthoc,
        warnings,
    )


def welch_anova(
    values: Sequence[float] | Sequence[Sequence[float]] | np.ndarray,
    groups: Sequence[Any] | np.ndarray | None = None,
) -> AnovaResult:
    """Welch one-way ANOVA using statsmodels' portable unequal-variance API."""
    samples, labels, flat_values, flat_groups = _group_samples(values, groups)
    result = statsmodels_anova_oneway(
        flat_values,
        groups=flat_groups,
        use_var="unequal",
        welch_correction=True,
    )
    degrees = tuple(float(item) for item in np.atleast_1d(result.df))
    return AnovaResult(
        "welch_anova",
        float(result.statistic),
        float(result.pvalue),
        (degrees[0], degrees[1]),
        _group_statistics(samples, labels),
        warnings=[
            "Welch ANOVA allows unequal variances; Games-Howell is not implemented "
            "in the pinned statsmodels 0.14 API."
        ],
    )


def kruskal_wallis(
    values: Sequence[float] | Sequence[Sequence[float]] | np.ndarray,
    groups: Sequence[Any] | np.ndarray | None = None,
) -> AnovaResult:
    """Kruskal-Wallis rank test with epsilon-squared effect size."""
    samples, labels, _, _ = _group_samples(values, groups)
    result = stats.kruskal(*samples)
    total = sum(item.size for item in samples)
    effect = max(
        0.0,
        (float(result.statistic) - len(samples) + 1) / (total - len(samples)),
    )
    return AnovaResult(
        "kruskal_wallis",
        float(result.statistic),
        float(result.pvalue),
        (float(len(samples) - 1),),
        _group_statistics(samples, labels),
        effect,
        "epsilon_squared",
        warnings=[
            "A stochastic-order or location interpretation requires compatible group shapes."
        ],
    )


def tukey_hsd(
    values: Sequence[float] | np.ndarray,
    groups: Sequence[Any] | np.ndarray,
    *,
    alpha: float = 0.05,
) -> list[PostHocComparison]:
    """Tukey honestly-significant-difference comparisons for all group pairs."""
    numeric = as_numeric_vector(values, label="values", minimum=3)
    labels = np.asarray(groups, dtype=object)
    if labels.ndim != 1 or labels.size != numeric.size:
        raise ValueError("groups must align with values.")
    if not 0 < float(alpha) < 1:
        raise ValueError("alpha must be between zero and one.")
    if len(set(labels.tolist())) < 2:
        raise ValueError("Tukey HSD requires at least two groups.")
    result = pairwise_tukeyhsd(numeric, labels, alpha=alpha)
    pairs = list(combinations(result.groupsunique.tolist(), 2))
    output: list[PostHocComparison] = []
    for index, (first, second) in enumerate(pairs):
        output.append(
            PostHocComparison(
                first,
                second,
                float(result.meandiffs[index]),
                float(result.pvalues[index]),
                float(result.confint[index, 0]),
                float(result.confint[index, 1]),
                bool(result.reject[index]),
            )
        )
    return output


def _group_samples(
    values: Sequence[float] | Sequence[Sequence[float]] | np.ndarray,
    groups: Sequence[Any] | np.ndarray | None,
) -> tuple[list[np.ndarray], list[Any], np.ndarray, np.ndarray]:
    if groups is None:
        raw_samples = list(values)
        if len(raw_samples) < 2:
            raise ValueError("At least two groups are required.")
        samples = [
            as_numeric_vector(item, label=f"group_{index + 1}", minimum=2)
            for index, item in enumerate(raw_samples)
        ]
        labels: list[Any] = [f"group_{index + 1}" for index in range(len(samples))]
        flat_values = np.concatenate(samples)
        flat_groups = np.concatenate(
            [np.repeat(label, sample.size) for label, sample in zip(labels, samples)]
        )
        return samples, labels, flat_values, flat_groups
    numeric = as_numeric_vector(values, label="values", minimum=4)
    raw_groups = np.asarray(groups, dtype=object)
    if raw_groups.ndim != 1 or raw_groups.size != numeric.size:
        raise ValueError("groups must be one-dimensional and align with values.")
    labels = sorted(set(raw_groups.tolist()), key=str)
    if len(labels) < 2:
        raise ValueError("At least two groups are required.")
    samples = [
        as_numeric_vector(
            numeric[np.asarray([item == label for item in raw_groups], dtype=bool)],
            label=f"group {label}",
            minimum=2,
        )
        for label in labels
    ]
    return samples, labels, numeric, raw_groups


def _group_statistics(
    samples: Sequence[np.ndarray],
    labels: Sequence[Any],
) -> list[GroupStatistics]:
    return [
        GroupStatistics(
            label,
            int(sample.size),
            float(np.mean(sample)),
            float(np.std(sample, ddof=1)),
            float(np.median(sample)),
        )
        for label, sample in zip(labels, samples)
    ]
