"""Float-safe discrete optimum selection and exact neighborhood verification.

Addresses floating-point summation-order drift in finite enumeration and dynamic
programming (such as binomial expected-profit tables where adjacent integer
decisions tie in exact rational arithmetic but differ by ~1e-12 in IEEE-754).
"""

from __future__ import annotations

import math
import operator
from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal
from fractions import Fraction
from typing import Any

ExactNumber = int | Fraction | Decimal
_VALID_SENSES = {"maximize", "minimize"}
_VALID_TIE_BREAKS = {"smallest", "largest", "first"}


def _normalize_sense(sense: str) -> str:
    norm = sense.strip().lower()
    if norm not in _VALID_SENSES:
        raise ValueError(f"sense must be 'maximize' or 'minimize'; got {sense!r}.")
    return norm


def _normalize_tie_break(tie_break: str) -> str:
    norm = tie_break.strip().lower()
    if norm not in _VALID_TIE_BREAKS:
        raise ValueError(f"tie_break must be 'smallest', 'largest', or 'first'; got {tie_break!r}.")
    return norm


def _validate_tolerances(rel_tol: float, abs_tol: float) -> tuple[float, float]:
    rtol, atol = float(rel_tol), float(abs_tol)
    if not math.isfinite(rtol) or rtol < 0.0:
        raise ValueError(f"rel_tol must be finite and non-negative; got {rel_tol!r}.")
    if not math.isfinite(atol) or atol < 0.0:
        raise ValueError(f"abs_tol must be finite and non-negative; got {abs_tol!r}.")
    return rtol, atol


def _normalize_candidate(candidate: Any) -> Any:
    if isinstance(candidate, (int, float, str, bytes, bool, tuple, list, dict, Fraction, Decimal)):
        return candidate
    item_fn = getattr(candidate, "item", None)
    if callable(item_fn):
        try:
            return item_fn()
        except (TypeError, ValueError):
            return candidate
    return candidate


def _pair_tolerance(s1: float, s2: float, *, rel_tol: float, abs_tol: float) -> float:
    return max(abs_tol, rel_tol * max(1.0, abs(s1), abs(s2)))


def _as_exact_fraction(value: Any) -> Fraction:
    if isinstance(value, (bool, float)):
        raise TypeError(f"exact_score_fn must return exact int, Fraction, or Decimal; got {type(value).__name__}.")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"exact_score_fn returned non-finite Decimal {value!r}.")
        return Fraction(value)
    try:
        return Fraction(operator.index(value))
    except TypeError as exc:
        raise TypeError(
            f"exact_score_fn must return exact int, Fraction, or Decimal; got {type(value).__name__}."
        ) from exc


def _apply_tie_break(entries: Sequence[dict[str, Any]], tie_break: str) -> dict[str, Any]:
    if tie_break == "first":
        return entries[0]
    if tie_break == "smallest":
        return min(entries, key=lambda item: item["candidate"])
    return max(entries, key=lambda item: item["candidate"])


def select_discrete_optimum(
    candidates: Iterable[Any],
    score_fn: Callable[[Any], float],
    *,
    sense: str = "maximize",
    tie_break: str = "smallest",
    rel_tol: float = 1e-12,
    abs_tol: float = 1e-15,
    exact_score_fn: Callable[[Any], ExactNumber] | None = None,
    exact_all_threshold: int = 1000,
) -> dict[str, Any]:
    """Select an optimum over finite discrete candidates with near-tie and exact-score protection."""
    sense_norm = _normalize_sense(sense)
    tie_norm = _normalize_tie_break(tie_break)
    rtol, atol = _validate_tolerances(rel_tol, abs_tol)
    exact_limit = int(exact_all_threshold)
    if exact_limit < 0:
        raise ValueError(f"exact_all_threshold must be non-negative; got {exact_all_threshold!r}.")

    raw_candidates = [_normalize_candidate(c) for c in candidates]
    if not raw_candidates:
        raise ValueError("candidates must be non-empty.")

    entries: list[dict[str, Any]] = []
    for idx, cand in enumerate(raw_candidates):
        score = float(score_fn(cand))
        if not math.isfinite(score):
            raise ValueError(f"score_fn returned non-finite score {score!r} for candidate {cand!r}.")
        entries.append({"index": idx, "candidate": cand, "score": score, "exact_raw": None, "exact_fraction": None})

    anchor_score = max(e["score"] for e in entries) if sense_norm == "maximize" else min(e["score"] for e in entries)
    float_cluster = [
        e for e in entries
        if abs(e["score"] - anchor_score) <= _pair_tolerance(e["score"], anchor_score, rel_tol=rtol, abs_tol=atol)
    ]

    warnings: list[str] = []
    exact_scope = "none"
    if exact_score_fn is not None:
        if len(entries) <= exact_limit:
            exact_scope = "all"
            exact_pool = entries
        else:
            exact_scope = "near_tie_cluster_only"
            exact_pool = float_cluster
            warnings.append(
                f"exact_score_fn evaluated only on float near-tie cluster ({len(float_cluster)}/{len(entries)} "
                f"candidates > exact_all_threshold={exact_limit}); non-cluster candidates were filtered in float."
            )
        for e in exact_pool:
            raw_exact = exact_score_fn(e["candidate"])
            e["exact_raw"] = str(raw_exact)
            e["exact_fraction"] = _as_exact_fraction(raw_exact)
        best_exact = (
            max(e["exact_fraction"] for e in exact_pool)
            if sense_norm == "maximize"
            else min(e["exact_fraction"] for e in exact_pool)
        )
        winners = [e for e in exact_pool if e["exact_fraction"] == best_exact]
    else:
        winners = float_cluster

    near_tie_detected = len(float_cluster) > 1 or len(winners) > 1
    chosen = _apply_tie_break(winners, tie_norm)
    cluster_indices = {e["index"] for e in float_cluster}
    table = [
        {
            "index": e["index"],
            "candidate": e["candidate"],
            "score": e["score"],
            "gap_to_anchor": float(anchor_score - e["score"]) if sense_norm == "maximize" else float(e["score"] - anchor_score),
            "in_near_tie_cluster": e["index"] in cluster_indices,
            "exact_score": e["exact_raw"],
            "selected": e["index"] == chosen["index"],
        }
        for e in entries
    ]

    return {
        "best_candidate": chosen["candidate"],
        "best_score": float(chosen["score"]),
        "exact_best_score": chosen["exact_raw"],
        "exact_evaluation_scope": exact_scope,
        "near_tie_detected": near_tie_detected,
        "near_tie_candidates": [e["candidate"] for e in float_cluster],
        "tie_break_rule": tie_norm,
        "sense": sense_norm,
        "evaluated_count": len(entries),
        "warnings": warnings,
        "table": table,
    }


def _build_neighborhood(
    proposed: Any, candidates: Iterable[Any] | None, *, step: Any, radius: int
) -> tuple[list[Any], bool]:
    grid = [_normalize_candidate(proposed + offset * step) for offset in range(-radius, radius + 1)]
    if candidates is None:
        return list(dict.fromkeys(grid)), True
    domain = [_normalize_candidate(c) for c in candidates]
    if not domain:
        raise ValueError("candidates must be non-empty when provided.")
    if proposed not in domain:
        return domain, False
    grid_set = set(grid)
    return list(dict.fromkeys(item for item in domain if item in grid_set)), True


def verify_discrete_optimum_neighborhood(
    best_candidate: Any,
    score_fn: Callable[[Any], float],
    *,
    candidates: Iterable[Any] | None = None,
    step: Any = 1,
    radius: int = 2,
    sense: str = "maximize",
    tie_break: str = "smallest",
    rel_tol: float = 1e-12,
    abs_tol: float = 1e-15,
    exact_score_fn: Callable[[Any], ExactNumber] | None = None,
) -> dict[str, Any]:
    """Audit a proposed discrete optimum against its local step-neighborhood."""
    sense_norm = _normalize_sense(sense)
    tie_norm = _normalize_tie_break(tie_break)
    rtol, atol = _validate_tolerances(rel_tol, abs_tol)
    rad = int(radius)
    if rad < 1:
        raise ValueError(f"radius must be >= 1; got {radius!r}.")
    if step <= 0:
        raise ValueError(f"step must be positive; got {step!r}.")

    proposed = _normalize_candidate(best_candidate)
    local_candidates, in_domain = _build_neighborhood(proposed, candidates, step=step, radius=rad)

    entries: list[dict[str, Any]] = []
    for idx, cand in enumerate(local_candidates):
        score = float(score_fn(cand))
        if not math.isfinite(score):
            raise ValueError(f"score_fn returned non-finite score {score!r} for candidate {cand!r}.")
        raw_exact = exact_score_fn(cand) if exact_score_fn is not None else None
        exact_frac = _as_exact_fraction(raw_exact) if raw_exact is not None else None
        entries.append(
            {"index": idx, "candidate": cand, "score": score, "exact_raw": None if raw_exact is None else str(raw_exact), "exact_fraction": exact_frac}
        )

    anchor_score = max(e["score"] for e in entries) if sense_norm == "maximize" else min(e["score"] for e in entries)
    float_cluster = [
        e for e in entries if abs(e["score"] - anchor_score) <= _pair_tolerance(e["score"], anchor_score, rel_tol=rtol, abs_tol=atol)
    ]
    if exact_score_fn is not None:
        best_exact = max(e["exact_fraction"] for e in entries) if sense_norm == "maximize" else min(e["exact_fraction"] for e in entries)
        winners = [e for e in entries if e["exact_fraction"] == best_exact]
    else:
        winners = float_cluster

    recommended = _apply_tie_break(winners, tie_norm)
    recommended_cand = recommended["candidate"]
    proposed_entry = next((e for e in entries if e["candidate"] == proposed), None)
    prop_score = proposed_entry["score"] if proposed_entry is not None else float(score_fn(proposed))
    prop_exact = (
        proposed_entry["exact_fraction"]
        if proposed_entry is not None
        else (_as_exact_fraction(exact_score_fn(proposed)) if exact_score_fn is not None else None)
    )

    cluster_indices = {e["index"] for e in float_cluster}
    neighbors: list[dict[str, Any]] = []
    for e in entries:
        diff = (
            float(e["exact_fraction"] - prop_exact)
            if (exact_score_fn is not None and prop_exact is not None)
            else float(e["score"] - prop_score)
        )
        neighbors.append(
            {
                "candidate": e["candidate"],
                "score": e["score"],
                "exact_score": e["exact_raw"],
                "advantage_over_proposed": diff if sense_norm == "maximize" else -diff,
                "in_near_tie_cluster": e["index"] in cluster_indices,
                "is_proposed": e["candidate"] == proposed,
                "is_recommended": e["candidate"] == recommended_cand,
            }
        )

    max_neighbor_advantage = float(
        max([0.0, *(n["advantage_over_proposed"] for n in neighbors if not n["is_proposed"])])
    )
    near_tie_warning: str | None = None
    if len(winners) > 1:
        near_tie_warning = (
            f"Tied neighborhood optima {[e['candidate'] for e in winners]}; "
            f"tie_break='{tie_norm}' selects {recommended_cand!r}."
        )
    elif len(float_cluster) > 1:
        near_tie_warning = (
            f"Float near-tie among {[e['candidate'] for e in float_cluster]} resolved strictly "
            f"to {recommended_cand!r} via exact arithmetic."
        )

    verified = bool(in_domain and proposed == recommended_cand)
    discrepancy_reason: str | None = None
    if not in_domain:
        discrepancy_reason = f"Proposed candidate {proposed!r} is outside the provided candidates domain."
    elif not verified:
        if any(e["candidate"] == proposed for e in winners):
            discrepancy_reason = (
                f"Tie-break violation: proposed {proposed!r} ties optimal score with "
                f"{[e['candidate'] for e in winners]}, but tie_break='{tie_norm}' requires {recommended_cand!r}."
            )
        else:
            discrepancy_reason = (
                f"Strict sub-optimality: neighbor {recommended_cand!r} improves over proposed "
                f"{proposed!r} by {max_neighbor_advantage:.3e}."
            )

    return {
        "verified": verified,
        "recommended_candidate": recommended_cand,
        "discrepancy_reason": discrepancy_reason,
        "max_neighbor_advantage": max_neighbor_advantage,
        "near_tie_warning": near_tie_warning,
        "neighbors": neighbors,
    }


__all__ = ["select_discrete_optimum", "verify_discrete_optimum_neighborhood"]
