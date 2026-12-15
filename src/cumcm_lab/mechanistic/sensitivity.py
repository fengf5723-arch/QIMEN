"""Owen-scrambled Saltelli-Sobol global sensitivity analysis, Morris OAT screening, and tornado table."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
from scipy.stats import qmc, spearmanr


def _bounds(bounds: Sequence[tuple[float, float]] | Mapping[str, tuple[float, float]], names: Sequence[str] | None) -> tuple[list[str], np.ndarray, np.ndarray]:
    if isinstance(bounds, Mapping):
        p_n, pairs = [str(k) for k in bounds], list(bounds.values())
    else:
        pairs = list(bounds)
        p_n = [str(n) for n in names] if names is not None else [f"x_{i}" for i in range(len(pairs))]
    if not pairs or len(p_n) != len(pairs): raise ValueError("Invalid bounds or parameter_names.")
    lo, hi = np.asarray([float(a) for a, _ in pairs]), np.asarray([float(b) for _, b in pairs])
    if not bool(np.all(np.isfinite(lo) & np.isfinite(hi) & (lo < hi))): raise ValueError("Bounds require finite lower < upper.")
    return p_n, lo, hi


def _eval(fn: Callable[[np.ndarray], Any], X: np.ndarray) -> np.ndarray:
    out = np.asarray([float(np.asarray(fn(X[i]), float).reshape(-1)[0]) for i in range(X.shape[0])], float)
    if not bool(np.all(np.isfinite(out))): raise ValueError("model_fn returned non-finite output.")
    return out


def _tornado(fn: Callable[[np.ndarray], Any], names: Sequence[str], lo: np.ndarray, hi: np.ndarray, pert: float) -> tuple[float, list[dict[str, Any]]]:
    bx, sp = 0.5 * (lo + hi), hi - lo
    by = float(np.asarray(fn(bx), float).reshape(-1)[0])
    rows = []
    for j, nm in enumerate(names):
        dx = pert * float(sp[j]); xl, xh = bx.copy(), bx.copy()
        xl[j], xh[j] = max(float(lo[j]), float(bx[j]) - dx), min(float(hi[j]), float(bx[j]) + dx)
        yl, yh = float(np.asarray(fn(xl), float).reshape(-1)[0]), float(np.asarray(fn(xh), float).reshape(-1)[0])
        rows.append({"parameter": nm, "low_output": yl, "high_output": yh, "swing": abs(yh - yl), "signed_effect": yh - yl})
    return by, sorted(rows, key=lambda r: (-float(r["swing"]), r["parameter"]))


def _sobol_est(fa: np.ndarray, fb: np.ndarray, fab: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    vy = np.var(np.concatenate([fa, fb], axis=-1), axis=-1, ddof=1)
    safe = np.where(vy > 1e-30, vy, 1.0)
    return np.where(vy > 1e-30, np.mean(fb * (fab - fa), axis=-1) / safe, 0.0), np.where(vy > 1e-30, 0.5 * np.mean((fa - fab) ** 2, axis=-1) / safe, 0.0), float(vy) if np.ndim(vy) == 0 else float(np.mean(vy))


def sobol_sensitivity(
    model_fn: Callable[[np.ndarray], Any], bounds: Sequence[tuple[float, float]] | Mapping[str, tuple[float, float]], *,
    parameter_names: Sequence[str] | None = None, n_samples: int = 256, seed: int = 20261123,
    method: str = "saltelli_sobol", n_bootstrap: int = 200, confidence_level: float = 0.95,
    oat_perturbation: float = 0.10, morris_levels: int = 4,
) -> dict[str, Any]:
    """Run Owen-scrambled Saltelli-Sobol S1/ST (or Morris OAT) global sensitivity analysis."""
    names, lo, hi = _bounds(bounds, parameter_names)
    d, sp, nm = len(names), hi - lo, method.strip().lower()
    by, torn = _tornado(model_fn, names, lo, hi, oat_perturbation)
    alpha = 0.5 * (1.0 - float(confidence_level))
    if nm in {"saltelli_sobol", "sobol", "owen_sobol"}:
        if n_samples < 16: raise ValueError("n_samples must be >= 16.")
        if (n_samples & (n_samples - 1)) == 0:
            u, s_nm = qmc.Sobol(d=2 * d, scramble=True, seed=int(seed)).random_base2(m=int(round(math.log2(n_samples)))), "owen_scrambled_sobol"
        else:
            u, s_nm = qmc.LatinHypercube(d=2 * d, seed=int(seed)).random(n=int(n_samples)), "latin_hypercube"
        A, B = lo + u[:, :d] * sp, lo + u[:, d:] * sp
        fa, fb = _eval(model_fn, A), _eval(model_fn, B)
        fab = np.empty((d, n_samples), float)
        for j in range(d):
            ab = A.copy(); ab[:, j] = B[:, j]; fab[j] = _eval(model_fn, ab)
        s1, st, vy = _sobol_est(fa, fb, fab)
        bi = np.random.default_rng(int(seed) + 1).integers(0, n_samples, size=(max(1, n_bootstrap), n_samples))
        s1b, stb, _ = _sobol_est(fa[bi], fb[bi], fab[:, bi])
        px, py = np.vstack([A, B]), np.concatenate([fa, fb])
        spr = {n: (0.0 if np.std(py) <= 1e-15 else float(spearmanr(px[:, j], py).statistic)) for j, n in enumerate(names)}
        rows = [{"parameter": n, "S1": float(s1[j]), "ST": float(max(0.0, st[j])), "interaction": float(max(0.0, st[j]) - s1[j]), "S1_ci": [float(np.quantile(s1b[j], alpha)), float(np.quantile(s1b[j], 1.0 - alpha))], "ST_ci": [float(max(0.0, np.quantile(stb[j], alpha))), float(max(0.0, np.quantile(stb[j], 1.0 - alpha)))], "spearman_rho": spr[n]} for j, n in enumerate(names)]
        return {"method": "saltelli_sobol", "sampler": s_nm, "seed": int(seed), "n_samples": int(n_samples), "S1": {r["parameter"]: r["S1"] for r in rows}, "ST": {r["parameter"]: r["ST"] for r in rows}, "S1_ci": {r["parameter"]: r["S1_ci"] for r in rows}, "ST_ci": {r["parameter"]: r["ST_ci"] for r in rows}, "ranking": [r["parameter"] for r in sorted(rows, key=lambda r: (-r["ST"], r["parameter"]))], "parameters": rows, "baseline_output": by, "tornado_table": torn, "output_variance": vy}
    if nm in {"morris", "morris_oat", "oat"}:
        rt, delta = max(8, int(n_samples) // (d + 1)), morris_levels / (2.0 * (morris_levels - 1))
        grid, rng, ee = np.linspace(0.0, 1.0 - delta, morris_levels // 2), np.random.default_rng(int(seed)), np.empty((d, rt), float)
        for r in range(rt):
            u = rng.choice(grid, size=d); yc = float(np.asarray(model_fn(lo + u * sp), float).reshape(-1)[0])
            for j in rng.permutation(d):
                un = u.copy(); un[j] += delta; yn = float(np.asarray(model_fn(lo + un * sp), float).reshape(-1)[0])
                ee[j, r] = (yn - yc) / delta; u, yc = un, yn
        rows = [{"parameter": n, "morris_mu": float(np.mean(ee[j])), "morris_mu_star": float(np.mean(np.abs(ee[j]))), "morris_sigma": float(np.std(ee[j], ddof=1))} for j, n in enumerate(names)]
        return {"method": "morris_oat", "seed": int(seed), "n_trajectories": rt, "ranking": [r["parameter"] for r in sorted(rows, key=lambda r: (-r["morris_mu_star"], r["parameter"]))], "parameters": rows, "baseline_output": by, "tornado_table": torn}
    raise ValueError(f"Unsupported method: {method!r}")


global_sensitivity_analysis = sobol_sensitivity
