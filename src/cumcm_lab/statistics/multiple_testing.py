"""Auditable p-value adjustments that preserve the original test order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .types import _json_safe, as_numeric_vector


@dataclass
class MultipleTestingResult:
    """Raw and adjusted p-values for one explicitly named test family."""

    method: str
    alpha: float
    family_id: str
    raw_p_values: np.ndarray
    adjusted_p_values: np.ndarray
    rejected: np.ndarray

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "method": self.method,
                "alpha": self.alpha,
                "family_id": self.family_id,
                "raw_p_values": self.raw_p_values,
                "adjusted_p_values": self.adjusted_p_values,
                "rejected": self.rejected,
            }
        )


def adjust_pvalues(
    p_values: Sequence[float] | np.ndarray,
    *,
    method: str = "benjamini_hochberg",
    alpha: float = 0.05,
    family_id: str = "unspecified",
) -> MultipleTestingResult:
    """Adjust one declared family by Bonferroni, Holm, or BH."""
    checked = as_numeric_vector(p_values, minimum=1)
    if np.any((checked < 0) | (checked > 1)):
        raise ValueError("p-values must lie between zero and one.")
    if not 0 < float(alpha) < 1:
        raise ValueError("alpha must be between zero and one.")
    if not str(family_id).strip():
        raise ValueError("family_id must be non-empty.")
    normalized = {
        "bonferroni": "bonferroni",
        "holm": "holm",
        "benjamini_hochberg": "benjamini_hochberg",
        "bh": "benjamini_hochberg",
        "fdr_bh": "benjamini_hochberg",
        "none": "none",
    }.get(method)
    if normalized is None:
        raise ValueError("method must be bonferroni, holm, benjamini_hochberg, or none.")
    count = checked.size
    if normalized == "none":
        adjusted = checked.copy()
    elif normalized == "bonferroni":
        adjusted = np.minimum(checked * count, 1.0)
    else:
        order = np.argsort(checked, kind="stable")
        ordered = checked[order]
        if normalized == "holm":
            ordered_adjusted = np.maximum.accumulate(
                ordered * (count - np.arange(count))
            )
        else:
            raw = ordered * count / np.arange(1, count + 1)
            ordered_adjusted = np.minimum.accumulate(raw[::-1])[::-1]
        adjusted = np.empty(count, dtype=float)
        adjusted[order] = np.clip(ordered_adjusted, 0.0, 1.0)
    return MultipleTestingResult(
        normalized,
        float(alpha),
        family_id,
        checked.copy(),
        adjusted,
        adjusted <= alpha,
    )
