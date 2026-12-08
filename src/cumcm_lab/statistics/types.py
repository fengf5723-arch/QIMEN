"""Shared records and controlled vocabularies for statistical modelling."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

import numpy as np


class VariableRole(str, Enum):
    """Controlled roles used by statistics variable metadata."""

    OUTCOME = "outcome"
    PREDICTOR = "predictor"
    CONTROL = "control"
    GROUP = "group"
    TIME = "time"
    IDENTIFIER = "identifier"
    WEIGHT = "weight"
    STRATUM = "stratum"


class VariableType(str, Enum):
    """Controlled statistical variable types."""

    CONTINUOUS = "continuous"
    COUNT = "count"
    BINARY = "binary"
    NOMINAL = "nominal"
    ORDINAL = "ordinal"
    DATETIME = "datetime"


class TaskObjective(str, Enum):
    """Whether model choice is driven by explanation or prediction."""

    EXPLANATION = "explanation"
    PREDICTION = "prediction"
    DESCRIPTION = "description"
    INFERENCE = "inference"


class Alternative(str, Enum):
    """Supported hypothesis-test directions."""

    TWO_SIDED = "two-sided"
    LESS = "less"
    GREATER = "greater"


class ConclusionLevel(str, Enum):
    """Maximum evidential strength supported by an analysis result."""

    DESCRIPTIVE = "descriptive"
    SAMPLE_ASSOCIATION = "sample_association"
    ADJUSTED_ASSOCIATION = "adjusted_association"
    PREDICTIVE = "predictive"
    STATISTICAL_DIFFERENCE = "statistical_difference"
    PRACTICAL_IMPORTANCE = "practical_importance"
    CAUSAL_EFFECT = "causal_effect"


@dataclass(frozen=True)
class VariableSpec:
    """Auditable metadata for one statistical variable."""

    name: str
    display_name: str
    variable_type: VariableType
    role: VariableRole
    unit: str | None = None
    data_source: str | None = None
    reasonable_min: float | None = None
    reasonable_max: float | None = None
    levels: tuple[Any, ...] = ()
    reference_level: Any | None = None
    encoding: str | None = None
    missing_strategy: str = "report"
    transformation: str | None = None
    include: bool = True
    exclusion_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Variable name must be non-empty.")
        if not self.display_name.strip():
            raise ValueError("Variable display_name must be non-empty.")
        object.__setattr__(self, "variable_type", VariableType(self.variable_type))
        object.__setattr__(self, "role", VariableRole(self.role))
        if (
            self.reasonable_min is not None
            and self.reasonable_max is not None
            and self.reasonable_min > self.reasonable_max
        ):
            raise ValueError("reasonable_min cannot exceed reasonable_max.")
        if not self.include and not (self.exclusion_reason or "").strip():
            raise ValueError("Excluded variables require exclusion_reason.")
        if self.reference_level is not None and self.levels:
            if self.reference_level not in self.levels:
                raise ValueError("reference_level must appear in levels.")

    @property
    def source(self) -> str | None:
        """Compatibility alias for metadata loaders using ``source``."""
        return self.data_source

    @property
    def reasonable_range(self) -> tuple[float | None, float | None] | None:
        """Compatibility alias exposing configured lower and upper bounds."""
        if self.reasonable_min is None and self.reasonable_max is None:
            return None
        return self.reasonable_min, self.reasonable_max

    @property
    def include_in_model(self) -> bool:
        """Compatibility alias for ``include``."""
        return self.include


@dataclass(frozen=True)
class HypothesisSpec:
    """Pre-specified hypothesis and reporting contract."""

    hypothesis_id: str
    null_hypothesis: str
    alternative_hypothesis: str
    alternative: Alternative = Alternative.TWO_SIDED
    alpha: float = 0.05
    primary_test: str = ""
    fallback_test: str | None = None
    effect_size: str | None = None
    multiple_testing: str = "none"
    prespecified: bool = True
    term: str | None = None
    variables: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.hypothesis_id.strip():
            raise ValueError("hypothesis_id must be non-empty.")
        if not self.null_hypothesis.strip() or not self.alternative_hypothesis.strip():
            raise ValueError("Both null and alternative hypotheses are required.")
        object.__setattr__(self, "alternative", Alternative(self.alternative))
        if not 0 < float(self.alpha) < 1:
            raise ValueError("alpha must be between zero and one.")
        if self.term is not None and not self.term.strip():
            raise ValueError("Hypothesis term must be null or non-empty.")
        variables = tuple(self.variables)
        object.__setattr__(self, "variables", variables)
        if variables and (
            len(variables) != 2
            or any(not isinstance(item, str) or not item.strip() for item in variables)
            or variables[0] == variables[1]
        ):
            raise ValueError(
                "Hypothesis variables must contain two distinct variable names."
            )
        if self.term is not None and variables:
            raise ValueError(
                "A hypothesis must target either one model term or one variable pair."
            )


@dataclass(frozen=True)
class ConfidenceInterval:
    """A two-sided confidence interval with explicit coverage and method."""

    lower: float
    upper: float
    confidence: float = 0.95
    method: str = ""

    def __post_init__(self) -> None:
        if not 0 < float(self.confidence) < 1:
            raise ValueError("confidence must be between zero and one.")
        if not np.isfinite(float(self.lower)) or not np.isfinite(float(self.upper)):
            raise ValueError("Confidence interval bounds must be finite.")
        if self.lower > self.upper:
            raise ValueError("Confidence interval lower bound exceeds upper bound.")

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class ContinuousSummary:
    """Descriptive statistics for one continuous variable."""

    n: int
    missing: int
    mean: float
    standard_deviation: float
    median: float
    q1: float
    q3: float
    iqr: float
    minimum: float
    maximum: float
    value_range: float
    skewness: float | None
    excess_kurtosis: float | None
    mean_confidence_interval: ConfidenceInterval | None

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass(frozen=True)
class CategorySummary:
    """Frequency and proportion for one observed category."""

    category: Any
    count: int
    proportion: float

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class CorrelationResult:
    """One correlation estimate and its inferential metadata."""

    method: str
    coefficient: float
    p_value: float
    n: int
    alternative: str
    confidence_interval: ConfidenceInterval | None = None
    adjusted_p_value: float | None = None
    rejected: bool | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class MulticollinearityResult:
    """Correlation, VIF, tolerance, and spectral collinearity diagnostics."""

    feature_names: list[str]
    correlation_matrix: np.ndarray
    vif: np.ndarray
    tolerance: np.ndarray
    eigenvalues: np.ndarray
    condition_indices: np.ndarray
    condition_number: float
    rank: int
    near_linear_dependence: bool
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class CoefficientEstimate:
    """One named model coefficient with conventional and robust inference."""

    name: str
    estimate: float
    standard_error: float
    statistic: float
    p_value: float
    confidence_interval: ConfidenceInterval
    robust_standard_error: float | None = None
    robust_statistic: float | None = None
    robust_p_value: float | None = None
    robust_confidence_interval: ConfidenceInterval | None = None

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class HypothesisTestResult:
    """Unified output for a named hypothesis test."""

    test: str
    statistic: float
    p_value: float
    alternative: str
    n: int
    degrees_of_freedom: float | tuple[float, ...] | None = None
    estimate: float | None = None
    confidence_interval: ConfidenceInterval | None = None
    effect_size: float | None = None
    effect_size_name: str | None = None
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not np.isfinite(float(self.statistic)):
            raise ValueError("Hypothesis-test statistic must be finite.")
        if not np.isfinite(float(self.p_value)) or not 0 <= float(self.p_value) <= 1:
            raise ValueError("Hypothesis-test p_value must be finite and in [0,1].")
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError("Hypothesis-test n must be a positive integer.")
        for label, value in (
            ("estimate", self.estimate),
            ("effect_size", self.effect_size),
        ):
            if value is not None and not np.isfinite(float(value)):
                raise ValueError(f"Hypothesis-test {label} must be finite when present.")

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass
class BinaryMetrics:
    """Threshold and probability metrics for a binary model."""

    n: int
    threshold: float
    true_negative: int
    false_positive: int
    false_negative: int
    true_positive: int
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    brier_score: float
    calibration: list[dict[str, float]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


def as_numeric_vector(
    values: Sequence[Any] | np.ndarray,
    *,
    label: str = "values",
    minimum: int = 1,
    allow_nan: bool = False,
) -> np.ndarray:
    """Convert input into a validated one-dimensional floating-point vector."""
    try:
        array = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain numeric values.") from exc
    if array.ndim != 1:
        raise ValueError(f"{label} must be one-dimensional.")
    if array.size < minimum:
        raise ValueError(f"{label} requires at least {minimum} observations.")
    if np.any(np.isinf(array)):
        raise ValueError(f"{label} contains infinite values.")
    if not allow_nan and np.any(np.isnan(array)):
        raise ValueError(f"{label} contains missing values.")
    return array.astype(float, copy=False)


def as_numeric_matrix(
    values: Sequence[Sequence[Any]] | np.ndarray,
    *,
    label: str = "values",
    minimum_rows: int = 1,
    minimum_columns: int = 1,
) -> np.ndarray:
    """Convert input into a finite two-dimensional floating-point matrix."""
    try:
        matrix = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain numeric values.") from exc
    if matrix.ndim != 2:
        raise ValueError(f"{label} must be two-dimensional.")
    if matrix.shape[0] < minimum_rows or matrix.shape[1] < minimum_columns:
        raise ValueError(
            f"{label} requires at least {minimum_rows} rows and "
            f"{minimum_columns} columns."
        )
    if not np.all(np.isfinite(matrix)):
        raise ValueError(f"{label} contains missing or infinite values.")
    return matrix.astype(float, copy=False)


def _json_safe(value: Any) -> Any:
    """Convert NumPy-rich records into JSON-safe primitives."""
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
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value
