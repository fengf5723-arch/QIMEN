"""Transparent additive weighted scoring with contribution accounting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .types import as_float_matrix
from .weights import validate_weights


@dataclass
class WeightedScoreResult:
    """Scores, ranks, and per-indicator additive contributions."""

    scores: np.ndarray
    ranks: np.ndarray
    contributions: np.ndarray
    weights: np.ndarray
    tie_groups: list[list[int]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "scores": self.scores.tolist(),
            "ranks": self.ranks.tolist(),
            "contributions": self.contributions.tolist(),
            "weights": self.weights.tolist(),
            "weight_sum": float(self.weights.sum()),
            "tie_groups": [list(group) for group in self.tie_groups],
        }


def weighted_score(
    values: Sequence[Sequence[float]],
    weights: Sequence[float],
    *,
    tie_tolerance: float = 1e-12,
) -> WeightedScoreResult:
    """Calculate ``score_i = sum_j(w_j*z_ij)`` on benefit-oriented values."""
    matrix = as_float_matrix(values)
    if not np.all(np.isfinite(matrix)):
        raise ValueError("Weighted-score input contains NaN or infinity.")
    checked = validate_weights(weights, expected_size=matrix.shape[1])
    contributions = matrix * checked
    scores = np.sum(contributions, axis=1)
    ranks, ties = rank_descending(scores, tolerance=tie_tolerance)
    return WeightedScoreResult(scores, ranks, contributions, checked, ties)


def rank_descending(
    scores: Sequence[float],
    *,
    tolerance: float = 1e-12,
) -> tuple[np.ndarray, list[list[int]]]:
    """Return average descending ranks and explicit zero-based tie groups."""
    values = np.asarray(scores, dtype=float)
    if values.ndim != 1 or values.size == 0:
        raise ValueError("Scores must be a non-empty one-dimensional array.")
    if not np.all(np.isfinite(values)):
        raise ValueError("Scores must be finite.")
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative.")
    order = np.argsort(-values, kind="stable")
    ranks = np.empty(values.size, dtype=float)
    ties: list[list[int]] = []
    position = 0
    while position < values.size:
        end = position + 1
        base = values[order[position]]
        while end < values.size and np.isclose(
            values[order[end]],
            base,
            rtol=0.0,
            atol=tolerance,
        ):
            end += 1
        members = [int(item) for item in order[position:end]]
        average_rank = ((position + 1) + end) / 2.0
        ranks[members] = average_rank
        if len(members) > 1:
            ties.append(members)
        position = end
    return ranks, ties
