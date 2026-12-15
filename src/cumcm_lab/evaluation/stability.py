"""Rank comparison, row-order-invariant tied-winner Monte Carlo stability, and evaluation runner."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from .methods import (
    ahp_weights, critic_weights, entropy_weights, equal_weights, normalize_matrix,
    pca_score, rank_descending, topsis, transform_indicators, validate_weights, weighted_score,
)


def _first_set(ranks: np.ndarray, tol: float = 1e-12) -> set[int]:
    return {int(i) for i in np.where(np.abs(ranks - float(np.min(ranks))) <= tol)[0]}


def spearman_rank_correlation(first: Sequence[float] | np.ndarray, second: Sequence[float] | np.ndarray) -> float:
    a, b = np.asarray(first, dtype=float), np.asarray(second, dtype=float)
    ac, bc = a - np.mean(a), b - np.mean(b)
    den = float(np.sqrt(np.sum(ac * ac) * np.sum(bc * bc)))
    return (1.0 if bool(np.allclose(a, b, atol=1e-12)) else 0.0) if den <= 1e-15 else float(np.clip(np.sum(ac * bc) / den, -1.0, 1.0))


def kendall_rank_correlation(first: Sequence[float] | np.ndarray, second: Sequence[float] | np.ndarray) -> float:
    a, b = np.asarray(first, dtype=float), np.asarray(second, dtype=float)
    conc = disc = tx = ty = 0
    for i in range(a.size):
        for j in range(i + 1, a.size):
            sa, sb = np.sign(a[i] - a[j]), np.sign(b[i] - b[j])
            if sa == 0 and sb == 0: continue
            if sa == 0: tx += 1
            elif sb == 0: ty += 1
            elif sa == sb: conc += 1
            else: disc += 1
    den = float(np.sqrt((conc + disc + tx) * (conc + disc + ty)))
    return (1.0 if bool(np.allclose(a, b, atol=1e-12)) else 0.0) if den <= 1e-15 else float((conc - disc) / den)


def top_k_consistency(first: Sequence[float] | np.ndarray, second: Sequence[float] | np.ndarray, k: int) -> float:
    """Tie-aware expected top-k overlap / k (invariant to row order)."""
    a, b = np.asarray(first, dtype=float), np.asarray(second, dtype=float)
    ke = max(1, min(int(k), a.size))
    def _probs(r: np.ndarray) -> np.ndarray:
        cut = float(np.sort(r)[ke - 1])
        st, td = r < cut - 1e-12, np.abs(r - cut) <= 1e-12
        p = np.where(st, 1.0, 0.0)
        rem, tc = ke - int(np.sum(st)), int(np.sum(td))
        if rem > 0 and tc > 0: p[td] = rem / tc
        return p
    return float(np.sum(_probs(a) * _probs(b)) / ke)


def compare_rankings(reference: Sequence[float] | np.ndarray, candidates: Mapping[str, Sequence[float] | np.ndarray], *, top_k: int = 3) -> list[dict[str, Any]]:
    base = np.asarray(reference, dtype=float)
    rf = _first_set(base)
    return [
        {
            "method": str(name), "spearman": spearman_rank_correlation(base, cur := np.asarray(r, dtype=float)),
            "kendall": kendall_rank_correlation(base, cur), "top_k_consistency": top_k_consistency(base, cur, min(top_k, base.size)),
            "first_place_same": _first_set(cur) == rf, "max_rank_change": float(np.max(np.abs(cur - base))),
            "mean_abs_rank_change": float(np.mean(np.abs(cur - base))),
        }
        for name, r in candidates.items()
    ]


def weight_perturbation_stability(
    values: Sequence[Sequence[float]] | np.ndarray, weights: Sequence[float] | np.ndarray, *,
    object_names: Sequence[str] | None = None, evaluator: Callable[[np.ndarray, np.ndarray], Any] | None = None,
    iterations: int = 500, perturbation_scale: float = 0.10, top_k: int = 3, seed: int = 20260726,
) -> dict[str, Any]:
    """Monte Carlo weight-perturbation rank stability with row-order-invariant tied-winner tracking."""
    mat = np.asarray(values, dtype=float)
    if mat.ndim != 2 or mat.shape[0] < 2 or not bool(np.all(np.isfinite(mat))):
        raise ValueError("Stability matrix must be finite 2D with >= 2 objects.")
    bw = validate_weights(weights, expected_size=mat.shape[1])
    if iterations < 1 or not (0.0 < perturbation_scale < 1.0):
        raise ValueError("iterations >= 1 and 0 < perturbation_scale < 1 required.")
    names = [str(x) for x in object_names] if object_names is not None else [f"obj_{i}" for i in range(mat.shape[0])]
    def _ev(m: np.ndarray, w: np.ndarray) -> np.ndarray:
        r = (m @ w) if evaluator is None else evaluator(m, w)
        return np.asarray(r["scores"] if isinstance(r, dict) else r, dtype=float)
    ref_r, ref_ties = rank_descending(_ev(mat, bw))
    ref_first = _first_set(ref_r)
    rng, ke = np.random.default_rng(int(seed)), min(int(top_k), mat.shape[0])
    sim = np.empty((iterations, mat.shape[0]), dtype=float)
    ret, any_ret, sp, kd, tk = np.empty(iterations), np.empty(iterations), np.empty(iterations), np.empty(iterations), np.empty(iterations)
    win_cnt = np.zeros(mat.shape[0], dtype=float)
    for it in range(iterations):
        rw = np.maximum(bw * (1.0 + rng.normal(0.0, perturbation_scale, size=bw.size)), 0.0)
        cw = bw.copy() if float(np.sum(rw)) <= 1e-15 else (rw / float(np.sum(rw)))
        r, _ = rank_descending(_ev(mat, cw))
        sim[it] = r
        cur_first = _first_set(r)
        for idx in cur_first:
            win_cnt[idx] += 1.0 / len(cur_first)
        overlap = len(ref_first & cur_first)
        ret[it], any_ret[it] = overlap / len(ref_first), (1.0 if overlap > 0 else 0.0)
        sp[it], kd[it], tk[it] = spearman_rank_correlation(ref_r, r), kendall_rank_correlation(ref_r, r), top_k_consistency(ref_r, r, ke)
    return {
        "iterations": int(iterations), "perturbation_scale": float(perturbation_scale), "seed": int(seed),
        "reference_ranks": ref_r.tolist(), "tied_first_indices": sorted(ref_first),
        "tied_first_names": sorted(names[i] for i in ref_first), "tie_groups": ref_ties,
        "first_place_retention": float(np.mean(ret)), "any_first_place_retention": float(np.mean(any_ret)),
        "first_place_frequency": {names[i]: float(win_cnt[i] / iterations) for i in range(mat.shape[0])},
        "mean_spearman": float(np.mean(sp)), "mean_kendall": float(np.mean(kd)), "mean_top_k_consistency": float(np.mean(tk)),
        "mean_rank": np.mean(sim, axis=0).tolist(), "rank_std": np.std(sim, axis=0, ddof=0).tolist(),
        "best_rank": np.min(sim, axis=0).tolist(), "worst_rank": np.max(sim, axis=0).tolist(),
    }


def run_evaluation(
    values: Sequence[Sequence[Any]] | np.ndarray, *, directions: Sequence[str] | None,
    object_names: Sequence[str] | None = None, indicator_names: Sequence[str] | None = None,
    method: str = "entropy_topsis", normalization: str = "minmax",
    ahp_matrix: Sequence[Sequence[float]] | None = None, weights: Sequence[float] | None = None,
    stability_iterations: int = 300, perturbation_scale: float = 0.10, seed: int = 20260726,
) -> dict[str, Any]:
    """End-to-end evaluation with explicit direction check, equal-weight baseline, and MC stability."""
    benefit = transform_indicators(values, directions)["matrix"]
    n_obj, n_ind = benefit.shape
    obj_names = [str(x) for x in object_names] if object_names is not None else [f"O{i + 1}" for i in range(n_obj)]
    ind_names = [str(x) for x in indicator_names] if indicator_names is not None else [f"I{j + 1}" for j in range(n_ind)]
    norm = normalize_matrix(benefit, method=normalization, constant_strategy="zeros")["matrix"]
    w_eq = equal_weights(n_ind)
    base = weighted_score(norm, w_eq)
    m = method.strip().lower()
    ev_fn: Callable[[np.ndarray, np.ndarray], Any] | None = None
    if m == "equal":
        w_u, res = w_eq, base
    elif m == "entropy":
        w_u = entropy_weights(norm)["weights"]; res = weighted_score(norm, w_u)
    elif m == "critic":
        w_u = critic_weights(norm)["weights"]; res = weighted_score(norm, w_u)
    elif m in {"topsis", "entropy_topsis"}:
        w_u = validate_weights(weights, expected_size=n_ind) if weights is not None else entropy_weights(norm)["weights"]
        res = topsis(benefit, w_u, normalization="vector")
        ev_fn = lambda mat, w: topsis(mat, w, normalization="vector")["scores"]
    elif m == "ahp":
        w_u = ahp_weights(ahp_matrix)["weights"]; res = weighted_score(norm, w_u)
    elif m == "pca":
        w_u, res = w_eq, pca_score(benefit)
    else:
        raise ValueError(f"Unsupported evaluation method: {method!r}")
    stab = weight_perturbation_stability(benefit if m in {"topsis", "entropy_topsis"} else norm, w_u, object_names=obj_names, evaluator=ev_fn, iterations=stability_iterations, perturbation_scale=perturbation_scale, seed=seed)
    table = sorted(
        [{"object": obj_names[i], "score": float(res["scores"][i]), "rank": float(res["ranks"][i]), "baseline_equal_score": float(base["scores"][i]), "baseline_equal_rank": float(base["ranks"][i])} for i in range(n_obj)],
        key=lambda r: (r["rank"], r["object"]),
    )
    return {"method": m, "indicator_names": ind_names, "weights": {ind_names[j]: float(w_u[j]) for j in range(n_ind)}, "ranking_table": table, "tied_first_names": stab["tied_first_names"], "vs_equal_baseline": compare_rankings(base["ranks"], {m: res["ranks"]})[0], "stability": stab}
