"""Technique for Order Preference by Similarity to Ideal Solution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .types import as_float_matrix
from .weighted_score import rank_descending
from .weights import validate_weights


@dataclass
class TOPSISResult:
    """All intermediate values needed to independently verify TOPSIS."""

    normalized_matrix: np.ndarray
    weighted_matrix: np.ndarray
    positive_ideal: np.ndarray
    negative_ideal: np.ndarray
    distance_to_positive: np.ndarray
    distance_to_negative: np.ndarray
    closeness: np.ndarray
    ranks: np.ndarray
    weights: np.ndarray
    normalization: str
    tie_groups: list[list[int]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "normalization": self.normalization,
            "normalized_matrix": self.normalized_matrix.tolist(),
            "weighted_matrix": self.weighted_matrix.tolist(),
            "positive_ideal": self.positive_ideal.tolist(),
            "negative_ideal": self.negative_ideal.tolist(),
            "distance_to_positive": self.distance_to_positive.tolist(),
            "distance_to_negative": self.distance_to_negative.tolist(),
            "closeness": self.closeness.tolist(),
            "ranks": self.ranks.tolist(),
            "weights": self.weights.tolist(),
            "weight_sum": float(self.weights.sum()),
            "tie_groups": [list(group) for group in self.tie_groups],
        }


def topsis(
    values: Sequence[Sequence[float]],
    weights: Sequence[float],
    *,
    normalization: str = "vector",
    tie_tolerance: float = 1e-12,
    zero_tolerance: float = 1e-12,
) -> TOPSISResult:
    """Run TOPSIS on already benefit-oriented indicators.

    ``normalization='vector'`` performs the standard TOPSIS vector step.
    ``normalization='none'`` is available only when the caller has already
    supplied and separately recorded a dimensionless matrix.
    """
    matrix = as_float_matrix(values)
    if matrix.shape[0] < 2:
        raise ValueError("TOPSIS requires at least two objects.")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("TOPSIS input contains NaN or infinity.")
    checked = validate_weights(weights, expected_size=matrix.shape[1])
    if normalization == "vector":
        norms = np.linalg.norm(matrix, axis=0)
        zero_columns = norms <= zero_tolerance
        if np.any(zero_columns):
            indices = np.where(zero_columns)[0].tolist()
            raise ValueError(f"TOPSIS vector normalization has zero-norm column(s): {indices}")
        normalized = matrix / norms
    elif normalization == "none":
        normalized = matrix.copy()
    else:
        raise ValueError("TOPSIS normalization must be vector or none.")
    weighted = normalized * checked
    positive = np.max(weighted, axis=0)
    negative = np.min(weighted, axis=0)
    distance_positive = np.linalg.norm(weighted - positive, axis=1)
    distance_negative = np.linalg.norm(weighted - negative, axis=1)
    denominator = distance_positive + distance_negative
    if np.all(denominator <= zero_tolerance):
        raise ValueError(
            "TOPSIS is undefined because all objects coincide with both ideal points."
        )
    if np.any(denominator <= zero_tolerance):
        indices = np.where(denominator <= zero_tolerance)[0].tolist()
        raise ValueError(
            "TOPSIS encountered zero total distance for object(s): "
            f"{indices}; inspect degenerate data."
        )
    closeness = distance_negative / denominator
    ranks, ties = rank_descending(closeness, tolerance=tie_tolerance)
    return TOPSISResult(
        normalized,
        weighted,
        positive,
        negative,
        distance_positive,
        distance_negative,
        closeness,
        ranks,
        checked,
        normalization,
        ties,
    )
