"""Global sensitivity analysis (Saltelli-Sobol S1/ST, Morris elementary effects, and OAT tornado)."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any


def _parse_bounds(
    bounds: Sequence[tuple[float, float]] | Mapping[str, tuple[float, float]],
    parameter_names: Sequence[str] | None,
) -> tuple[list[str], Any, Any]:
    import numpy as np

    if isinstance(bounds, Mapping):
        names = [str(k) for k in bounds.keys()]
        pairs = list(bounds.values())
    else:
        pairs = list(bounds)
        names = (
            [str(n) for n in parameter_names]
            if parameter_names is not None
            else [f"x_{i}" for i in range(len(pairs))]
        )
    if not pairs:
        raise ValueError("bounds must contain at least one parameter interval.")
    if len(names) != len(pairs):
        raise ValueError("parameter_names length must match bounds length.")

    lows: list[float] = []
    highs: list[float] = []
    for name, pair in zip(names, pairs, strict=True):
        lb, ub = float(pair[0]), float(pair[1])
        if not (math.isfinite(lb) and math.isfinite(ub)) or lb >= ub:
            raise ValueError(f"Parameter {name!r} requires finite bounds with lower < upper; got ({lb}, {ub}).")
        lows.append(lb)
        highs.append(ub)
    return names, np.asarray(lows, dtype=float), np.asarray(highs, dtype=float)


def _eval_batch(model_fn: Callable[[Any], Any], X: Any) -> Any:
    import numpy as np

    out = np.empty(X.shape[0], dtype=float)
    for idx in range(X.shape[0]):
        val = float(np.asarray(model_fn(X[idx]), dtype=float).reshape(-1)[0])
        if not math.isfinite(val):
            raise ValueError(f"model_fn returned non-finite value {val} at sample row {idx}.")
        out[idx] = val
    return out


def _spearman_correlations(X: Any, y: Any, names: Sequence[str]) -> dict[str, float]:
    import numpy as np
    from scipy.stats import spearmanr

    y_std = float(np.std(y))
    result: dict[str, float] = {}
    for j, name in enumerate(names):
        if y_std <= 1e-15 or float(np.std(X[:, j])) <= 1e-15:
            result[name] = 0.0
        else:
            rho = float(spearmanr(X[:, j], y).statistic)
            result[name] = rho if math.isfinite(rho) else 0.0
    return result


def _build_oat_tornado(
    model_fn: Callable[[Any], Any],
    names: Sequence[str],
    lows: Any,
    highs: Any,
    *,
    perturbation: float,
) -> tuple[float, list[dict[str, Any]]]:
    import numpy as np

    if not (0.0 < float(perturbation) <= 0.5):
        raise ValueError("oat_perturbation must lie in (0, 0.5].")
    base_x = 0.5 * (lows + highs)
    span = highs - lows
    base_y = float(np.asarray(model_fn(base_x), dtype=float).reshape(-1)[0])
    rows: list[dict[str, Any]] = []
    for j, name in enumerate(names):
        delta = float(perturbation) * float(span[j])
        x_low = base_x.copy()
        x_high = base_x.copy()
        x_low[j] = max(float(lows[j]), float(base_x[j]) - delta)
        x_high[j] = min(float(highs[j]), float(base_x[j]) + delta)
        y_low = float(np.asarray(model_fn(x_low), dtype=float).reshape(-1)[0])
        y_high = float(np.asarray(model_fn(x_high), dtype=float).reshape(-1)[0])
        swing = abs(y_high - y_low)
        signed = y_high - y_low
        denom_x = max(abs(x_high[j] - x_low[j]), 1e-15)
        scale_x = max(abs(float(base_x[j])), float(span[j]), 1e-12)
        scale_y = max(abs(base_y), swing, 1e-12)
        elasticity = (signed / denom_x) * (scale_x / scale_y)
        rows.append(
            {
                "parameter": name,
                "baseline_input": float(base_x[j]),
                "low_input": float(x_low[j]),
                "high_input": float(x_high[j]),
                "baseline_output": base_y,
                "low_output": y_low,
                "high_output": y_high,
                "swing": swing,
                "signed_effect": signed,
                "normalized_elasticity": float(elasticity),
            }
        )
    rows.sort(key=lambda item: (-float(item["swing"]), str(item["parameter"])))
    return base_y, rows


def _saltelli_unit_matrices(n_samples: int, dim: int, seed: int) -> tuple[Any, Any]:
    from scipy.stats import qmc

    if n_samples >= 8 and (n_samples & (n_samples - 1)) == 0:
        m = int(round(math.log2(n_samples)))
        sampler = qmc.Sobol(d=2 * dim, scramble=True, seed=int(seed))
        unit = sampler.random_base2(m=m)
    else:
        sampler = qmc.LatinHypercube(d=2 * dim, seed=int(seed))
        unit = sampler.random(n=n_samples)
    return unit[:, :dim], unit[:, dim:]


def _sobol_indices_from_arrays(f_a: Any, f_b: Any, f_ab: Any) -> tuple[Any, Any, float]:
    import numpy as np

    pooled = np.concatenate([f_a, f_b], axis=-1)
    var_y = np.var(pooled, axis=-1, ddof=1)
    # Saltelli (2010) first-order S1 and Jansen (1999) total-effect ST estimators.
    # f_ab has shape (d, N) or (d, B, N).
    v1 = np.mean(f_b * (f_ab - f_a), axis=-1)
    vt = 0.5 * np.mean((f_a - f_ab) ** 2, axis=-1)
    safe_var = np.where(var_y > 1e-30, var_y, 1.0)
    s1 = np.where(var_y > 1e-30, v1 / safe_var, 0.0)
    st = np.where(var_y > 1e-30, vt / safe_var, 0.0)
    scalar_var = float(var_y) if np.ndim(var_y) == 0 else float(np.mean(var_y))
    return s1, st, scalar_var


def _run_saltelli_sobol(
    model_fn: Callable[[Any], Any],
    names: Sequence[str],
    lows: Any,
    highs: Any,
    *,
    n_samples: int,
    seed: int,
    n_bootstrap: int,
    confidence_level: float,
    oat_perturbation: float,
) -> dict[str, Any]:
    import numpy as np

    if int(n_samples) < 16:
        raise ValueError("n_samples must be at least 16 for Saltelli-Sobol sensitivity analysis.")
    dim = len(names)
    span = highs - lows
    u_a, u_b = _saltelli_unit_matrices(int(n_samples), dim, int(seed))
    A = lows + u_a * span
    B = lows + u_b * span

    f_a = _eval_batch(model_fn, A)
    f_b = _eval_batch(model_fn, B)
    f_ab = np.empty((dim, int(n_samples)), dtype=float)
    for j in range(dim):
        ab_j = A.copy()
        ab_j[:, j] = B[:, j]
        f_ab[j] = _eval_batch(model_fn, ab_j)

    s1_raw, st_raw, var_y = _sobol_indices_from_arrays(f_a, f_b, f_ab)
    warnings: list[str] = []
    if var_y <= 1e-24:
        warnings.append("Model output variance is near zero across the parameter box; Sobol indices are 0.")

    alpha = 0.5 * (1.0 - float(confidence_level))
    rng = np.random.default_rng(int(seed) + 1)
    boot_idx = rng.integers(0, int(n_samples), size=(max(1, int(n_bootstrap)), int(n_samples)))
    f_a_b = f_a[boot_idx]
    f_b_b = f_b[boot_idx]
    f_ab_b = f_ab[:, boot_idx]
    s1_boot, st_boot, _ = _sobol_indices_from_arrays(f_a_b, f_b_b, f_ab_b)

    pooled_x = np.vstack([A, B])
    pooled_y = np.concatenate([f_a, f_b])
    spearman = _spearman_correlations(pooled_x, pooled_y, names)
    base_y, tornado = _build_oat_tornado(
        model_fn, names, lows, highs, perturbation=oat_perturbation
    )

    s1_map: dict[str, float] = {}
    st_map: dict[str, float] = {}
    s1_ci: dict[str, tuple[float, float]] = {}
    st_ci: dict[str, tuple[float, float]] = {}
    interaction_map: dict[str, float] = {}
    param_rows: list[dict[str, Any]] = []

    for j, name in enumerate(names):
        s1_val = float(s1_raw[j])
        st_val = float(max(0.0, st_raw[j]))
        s1_q = (
            float(np.quantile(s1_boot[j], alpha)),
            float(np.quantile(s1_boot[j], 1.0 - alpha)),
        )
        st_q = (
            float(max(0.0, np.quantile(st_boot[j], alpha))),
            float(max(0.0, np.quantile(st_boot[j], 1.0 - alpha))),
        )
        s1_map[name] = s1_val
        st_map[name] = st_val
        s1_ci[name] = s1_q
        st_ci[name] = st_q
        interaction_map[name] = float(st_val - s1_val)
        param_rows.append(
            {
                "parameter": name,
                "S1": s1_val,
                "ST": st_val,
                "interaction": float(st_val - s1_val),
                "S1_ci": s1_q,
                "ST_ci": st_q,
                "spearman_rho": spearman[name],
            }
        )

    ranking = [
        item["parameter"]
        for item in sorted(param_rows, key=lambda r: (-float(r["ST"]), str(r["parameter"])))
    ]
    n_evals = int(n_samples) * (dim + 2) + 1 + 2 * dim
    return {
        "method": "saltelli_sobol",
        "seed": int(seed),
        "n_samples": int(n_samples),
        "n_evaluations": n_evals,
        "confidence_level": float(confidence_level),
        "parameter_names": list(names),
        "S1": s1_map,
        "ST": st_map,
        "S1_ci": s1_ci,
        "ST_ci": st_ci,
        "interaction_index": interaction_map,
        "spearman_rho": spearman,
        "ranking": ranking,
        "parameters": param_rows,
        "baseline_output": base_y,
        "tornado_table": tornado,
        "output_summary": {
            "mean": float(np.mean(pooled_y)),
            "variance": var_y,
            "std": float(math.sqrt(max(0.0, var_y))),
            "min": float(np.min(pooled_y)),
            "max": float(np.max(pooled_y)),
        },
        "warnings": warnings,
    }


def _run_morris_oat(
    model_fn: Callable[[Any], Any],
    names: Sequence[str],
    lows: Any,
    highs: Any,
    *,
    n_samples: int,
    seed: int,
    n_bootstrap: int,
    confidence_level: float,
    oat_perturbation: float,
    n_trajectories: int | None,
    levels: int,
) -> dict[str, Any]:
    import numpy as np

    if int(levels) < 4 or int(levels) % 2 != 0:
        raise ValueError("morris_levels must be an even integer >= 4.")
    dim = len(names)
    span = highs - lows
    r_traj = int(n_trajectories) if n_trajectories is not None else max(8, int(n_samples) // (dim + 1))
    delta = float(levels) / (2.0 * float(levels - 1))
    grid_choices = np.linspace(0.0, 1.0 - delta, int(levels) // 2)

    rng = np.random.default_rng(int(seed))
    ee = np.empty((dim, r_traj), dtype=float)
    all_x: list[Any] = []
    all_y: list[float] = []

    for r in range(r_traj):
        u_cur = rng.choice(grid_choices, size=dim)
        order = rng.permutation(dim)
        x_cur = lows + u_cur * span
        y_cur = float(np.asarray(model_fn(x_cur), dtype=float).reshape(-1)[0])
        all_x.append(x_cur.copy())
        all_y.append(y_cur)
        for j in order:
            u_next = u_cur.copy()
            u_next[j] = u_cur[j] + delta
            x_next = lows + u_next * span
            y_next = float(np.asarray(model_fn(x_next), dtype=float).reshape(-1)[0])
            ee[j, r] = (y_next - y_cur) / delta
            u_cur, y_cur = u_next, y_next
            all_x.append(x_next)
            all_y.append(y_next)

    X_mat = np.asarray(all_x, dtype=float)
    y_vec = np.asarray(all_y, dtype=float)
    mu = np.mean(ee, axis=1)
    mu_star = np.mean(np.abs(ee), axis=1)
    sigma = np.std(ee, axis=1, ddof=1) if r_traj > 1 else np.zeros(dim, dtype=float)
    total_mu_star = float(np.sum(mu_star))
    s1_proxy = np.abs(mu) / total_mu_star if total_mu_star > 1e-30 else np.zeros(dim, dtype=float)
    st_proxy = mu_star / total_mu_star if total_mu_star > 1e-30 else np.zeros(dim, dtype=float)

    alpha = 0.5 * (1.0 - float(confidence_level))
    boot_rng = np.random.default_rng(int(seed) + 1)
    b_idx = boot_rng.integers(0, r_traj, size=(max(1, int(n_bootstrap)), r_traj))
    ee_boot = ee[:, b_idx]
    mu_star_boot = np.mean(np.abs(ee_boot), axis=-1)
    mu_boot = np.mean(ee_boot, axis=-1)
    denom_boot = np.maximum(np.sum(mu_star_boot, axis=0, keepdims=True), 1e-30)
    s1_boot = np.abs(mu_boot) / denom_boot
    st_boot = mu_star_boot / denom_boot

    spearman = _spearman_correlations(X_mat, y_vec, names)
    base_y, tornado = _build_oat_tornado(
        model_fn, names, lows, highs, perturbation=oat_perturbation
    )

    s1_map: dict[str, float] = {}
    st_map: dict[str, float] = {}
    s1_ci: dict[str, tuple[float, float]] = {}
    st_ci: dict[str, tuple[float, float]] = {}
    morris_mu: dict[str, float] = {}
    morris_mu_star: dict[str, float] = {}
    morris_sigma: dict[str, float] = {}
    param_rows: list[dict[str, Any]] = []

    for j, name in enumerate(names):
        s1_map[name] = float(s1_proxy[j])
        st_map[name] = float(st_proxy[j])
        s1_ci[name] = (
            float(np.quantile(s1_boot[j], alpha)),
            float(np.quantile(s1_boot[j], 1.0 - alpha)),
        )
        st_ci[name] = (
            float(np.quantile(st_boot[j], alpha)),
            float(np.quantile(st_boot[j], 1.0 - alpha)),
        )
        morris_mu[name] = float(mu[j])
        morris_mu_star[name] = float(mu_star[j])
        morris_sigma[name] = float(sigma[j])
        param_rows.append(
            {
                "parameter": name,
                "morris_mu": float(mu[j]),
                "morris_mu_star": float(mu_star[j]),
                "morris_sigma": float(sigma[j]),
                "S1": float(s1_proxy[j]),
                "ST": float(st_proxy[j]),
                "S1_ci": s1_ci[name],
                "ST_ci": st_ci[name],
                "spearman_rho": spearman[name],
            }
        )

    ranking = [
        item["parameter"]
        for item in sorted(param_rows, key=lambda r: (-float(r["morris_mu_star"]), str(r["parameter"])))
    ]
    return {
        "method": "morris_oat",
        "seed": int(seed),
        "n_samples": r_traj,
        "n_trajectories": r_traj,
        "n_evaluations": int(X_mat.shape[0]) + 1 + 2 * dim,
        "confidence_level": float(confidence_level),
        "parameter_names": list(names),
        "S1": s1_map,
        "ST": st_map,
        "S1_ci": s1_ci,
        "ST_ci": st_ci,
        "morris_mu": morris_mu,
        "morris_mu_star": morris_mu_star,
        "morris_sigma": morris_sigma,
        "spearman_rho": spearman,
        "ranking": ranking,
        "parameters": param_rows,
        "baseline_output": base_y,
        "tornado_table": tornado,
        "output_summary": {
            "mean": float(np.mean(y_vec)),
            "variance": float(np.var(y_vec, ddof=1)) if y_vec.size > 1 else 0.0,
            "std": float(np.std(y_vec, ddof=1)) if y_vec.size > 1 else 0.0,
            "min": float(np.min(y_vec)),
            "max": float(np.max(y_vec)),
        },
        "warnings": [
            "In morris_oat mode, S1 and ST report normalized |mu| and mu* screening shares, "
            "not variance-decomposed Sobol indices."
        ],
    }


def global_sensitivity_analysis(
    model_fn: Callable[[Any], float],
    bounds: Sequence[tuple[float, float]] | Mapping[str, tuple[float, float]],
    *,
    parameter_names: Sequence[str] | None = None,
    n_samples: int = 256,
    seed: int = 20261123,
    method: str = "saltelli_sobol",
    n_bootstrap: int = 200,
    confidence_level: float = 0.95,
    oat_perturbation: float = 0.10,
    n_morris_trajectories: int | None = None,
    morris_levels: int = 4,
) -> dict[str, Any]:
    """Run global sensitivity analysis (Saltelli-Sobol S1/ST or Morris OAT) plus tornado table."""
    if not (0.0 < float(confidence_level) < 1.0):
        raise ValueError("confidence_level must lie strictly between 0 and 1.")
    names, lows, highs = _parse_bounds(bounds, parameter_names)
    norm_method = str(method).strip().lower()
    if norm_method in {"saltelli_sobol", "sobol"}:
        return _run_saltelli_sobol(
            model_fn,
            names,
            lows,
            highs,
            n_samples=int(n_samples),
            seed=int(seed),
            n_bootstrap=int(n_bootstrap),
            confidence_level=float(confidence_level),
            oat_perturbation=float(oat_perturbation),
        )
    if norm_method in {"morris_oat", "morris", "oat"}:
        return _run_morris_oat(
            model_fn,
            names,
            lows,
            highs,
            n_samples=int(n_samples),
            seed=int(seed),
            n_bootstrap=int(n_bootstrap),
            confidence_level=float(confidence_level),
            oat_perturbation=float(oat_perturbation),
            n_trajectories=n_morris_trajectories,
            levels=int(morris_levels),
        )
    raise ValueError(f"Unsupported sensitivity method {method!r}; expected 'saltelli_sobol' or 'morris_oat'.")


__all__ = ["global_sensitivity_analysis"]
