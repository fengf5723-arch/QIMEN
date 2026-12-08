"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Callable

import numpy as np
import pandas as pd
from scipy import stats





def _contingency_bootstrap_values(
    frame: pd.DataFrame,
    left: str,
    right: str,
    *,
    iterations: int,
    random_seed: int,
) -> list[float]:
    """Bootstrap Cramér's V by resampling aligned observation rows."""
    row_levels = sorted(frame[left].unique().tolist(), key=str)
    column_levels = sorted(frame[right].unique().tolist(), key=str)
    rng = np.random.default_rng(random_seed)
    draws: list[float] = []
    attempts = 0
    while len(draws) < iterations and attempts < iterations * 5:
        attempts += 1
        indices = rng.integers(0, len(frame), len(frame))
        sampled = frame.iloc[indices]
        table = (
            pd.crosstab(sampled[left], sampled[right])
            .reindex(index=row_levels, columns=column_levels, fill_value=0)
            .to_numpy(dtype=float)
        )
        if np.any(table.sum(axis=0) == 0) or np.any(table.sum(axis=1) == 0):
            continue
        statistic = float(stats.chi2_contingency(table, correction=False)[0])
        denominator = table.sum() * min(table.shape[0] - 1, table.shape[1] - 1)
        if denominator > 0:
            draws.append(float(np.sqrt(statistic / denominator)))
    if len(draws) < max(20, iterations // 2):
        raise ValueError("Too few valid contingency bootstrap draws.")
    return draws


__all__ = [
    "_contingency_bootstrap_values",
    "_independent_group_bootstrap",
    "_independent_group_statistic_bootstrap",
    "_one_sample_bootstrap",
    "_paired_difference_bootstrap",
    "_paired_statistic_bootstrap",
    "_regression_bootstrap_draws",
    "_correlation_bootstrap_draws",
]


def _independent_group_bootstrap(
    values: np.ndarray,
    groups: np.ndarray,
    *,
    iterations: int,
    random_seed: int,
) -> list[float]:
    levels = sorted(set(groups.tolist()), key=str)
    if len(levels) < 2:
        raise ValueError("Group bootstrap requires at least two groups.")
    first = values[np.asarray([item == levels[0] for item in groups])]
    second = values[np.asarray([item == levels[1] for item in groups])]
    rng = np.random.default_rng(random_seed)
    draws = [
        float(
            np.mean(first[rng.integers(0, first.size, first.size)])
            - np.mean(second[rng.integers(0, second.size, second.size)])
        )
        for _ in range(iterations)
    ]
    return draws


def _independent_group_statistic_bootstrap(
    first: np.ndarray,
    second: np.ndarray,
    *,
    statistic: Callable[[np.ndarray], float],
    iterations: int,
    random_seed: int,
) -> list[float]:
    """Resample two independent groups and preserve their separate sizes."""
    left = np.asarray(first, dtype=float)
    right = np.asarray(second, dtype=float)
    if left.size < 2 or right.size < 2:
        raise ValueError(
            "Independent-group bootstrap requires at least two rows per group."
        )
    rng = np.random.default_rng(random_seed)
    return [
        float(
            statistic(left[rng.integers(0, left.size, left.size)])
            - statistic(right[rng.integers(0, right.size, right.size)])
        )
        for _ in range(iterations)
    ]


def _one_sample_bootstrap(
    values: np.ndarray,
    *,
    population_mean: float,
    iterations: int,
    random_seed: int,
) -> list[float]:
    """Bootstrap the mean difference from one explicit reference value."""
    sample = np.asarray(values, dtype=float)
    if sample.size < 2:
        raise ValueError("One-sample bootstrap requires at least two rows.")
    rng = np.random.default_rng(random_seed)
    return [
        float(
            np.mean(sample[rng.integers(0, sample.size, sample.size)])
            - population_mean
        )
        for _ in range(iterations)
    ]


def _paired_difference_bootstrap(
    differences: np.ndarray,
    *,
    iterations: int,
    random_seed: int,
) -> list[float]:
    rng = np.random.default_rng(random_seed)
    return [
        float(np.mean(differences[rng.integers(0, differences.size, differences.size)]))
        for _ in range(iterations)
    ]


def _paired_statistic_bootstrap(
    differences: np.ndarray,
    *,
    statistic: Callable[[np.ndarray], float],
    iterations: int,
    random_seed: int,
) -> list[float]:
    rng = np.random.default_rng(random_seed)
    return [
        float(
            statistic(
                differences[
                    rng.integers(0, differences.size, differences.size)
                ]
            )
        )
        for _ in range(iterations)
    ]


def _regression_bootstrap_draws(
    predictors: np.ndarray,
    outcome: np.ndarray,
    *,
    iterations: int,
    random_seed: int,
    coefficient_index: int,
) -> list[float]:
    rng = np.random.default_rng(random_seed)
    draws: list[float] = []
    design = np.column_stack([np.ones(outcome.size), predictors])
    for _ in range(iterations):
        indices = rng.integers(0, outcome.size, outcome.size)
        coefficients = np.linalg.lstsq(
            design[indices],
            outcome[indices],
            rcond=None,
        )[0]
        draws.append(float(coefficients[coefficient_index]))
    return draws


def _correlation_bootstrap_draws(
    first: np.ndarray,
    second: np.ndarray,
    *,
    method: str,
    iterations: int,
    random_seed: int,
) -> list[float]:
    rng = np.random.default_rng(random_seed)
    draws: list[float] = []
    attempts = 0
    while len(draws) < iterations and attempts < iterations * 5:
        attempts += 1
        indices = rng.integers(0, first.size, first.size)
        left, right = first[indices], second[indices]
        if np.ptp(left) <= 0 or np.ptp(right) <= 0:
            continue
        if method == "pearson":
            value = stats.pearsonr(left, right).statistic
        elif method == "spearman":
            value = stats.spearmanr(left, right).statistic
        else:
            value = stats.kendalltau(left, right, variant="b").statistic
        if np.isfinite(value):
            draws.append(float(value))
    if len(draws) < max(20, iterations // 2):
        raise ValueError("Too few valid bootstrap correlation draws.")
    return draws
