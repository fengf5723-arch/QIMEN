"""Multi-criteria evaluation: explicit directions, normalization, Entropy/CRITIC/AHP, TOPSIS, Fuzzy, PCA, DEA CCR."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.optimize import linprog

_DIR = {
    "positive": "positive", "benefit": "positive", "max": "positive", "higher_is_better": "positive",
    "negative": "negative", "cost": "negative", "min": "negative", "lower_is_better": "negative",
    "midpoint": "midpoint", "interval": "interval", "qualitative": "qualitative",
}
_RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48, 13: 1.56, 14: 1.57, 15: 1.59}


class AHPConsistencyError(ValueError):
    """Raised when an AHP judgment matrix fails Saaty's CR < threshold check."""
    def __init__(self, cr: float, threshold: float) -> None:
        self.cr, self.threshold = cr, threshold
        super().__init__(f"AHP failed consistency: CR={cr:.6g} >= {threshold:.6g}.")


def _m2d(values: Sequence[Sequence[float]] | np.ndarray, r0: int = 1, c0: int = 1) -> np.ndarray:
    a = np.asarray(values, dtype=float)
    if a.ndim != 2 or a.shape[0] < r0 or a.shape[1] < c0 or not bool(np.all(np.isfinite(a))):
        raise ValueError(f"Expected finite 2D matrix with shape >= ({r0}, {c0}).")
    return a.copy()


def validate_weights(weights: Sequence[float] | np.ndarray, *, expected_size: int | None = None, tol: float = 1e-6) -> np.ndarray:
    w = np.asarray(weights, dtype=float).reshape(-1)
    if w.size == 0 or not bool(np.all(np.isfinite(w))) or bool(np.any(w < -tol)):
        raise ValueError("Weights must be non-empty, finite, and non-negative.")
    w = np.maximum(w, 0.0)
    if expected_size is not None and w.size != expected_size:
        raise ValueError(f"Expected {expected_size} weights, got {w.size}.")
    s = float(np.sum(w))
    if s <= 1e-15:
        raise ValueError("Weights must have positive sum.")
    return w / s


def equal_weights(n: int) -> np.ndarray:
    if n < 1:
        raise ValueError("n must be >= 1.")
    return np.full(n, 1.0 / n, dtype=float)


def rank_descending(scores: Sequence[float] | np.ndarray, *, tolerance: float = 1e-12) -> tuple[np.ndarray, list[list[int]]]:
    v = np.asarray(scores, dtype=float).reshape(-1)
    if v.size == 0 or not bool(np.all(np.isfinite(v))):
        raise ValueError("Scores must be a non-empty finite 1D sequence.")
    order = np.argsort(-v, kind="stable")
    ranks, ties, i = np.empty(v.size, dtype=float), [], 0
    while i < v.size:
        j = i + 1
        while j < v.size and abs(float(v[order[j]] - v[order[i]])) <= tolerance:
            j += 1
        grp = [int(k) for k in order[i:j]]
        ranks[grp] = ((i + 1) + j) / 2.0
        if len(grp) > 1:
            ties.append(sorted(grp))
        i = j
    return ranks, ties


def transform_indicators(
    values: Sequence[Sequence[Any]] | np.ndarray, directions: Sequence[str] | None, *,
    targets: Mapping[int, float] | None = None, intervals: Mapping[int, tuple[float, float]] | None = None,
    max_deviations: Mapping[int, float] | None = None, qualitative_mappings: Mapping[int, Mapping[Any, float]] | None = None,
) -> dict[str, Any]:
    """Validate explicit indicator directions (never guess) and convert columns to benefit orientation."""
    raw = np.asarray(values, dtype=object)
    if raw.ndim != 2 or raw.shape[0] < 1 or raw.shape[1] < 1:
        raise ValueError("values must be a non-empty 2D matrix.")
    if directions is None or len(directions) != raw.shape[1]:
        raise ValueError("Explicit indicator directions must be supplied for every column (never guessed).")
    out, specs = np.empty(raw.shape, dtype=float), []
    for j, d in enumerate(directions):
        if not isinstance(d, str) or d.strip().lower() not in _DIR:
            raise ValueError(f"Unknown or missing direction at column {j}: {d!r}.")
        kind, col = _DIR[d.strip().lower()], raw[:, j]
        if kind == "qualitative":
            mp = (qualitative_mappings or {}).get(j)
            if not mp:
                raise ValueError(f"Qualitative column {j} requires qualitative_mappings[{j}].")
            out[:, j] = [float(mp[x]) for x in col]
        else:
            num = np.asarray(col, dtype=float)
            if not bool(np.all(np.isfinite(num))):
                raise ValueError(f"Column {j} has non-finite values.")
            if kind == "positive":
                out[:, j] = num
            elif kind == "negative":
                out[:, j] = float(np.max(num)) + float(np.min(num)) - num
            elif kind == "midpoint":
                if not targets or j not in targets:
                    raise ValueError(f"Midpoint column {j} requires targets[{j}].")
                dist = np.abs(num - float(targets[j]))
                sc = float((max_deviations or {}).get(j, float(np.max(dist))))
                if sc <= 0:
                    raise ValueError(f"Midpoint column {j} has zero deviation scale.")
                out[:, j] = np.clip(1.0 - dist / sc, 0.0, 1.0)
            else:
                if not intervals or j not in intervals:
                    raise ValueError(f"Interval column {j} requires intervals[{j}].")
                lo, hi = float(intervals[j][0]), float(intervals[j][1])
                dist = np.maximum(np.maximum(lo - num, num - hi), 0.0)
                out[:, j] = 1.0 if float(np.max(dist)) == 0.0 else np.clip(1.0 - dist / float((max_deviations or {}).get(j, float(np.max(dist)))), 0.0, 1.0)
        specs.append({"column": j, "direction": kind})
    return {"matrix": out, "directions": specs}


def normalize_matrix(values: Sequence[Sequence[float]] | np.ndarray, method: str = "minmax", *, constant_strategy: str = "zeros", tol: float = 1e-12) -> dict[str, Any]:
    mat = _m2d(values)
    out, consts = np.empty_like(mat, dtype=float), []
    for j in range(mat.shape[1]):
        c = mat[:, j]
        if method in {"minmax", "range"}:
            ctr, den = float(np.min(c)), float(np.ptp(c))
        elif method == "vector":
            ctr, den = 0.0, float(np.linalg.norm(c))
        elif method == "zscore":
            ctr, den = float(np.mean(c)), float(np.std(c, ddof=0))
        elif method == "robust":
            q1, q3 = (float(x) for x in np.quantile(c, [0.25, 0.75]))
            ctr, den = float(np.median(c)), q3 - q1
        else:
            raise ValueError(f"Unsupported normalization: {method!r}")
        if abs(den) <= tol:
            consts.append(j)
            if constant_strategy == "reject":
                raise ValueError(f"Column {j} is constant under {method!r}.")
            out[:, j] = 0.0
        else:
            out[:, j] = (c - ctr) / den
    return {"matrix": out, "method": method, "constant_columns": consts}


def weighted_score(values: Sequence[Sequence[float]] | np.ndarray, weights: Sequence[float] | np.ndarray, *, tol: float = 1e-12) -> dict[str, Any]:
    mat = _m2d(values)
    w = validate_weights(weights, expected_size=mat.shape[1])
    scores = mat @ w
    ranks, ties = rank_descending(scores, tolerance=tol)
    return {"scores": scores, "ranks": ranks, "weights": w, "tie_groups": ties}


def entropy_weights(values: Sequence[Sequence[float]] | np.ndarray, *, tol: float = 1e-12) -> dict[str, Any]:
    """Information-entropy weights with 0-weight protection for constant/zero columns."""
    mat = _m2d(values, 2, 1)
    rows = mat.shape[0]
    if bool(np.any(mat < -tol * np.maximum(1.0, np.max(np.abs(mat), axis=0)))):
        raise ValueError("Entropy weighting requires non-negative values.")
    mat = np.maximum(mat, 0.0)
    cs, cmax = np.sum(mat, axis=0), np.max(mat, axis=0)
    z = cs <= 0.0
    p = np.where(z[None, :], 1.0 / rows, mat / np.where(z, 1.0, cs)[None, :])
    ent = np.clip(-np.sum(np.where(p > tol, p * np.log(np.where(p > tol, p, 1.0)), 0.0), axis=0) / math.log(rows), 0.0, 1.0)
    div = 1.0 - ent
    const = z | (np.ptp(mat, axis=0) <= tol * np.maximum(cmax, 1.0))
    div[const] = 0.0
    if float(np.sum(div)) <= tol:
        raise ValueError("Entropy weighting undefined: all columns have zero divergence.")
    return {"weights": div / float(np.sum(div)), "entropy": ent, "divergence": div, "constant_columns": [int(j) for j in np.where(const)[0]]}


def critic_weights(values: Sequence[Sequence[float]] | np.ndarray, *, tol: float = 1e-12) -> dict[str, Any]:
    mat = _m2d(values, 2, 1)
    cols = mat.shape[1]
    sd = np.std(mat, axis=0, ddof=0)
    corr = np.eye(cols, dtype=float)
    act = np.where(sd > tol)[0]
    if act.size >= 2:
        corr[np.ix_(act, act)] = np.atleast_2d(np.corrcoef(mat[:, act], rowvar=False))
    info = sd if cols == 1 else sd * np.sum(1.0 - corr, axis=1)
    if float(np.sum(info)) <= tol:
        raise ValueError("CRITIC undefined: all indicators are constant.")
    return {"weights": info / float(np.sum(info)), "std": sd, "correlation": corr, "information": info}


def topsis(values: Sequence[Sequence[float]] | np.ndarray, weights: Sequence[float] | np.ndarray, *, normalization: str = "vector", tol: float = 1e-12) -> dict[str, Any]:
    mat = _m2d(values, 2, 1)
    w = validate_weights(weights, expected_size=mat.shape[1])
    if normalization == "vector":
        norms = np.linalg.norm(mat, axis=0)
        z = np.where(norms > tol, mat / np.where(norms > tol, norms, 1.0), 0.0) * w
    elif normalization == "none":
        z = mat * w
    else:
        raise ValueError("TOPSIS normalization must be 'vector' or 'none'.")
    zp, zn = np.max(z, axis=0), np.min(z, axis=0)
    dp, dn = np.linalg.norm(z - zp, axis=1), np.linalg.norm(z - zn, axis=1)
    den = dp + dn
    if bool(np.any(den <= tol)):
        raise ValueError("TOPSIS undefined: object coincides with both ideal points.")
    cl = dn / den
    ranks, ties = rank_descending(cl, tolerance=tol)
    return {"scores": cl, "closeness": cl, "ranks": ranks, "weights": w, "positive_ideal": zp, "negative_ideal": zn, "distance_positive": dp, "distance_negative": dn, "tie_groups": ties}


def ahp_weights(judgment_matrix: Sequence[Sequence[float]] | np.ndarray | None, *, method: str = "eigenvector", consistency_threshold: float = 0.10, reject_inconsistent: bool = True, reciprocity_tol: float = 1e-6) -> dict[str, Any]:
    """Fail-closed AHP weights with positive-reciprocity and CR < 0.10 consistency check."""
    if judgment_matrix is None:
        raise ValueError("AHP fail-closed: an explicit positive reciprocal judgment_matrix is required.")
    mat = _m2d(judgment_matrix)
    n = mat.shape[0]
    if mat.shape[1] != n or bool(np.any(mat <= 0)) or not bool(np.allclose(np.diag(mat), 1.0, atol=reciprocity_tol)):
        raise ValueError("AHP matrix must be square, strictly positive, with unit diagonal.")
    if float(np.max(np.abs(mat * mat.T - 1.0))) > reciprocity_tol:
        raise ValueError("AHP matrix is not positive reciprocal.")
    vals, vecs = np.linalg.eig(mat)
    pi = int(np.argmax(vals.real))
    lmax = float(vals[pi].real)
    ew = validate_weights(np.abs(vecs[:, pi].real))
    gw = validate_weights(np.exp(np.mean(np.log(mat), axis=1)))
    ci = 0.0 if n <= 1 else max(0.0, (lmax - n) / (n - 1))
    ri = _RI.get(n, 1.98 * (n - 2) / n)
    cr = 0.0 if ri == 0.0 else ci / ri
    ok = cr < float(consistency_threshold)
    if reject_inconsistent and not ok:
        raise AHPConsistencyError(cr, float(consistency_threshold))
    return {"weights": ew if method == "eigenvector" else gw, "eigenvector_weights": ew, "geometric_mean_weights": gw, "lambda_max": lmax, "ci": ci, "ri": ri, "cr": cr, "consistent": ok}


def triangular_membership(x: float, left: float, peak: float, right: float) -> float:
    if not (left <= peak <= right) or left == right:
        raise ValueError("Triangular params require left <= peak <= right and left < right.")
    if x < left or x > right: return 0.0
    if x == peak: return 1.0
    return (1.0 if peak == left else (x - left) / (peak - left)) if x < peak else (1.0 if peak == right else (right - x) / (right - peak))


def fuzzy_evaluate(relation_matrix: Sequence[Sequence[float]] | np.ndarray, weights: Sequence[float] | np.ndarray, grades: Sequence[str], *, grade_scores: Sequence[float] | None = None, operator: str = "weighted_average") -> dict[str, Any]:
    r = _m2d(relation_matrix, 1, 2)
    if bool(np.any((r < -1e-9) | (r > 1.0 + 1e-9))) or not bool(np.allclose(np.sum(r, axis=1), 1.0, atol=1e-6)):
        raise ValueError("Fuzzy relation entries must be in [0, 1] with rows summing to 1.")
    w = validate_weights(weights, expected_size=r.shape[0])
    if len(grades) != r.shape[1] or (grade_scores is not None and len(grade_scores) != r.shape[1]):
        raise ValueError("grades and grade_scores lengths must match relation columns.")
    if operator not in {"weighted_average", "max_min", "max_product"}:
        raise ValueError(f"Unsupported fuzzy operator: {operator!r}")
    b = (w @ r) if operator == "weighted_average" else (np.max(np.minimum(w[:, None], r), axis=0) if operator == "max_min" else np.max(w[:, None] * r, axis=0))
    b = b / float(np.sum(b))
    idx = int(np.argmax(b))
    return {"membership": b, "grade_index": idx, "grade": str(grades[idx]), "score": None if grade_scores is None else float(b @ np.asarray(grade_scores, dtype=float)), "grades": [str(g) for g in grades]}


def pca_score(values: Sequence[Sequence[float]] | np.ndarray, *, matrix_kind: str = "correlation", cumulative_threshold: float = 0.85, n_components: int | None = None, tol: float = 1e-12) -> dict[str, Any]:
    mat = _m2d(values, 3, 2)
    mu, sd = np.mean(mat, axis=0), np.std(mat, axis=0, ddof=1)
    if bool(np.any(sd <= tol)):
        raise ValueError("PCA input contains constant column(s).")
    z = (mat - mu) / sd
    cov = np.corrcoef(mat, rowvar=False) if matrix_kind == "correlation" else np.cov(mat, rowvar=False, ddof=1)
    ev, ec = np.linalg.eigh(cov)
    ord_i = np.argsort(ev)[::-1]
    ev, ec = np.maximum(ev[ord_i], 0.0), ec[:, ord_i]
    exp = ev / float(np.sum(ev))
    cum = np.cumsum(exp)
    k = int(n_components) if n_components is not None else max(1, min(mat.shape[1], int(np.searchsorted(cum, cumulative_threshold - tol) + 1)))
    vs = ec[:, :k].copy()
    for c in range(k):
        if float(np.sum(vs[:, c])) < 0: vs[:, c] *= -1.0
    cw = exp[:k] / float(np.sum(exp[:k]))
    scores = ((z if matrix_kind == "correlation" else (mat - mu)) @ vs) @ cw
    ranks, ties = rank_descending(scores, tolerance=tol)
    return {"scores": scores, "ranks": ranks, "explained_variance_ratio": exp, "cumulative_variance_ratio": cum, "n_components": k, "composite_weights": cw, "tie_groups": ties}


def dea_ccr(inputs: Sequence[Sequence[float]] | np.ndarray, outputs: Sequence[Sequence[float]] | np.ndarray, *, orientation: str = "input", tol: float = 1e-7) -> dict[str, Any]:
    """Two-phase CCR Data Envelopment Analysis (input- or output-oriented) via HiGHS LP."""
    x, y = _m2d(inputs, 2, 1), _m2d(outputs, 2, 1)
    if x.shape[0] != y.shape[0] or bool(np.any(x < 0)) or bool(np.any(y < 0)):
        raise ValueError("DEA inputs/outputs must be non-negative with equal DMU counts.")
    n, m, s = x.shape[0], x.shape[1], y.shape[1]
    effs, statuses, s_in_l, s_out_l, peers = np.zeros(n), [], [], [], []
    for k in range(n):
        if orientation == "input":
            c1 = np.zeros(n + 1); c1[0] = 1.0
            r1 = linprog(c1, A_ub=np.vstack([np.column_stack([-x[k], x.T]), np.column_stack([np.zeros(s), -y.T])]), b_ub=np.concatenate([np.zeros(m), -y[k]]), bounds=[(0.0, None)] * (n + 1), method="highs")
            if not r1.success or r1.x is None: raise ValueError(f"DEA CCR failed for DMU {k}.")
            eff = float(r1.x[0])
            r2 = linprog(np.concatenate([np.zeros(n), -np.ones(m + s)]), A_eq=np.vstack([np.hstack([x.T, np.eye(m), np.zeros((m, s))]), np.hstack([y.T, np.zeros((s, m)), -np.eye(s)])]), b_eq=np.concatenate([eff * x[k], y[k]]), bounds=[(0.0, None)] * (n + m + s), method="highs")
            lam = r2.x[:n] if (r2.success and r2.x is not None) else r1.x[1:]
            si = r2.x[n:n + m] if (r2.success and r2.x is not None) else np.zeros(m)
            so = r2.x[n + m:] if (r2.success and r2.x is not None) else np.zeros(s)
        elif orientation == "output":
            c1 = np.zeros(n + 1); c1[0] = -1.0
            r1 = linprog(c1, A_ub=np.vstack([np.column_stack([np.zeros(m), x.T]), np.column_stack([y[k], -y.T])]), b_ub=np.concatenate([x[k], np.zeros(s)]), bounds=[(0.0, None)] * (n + 1), method="highs")
            if not r1.success or r1.x is None or r1.x[0] <= tol: raise ValueError(f"DEA output CCR failed for DMU {k}.")
            eff, lam = 1.0 / float(r1.x[0]), r1.x[1:]
            si, so = np.maximum(0.0, x[k] - x.T @ lam), np.maximum(0.0, y.T @ lam - float(r1.x[0]) * y[k])
        else:
            raise ValueError("orientation must be 'input' or 'output'.")
        effs[k] = eff
        tot_s = float(np.sum(si) + np.sum(so))
        statuses.append("strongly_efficient" if (abs(eff - 1.0) <= tol and tot_s <= tol) else ("weakly_efficient" if abs(eff - 1.0) <= tol else "inefficient"))
        s_in_l.append([float(v) for v in si]); s_out_l.append([float(v) for v in so])
        peers.append({int(j): float(lam[j]) for j in range(n) if lam[j] > tol})
    ranks, ties = rank_descending(effs, tolerance=tol)
    return {"efficiency": effs, "scores": effs, "ranks": ranks, "status": statuses, "input_slacks": s_in_l, "output_slacks": s_out_l, "peers": peers, "tie_groups": ties, "orientation": orientation}
