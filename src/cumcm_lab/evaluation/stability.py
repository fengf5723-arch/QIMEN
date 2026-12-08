"""Controlled ranking-stability analyses with reproducible random seeds."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .comparison import (
    kendall_rank_correlation,
    spearman_rank_correlation,
    top_k_consistency,
    top_k_indices,
)
from .types import as_float_matrix
from .weighted_score import rank_descending, weighted_score
from .weights import normalize_weights, validate_weights


ScoreEvaluator = Callable[[np.ndarray, np.ndarray], Any]


@dataclass
class RankStabilityResult:
    """Reference and simulated ranks plus aggregate stability evidence."""

    analysis: str
    reference_ranks: np.ndarray
    simulated_ranks: np.ndarray
    first_place_retention: float
    mean_spearman: float
    mean_kendall: float
    mean_top_k_consistency: float
    mean_rank: np.ndarray
    rank_std: np.ndarray
    best_rank: np.ndarray
    worst_rank: np.ndarray
    stable_objects: list[int]
    unstable_objects: list[int]
    random_seed: int
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis": self.analysis,
            "reference_ranks": self.reference_ranks.tolist(),
            "simulated_ranks": _json_safe(self.simulated_ranks),
            "iterations": int(self.simulated_ranks.shape[0]),
            "first_place_retention": self.first_place_retention,
            "mean_spearman": self.mean_spearman,
            "mean_kendall": self.mean_kendall,
            "mean_top_k_consistency": self.mean_top_k_consistency,
            "mean_rank": self.mean_rank.tolist(),
            "rank_std": self.rank_std.tolist(),
            "best_rank": self.best_rank.tolist(),
            "worst_rank": self.worst_rank.tolist(),
            "stable_objects": list(self.stable_objects),
            "unstable_objects": list(self.unstable_objects),
            "random_seed": self.random_seed,
            "metadata": _json_safe(self.metadata),
            "warnings": list(self.warnings),
        }


def weight_perturbation_stability(
    values: Sequence[Sequence[float]],
    weights: Sequence[float],
    *,
    evaluator: ScoreEvaluator | None = None,
    iterations: int = 500,
    perturbation_scale: float = 0.10,
    top_k: int = 3,
    random_seed: int = 20260726,
    stable_rank_std_threshold: float = 0.5,
) -> RankStabilityResult:
    """Perturb weights multiplicatively, clip, and renormalize every draw."""
    matrix = as_float_matrix(values)
    if not np.all(np.isfinite(matrix)):
        raise ValueError("Stability input contains NaN or infinity.")
    checked = validate_weights(weights, expected_size=matrix.shape[1])
    _validate_stability_parameters(iterations, perturbation_scale, top_k, matrix.shape[0])
    evaluation = evaluator or _weighted_score_evaluator
    object_ids = np.arange(matrix.shape[0], dtype=int)
    reference_scores = _extract_scores(
        _call_evaluator(evaluation, matrix, checked, object_indices=object_ids)
    )
    reference_ranks, _ = rank_descending(reference_scores)
    rng = np.random.default_rng(random_seed)
    ranks = np.empty((iterations, matrix.shape[0]), dtype=float)
    perturbed_weights = np.empty((iterations, matrix.shape[1]), dtype=float)
    for iteration in range(iterations):
        factors = 1.0 + rng.normal(0.0, perturbation_scale, size=checked.size)
        raw = np.maximum(checked * factors, 0.0)
        if float(np.sum(raw)) <= 1e-15:
            raw = checked.copy()
        current_weights = normalize_weights(raw)
        perturbed_weights[iteration] = current_weights
        scores = _extract_scores(
            _call_evaluator(evaluation, matrix, current_weights, object_indices=object_ids)
        )
        ranks[iteration], _ = rank_descending(scores)
    return _summarize(
        "weight_perturbation",
        reference_ranks,
        ranks,
        top_k=top_k,
        random_seed=random_seed,
        stable_rank_std_threshold=stable_rank_std_threshold,
        metadata={
            "resampling_unit": "weights",
            "perturbation_distribution": "multiplicative Gaussian then nonnegative clipping",
            "perturbation_scale": float(perturbation_scale),
            "base_weights": checked,
            "perturbed_weights": perturbed_weights,
        },
    )


def bootstrap_rank_stability(
    values: Sequence[Any],
    weights: Sequence[float],
    *,
    evaluator: ScoreEvaluator | None = None,
    iterations: int = 500,
    top_k: int = 3,
    random_seed: int = 20260726,
    resample_unit: str = "objects",
    stable_rank_std_threshold: float = 1.0,
) -> RankStabilityResult:
    """Bootstrap explicitly declared objects or repeated observations.

    For ``resample_unit='objects'``, input is objects-by-indicators. Each draw
    samples objects with replacement, evaluates the sampled set, averages scores
    for duplicate object IDs, and assigns absent objects a common worst score.

    For ``resample_unit='observations'``, input must be
    objects-by-repeated-observations-by-indicators. Repeated observations are
    resampled within each object and averaged before evaluation.
    """
    array = np.asarray(values, dtype=float)
    evaluation = evaluator or _weighted_score_evaluator
    if not isinstance(iterations, int) or isinstance(iterations, bool) or iterations < 1:
        raise ValueError("iterations must be a positive integer.")
    rng = np.random.default_rng(random_seed)
    if resample_unit == "objects":
        if array.ndim != 2:
            raise ValueError("Object bootstrap requires an objects-by-indicators matrix.")
        if not np.all(np.isfinite(array)):
            raise ValueError("Bootstrap input contains NaN or infinity.")
        rows, columns = array.shape
        checked = validate_weights(weights, expected_size=columns)
        if not 1 <= top_k <= rows:
            raise ValueError("top_k must be from one to object count.")
        reference_scores = _extract_scores(
            _call_evaluator(evaluation, array, checked, object_indices=np.arange(rows, dtype=int))
        )
        reference_ranks, _ = rank_descending(reference_scores)
        reference_first_set = {
            int(item) for item in top_k_indices(reference_ranks, 1)
        }
        valid_rows: list[np.ndarray] = []
        spearman_draws: list[float] = []
        kendall_draws: list[float] = []
        top_k_draws: list[float] = []
        first_retention_draws: list[bool] = []
        first_place_wins = np.zeros(rows, dtype=int)
        first_place_opportunities = np.zeros(rows, dtype=int)
        skipped_draws = 0
        for _ in range(iterations):
            sampled_indices = rng.integers(0, rows, size=rows)
            unique_indices = np.unique(sampled_indices)
            if unique_indices.size < 2:
                skipped_draws += 1
                continue
            try:
                sampled_scores = _extract_scores(
                    _call_evaluator(
                        evaluation,
                        array[sampled_indices],
                        checked,
                        object_indices=sampled_indices,
                    )
                )
            except ValueError:
                skipped_draws += 1
                continue
            subset_scores = np.asarray(
                [
                    float(np.mean(sampled_scores[sampled_indices == int(object_index)]))
                    for object_index in unique_indices
                ],
                dtype=float,
            )
            subset_ranks, _ = rank_descending(subset_scores)
            ref_subset_ranks, _ = rank_descending(-reference_ranks[unique_indices])
            spearman_draws.append(
                spearman_rank_correlation(ref_subset_ranks, subset_ranks)
            )
            kendall_draws.append(
                kendall_rank_correlation(ref_subset_ranks, subset_ranks)
            )
            top_k_draws.append(
                top_k_consistency(
                    ref_subset_ranks,
                    subset_ranks,
                    min(top_k, int(unique_indices.size)),
                )
            )
            sorted_ref_subset = np.sort(reference_ranks[unique_indices])
            mapped_subset = _project_subset_ranks(subset_scores, sorted_ref_subset)
            draw_row = np.full(rows, np.nan, dtype=float)
            draw_row[unique_indices] = mapped_subset
            valid_rows.append(draw_row)

            sampled_set = {int(item) for item in unique_indices}
            subset_winners = {
                int(unique_indices[int(pos)])
                for pos in top_k_indices(subset_ranks, 1)
            }
            if reference_first_set & sampled_set:
                first_retention_draws.append(bool(subset_winners & reference_first_set))
                for object_index in sampled_set:
                    first_place_opportunities[object_index] += 1
                    if object_index in subset_winners:
                        first_place_wins[object_index] += 1
        if not valid_rows:
            raise ValueError(
                "All object-bootstrap draws were degenerate; increase iterations or object count."
            )
        ranks = np.vstack(valid_rows)
        first_place_rates = [
            float(first_place_wins[index] / first_place_opportunities[index])
            if first_place_opportunities[index] > 0
            else 0.0
            for index in range(rows)
        ]
        extra_warnings: list[str] = []
        if skipped_draws > 0:
            extra_warnings.append(
                f"Skipped {skipped_draws} degenerate object-bootstrap draw(s) with "
                "fewer than two distinct objects or zero spread."
            )
        metadata = {
            "resampling_unit": "objects",
            "draw_size": rows,
            "requested_iterations": iterations,
            "valid_iterations": int(ranks.shape[0]),
            "skipped_degenerate_draws": skipped_draws,
            "absent_object_policy": "evaluated on sampled unique-object subsets without worst-score imputation",
            "first_place_rates": first_place_rates,
        }
        return _summarize_object_bootstrap(
            reference_ranks=reference_ranks,
            simulated_ranks=ranks,
            spearman_draws=np.asarray(spearman_draws, dtype=float),
            kendall_draws=np.asarray(kendall_draws, dtype=float),
            top_k_draws=np.asarray(top_k_draws, dtype=float),
            first_retention=(
                float(np.mean(first_retention_draws))
                if first_retention_draws
                else float(np.mean(top_k_draws))
            ),
            random_seed=random_seed,
            stable_rank_std_threshold=stable_rank_std_threshold,
            metadata=metadata,
            extra_warnings=extra_warnings,
        )
    elif resample_unit == "observations":
        if array.ndim != 3:
            raise ValueError(
                "Observation bootstrap requires objects-by-observations-by-indicators data."
            )
        if not np.all(np.isfinite(array)):
            raise ValueError("Bootstrap input contains NaN or infinity.")
        objects, observations, columns = array.shape
        if observations < 2:
            raise ValueError("Observation bootstrap requires at least two observations.")
        checked = validate_weights(weights, expected_size=columns)
        if not 1 <= top_k <= objects:
            raise ValueError("top_k must be from one to object count.")
        aggregate = np.mean(array, axis=1)
        object_ids = np.arange(objects, dtype=int)
        reference_scores = _extract_scores(
            _call_evaluator(evaluation, aggregate, checked, object_indices=object_ids)
        )
        reference_ranks, _ = rank_descending(reference_scores)
        ranks = np.empty((iterations, objects), dtype=float)
        for iteration in range(iterations):
            sampled = np.empty_like(array)
            for object_index in range(objects):
                indices = rng.integers(0, observations, size=observations)
                sampled[object_index] = array[object_index, indices]
            scores = _extract_scores(
                _call_evaluator(
                    evaluation,
                    np.mean(sampled, axis=1),
                    checked,
                    object_indices=object_ids,
                )
            )
            ranks[iteration], _ = rank_descending(scores)
        metadata = {
            "resampling_unit": "repeated observations within each object",
            "observation_count_per_object": observations,
        }
    else:
        raise ValueError("resample_unit must be objects or observations.")
    return _summarize(
        "bootstrap",
        reference_ranks,
        ranks,
        top_k=top_k,
        random_seed=random_seed,
        stable_rank_std_threshold=stable_rank_std_threshold,
        metadata=metadata,
    )


def normalization_rank_stability(
    rankings: dict[str, Sequence[float]],
    *,
    reference_method: str,
    top_k: int = 3,
) -> dict[str, dict[str, float | bool]]:
    """Compare normalization-specific rankings against one declared reference."""
    if reference_method not in rankings:
        raise ValueError("reference_method is absent from rankings.")
    reference = np.asarray(rankings[reference_method], dtype=float)
    output: dict[str, dict[str, float | bool]] = {}
    reference_first = int(top_k_indices(reference, 1)[0])
    for method, rank_values in rankings.items():
        if method == reference_method:
            continue
        current = np.asarray(rank_values, dtype=float)
        output[method] = {
            "spearman": spearman_rank_correlation(reference, current),
            "kendall": kendall_rank_correlation(reference, current),
            "top_k_consistency": top_k_consistency(reference, current, top_k),
            "first_place_same": int(top_k_indices(current, 1)[0]) == reference_first,
        }
    if not output:
        raise ValueError("At least two normalization rankings are required.")
    return output


def _summarize(
    analysis: str,
    reference_ranks: np.ndarray,
    simulated_ranks: np.ndarray,
    *,
    top_k: int,
    random_seed: int,
    stable_rank_std_threshold: float,
    metadata: dict[str, Any],
) -> RankStabilityResult:
    reference_first = int(top_k_indices(reference_ranks, 1)[0])
    first_retention = float(
        np.mean(
            [
                reference_first in set(int(item) for item in top_k_indices(row, 1))
                for row in simulated_ranks
            ]
        )
    )
    spearman = np.asarray(
        [spearman_rank_correlation(reference_ranks, row) for row in simulated_ranks],
        dtype=float,
    )
    kendall = np.asarray(
        [kendall_rank_correlation(reference_ranks, row) for row in simulated_ranks],
        dtype=float,
    )
    top_k_values = np.asarray(
        [top_k_consistency(reference_ranks, row, top_k) for row in simulated_ranks],
        dtype=float,
    )
    mean_rank = np.mean(simulated_ranks, axis=0)
    rank_std = np.std(simulated_ranks, axis=0, ddof=0)
    best_rank = np.min(simulated_ranks, axis=0)
    worst_rank = np.max(simulated_ranks, axis=0)
    stable = [int(item) for item in np.where(rank_std <= stable_rank_std_threshold)[0]]
    unstable = [int(item) for item in np.where(rank_std > stable_rank_std_threshold)[0]]
    warnings: list[str] = []
    if first_retention < 0.8 or float(np.mean(spearman)) < 0.9:
        warnings.append(
            "Ranking is sensitive to the analyzed perturbation/resampling; report "
            "stable candidates or rank intervals instead of an absolute order."
        )
    if unstable:
        warnings.append(f"Unstable zero-based object indices: {unstable}")
    return RankStabilityResult(
        analysis,
        reference_ranks,
        simulated_ranks,
        first_retention,
        float(np.mean(spearman)),
        float(np.mean(kendall)),
        float(np.mean(top_k_values)),
        mean_rank,
        rank_std,
        best_rank,
        worst_rank,
        stable,
        unstable,
        int(random_seed),
        metadata,
        warnings,
    )


def _validate_stability_parameters(
    iterations: int,
    perturbation_scale: float,
    top_k: int,
    object_count: int,
) -> None:
    if not isinstance(iterations, int) or isinstance(iterations, bool) or iterations < 1:
        raise ValueError("iterations must be a positive integer.")
    if not 0 < perturbation_scale < 1:
        raise ValueError("perturbation_scale must be between zero and one.")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= object_count:
        raise ValueError("top_k must be from one to object count.")


def _weighted_score_evaluator(matrix: np.ndarray, weights: np.ndarray) -> np.ndarray:
    return weighted_score(matrix, weights).scores


def _call_evaluator(
    evaluation: ScoreEvaluator,
    matrix: np.ndarray,
    weights: np.ndarray,
    *,
    object_indices: Sequence[int] | np.ndarray | None = None,
) -> Any:
    if object_indices is not None:
        try:
            return evaluation(matrix, weights, object_indices=object_indices)
        except TypeError:
            pass
    return evaluation(matrix, weights)


def _extract_scores(value: Any) -> np.ndarray:
    if hasattr(value, "scores"):
        value = value.scores
    elif hasattr(value, "closeness"):
        value = value.closeness
    scores = np.asarray(value, dtype=float)
    if scores.ndim != 1 or scores.size == 0 or not np.all(np.isfinite(scores)):
        raise ValueError("Evaluator must return one finite score per input object.")
    return scores


def _project_subset_ranks(
    subset_scores: np.ndarray,
    sorted_ref_subset: np.ndarray,
    *,
    tolerance: float = 1e-12,
) -> np.ndarray:
    order = np.argsort(-subset_scores, kind="stable")
    projected = np.empty_like(subset_scores, dtype=float)
    start = 0
    size = subset_scores.size
    while start < size:
        end = start + 1
        while (
            end < size
            and abs(float(subset_scores[order[end]] - subset_scores[order[start]])) <= tolerance
        ):
            end += 1
        projected[order[start:end]] = float(np.mean(sorted_ref_subset[start:end]))
        start = end
    return projected


def _summarize_object_bootstrap(
    *,
    reference_ranks: np.ndarray,
    simulated_ranks: np.ndarray,
    spearman_draws: np.ndarray,
    kendall_draws: np.ndarray,
    top_k_draws: np.ndarray,
    first_retention: float,
    random_seed: int,
    stable_rank_std_threshold: float,
    metadata: dict[str, Any],
    extra_warnings: list[str],
) -> RankStabilityResult:
    rows = reference_ranks.size
    mean_rank = np.empty(rows, dtype=float)
    rank_std = np.empty(rows, dtype=float)
    best_rank = np.empty(rows, dtype=float)
    worst_rank = np.empty(rows, dtype=float)
    for col in range(rows):
        present = simulated_ranks[np.isfinite(simulated_ranks[:, col]), col]
        if present.size == 0:
            mean_rank[col] = float(reference_ranks[col])
            rank_std[col] = 0.0
            best_rank[col] = float(reference_ranks[col])
            worst_rank[col] = float(reference_ranks[col])
        else:
            mean_rank[col] = float(np.mean(present))
            rank_std[col] = float(np.std(present, ddof=0))
            best_rank[col] = float(np.min(present))
            worst_rank[col] = float(np.max(present))
    stable = [int(item) for item in np.where(rank_std <= stable_rank_std_threshold)[0]]
    unstable = [int(item) for item in np.where(rank_std > stable_rank_std_threshold)[0]]
    warnings = list(extra_warnings)
    mean_spearman = float(np.mean(spearman_draws))
    mean_kendall = float(np.mean(kendall_draws))
    mean_top_k = float(np.mean(top_k_draws))
    if first_retention < 0.8 or mean_spearman < 0.9:
        warnings.append(
            "Ranking is sensitive to the analyzed perturbation/resampling; report "
            "stable candidates or rank intervals instead of an absolute order."
        )
    if unstable:
        warnings.append(f"Unstable zero-based object indices: {unstable}")
    return RankStabilityResult(
        "bootstrap",
        reference_ranks,
        simulated_ranks,
        first_retention,
        mean_spearman,
        mean_kendall,
        mean_top_k,
        mean_rank,
        rank_std,
        best_rank,
        worst_rank,
        stable,
        unstable,
        int(random_seed),
        metadata,
        warnings,
    )


def _json_safe(value: Any) -> Any:
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    if isinstance(value, np.ndarray):
        return [_json_safe(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value
