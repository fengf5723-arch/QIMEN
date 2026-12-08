"""Transparent effect-size calculations for common inferential designs."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from .types import as_numeric_matrix, as_numeric_vector


def cohens_d(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
) -> float:
    """Return pooled-standard-deviation Cohen's d (first minus second)."""
    left = as_numeric_vector(first, label="first", minimum=2)
    right = as_numeric_vector(second, label="second", minimum=2)
    degrees = left.size + right.size - 2
    pooled_variance = (
        (left.size - 1) * np.var(left, ddof=1)
        + (right.size - 1) * np.var(right, ddof=1)
    ) / degrees
    if pooled_variance <= 0:
        raise ValueError("Cohen's d is undefined when pooled variance is zero.")
    return float((np.mean(left) - np.mean(right)) / np.sqrt(pooled_variance))


def cohen_d(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
) -> float:
    """Alias for :func:`cohens_d`."""
    return cohens_d(first, second)


def hedges_g(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
) -> float:
    """Return small-sample bias-corrected Hedges' g."""
    left = as_numeric_vector(first, label="first", minimum=2)
    right = as_numeric_vector(second, label="second", minimum=2)
    degrees = left.size + right.size - 2
    correction = 1 - 3 / (4 * degrees - 1)
    return float(correction * cohens_d(left, right))


def paired_effect_size(
    before: Sequence[float] | np.ndarray,
    after: Sequence[float] | np.ndarray,
) -> float:
    """Return paired-sample d_z for after minus before."""
    baseline = as_numeric_vector(before, label="before", minimum=2)
    followup = as_numeric_vector(after, label="after", minimum=2)
    if baseline.size != followup.size:
        raise ValueError("Paired effect size requires aligned samples.")
    difference = followup - baseline
    standard_deviation = float(np.std(difference, ddof=1))
    if standard_deviation <= 0:
        raise ValueError("Paired effect size is undefined for constant differences.")
    return float(np.mean(difference) / standard_deviation)


def eta_squared(between_sum_squares: float, total_sum_squares: float) -> float:
    """Return eta squared from ANOVA sums of squares."""
    _nonnegative(between_sum_squares, "between_sum_squares")
    if total_sum_squares <= 0:
        raise ValueError("total_sum_squares must be positive.")
    return float(np.clip(between_sum_squares / total_sum_squares, 0.0, 1.0))


def partial_eta_squared(effect_sum_squares: float, error_sum_squares: float) -> float:
    """Return partial eta squared."""
    _nonnegative(effect_sum_squares, "effect_sum_squares")
    _nonnegative(error_sum_squares, "error_sum_squares")
    denominator = effect_sum_squares + error_sum_squares
    if denominator <= 0:
        raise ValueError("Effect and error sums of squares cannot both be zero.")
    return float(np.clip(effect_sum_squares / denominator, 0.0, 1.0))


def omega_squared(
    between_sum_squares: float,
    between_degrees_of_freedom: int,
    error_mean_square: float,
    total_sum_squares: float,
) -> float:
    """Return nonnegative one-way omega squared."""
    _nonnegative(between_sum_squares, "between_sum_squares")
    _nonnegative(error_mean_square, "error_mean_square")
    if between_degrees_of_freedom < 1 or total_sum_squares <= 0:
        raise ValueError("ANOVA degrees of freedom and total sum of squares are invalid.")
    numerator = (
        between_sum_squares - between_degrees_of_freedom * error_mean_square
    )
    denominator = total_sum_squares + error_mean_square
    return float(max(0.0, numerator / denominator))


def cramers_v(
    table: Sequence[Sequence[float]] | np.ndarray,
    *,
    bias_corrected: bool = False,
) -> float:
    """Return Cramér's V for a nonnegative contingency table."""
    observed = as_numeric_matrix(table, label="table", minimum_rows=2, minimum_columns=2)
    if np.any(observed < 0) or float(np.sum(observed)) <= 0:
        raise ValueError("Contingency counts must be nonnegative with positive total.")
    rows, columns = observed.shape
    total = float(np.sum(observed))
    expected = np.outer(np.sum(observed, axis=1), np.sum(observed, axis=0)) / total
    if np.any(expected <= 0):
        raise ValueError("Cramér's V is undefined with an empty marginal category.")
    chi_square = float(np.sum((observed - expected) ** 2 / expected))
    phi_squared = chi_square / total
    if not bias_corrected:
        return float(np.sqrt(phi_squared / min(rows - 1, columns - 1)))
    if total <= 1:
        raise ValueError("Bias-corrected Cramér's V requires more than one observation.")
    corrected_phi = max(0.0, phi_squared - (columns - 1) * (rows - 1) / (total - 1))
    corrected_rows = rows - (rows - 1) ** 2 / (total - 1)
    corrected_columns = columns - (columns - 1) ** 2 / (total - 1)
    denominator = min(corrected_rows - 1, corrected_columns - 1)
    return 0.0 if denominator <= 0 else float(np.sqrt(corrected_phi / denominator))


def odds_ratio(
    table: Sequence[Sequence[float]] | np.ndarray,
    *,
    zero_cell_correction: float | None = None,
) -> float:
    """Return the 2x2 cross-product odds ratio."""
    observed = as_numeric_matrix(table, label="table", minimum_rows=2, minimum_columns=2)
    if observed.shape != (2, 2) or np.any(observed < 0):
        raise ValueError("Odds ratio requires a nonnegative 2x2 table.")
    if np.any(observed == 0):
        if zero_cell_correction is None or zero_cell_correction <= 0:
            raise ValueError("A zero cell requires an explicit positive correction.")
        observed = observed + zero_cell_correction
    return float(observed[0, 0] * observed[1, 1] / (observed[0, 1] * observed[1, 0]))


def risk_difference(
    first_successes: int,
    first_total: int,
    second_successes: int,
    second_total: int,
) -> float:
    """Return first-group risk minus second-group risk."""
    for successes, total, label in (
        (first_successes, first_total, "first"),
        (second_successes, second_total, "second"),
    ):
        if total < 1 or not 0 <= successes <= total:
            raise ValueError(f"{label} counts must satisfy 0 <= successes <= total.")
    return float(first_successes / first_total - second_successes / second_total)


def _nonnegative(value: float, label: str) -> None:
    if not np.isfinite(value) or value < 0:
        raise ValueError(f"{label} must be finite and nonnegative.")
