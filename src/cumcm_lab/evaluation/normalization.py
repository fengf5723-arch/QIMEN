"""Explicit, reproducible normalization methods for benefit-oriented data."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .types import MatrixResult, NormalizationMethod, as_float_matrix


def normalize_matrix(
    values: Sequence[Sequence[float]],
    method: str | NormalizationMethod = NormalizationMethod.MINMAX,
    *,
    indicator_ids: Sequence[str] | None = None,
    constant_strategy: str = "reject",
    tolerance: float = 1e-12,
) -> MatrixResult:
    """Normalize each indicator and record every fitted column parameter."""
    matrix = as_float_matrix(values)
    if not np.all(np.isfinite(matrix)):
        raise ValueError("Normalization input contains NaN or infinity.")
    selected = method if isinstance(method, NormalizationMethod) else NormalizationMethod(method)
    if constant_strategy not in {"reject", "zeros"}:
        raise ValueError("constant_strategy must be reject or zeros.")
    if tolerance <= 0:
        raise ValueError("tolerance must be positive.")
    rows, columns = matrix.shape
    ids = (
        [str(item) for item in indicator_ids]
        if indicator_ids is not None
        else [f"I{index + 1}" for index in range(columns)]
    )
    if len(ids) != columns:
        raise ValueError("indicator_ids length must match matrix columns.")
    output = np.empty_like(matrix, dtype=float)
    parameters: list[dict[str, float | str | bool]] = []
    notes: list[str] = []
    for column, indicator_id in enumerate(ids):
        source = matrix[:, column]
        minimum = float(np.min(source))
        maximum = float(np.max(source))
        mean = float(np.mean(source))
        std = float(np.std(source, ddof=0))
        median = float(np.median(source))
        q1, q3 = (float(item) for item in np.quantile(source, [0.25, 0.75]))
        value_range = maximum - minimum
        vector_norm = float(np.linalg.norm(source))
        iqr = q3 - q1
        if selected in {NormalizationMethod.MINMAX, NormalizationMethod.RANGE}:
            denominator = value_range
            center = minimum
            formula = "(x - min) / (max - min)"
        elif selected is NormalizationMethod.VECTOR:
            denominator = vector_norm
            center = 0.0
            formula = "x / sqrt(sum(x^2))"
        elif selected is NormalizationMethod.ZSCORE:
            denominator = std
            center = mean
            formula = "(x - mean) / population_std"
        elif selected is NormalizationMethod.ROBUST:
            denominator = iqr
            center = median
            formula = "(x - median) / IQR"
        else:  # pragma: no cover - Enum exhaustiveness
            raise ValueError(f"Unsupported normalization method: {selected.value}")
        constant = abs(denominator) <= tolerance
        if constant:
            if constant_strategy == "reject":
                raise ValueError(
                    f"Indicator {indicator_id!r} is constant under {selected.value} "
                    "normalization."
                )
            output[:, column] = 0.0
            notes.append(
                f"{indicator_id} has zero denominator and was explicitly mapped to zeros."
            )
        else:
            output[:, column] = (source - center) / denominator
        parameters.append(
            {
                "indicator_id": indicator_id,
                "formula": formula,
                "center": center,
                "denominator": denominator,
                "minimum": minimum,
                "maximum": maximum,
                "mean": mean,
                "population_std": std,
                "median": median,
                "q1": q1,
                "q3": q3,
                "iqr": iqr,
                "vector_norm": vector_norm,
                "constant": constant,
                "row_count": rows,
            }
        )
    if selected in {NormalizationMethod.MINMAX, NormalizationMethod.RANGE}:
        notes.append("Min-Max/range normalization is sensitive to extreme values.")
    elif selected is NormalizationMethod.ZSCORE:
        notes.append(
            "Z-score values may be negative and cannot feed nonnegative-proportion "
            "methods such as entropy weighting without an explicit further transform."
        )
    elif selected is NormalizationMethod.ROBUST:
        notes.append(
            "Robust normalization uses median and IQR and was selected explicitly."
        )
    return MatrixResult(output, selected.value, parameters, notes)


def compare_normalizations(
    values: Sequence[Sequence[float]],
    methods: Sequence[str] = ("minmax", "vector", "zscore"),
    *,
    indicator_ids: Sequence[str] | None = None,
    constant_strategy: str = "reject",
) -> dict[str, MatrixResult]:
    """Fit each requested normalization independently on the same matrix."""
    if not methods:
        raise ValueError("At least one normalization method is required.")
    return {
        str(method): normalize_matrix(
            values,
            method,
            indicator_ids=indicator_ids,
            constant_strategy=constant_strategy,
        )
        for method in methods
    }
