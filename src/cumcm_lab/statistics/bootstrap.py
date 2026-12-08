"""Deterministic percentile bootstrap utilities with explicit sampling units."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .types import _json_safe


Statistic = Callable[..., float | Sequence[float] | np.ndarray]


@dataclass
class BootstrapResult:
    """Observed statistic and a reproducible percentile bootstrap interval."""

    estimate: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    confidence: float
    iterations: int
    random_seed: int
    resampling_unit: str
    successful_iterations: int

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "estimate": self.estimate,
                "lower": self.lower,
                "upper": self.upper,
                "confidence": self.confidence,
                "iterations": self.iterations,
                "random_seed": self.random_seed,
                "resampling_unit": self.resampling_unit,
                "successful_iterations": self.successful_iterations,
            }
        )


def bootstrap_statistic(
    values: Sequence[Any] | np.ndarray,
    statistic: Statistic,
    *,
    paired_arrays: Sequence[Sequence[Any] | np.ndarray] = (),
    iterations: int = 500,
    confidence: float = 0.95,
    random_seed: int = 20260726,
    resampling_unit: str = "independent",
) -> BootstrapResult:
    """Bootstrap rows, preserving alignment across explicitly paired arrays.

    Time series are deliberately rejected because ordinary row bootstrap would
    destroy serial dependence.
    """
    if resampling_unit == "time_series":
        raise ValueError(
            "Ordinary independent bootstrap is invalid for time_series data."
        )
    if resampling_unit not in {"independent", "paired"}:
        raise ValueError("resampling_unit must be independent, paired, or time_series.")
    if not isinstance(iterations, int) or isinstance(iterations, bool) or iterations < 1:
        raise ValueError("iterations must be a positive integer.")
    if not 0 < float(confidence) < 1:
        raise ValueError("confidence must be between zero and one.")
    primary = np.asarray(values)
    if primary.ndim < 1 or primary.shape[0] < 2:
        raise ValueError("Bootstrap requires at least two sampling units.")
    companions = [np.asarray(item) for item in paired_arrays]
    if any(item.ndim < 1 or item.shape[0] != primary.shape[0] for item in companions):
        raise ValueError("All paired arrays must align on the first dimension.")
    if companions and resampling_unit != "paired":
        raise ValueError("paired_arrays require resampling_unit='paired'.")
    estimate = _as_statistic_array(statistic(primary, *companions))
    rng = np.random.default_rng(random_seed)
    draws = np.empty((iterations, estimate.size), dtype=float)
    for iteration in range(iterations):
        indices = rng.integers(0, primary.shape[0], size=primary.shape[0])
        current = _as_statistic_array(
            statistic(primary[indices], *(item[indices] for item in companions))
        )
        if current.shape != estimate.shape:
            raise ValueError("Bootstrap statistic changed shape across resamples.")
        if not np.all(np.isfinite(current)):
            raise ValueError("Bootstrap statistic produced a non-finite value.")
        draws[iteration] = current
    tail = (1 - confidence) / 2
    lower = np.quantile(draws, tail, axis=0)
    upper = np.quantile(draws, 1 - tail, axis=0)
    return BootstrapResult(
        estimate,
        np.asarray(lower, dtype=float),
        np.asarray(upper, dtype=float),
        float(confidence),
        iterations,
        int(random_seed),
        resampling_unit,
        iterations,
    )


def bootstrap_mean(
    values: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> BootstrapResult:
    """Bootstrap a sample mean."""
    return bootstrap_statistic(values, lambda sample: float(np.mean(sample)), **kwargs)


def bootstrap_median(
    values: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> BootstrapResult:
    """Bootstrap a sample median."""
    return bootstrap_statistic(values, lambda sample: float(np.median(sample)), **kwargs)


def bootstrap_correlation(
    first: Sequence[float] | np.ndarray,
    second: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> BootstrapResult:
    """Bootstrap Pearson correlation by resampling aligned observation pairs."""

    def statistic(left: np.ndarray, right: np.ndarray) -> float:
        if np.std(left) <= 0 or np.std(right) <= 0:
            raise ValueError("A bootstrap draw is constant; correlation is undefined.")
        return float(np.corrcoef(left, right)[0, 1])

    return bootstrap_statistic(
        first,
        statistic,
        paired_arrays=(second,),
        resampling_unit="paired",
        **kwargs,
    )


def bootstrap_regression_coefficients(
    predictors: Sequence[Sequence[float]] | np.ndarray,
    outcome: Sequence[float] | np.ndarray,
    **kwargs: Any,
) -> BootstrapResult:
    """Bootstrap OLS coefficients, including an intercept, by sampling rows."""

    def statistic(matrix: np.ndarray, target: np.ndarray) -> np.ndarray:
        design = np.column_stack([np.ones(matrix.shape[0]), matrix])
        coefficients, _, _, _ = np.linalg.lstsq(design, target, rcond=None)
        return coefficients

    return bootstrap_statistic(
        predictors,
        statistic,
        paired_arrays=(outcome,),
        resampling_unit="paired",
        **kwargs,
    )


def _as_statistic_array(value: float | Sequence[float] | np.ndarray) -> np.ndarray:
    array = np.atleast_1d(np.asarray(value, dtype=float))
    if array.ndim != 1 or not np.all(np.isfinite(array)):
        raise ValueError("Bootstrap statistic must return finite scalar or vector output.")
    return array
