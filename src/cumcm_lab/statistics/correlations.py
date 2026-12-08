"""Pearson, Spearman, Kendall, partial, and matrix correlation analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from scipy import stats

from .multiple_testing import adjust_pvalues
from .types import (
    ConfidenceInterval,
    CorrelationResult,
    _json_safe,
    as_numeric_vector,
)


CORRELATION_METHODS = {"pearson", "spearman", "kendall"}


@dataclass
class CorrelationMatrixResult:
    """Symmetric coefficient, raw-p, and adjusted-p matrices."""

    method: str
    variable_names: list[str]
    coefficients: np.ndarray
    p_values: np.ndarray
    adjusted_p_values: np.ndarray
    rejected: np.ndarray
    sample_sizes: np.ndarray
    correction: str
    family_id: str

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(self.__dict__)


def correlation_test(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    *,
    method: str = "pearson",
    alternative: str = "two-sided",
    confidence: float = 0.95,
    bootstrap_iterations: int = 500,
    random_seed: int = 20260726,
) -> CorrelationResult:
    """Estimate a correlation using complete aligned pairs."""
    if method not in CORRELATION_METHODS:
        raise ValueError(f"Unsupported correlation method: {method!r}")
    if alternative not in {"two-sided", "less", "greater"}:
        raise ValueError("alternative must be two-sided, less, or greater.")
    if not 0 < float(confidence) < 1:
        raise ValueError("confidence must be between zero and one.")
    left, right = _complete_pairs(first, second)
    if left.size < 3:
        raise ValueError("Correlation requires at least three complete pairs.")
    if np.ptp(left) <= 0 or np.ptp(right) <= 0:
        raise ValueError("Correlation is undefined for a constant variable.")
    if method == "pearson":
        result = stats.pearsonr(left, right, alternative=alternative)
    elif method == "spearman":
        result = stats.spearmanr(left, right, alternative=alternative)
    else:
        result = stats.kendalltau(left, right, alternative=alternative, variant="b")
    coefficient = float(result.statistic)
    p_value = float(result.pvalue)
    interval: ConfidenceInterval | None = None
    warnings: list[str] = []
    if method == "pearson" and left.size > 3:
        clipped = float(np.clip(coefficient, -1 + 1e-15, 1 - 1e-15))
        transformed = np.arctanh(clipped)
        critical = float(stats.norm.ppf(0.5 + confidence / 2))
        margin = critical / np.sqrt(left.size - 3)
        lower, upper = np.tanh([transformed - margin, transformed + margin])
        interval = ConfidenceInterval(
            float(lower),
            float(upper),
            confidence,
            "fisher_z",
        )
    elif bootstrap_iterations > 0:
        interval, valid = _bootstrap_correlation_interval(
            left,
            right,
            method=method,
            iterations=bootstrap_iterations,
            confidence=confidence,
            random_seed=random_seed,
        )
        if valid < bootstrap_iterations:
            warnings.append(
                f"{bootstrap_iterations - valid} constant bootstrap draws were omitted."
            )
    else:
        warnings.append("No confidence interval was requested for this rank correlation.")
    warnings.append("Correlation is an association and does not establish causation.")
    return CorrelationResult(
        method,
        coefficient,
        p_value,
        int(left.size),
        alternative,
        interval,
        warnings=warnings,
    )


def partial_correlation(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    controls: Sequence[Sequence[float]] | np.ndarray,
    *,
    method: str = "pearson",
    alternative: str = "two-sided",
    confidence: float = 0.95,
    bootstrap_iterations: int = 500,
    random_seed: int = 20260726,
) -> CorrelationResult:
    """Correlate residuals after linear adjustment for explicit controls."""
    left = as_numeric_vector(first, minimum=3, allow_nan=True)
    right = as_numeric_vector(second, minimum=3, allow_nan=True)
    matrix = np.asarray(controls, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    if matrix.ndim != 2 or matrix.shape[0] != left.size or right.size != left.size:
        raise ValueError("controls and both variables must have aligned rows.")
    mask = np.isfinite(left) & np.isfinite(right) & np.all(np.isfinite(matrix), axis=1)
    left, right, matrix = left[mask], right[mask], matrix[mask]
    if left.size <= matrix.shape[1] + 2:
        raise ValueError("Partial correlation has insufficient residual degrees of freedom.")
    if method == "spearman":
        left = stats.rankdata(left)
        right = stats.rankdata(right)
        matrix = np.column_stack(
            [stats.rankdata(matrix[:, column]) for column in range(matrix.shape[1])]
        )
    elif method != "pearson":
        raise ValueError("Partial correlation supports pearson or spearman.")
    design = np.column_stack([np.ones(left.size), matrix])
    left_residual = left - design @ np.linalg.lstsq(design, left, rcond=None)[0]
    right_residual = right - design @ np.linalg.lstsq(design, right, rcond=None)[0]
    result = correlation_test(
        left_residual,
        right_residual,
        method="pearson",
        alternative=alternative,
        confidence=confidence,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )
    control_count = int(matrix.shape[1])
    degrees_of_freedom = int(left.size - control_count - 2)
    coefficient = float(result.coefficient)
    denominator = max(1.0 - coefficient**2, np.finfo(float).tiny)
    statistic = coefficient * np.sqrt(degrees_of_freedom / denominator)
    if alternative == "two-sided":
        result.p_value = float(2 * stats.t.sf(abs(statistic), degrees_of_freedom))
    elif alternative == "greater":
        result.p_value = float(stats.t.sf(statistic, degrees_of_freedom))
    else:
        result.p_value = float(stats.t.cdf(statistic, degrees_of_freedom))
    fisher_denom = left.size - control_count - 3
    if fisher_denom > 0:
        clipped = float(np.clip(coefficient, -1 + 1e-15, 1 - 1e-15))
        transformed = np.arctanh(clipped)
        critical = float(stats.norm.ppf(0.5 + confidence / 2))
        margin = critical / np.sqrt(fisher_denom)
        lower, upper = np.tanh([transformed - margin, transformed + margin])
        result.confidence_interval = ConfidenceInterval(
            float(lower),
            float(upper),
            confidence,
            "partial_fisher_z",
        )
    else:
        result.confidence_interval = None
        result.warnings.append(
            "Too few residual degrees of freedom for a partial-correlation interval."
        )
    result.method = f"partial_{method}"
    result.warnings.append(
        "Partial correlation adjusts only for the listed controls, deducts their "
        f"{control_count} degree(s) of freedom, and remains non-causal."
    )
    return result


def correlation_matrix(
    values: Sequence[Sequence[float]] | np.ndarray,
    variable_names: Sequence[str] | None = None,
    *,
    method: str = "pearson",
    alternative: str = "two-sided",
    correction: str = "benjamini_hochberg",
    alpha: float = 0.05,
    family_id: str = "correlation_matrix",
) -> CorrelationMatrixResult:
    """Calculate all unique pairwise correlations and adjust that test family."""
    matrix = np.asarray(values, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] < 3 or matrix.shape[1] < 2:
        raise ValueError("Correlation matrix requires at least three rows and two columns.")
    if np.any(np.isinf(matrix)):
        raise ValueError("Correlation input contains infinite values.")
    names = (
        [str(item) for item in variable_names]
        if variable_names is not None
        else [f"x{index + 1}" for index in range(matrix.shape[1])]
    )
    if len(names) != matrix.shape[1] or len(set(names)) != len(names):
        raise ValueError("variable_names must be unique and match the column count.")
    coefficients = np.eye(matrix.shape[1], dtype=float)
    p_values = np.zeros_like(coefficients)
    adjusted = np.zeros_like(coefficients)
    rejected = np.zeros_like(coefficients, dtype=bool)
    sample_sizes = np.zeros_like(coefficients, dtype=int)
    pairs: list[tuple[int, int]] = []
    raw: list[float] = []
    for left in range(matrix.shape[1]):
        sample_sizes[left, left] = int(np.sum(np.isfinite(matrix[:, left])))
        for right in range(left + 1, matrix.shape[1]):
            result = correlation_test(
                matrix[:, left],
                matrix[:, right],
                method=method,
                alternative=alternative,
                bootstrap_iterations=0,
            )
            coefficients[left, right] = coefficients[right, left] = result.coefficient
            p_values[left, right] = p_values[right, left] = result.p_value
            sample_sizes[left, right] = sample_sizes[right, left] = result.n
            pairs.append((left, right))
            raw.append(result.p_value)
    correction_result = adjust_pvalues(
        raw,
        method=correction,
        alpha=alpha,
        family_id=family_id,
    )
    for index, (left, right) in enumerate(pairs):
        adjusted[left, right] = adjusted[right, left] = (
            correction_result.adjusted_p_values[index]
        )
        rejected[left, right] = rejected[right, left] = bool(
            correction_result.rejected[index]
        )
    return CorrelationMatrixResult(
        method,
        names,
        coefficients,
        p_values,
        adjusted,
        rejected,
        sample_sizes,
        correction_result.method,
        family_id,
    )


def _complete_pairs(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    left = as_numeric_vector(first, minimum=1, allow_nan=True)
    right = as_numeric_vector(second, minimum=1, allow_nan=True)
    if left.size != right.size:
        raise ValueError("Correlation variables must have equal length.")
    mask = np.isfinite(left) & np.isfinite(right)
    return left[mask], right[mask]


def _bootstrap_correlation_interval(
    first: np.ndarray,
    second: np.ndarray,
    *,
    method: str,
    iterations: int,
    confidence: float,
    random_seed: int,
) -> tuple[ConfidenceInterval, int]:
    if not isinstance(iterations, int) or isinstance(iterations, bool) or iterations < 1:
        raise ValueError("bootstrap_iterations must be a positive integer or zero.")
    rng = np.random.default_rng(random_seed)
    draws: list[float] = []
    for _ in range(iterations):
        indices = rng.integers(0, first.size, size=first.size)
        left, right = first[indices], second[indices]
        if np.ptp(left) <= 0 or np.ptp(right) <= 0:
            continue
        if method == "pearson":
            value = stats.pearsonr(left, right).statistic
        elif method == "spearman":
            value = stats.spearmanr(left, right).statistic
        elif method == "kendall":
            value = stats.kendalltau(left, right, variant="b").statistic
        else:
            raise ValueError(f"Unsupported correlation method: {method!r}")
        if np.isfinite(value):
            draws.append(float(value))
    minimum = max(20, iterations // 2)
    if len(draws) < minimum:
        raise ValueError("Too few valid bootstrap draws for a correlation interval.")
    tail = (1 - confidence) / 2
    lower, upper = np.quantile(draws, [tail, 1 - tail])
    return (
        ConfidenceInterval(
            float(lower),
            float(upper),
            confidence,
            "percentile_bootstrap",
        ),
        len(draws),
    )
