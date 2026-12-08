"""Translate native solver certificates without inventing missing evidence."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .types import ObjectiveSense


@dataclass(frozen=True, slots=True)
class MilpBoundEvidence:
    """A solver-native dual bound and relative gap in reported semantics."""

    best_bound: float | None
    relative_gap: float | None
    bound_source: str
    raw_dual_bound: float | None


def _finite_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def extract_scipy_milp_evidence(
    raw_result: Any,
    *,
    objective_sense: ObjectiveSense,
    internal_constant: float,
    single_objective: bool,
    normalized: bool,
    objective_weight: float = 1.0,
) -> MilpBoundEvidence:
    """Restore SciPy/HiGHS evidence to the original objective convention.

    ``scipy.optimize.milp`` minimizes and reports ``mip_dual_bound`` in that
    transformed minimization space. A single, unnormalised objective has an
    unambiguous inverse transform. Other cases retain the native gap but expose
    no apparently precise reported-unit bound.
    """

    raw_bound = _finite_number(getattr(raw_result, "mip_dual_bound", None))
    raw_gap = _finite_number(getattr(raw_result, "mip_gap", None))
    relative_gap = raw_gap if raw_gap is not None and raw_gap >= 0.0 else None
    if (
        raw_bound is None
        or not single_objective
        or normalized
        or isinstance(objective_weight, bool)
        or not math.isfinite(float(objective_weight))
        or float(objective_weight) <= 0.0
    ):
        return MilpBoundEvidence(None, relative_gap, "UNKNOWN", raw_bound)

    internal_bound = (raw_bound + float(internal_constant)) / float(objective_weight)
    reported_bound = (
        -internal_bound
        if objective_sense is ObjectiveSense.MAXIMIZE
        else internal_bound
    )
    return MilpBoundEvidence(
        reported_bound,
        relative_gap,
        "scipy.mip_dual_bound",
        raw_bound,
    )
