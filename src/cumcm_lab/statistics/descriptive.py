"""Type-aware descriptive statistics without filesystem side effects."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from scipy import stats

from .intervals import mean_confidence_interval
from .types import CategorySummary, ContinuousSummary, _json_safe, as_numeric_vector


@dataclass
class CategoricalSummary:
    """Frequency table plus explicit missingness accounting."""

    n: int
    missing: int
    categories: list[CategorySummary]

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "n": self.n,
                "missing": self.missing,
                "categories": [item.to_dict() for item in self.categories],
            }
        )


@dataclass
class GroupSummary:
    """Continuous summary for one explicit group."""

    group: Any
    summary: ContinuousSummary

    def to_dict(self) -> dict[str, Any]:
        return {"group": _json_safe(self.group), **self.summary.to_dict()}


def describe_continuous(
    values: Sequence[float] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> ContinuousSummary:
    """Describe finite observations after explicitly counting missing values."""
    array = as_numeric_vector(values, minimum=1, allow_nan=True)
    finite = array[~np.isnan(array)]
    if finite.size == 0:
        raise ValueError("Continuous summary requires at least one non-missing value.")
    q1, median, q3 = np.quantile(finite, [0.25, 0.5, 0.75])
    standard_deviation = float(np.std(finite, ddof=1)) if finite.size > 1 else 0.0
    skewness = (
        float(stats.skew(finite, bias=False))
        if finite.size >= 3 and standard_deviation > 0
        else None
    )
    kurtosis = (
        float(stats.kurtosis(finite, fisher=True, bias=False))
        if finite.size >= 4 and standard_deviation > 0
        else None
    )
    interval = (
        mean_confidence_interval(finite, confidence=confidence)
        if finite.size >= 2
        else None
    )
    minimum = float(np.min(finite))
    maximum = float(np.max(finite))
    return ContinuousSummary(
        n=int(finite.size),
        missing=int(array.size - finite.size),
        mean=float(np.mean(finite)),
        standard_deviation=standard_deviation,
        median=float(median),
        q1=float(q1),
        q3=float(q3),
        iqr=float(q3 - q1),
        minimum=minimum,
        maximum=maximum,
        value_range=maximum - minimum,
        skewness=skewness,
        excess_kurtosis=kurtosis,
        mean_confidence_interval=interval,
    )


def describe_categorical(values: Sequence[Any] | np.ndarray) -> CategoricalSummary:
    """Count category frequencies and proportions among non-missing values."""
    array = np.asarray(values, dtype=object)
    if array.ndim != 1 or array.size == 0:
        raise ValueError("Categorical values must be a non-empty one-dimensional array.")
    observed: list[Any] = []
    missing = 0
    for value in array:
        if value is None or (
            isinstance(value, (float, np.floating)) and np.isnan(value)
        ):
            missing += 1
        else:
            observed.append(value)
    if not observed:
        raise ValueError("Categorical summary requires at least one non-missing value.")
    counts = Counter(observed)
    denominator = len(observed)
    categories = [
        CategorySummary(category, count, count / denominator)
        for category, count in sorted(counts.items(), key=lambda item: str(item[0]))
    ]
    return CategoricalSummary(denominator, missing, categories)


def describe_by_group(
    values: Sequence[float] | np.ndarray,
    groups: Sequence[Any] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> list[GroupSummary]:
    """Return continuous summaries for every observed non-missing group."""
    numeric = as_numeric_vector(values, minimum=1, allow_nan=True)
    labels = np.asarray(groups, dtype=object)
    if labels.ndim != 1 or labels.size != numeric.size:
        raise ValueError("groups must be one-dimensional and aligned with values.")
    unique = sorted(
        {
            item
            for item in labels
            if item is not None
            and not (
                isinstance(item, (float, np.floating)) and np.isnan(item)
            )
        },
        key=str,
    )
    if not unique:
        raise ValueError("At least one non-missing group is required.")
    output: list[GroupSummary] = []
    for group in unique:
        subset = numeric[np.asarray([item == group for item in labels], dtype=bool)]
        output.append(
            GroupSummary(
                group,
                describe_continuous(subset, confidence=confidence),
            )
        )
    return output
