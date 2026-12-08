"""CRITIC weights from indicator variability and correlation conflict."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .types import WeightResult, as_float_matrix
from .weights import normalize_weights


def critic_weights(
    values: Sequence[Sequence[float]],
    *,
    indicator_ids: Sequence[str] | None = None,
    high_correlation_threshold: float = 0.95,
    tolerance: float = 1e-12,
) -> WeightResult:
    """Compute CRITIC information quantities and normalized weights."""
    matrix = as_float_matrix(values)
    rows, columns = matrix.shape
    if rows < 2:
        raise ValueError("CRITIC weighting requires at least two objects.")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("CRITIC input contains NaN or infinity.")
    if not 0 < high_correlation_threshold <= 1:
        raise ValueError("high_correlation_threshold must be in (0, 1].")
    ids = (
        [str(item) for item in indicator_ids]
        if indicator_ids is not None
        else [f"I{index + 1}" for index in range(columns)]
    )
    if len(ids) != columns:
        raise ValueError("indicator_ids length must match matrix columns.")
    standard_deviation = np.std(matrix, axis=0, ddof=0)
    if columns == 1:
        correlation = np.ones((1, 1), dtype=float)
        conflict = np.ones(1, dtype=float)
        information = standard_deviation.copy()
    else:
        correlation = np.eye(columns, dtype=float)
        variable = standard_deviation > tolerance
        indices = np.where(variable)[0]
        if indices.size >= 2:
            submatrix = np.atleast_2d(np.corrcoef(matrix[:, indices], rowvar=False))
            correlation[np.ix_(indices, indices)] = submatrix
        for index in np.where(~variable)[0]:
            correlation[index, :] = 0.0
            correlation[:, index] = 0.0
            correlation[index, index] = 1.0
        conflict = np.sum(1.0 - correlation, axis=1)
        information = standard_deviation * conflict
    if float(np.sum(information)) <= tolerance:
        raise ValueError(
            "CRITIC weighting is undefined because all information quantities are zero."
        )
    weights = normalize_weights(information)
    warnings: list[str] = []
    for index in np.where(standard_deviation <= tolerance)[0]:
        warnings.append(
            f"{ids[int(index)]} is constant and receives zero CRITIC information."
        )
    if columns >= 2:
        for left in range(columns):
            for right in range(left + 1, columns):
                value = float(correlation[left, right])
                if value >= high_correlation_threshold:
                    warnings.append(
                        f"{ids[left]} and {ids[right]} are highly positively correlated "
                        f"({value:.6g}); their conflict contribution is reduced."
                    )
    warnings.append(
        "CRITIC weights quantify sample variability and correlation conflict; "
        "they do not encode subjective policy importance."
    )
    return WeightResult(
        method="critic",
        raw_weights=information,
        weights=weights,
        source="CRITIC variability and inter-indicator conflict",
        details={
            "indicator_ids": ids,
            "population_standard_deviation": standard_deviation,
            "correlation_matrix": correlation,
            "conflict": conflict,
            "information": information,
        },
        warnings=warnings,
    )
