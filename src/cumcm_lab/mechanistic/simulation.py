"""Antithetic-variate Monte Carlo simulation and exact discrete-optimum verification."""

from __future__ import annotations

import math
import operator
from collections.abc import Callable, Iterable
from decimal import Decimal
from fractions import Fraction
from statistics import NormalDist
from typing import Any

import numpy as np
from scipy.stats import t as student_t

ExactNumber = int | Fraction | Decimal


def _wilson(k: int, n: int, conf: float) -> list[float]:
    if n <= 0: return [0.0, 1.0]
    z = float(NormalDist().inv_cdf(0.5 + 0.5 * conf))
    p, z2n = k / n, (z * z) / n
    den, ctr = 1.0 + z2n, (p + 0.5 * z2n) / (1.0 + z2n)
    hw = (z * math.sqrt((p * (1.0 - p) + 0.25 * z2n) / n)) / den
    return [max(0.0, ctr - hw), min(1.0, ctr + hw)]


def run_monte_carlo(
    simulator_fn: Callable[[np.ndarray], Any], *, n_replications: int = 2000, dim: int = 1,
    seed: int = 20261123, antithetic: bool = False, confidence_level: float = 0.95,
    relative_half_width_target: float = 0.05, absolute_half_width_target: float | None = None,
    event_fn: Callable[[float], bool] | None = None, event_threshold: float | None = None,
    event_direction: str = "greater_equal",
) -> dict[str, Any]:
    """Run seeded crude or antithetic Monte Carlo with Student-t CI, variance reduction, and Wilson event CI."""
    if n_replications < 10 or dim < 1 or not (0.0 < confidence_level < 1.0):
        raise ValueError("Require n_replications >= 10, dim >= 1, and 0 < confidence_level < 1.")
    rng, eps = np.random.default_rng(int(seed)), 1e-12
    if antithetic:
        npairs = max(5, int(n_replications) // 2)
        up = np.clip(rng.random((npairs, int(dim))), eps, 1.0 - eps)
        yp = np.asarray([float(simulator_fn(up[i])) for i in range(npairs)], float)
        yn = np.asarray([float(simulator_fn(1.0 - up[i])) for i in range(npairs)], float)
        samples, pm = np.concatenate([yp, yn]), 0.5 * (yp + yn)
        mu, se, dof, sd, ne = float(np.mean(pm)), float(np.std(pm, ddof=1)) / math.sqrt(npairs), npairs - 1, float(np.std(samples, ddof=1)), 2 * npairs
        vr = ((sd ** 2) / ne) / (se ** 2) if se > 1e-15 else None
        pc = float(np.corrcoef(yp, yn)[0, 1]) if (np.std(yp) > 1e-15 and np.std(yn) > 1e-15) else 0.0
    else:
        ne = int(n_replications)
        ua = np.clip(rng.random((ne, int(dim))), eps, 1.0 - eps)
        samples = np.asarray([float(simulator_fn(ua[i])) for i in range(ne)], float)
        mu, sd = float(np.mean(samples)), float(np.std(samples, ddof=1))
        se, dof, vr, pc = sd / math.sqrt(ne), ne - 1, 1.0, None
    if not bool(np.all(np.isfinite(samples))): raise ValueError("simulator_fn returned non-finite values.")
    hw = float(student_t.ppf(0.5 + 0.5 * confidence_level, df=dof)) * se
    rhw = hw / max(abs(mu), 1e-12)
    conv = (hw <= float(absolute_half_width_target)) if absolute_half_width_target is not None else (abs(mu) > 1e-12 and rhw <= relative_half_width_target)
    ep, eci = None, None
    if event_fn is not None or event_threshold is not None:
        if event_fn is not None:
            ind = np.asarray([bool(event_fn(float(v))) for v in samples], bool)
        else:
            thr, d = float(event_threshold), event_direction.strip().lower()  # type: ignore[arg-type]
            ind = (samples < thr) if d in {"less", "lt", "<"} else ((samples <= thr) if d in {"less_equal", "le", "<="} else ((samples > thr) if d in {"greater", "gt", ">"} else (samples >= thr)))
        cnt = int(np.count_nonzero(ind)); ep = cnt / ne
        if antithetic:
            nh = ne // 2; ip, ineg = ind[:nh].astype(float), ind[nh:].astype(float)
            rho = float(np.corrcoef(ip, ineg)[0, 1]) if (np.std(ip) > 1e-15 and np.std(ineg) > 1e-15) else 0.0
            en = ne if rho <= 0.0 else max(nh, int(math.floor(ne / (1.0 + rho))))
            eci = _wilson(int(round(ep * en)), en, confidence_level)
        else:
            eci = _wilson(cnt, ne, confidence_level)
    return {"seed": int(seed), "n_replications": ne, "antithetic": bool(antithetic), "mean": mu, "std": sd, "se": se, "half_width": hw, "relative_half_width": rhw, "confidence_interval": [mu - hw, mu + hw], "converged": bool(conv), "pair_correlation": pc, "variance_reduction_ratio": vr, "event_probability": ep, "event_wilson_ci": eci}


run_monte_carlo_experiment = run_monte_carlo


def _efrac(v: Any) -> Fraction:
    if isinstance(v, (bool, float)): raise TypeError(f"exact_score_fn must return int/Fraction/Decimal, got {type(v).__name__}.")
    return v if isinstance(v, Fraction) else (Fraction(v) if isinstance(v, Decimal) else Fraction(operator.index(v)))


def select_discrete_optimum(candidates: Iterable[Any], score_fn: Callable[[Any], float], *, sense: str = "maximize", tie_break: str = "smallest", rel_tol: float = 1e-12, exact_score_fn: Callable[[Any], ExactNumber] | None = None) -> dict[str, Any]:
    """Float-safe discrete optimum selection with optional exact Fraction/Decimal tie adjudication."""
    items = list(candidates)
    if not items: raise ValueError("candidates must be non-empty.")
    sn, tn = sense.strip().lower(), tie_break.strip().lower()
    rows = [{"c": c, "s": float(score_fn(c)), "e": None if exact_score_fn is None else _efrac(exact_score_fn(c))} for c in items]
    anc = max(r["s"] for r in rows) if sn == "maximize" else min(r["s"] for r in rows)
    cl = [r for r in rows if abs(r["s"] - anc) <= rel_tol * max(1.0, abs(anc), abs(r["s"]))]
    if exact_score_fn is not None:
        be = max(r["e"] for r in rows) if sn == "maximize" else min(r["e"] for r in rows)
        wins = [r for r in rows if r["e"] == be]
    else:
        wins = cl
    ch = wins[0] if tn == "first" else (min(wins, key=lambda r: r["c"]) if tn == "smallest" else max(wins, key=lambda r: r["c"]))
    return {"best_candidate": ch["c"], "best_score": ch["s"], "exact_best_score": None if ch["e"] is None else str(ch["e"]), "near_tie_detected": len(cl) > 1 or len(wins) > 1, "tied_winners": [r["c"] for r in wins], "near_tie_candidates": [r["c"] for r in cl]}


def verify_discrete_optimum_neighborhood(best_candidate: Any, score_fn: Callable[[Any], float], *, step: Any = 1, radius: int = 2, sense: str = "maximize", tie_break: str = "smallest", exact_score_fn: Callable[[Any], ExactNumber] | None = None) -> dict[str, Any]:
    """Independently verify a proposed discrete optimum against its +/- radius*step neighborhood."""
    res = select_discrete_optimum([best_candidate + k * step for k in range(-radius, radius + 1)], score_fn, sense=sense, tie_break=tie_break, exact_score_fn=exact_score_fn)
    return {"verified": bool(best_candidate == res["best_candidate"]), "recommended_candidate": res["best_candidate"], "tied_winners": res["tied_winners"], "near_tie_detected": res["near_tie_detected"]}
