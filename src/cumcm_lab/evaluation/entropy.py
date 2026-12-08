"""Entropy weighting as sample-dispersion evidence, not policy importance."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .types import WeightResult, as_float_matrix
from .weights import normalize_weights


def entropy_weights(
    values: Sequence[Sequence[float]],
    *,
    indicator_ids: Sequence[str] | None = None,
    zero_tolerance: float = 1e-12,
) -> WeightResult:
    """Compute entropy weights from a finite, nonnegative matrix."""
    matrix = as_float_matrix(values)
    rows, columns = matrix.shape
    if rows < 2:
        raise ValueError("Entropy weighting requires at least two objects.")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("Entropy weighting input contains NaN or infinity.")
    col_scale = np.maximum(1.0, np.max(np.abs(matrix), axis=0))
    if np.any(matrix < -zero_tolerance * col_scale):
        minimum = float(np.min(matrix))
        raise ValueError(
            "Entropy weighting requires nonnegative values; "
            f"observed minimum {minimum:.16g}."
        )
    matrix = np.maximum(matrix, 0.0)
    ids = _ids(indicator_ids, columns)
    proportions = np.empty_like(matrix)
    column_sums = np.sum(matrix, axis=0)
    col_max = np.max(matrix, axis=0)
    warnings: list[str] = []
    zero_sum = column_sums <= 0.0
    for column in range(columns):
        if zero_sum[column]:
            proportions[:, column] = 1.0 / rows
            warnings.append(
                f"{ids[column]} has zero column sum and receives zero divergence."
            )
        else:
            proportions[:, column] = matrix[:, column] / column_sums[column]
    log_terms = np.zeros_like(proportions)
    positive = proportions > zero_tolerance
    log_terms[positive] = proportions[positive] * np.log(proportions[positive])
    entropy = -np.sum(log_terms, axis=0) / np.log(rows)
    entropy = np.clip(entropy, 0.0, 1.0)
    divergence = 1.0 - entropy
    spread = np.ptp(matrix, axis=0)
    constant = zero_sum | (spread <= zero_tolerance * col_max)
    divergence[constant] = 0.0
    for column in np.where(constant)[0]:
        warnings.append(
            f"{ids[int(column)]} is constant and receives zero entropy divergence."
        )
    if float(np.sum(divergence)) <= zero_tolerance:
        raise ValueError(
            "Entropy weighting is undefined because every indicator has zero "
            "information divergence."
        )
    weights = normalize_weights(divergence)
    zero_cutoff = zero_tolerance * np.where(col_max > 0.0, col_max, 1.0)
    return WeightResult(
        method="entropy",
        raw_weights=divergence,
        weights=weights,
        source="sample dispersion measured by information entropy",
        details={
            "indicator_ids": ids,
            "column_sums": column_sums,
            "proportions": proportions,
            "entropy": entropy,
            "divergence": divergence,
            "constant_columns": constant,
            "zero_value_count": np.sum(matrix <= zero_cutoff, axis=0),
        },
        warnings=warnings
        + [
            "Entropy weights describe sample information dispersion and do not "
            "automatically represent real-world importance."
        ],
    )


def _ids(indicator_ids: Sequence[str] | None, size: int) -> list[str]:
    ids = (
        [str(item) for item in indicator_ids]
        if indicator_ids is not None
        else [f"I{index + 1}" for index in range(size)]
    )
    if len(ids) != size:
        raise ValueError("indicator_ids length must match matrix columns.")
    return ids
