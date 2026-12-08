"""Shared records and controlled vocabularies for evaluation models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

import numpy as np


class IndicatorDirection(str, Enum):
    """Supported indicator preference directions."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    MIDPOINT = "midpoint"
    INTERVAL = "interval"
    QUALITATIVE = "qualitative"


class NormalizationMethod(str, Enum):
    """Supported dimensionless transformations."""

    MINMAX = "minmax"
    RANGE = "range"
    VECTOR = "vector"
    ZSCORE = "zscore"
    ROBUST = "robust"


class WeightMethod(str, Enum):
    """Supported weighting sources."""

    EQUAL = "equal"
    ENTROPY = "entropy"
    CRITIC = "critic"
    AHP = "ahp"
    COMBINATION = "combination"


class EvaluationMethod(str, Enum):
    """Supported principal evaluation methods."""

    WEIGHTED_SCORE = "weighted_score"
    TOPSIS = "topsis"
    FUZZY = "fuzzy"
    PCA = "pca"


@dataclass(frozen=True)
class EvaluationObject:
    """Metadata for one evaluated object."""

    object_id: str
    name: str
    group: str | None = None
    data_source: str | None = None
    time: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        if not self.object_id.strip():
            raise ValueError("object_id must be non-empty.")
        if not self.name.strip():
            raise ValueError("Evaluation object name must be non-empty.")


@dataclass(frozen=True)
class IndicatorSpec:
    """Auditable metadata for one evaluation indicator."""

    indicator_id: str
    name: str
    direction: IndicatorDirection
    unit: str | None = None
    data_type: str = "numeric"
    target_value: float | None = None
    interval_lower: float | None = None
    interval_upper: float | None = None
    maximum_deviation: float | None = None
    level: str | None = None
    data_source: str | None = None
    allow_missing: bool = False
    include: bool = True
    exclusion_reason: str | None = None
    qualitative_mapping: Mapping[str, float] | None = None
    reasonable_min: float | None = None
    reasonable_max: float | None = None

    def __post_init__(self) -> None:
        if not self.indicator_id.strip():
            raise ValueError("indicator_id must be non-empty.")
        if not self.name.strip():
            raise ValueError("Indicator name must be non-empty.")
        direction = (
            self.direction
            if isinstance(self.direction, IndicatorDirection)
            else IndicatorDirection(str(self.direction))
        )
        object.__setattr__(self, "direction", direction)
        if direction is IndicatorDirection.MIDPOINT and self.target_value is None:
            raise ValueError(
                f"Midpoint indicator {self.indicator_id!r} requires target_value."
            )
        if direction is IndicatorDirection.INTERVAL:
            if self.interval_lower is None or self.interval_upper is None:
                raise ValueError(
                    f"Interval indicator {self.indicator_id!r} requires both bounds."
                )
            if self.interval_lower > self.interval_upper:
                raise ValueError(
                    f"Interval indicator {self.indicator_id!r} has lower > upper."
                )
        if self.maximum_deviation is not None and self.maximum_deviation <= 0:
            raise ValueError("maximum_deviation must be positive when supplied.")
        if direction is IndicatorDirection.QUALITATIVE:
            if not self.qualitative_mapping:
                raise ValueError(
                    f"Qualitative indicator {self.indicator_id!r} requires a mapping."
                )
            values = [float(value) for value in self.qualitative_mapping.values()]
            if not all(np.isfinite(values)):
                raise ValueError("Qualitative mapping values must be finite.")
        if (
            self.reasonable_min is not None
            and self.reasonable_max is not None
            and self.reasonable_min > self.reasonable_max
        ):
            raise ValueError("reasonable_min cannot exceed reasonable_max.")
        if not self.include and not (self.exclusion_reason or "").strip():
            raise ValueError("Excluded indicators require exclusion_reason.")


@dataclass
class MatrixResult:
    """A numeric matrix plus parameters needed to reproduce it."""

    values: np.ndarray
    method: str
    parameters: list[dict[str, Any]]
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.values = np.asarray(self.values, dtype=float)
        if self.values.ndim != 2:
            raise ValueError("MatrixResult.values must be two-dimensional.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "values": self.values.tolist(),
            "parameters": _json_safe(self.parameters),
            "notes": list(self.notes),
        }


@dataclass
class WeightResult:
    """Raw and normalized weights with their provenance."""

    method: str
    raw_weights: np.ndarray
    weights: np.ndarray
    source: str
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    consistency: dict[str, Any] | None = None
    uncertainty: dict[str, Any] | None = None
    human_confirmed: bool = False

    def __post_init__(self) -> None:
        self.raw_weights = np.asarray(self.raw_weights, dtype=float)
        self.weights = np.asarray(self.weights, dtype=float)
        if self.raw_weights.ndim != 1 or self.weights.ndim != 1:
            raise ValueError("Weights must be one-dimensional.")
        if self.raw_weights.size != self.weights.size:
            raise ValueError("Raw and normalized weights must have equal length.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "raw_weights": self.raw_weights.tolist(),
            "weights": self.weights.tolist(),
            "weight_sum": float(self.weights.sum()),
            "source": self.source,
            "details": _json_safe(self.details),
            "warnings": list(self.warnings),
            "consistency": _json_safe(self.consistency),
            "uncertainty": _json_safe(self.uncertainty),
            "human_confirmed": self.human_confirmed,
        }


@dataclass(frozen=True)
class AuditIssue:
    """One data-audit finding."""

    severity: str
    code: str
    message: str
    indicator_id: str | None = None
    object_id: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in {"fatal", "error", "warning", "information"}:
            raise ValueError(f"Unsupported audit severity: {self.severity!r}")


@dataclass
class AuditReport:
    """Complete audit result used to decide whether evaluation may continue."""

    object_count: int
    indicator_count: int
    issues: list[AuditIssue]
    correlation_matrix: np.ndarray | None = None
    indicator_ids: list[str] = field(default_factory=list)

    @property
    def blocking(self) -> bool:
        return any(issue.severity in {"fatal", "error"} for issue in self.issues)

    @property
    def severity_counts(self) -> dict[str, int]:
        return {
            severity: sum(issue.severity == severity for issue in self.issues)
            for severity in ("fatal", "error", "warning", "information")
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_count": self.object_count,
            "indicator_count": self.indicator_count,
            "blocking": self.blocking,
            "severity_counts": self.severity_counts,
            "indicator_ids": list(self.indicator_ids),
            "issues": [_json_safe(asdict(issue)) for issue in self.issues],
            "correlation_matrix": (
                None if self.correlation_matrix is None else self.correlation_matrix.tolist()
            ),
        }


def _json_safe(value: Any) -> Any:
    """Convert NumPy-rich results into JSON-safe primitives."""
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def as_float_matrix(values: Sequence[Sequence[Any]], *, label: str = "values") -> np.ndarray:
    """Convert input to a finite-shape two-dimensional array."""
    try:
        matrix = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain numeric values.") from exc
    if matrix.ndim != 2:
        raise ValueError(f"{label} must be a two-dimensional matrix.")
    if matrix.shape[0] < 1 or matrix.shape[1] < 1:
        raise ValueError(f"{label} must contain at least one row and one column.")
    return matrix
