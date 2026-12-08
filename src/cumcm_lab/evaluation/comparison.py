"""Evidence-based comparison of weights, scores, and rankings."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class RankingComparison:
    """Comparison of one candidate ranking against a named reference."""

    reference_method: str
    candidate_method: str
    spearman: float
    kendall: float
    top_k: int
    top_k_consistency: float
    first_place_same: bool
    maximum_rank_change: float
    mean_absolute_rank_change: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "reference_method": self.reference_method,
            "candidate_method": self.candidate_method,
            "spearman": self.spearman,
            "kendall": self.kendall,
            "top_k": self.top_k,
            "top_k_consistency": self.top_k_consistency,
            "first_place_same": self.first_place_same,
            "maximum_rank_change": self.maximum_rank_change,
            "mean_absolute_rank_change": self.mean_absolute_rank_change,
        }


def spearman_rank_correlation(
    first: Sequence[float],
    second: Sequence[float],
) -> float:
    """Compute Spearman's rho as Pearson correlation of average ranks."""
    left, right = _paired_ranks(first, second)
    left_centered = left - np.mean(left)
    right_centered = right - np.mean(right)
    denominator = float(
        np.sqrt(np.sum(left_centered**2) * np.sum(right_centered**2))
    )
    if denominator == 0:
        if np.allclose(left, right, rtol=0.0, atol=1e-12):
            return 1.0
        raise ValueError("Spearman correlation is undefined for a constant ranking.")
    return float(np.clip(np.sum(left_centered * right_centered) / denominator, -1.0, 1.0))


def kendall_rank_correlation(
    first: Sequence[float],
    second: Sequence[float],
) -> float:
    """Compute Kendall's tau-b, including ties in either ranking."""
    left, right = _paired_ranks(first, second)
    concordant = 0
    discordant = 0
    left_only_ties = 0
    right_only_ties = 0
    for first_index in range(left.size):
        for second_index in range(first_index + 1, left.size):
            left_sign = np.sign(left[first_index] - left[second_index])
            right_sign = np.sign(right[first_index] - right[second_index])
            if left_sign == 0 and right_sign == 0:
                continue
            if left_sign == 0:
                left_only_ties += 1
            elif right_sign == 0:
                right_only_ties += 1
            elif left_sign == right_sign:
                concordant += 1
            else:
                discordant += 1
    denominator = np.sqrt(
        (concordant + discordant + left_only_ties)
        * (concordant + discordant + right_only_ties)
    )
    if denominator == 0:
        if np.allclose(left, right, rtol=0.0, atol=1e-12):
            return 1.0
        raise ValueError("Kendall correlation is undefined for these rankings.")
    return float((concordant - discordant) / denominator)


def _top_k_inclusion_probabilities(
    ranks: Sequence[float],
    k: int,
    *,
    tolerance: float = 1e-12,
) -> np.ndarray:
    """Return exact uniform tie-breaking inclusion probability for each item in top-k."""
    values = _rank_vector(ranks)
    if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= values.size:
        raise ValueError("k must be an integer from one to the object count.")
    cutoff = float(np.sort(values)[k - 1])
    strict_mask = values < cutoff - tolerance
    tie_mask = np.abs(values - cutoff) <= tolerance
    probs = np.zeros(values.size, dtype=float)
    probs[strict_mask] = 1.0
    remaining = k - int(np.sum(strict_mask))
    tie_count = int(np.sum(tie_mask))
    if remaining > 0 and tie_count > 0:
        probs[tie_mask] = float(remaining / tie_count)
    return probs


def _first_place_set(ranks: np.ndarray, *, tolerance: float = 1e-12) -> set[int]:
    """Return indices of all items tied for the best (minimum) rank."""
    best = float(np.min(ranks))
    return {int(idx) for idx in np.where(np.abs(ranks - best) <= tolerance)[0]}


def top_k_indices(ranks: Sequence[float], k: int) -> np.ndarray:
    """Return exactly k object indices, breaking cutoff ties by source order."""
    values = _rank_vector(ranks)
    if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= values.size:
        raise ValueError("k must be an integer from one to the object count.")
    return np.argsort(values, kind="stable")[:k]


def top_k_consistency(
    first: Sequence[float],
    second: Sequence[float],
    k: int,
) -> float:
    """Return tie-aware expected top-k overlap divided by k (order-invariant)."""
    left, right = _paired_ranks(first, second)
    left_probs = _top_k_inclusion_probabilities(left, k)
    right_probs = _top_k_inclusion_probabilities(right, k)
    return float(np.sum(left_probs * right_probs) / k)


def compare_rankings(
    reference: Sequence[float],
    candidates: Mapping[str, Sequence[float]],
    *,
    reference_method: str = "equal",
    top_k: int = 3,
) -> list[RankingComparison]:
    """Compare named methods with correlation and explicit rank changes."""
    base = _rank_vector(reference)
    if not candidates:
        raise ValueError("At least one candidate ranking is required.")
    results: list[RankingComparison] = []
    reference_first = _first_place_set(base)
    for name, ranks in candidates.items():
        candidate = _rank_vector(ranks)
        if candidate.size != base.size:
            raise ValueError(f"Ranking {name!r} has a different object count.")
        difference = np.abs(candidate - base)
        results.append(
            RankingComparison(
                reference_method=reference_method,
                candidate_method=str(name),
                spearman=spearman_rank_correlation(base, candidate),
                kendall=kendall_rank_correlation(base, candidate),
                top_k=top_k,
                top_k_consistency=top_k_consistency(base, candidate, top_k),
                first_place_same=_first_place_set(candidate) == reference_first,
                maximum_rank_change=float(np.max(difference)),
                mean_absolute_rank_change=float(np.mean(difference)),
            )
        )
    return results


def compare_weight_vectors(
    reference: Sequence[float],
    candidates: Mapping[str, Sequence[float]],
) -> list[dict[str, Any]]:
    """Report L1/L2/maximum differences between normalized weight vectors."""
    from .weights import validate_weights

    base = validate_weights(reference)
    output: list[dict[str, Any]] = []
    for name, values in candidates.items():
        candidate = validate_weights(values, expected_size=base.size)
        difference = candidate - base
        output.append(
            {
                "candidate_method": str(name),
                "l1_distance": float(np.sum(np.abs(difference))),
                "l2_distance": float(np.linalg.norm(difference)),
                "maximum_absolute_difference": float(np.max(np.abs(difference))),
            }
        )
    return output


def _paired_ranks(
    first: Sequence[float],
    second: Sequence[float],
) -> tuple[np.ndarray, np.ndarray]:
    left = _rank_vector(first)
    right = _rank_vector(second)
    if left.size != right.size:
        raise ValueError("Ranking lengths differ.")
    if left.size < 2:
        raise ValueError("Rank correlation requires at least two objects.")
    return left, right


def _rank_vector(values: Sequence[float]) -> np.ndarray:
    result = np.asarray(values, dtype=float)
    if result.ndim != 1 or result.size == 0:
        raise ValueError("Ranking must be a non-empty one-dimensional array.")
    if not np.all(np.isfinite(result)):
        raise ValueError("Ranking must contain finite values.")
    return result
