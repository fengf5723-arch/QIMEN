"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from itertools import combinations
from typing import Any, Sequence

import numpy as np
from scipy import stats

from ..effect_sizes import hedges_g
from ..multiple_testing import adjust_pvalues




def _tukey_posthoc_evidence(
    comparisons: Sequence[Any],
    values: np.ndarray,
    groups: np.ndarray,
    *,
    alpha: float,
    family_id: str,
    hypothesis_prefix: str,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Convert simultaneous Tukey HSD contrasts into auditable evidence."""
    coefficients: list[dict[str, Any]] = []
    hypotheses: list[dict[str, Any]] = []
    effects: list[dict[str, Any]] = []
    unique_groups = list(dict.fromkeys(groups.tolist()))
    df_within = int(values.size - len(unique_groups))
    ss_within = float(
        sum(
            np.sum(
                (
                    values[np.asarray(groups == group_label, dtype=bool)]
                    - np.mean(values[np.asarray(groups == group_label, dtype=bool)])
                )
                ** 2
            )
            for group_label in unique_groups
        )
    )
    ms_within = ss_within / df_within if df_within > 0 else 0.0
    for item in comparisons:
        first = item.first_group
        second = item.second_group
        left = values[np.asarray(groups == first, dtype=bool)]
        right = values[np.asarray(groups == second, dtype=bool)]
        term = f"{second}-{first}"
        estimate = float(item.mean_difference)
        se = (
            float(np.sqrt(ms_within * (1.0 / left.size + 1.0 / right.size)))
            if df_within > 0 and left.size > 0 and right.size > 0
            else None
        )
        t_stat = (
            float(estimate / se)
            if se is not None and se > 0
            else (0.0 if se == 0.0 and estimate == 0.0 else None)
        )
        raw_p = (
            min(float(2.0 * stats.t.sf(abs(t_stat), df_within)), float(item.adjusted_p_value))
            if t_stat is not None and df_within > 0
            else float(item.adjusted_p_value)
        )
        coefficients.append(
            {
                "term": term,
                "group": f"{first}|{second}",
                "estimate": estimate,
                "standard_error": se,
                "statistic": t_stat,
                "p_value": raw_p,
                "adjusted_p_value": float(item.adjusted_p_value),
                "ci_lower": float(item.confidence_lower),
                "ci_upper": float(item.confidence_upper),
                "confidence": 1 - alpha,
                "n": int(left.size + right.size),
                "source_model": "tukey_hsd",
                "ci_adjustment": "tukey_familywise_simultaneous",
            }
        )
        hypotheses.append(
            {
                "hypothesis_id": f"{hypothesis_prefix}:POSTHOC:{term}",
                "evidence_id": f"EXPLORATORY-POSTHOC:{term}",
                "test": "tukey_hsd",
                "method_role": "posthoc",
                "multiplicity_role": "posthoc",
                "term": term,
                "statistic": t_stat,
                "p_value": raw_p,
                "adjusted_p_value": float(item.adjusted_p_value),
                "rejected": bool(item.rejected),
                "alternative": "two-sided",
                "alpha": alpha,
                "family_id": family_id,
                "multiple_testing_method": "tukey_hsd",
                "prespecified": False,
                "ci_adjustment": "tukey_familywise_simultaneous",
            }
        )
        effects.append(
            {
                "effect": "hedges_g",
                "term": term,
                "estimate": hedges_g(right, left),
                "source_model": "tukey_hsd",
                "interpretation": "standardized exploratory pairwise mean difference",
            }
        )
    return coefficients, hypotheses, effects


__all__ = [
    "_tukey_posthoc_evidence",
    "_pairwise_rank_evidence",
    "_pairwise_welch_evidence",
]


def _pairwise_rank_evidence(
    values: np.ndarray,
    groups: np.ndarray,
    *,
    alpha: float,
    correction: str,
    family_id: str,
    hypothesis_prefix: str,
    iterations: int,
    random_seed: int,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Pairwise Mann–Whitney contrasts after a selected Kruskal–Wallis test."""
    levels = sorted(set(groups.tolist()), key=str)
    raw: list[dict[str, Any]] = []
    rng = np.random.default_rng(random_seed)
    pair_count = len(levels) * (len(levels) - 1) // 2
    tail_probability = alpha / max(2 * pair_count, 2)
    for first, second in combinations(levels, 2):
        left = values[np.asarray(groups == first, dtype=bool)]
        right = values[np.asarray(groups == second, dtype=bool)]
        result = stats.mannwhitneyu(right, left, alternative="two-sided")
        estimate = float(np.median(right) - np.median(left))
        draws = [
            float(
                np.median(
                    right[rng.integers(0, right.size, right.size)]
                )
                - np.median(
                    left[rng.integers(0, left.size, left.size)]
                )
            )
            for _ in range(iterations)
        ]
        interval = np.quantile(draws, [tail_probability, 1 - tail_probability])
        rank_biserial = float(
            2 * float(result.statistic) / (right.size * left.size) - 1
        )
        raw.append(
            {
                "first": first,
                "second": second,
                "estimate": estimate,
                "statistic": float(result.statistic),
                "p_value": float(result.pvalue),
                "ci_lower": float(interval[0]),
                "ci_upper": float(interval[1]),
                "effect": rank_biserial,
                "n": int(left.size + right.size),
            }
        )
    adjusted = adjust_pvalues(
        [row["p_value"] for row in raw],
        method=correction,
        alpha=alpha,
        family_id=family_id,
    )
    coefficients: list[dict[str, Any]] = []
    hypotheses: list[dict[str, Any]] = []
    effects: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        term = f"{item['second']}-{item['first']}"
        coefficients.append(
            {
                "term": term,
                "group": f"{item['first']}|{item['second']}",
                "estimate": item["estimate"],
                "standard_error": None,
                "statistic": item["statistic"],
                "p_value": item["p_value"],
                "adjusted_p_value": float(adjusted.adjusted_p_values[index]),
                "ci_lower": item["ci_lower"],
                "ci_upper": item["ci_upper"],
                "confidence": 1 - alpha,
                "n": item["n"],
                "source_model": "pairwise_mann_whitney",
                "ci_adjustment": "bonferroni_percentile_bootstrap",
            }
        )
        hypotheses.append(
            {
                "hypothesis_id": f"{hypothesis_prefix}:POSTHOC:{term}",
                "evidence_id": f"EXPLORATORY-POSTHOC:{term}",
                "test": "pairwise_mann_whitney",
                "method_role": "posthoc",
                "multiplicity_role": "posthoc",
                "term": term,
                "statistic": item["statistic"],
                "p_value": item["p_value"],
                "adjusted_p_value": float(adjusted.adjusted_p_values[index]),
                "rejected": bool(adjusted.rejected[index]),
                "alternative": "two-sided",
                "alpha": alpha,
                "family_id": adjusted.family_id,
                "multiple_testing_method": adjusted.method,
                "prespecified": False,
                "ci_adjustment": "bonferroni_percentile_bootstrap",
            }
        )
        effects.append(
            {
                "effect": "rank_biserial",
                "term": term,
                "estimate": item["effect"],
                "source_model": "pairwise_mann_whitney",
                "interpretation": "exploratory pairwise stochastic-order effect",
            }
        )
    return coefficients, hypotheses, effects


def _pairwise_welch_evidence(
    values: np.ndarray,
    groups: np.ndarray,
    *,
    alpha: float,
    correction: str,
    family_id: str,
    hypothesis_prefix: str,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Return unequal-variance pairwise contrasts with one declared test family."""
    levels = sorted(set(groups.tolist()), key=str)
    raw: list[dict[str, Any]] = []
    for first, second in combinations(levels, 2):
        left = values[np.asarray([item == first for item in groups], dtype=bool)]
        right = values[np.asarray([item == second for item in groups], dtype=bool)]
        left_variance = float(np.var(left, ddof=1))
        right_variance = float(np.var(right, ddof=1))
        standard_error = float(
            np.sqrt(left_variance / left.size + right_variance / right.size)
        )
        if standard_error <= 0:
            raise ValueError("Pairwise Welch contrast has zero standard error.")
        numerator = (left_variance / left.size + right_variance / right.size) ** 2
        denominator = (
            (left_variance / left.size) ** 2 / (left.size - 1)
            + (right_variance / right.size) ** 2 / (right.size - 1)
        )
        degrees = float(numerator / denominator)
        difference = float(np.mean(right) - np.mean(left))
        statistic = float(difference / standard_error)
        p_value = float(2 * stats.t.sf(abs(statistic), degrees))
        raw.append(
            {
                "first": first,
                "second": second,
                "difference": difference,
                "standard_error": standard_error,
                "statistic": statistic,
                "degrees_of_freedom": degrees,
                "p_value": p_value,
                "effect": hedges_g(right, left),
            }
        )
    adjusted = adjust_pvalues(
        [row["p_value"] for row in raw],
        method=correction,
        alpha=alpha,
        family_id=family_id,
    )
    coefficients: list[dict[str, Any]] = []
    hypotheses: list[dict[str, Any]] = []
    effects: list[dict[str, Any]] = []
    pair_count = len(raw)
    for index, item in enumerate(raw):
        term = f"{item['second']}-{item['first']}"
        critical = float(
            stats.t.ppf(
                1 - alpha / max(2 * pair_count, 2),
                item["degrees_of_freedom"],
            )
        )
        ci_lower = item["difference"] - critical * item["standard_error"]
        ci_upper = item["difference"] + critical * item["standard_error"]
        coefficients.append(
            {
                "term": term,
                "group": f"{item['first']}|{item['second']}",
                "estimate": item["difference"],
                "standard_error": item["standard_error"],
                "statistic": item["statistic"],
                "p_value": item["p_value"],
                "adjusted_p_value": float(adjusted.adjusted_p_values[index]),
                "ci_lower": ci_lower,
                "ci_upper": ci_upper,
                "confidence": 1 - alpha,
                "n": int(
                    np.sum(groups == item["first"])
                    + np.sum(groups == item["second"])
                ),
                "source_model": "pairwise_welch",
                "ci_adjustment": "bonferroni_familywise_simultaneous",
            }
        )
        hypotheses.append(
            {
                "hypothesis_id": f"{hypothesis_prefix}:POSTHOC:{term}",
                "evidence_id": f"EXPLORATORY-POSTHOC:{term}",
                "test": "pairwise_welch",
                "method_role": "posthoc",
                "multiplicity_role": "posthoc",
                "term": term,
                "statistic": item["statistic"],
                "degrees_of_freedom": item["degrees_of_freedom"],
                "p_value": item["p_value"],
                "adjusted_p_value": float(adjusted.adjusted_p_values[index]),
                "rejected": bool(adjusted.rejected[index]),
                "alternative": "two-sided",
                "alpha": alpha,
                "family_id": adjusted.family_id,
                "multiple_testing_method": adjusted.method,
                "prespecified": False,
                "ci_adjustment": "bonferroni_familywise_simultaneous",
            }
        )
        effects.append(
            {
                "effect": "hedges_g",
                "term": term,
                "estimate": item["effect"],
                "source_model": "pairwise_welch",
                "interpretation": "standardized pairwise mean difference",
            }
        )
    return coefficients, hypotheses, effects
