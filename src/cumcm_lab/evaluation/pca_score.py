"""PCA composite scoring as an explicitly auxiliary data-structure analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .types import as_float_matrix
from .weighted_score import rank_descending


@dataclass
class PCAResult:
    """Eigenstructure, component scores, and composite ranking."""

    standardized_matrix: np.ndarray
    matrix_kind: str
    eigenvalues: np.ndarray
    explained_variance_ratio: np.ndarray
    cumulative_variance_ratio: np.ndarray
    loadings: np.ndarray
    component_scores: np.ndarray
    selected_component_count: int
    composite_weights: np.ndarray
    composite_scores: np.ndarray
    ranks: np.ndarray
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "matrix_kind": self.matrix_kind,
            "standardized_matrix": self.standardized_matrix.tolist(),
            "eigenvalues": self.eigenvalues.tolist(),
            "explained_variance_ratio": self.explained_variance_ratio.tolist(),
            "cumulative_variance_ratio": self.cumulative_variance_ratio.tolist(),
            "loadings": self.loadings.tolist(),
            "component_scores": self.component_scores.tolist(),
            "selected_component_count": self.selected_component_count,
            "composite_weights": self.composite_weights.tolist(),
            "composite_scores": self.composite_scores.tolist(),
            "ranks": self.ranks.tolist(),
            "warnings": list(self.warnings),
        }


def pca_composite_score(
    values: Sequence[Sequence[float]],
    *,
    matrix_kind: str = "correlation",
    cumulative_threshold: float = 0.85,
    component_count: int | None = None,
    allow_small_sample: bool = False,
    orient_by_sum: bool = True,
    tolerance: float = 1e-12,
) -> PCAResult:
    """Compute reproducibly oriented principal components and a composite score."""
    matrix = as_float_matrix(values)
    rows, columns = matrix.shape
    if rows < 3:
        raise ValueError("PCA requires at least three objects.")
    if columns < 2:
        raise ValueError("PCA requires at least two indicators.")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("PCA input contains NaN or infinity.")
    if columns >= rows and not allow_small_sample:
        raise ValueError(
            f"Uncontrolled PCA rejected: {columns} indicators for {rows} objects."
        )
    if matrix_kind not in {"correlation", "covariance"}:
        raise ValueError("matrix_kind must be correlation or covariance.")
    if not 0 < cumulative_threshold <= 1:
        raise ValueError("cumulative_threshold must be in (0, 1].")
    mean = np.mean(matrix, axis=0)
    standard_deviation = np.std(matrix, axis=0, ddof=1)
    if np.any(standard_deviation <= tolerance):
        indices = np.where(standard_deviation <= tolerance)[0].tolist()
        raise ValueError(f"PCA contains constant indicator column(s): {indices}")
    standardized = (matrix - mean) / standard_deviation
    analysis_matrix = (
        np.corrcoef(matrix, rowvar=False)
        if matrix_kind == "correlation"
        else np.cov(matrix, rowvar=False, ddof=1)
    )
    eigenvalues, eigenvectors = np.linalg.eigh(analysis_matrix)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues = np.asarray(eigenvalues[order], dtype=float)
    eigenvectors = np.asarray(eigenvectors[:, order], dtype=float)
    tiny_negative = (eigenvalues < 0) & (eigenvalues >= -tolerance)
    eigenvalues[tiny_negative] = 0.0
    if np.any(eigenvalues < -tolerance):
        raise ValueError("PCA produced materially negative eigenvalues.")
    total = float(np.sum(eigenvalues))
    if total <= tolerance:
        raise ValueError("PCA total variance is zero.")
    explained = eigenvalues / total
    cumulative = np.cumsum(explained)
    if component_count is None:
        selected_count = max(
            1,
            min(
                columns,
                int(np.searchsorted(cumulative, cumulative_threshold - tolerance) + 1),
            ),
        )
    else:
        if (
            not isinstance(component_count, int)
            or isinstance(component_count, bool)
            or not 1 <= component_count <= columns
        ):
            raise ValueError("component_count must be from one to indicator count.")
        selected_count = component_count
    vectors = eigenvectors[:, :selected_count].copy()
    # Eigenvector signs are mathematically arbitrary. This deterministic
    # orientation is recorded and must not be presented as a value judgment.
    if orient_by_sum:
        for component in range(selected_count):
            if float(np.sum(vectors[:, component])) < 0:
                vectors[:, component] *= -1.0
    if matrix_kind == "correlation":
        loadings = vectors * np.sqrt(np.maximum(eigenvalues[:selected_count], 0.0))
        score_input = standardized
    else:
        loadings = vectors * np.sqrt(np.maximum(eigenvalues[:selected_count], 0.0))
        score_input = matrix - mean
    component_scores = score_input @ vectors
    selected_variance = explained[:selected_count]
    composite_weights = selected_variance / float(np.sum(selected_variance))
    composite_scores = component_scores @ composite_weights
    ranks, _ = rank_descending(composite_scores)
    warnings = [
        "PCA extracts sample variation structure and is not automatically a "
        "value judgment or policy-importance model.",
        "Principal-component signs are not unique; components were oriented "
        f"deterministically by {'loading sum' if orient_by_sum else 'raw eigensolver sign'}.",
    ]
    if columns >= rows:
        warnings.append(
            "Small-sample PCA was explicitly allowed; interpretation requires extra caution."
        )
    return PCAResult(
        standardized,
        matrix_kind,
        eigenvalues,
        explained,
        cumulative,
        loadings,
        component_scores,
        selected_count,
        composite_weights,
        composite_scores,
        ranks,
        warnings,
    )
