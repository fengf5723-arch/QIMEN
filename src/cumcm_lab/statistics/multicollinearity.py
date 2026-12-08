"""Variance-inflation and spectral multicollinearity diagnostics."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from .types import MulticollinearityResult, as_numeric_matrix


def diagnose_multicollinearity(
    predictors: Sequence[Sequence[float]] | np.ndarray,
    feature_names: Sequence[str] | None = None,
    *,
    vif_warning_threshold: float = 5.0,
    condition_warning_threshold: float = 30.0,
) -> MulticollinearityResult:
    """Return VIF/tolerance and scale-free singularity diagnostics."""
    matrix = as_numeric_matrix(
        predictors,
        label="predictors",
        minimum_rows=3,
        minimum_columns=1,
    )
    rows, columns = matrix.shape
    names = (
        [str(item) for item in feature_names]
        if feature_names is not None
        else [f"x{index + 1}" for index in range(columns)]
    )
    if len(names) != columns or len(set(names)) != columns:
        raise ValueError("feature_names must be unique and match predictor columns.")
    deviations = np.std(matrix, axis=0, ddof=1)
    if np.any(deviations <= np.finfo(float).eps):
        constant = [names[index] for index in np.where(deviations <= 1e-15)[0]]
        raise ValueError(f"VIF is undefined for constant predictor(s): {constant}")
    standardized = (matrix - np.mean(matrix, axis=0)) / deviations
    correlation = np.atleast_2d(np.corrcoef(standardized, rowvar=False))
    tolerance = np.ones(columns, dtype=float)
    vif = np.ones(columns, dtype=float)
    for index in range(columns):
        if columns == 1:
            continue
        target = standardized[:, index]
        others = np.delete(standardized, index, axis=1)
        design = np.column_stack([np.ones(rows), others])
        prediction = design @ np.linalg.lstsq(design, target, rcond=None)[0]
        residual_sum = float(np.sum((target - prediction) ** 2))
        total_sum = float(np.sum((target - np.mean(target)) ** 2))
        current_tolerance = max(0.0, residual_sum / total_sum)
        tolerance[index] = current_tolerance
        vif[index] = (
            float("inf") if current_tolerance <= 1e-12 else 1 / current_tolerance
        )
    eigenvalues = np.linalg.eigvalsh(correlation)[::-1]
    maximum = float(np.max(eigenvalues))
    condition_indices = np.asarray(
        [
            np.sqrt(maximum / value) if value > 1e-12 else float("inf")
            for value in eigenvalues
        ],
        dtype=float,
    )
    condition_number = float(np.linalg.cond(standardized))
    rank = int(np.linalg.matrix_rank(standardized))
    near_dependence = bool(
        rank < columns
        or np.any(~np.isfinite(vif))
        or float(np.max(condition_indices)) >= condition_warning_threshold
    )
    warnings: list[str] = []
    high_vif = [
        names[index]
        for index, value in enumerate(vif)
        if not np.isfinite(value) or value >= vif_warning_threshold
    ]
    if high_vif:
        warnings.append(
            "High VIF affects coefficient stability for: " + ", ".join(high_vif)
        )
    if near_dependence:
        warnings.append(
            "Near-linear dependence was detected; do not automatically delete variables."
        )
    return MulticollinearityResult(
        names,
        correlation,
        vif,
        tolerance,
        eigenvalues,
        condition_indices,
        condition_number,
        rank,
        near_dependence,
        warnings,
    )
