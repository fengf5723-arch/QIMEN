"""Data audit for cross-sectional comprehensive-evaluation matrices."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
import math
from typing import Any

import numpy as np

from .types import AuditIssue, AuditReport, IndicatorSpec


def audit_indicator_data(
    values: Sequence[Sequence[Any]],
    indicators: Sequence[IndicatorSpec],
    *,
    object_ids: Sequence[str] | None = None,
    constant_strategy: str = "reject",
    high_correlation_threshold: float = 0.95,
    near_constant_relative_tolerance: float = 1e-8,
    outlier_iqr_multiplier: float = 1.5,
    pca_requested: bool = False,
    allow_small_sample_pca: bool = False,
) -> AuditReport:
    """Audit values without changing, deleting, or imputing any observation."""
    if constant_strategy not in {"reject", "zeros"}:
        raise ValueError("constant_strategy must be reject or zeros.")
    if not 0 < high_correlation_threshold <= 1:
        raise ValueError("high_correlation_threshold must be in (0, 1].")
    if outlier_iqr_multiplier <= 0:
        raise ValueError("outlier_iqr_multiplier must be positive.")
    raw = np.asarray(values, dtype=object)
    if raw.ndim != 2:
        raise ValueError("Evaluation values must be a two-dimensional matrix.")
    rows, columns = raw.shape
    if rows < 2:
        raise ValueError("Evaluation requires at least two objects.")
    if columns != len(indicators):
        raise ValueError(
            f"Indicator count mismatch: matrix has {columns}, metadata has {len(indicators)}."
        )
    issues: list[AuditIssue] = []
    indicator_ids = [item.indicator_id for item in indicators]
    duplicates = _duplicates(indicator_ids)
    for duplicate in duplicates:
        issues.append(
            AuditIssue(
                "error",
                "duplicate_indicator_id",
                f"Indicator ID {duplicate!r} is duplicated.",
                indicator_id=duplicate,
            )
        )
    names = [item.name for item in indicators]
    for duplicate in _duplicates(names):
        issues.append(
            AuditIssue(
                "error",
                "duplicate_indicator_name",
                f"Indicator name {duplicate!r} is duplicated.",
            )
        )
    if object_ids is not None:
        if len(object_ids) != rows:
            raise ValueError("object_ids length must match matrix row count.")
        for duplicate in _duplicates([str(item) for item in object_ids]):
            issues.append(
                AuditIssue(
                    "error",
                    "duplicate_object_id",
                    f"Object ID {duplicate!r} is duplicated and must be resolved.",
                    object_id=duplicate,
                )
            )
    numeric = np.full((rows, columns), np.nan, dtype=float)
    for column, spec in enumerate(indicators):
        if not spec.include:
            issues.append(
                AuditIssue(
                    "information",
                    "indicator_excluded",
                    f"{spec.indicator_id} is excluded: {spec.exclusion_reason}",
                    indicator_id=spec.indicator_id,
                )
            )
        if spec.unit is None:
            issues.append(
                AuditIssue(
                    "information",
                    "unit_not_recorded",
                    f"Unit is not recorded for {spec.indicator_id}.",
                    indicator_id=spec.indicator_id,
                )
            )
        for row, value in enumerate(raw[:, column]):
            if _is_missing_scalar(value):
                issues.append(
                    AuditIssue(
                        "warning" if spec.allow_missing else "error",
                        "missing_value",
                        f"Missing value in {spec.indicator_id} at row {row}.",
                        indicator_id=spec.indicator_id,
                        object_id=_object_at(object_ids, row),
                    )
                )
                continue
            if spec.qualitative_mapping is not None:
                key = str(value)
                if key not in spec.qualitative_mapping:
                    issues.append(
                        AuditIssue(
                            "error",
                            "unknown_qualitative_level",
                            f"Level {key!r} has no controlled encoding.",
                            indicator_id=spec.indicator_id,
                            object_id=_object_at(object_ids, row),
                        )
                    )
                    continue
                numeric[row, column] = float(spec.qualitative_mapping[key])
            else:
                try:
                    parsed = float(value)
                except (TypeError, ValueError):
                    issues.append(
                        AuditIssue(
                            "error",
                            "nonnumeric_value",
                            f"Value {value!r} in {spec.indicator_id} is not numeric.",
                            indicator_id=spec.indicator_id,
                            object_id=_object_at(object_ids, row),
                        )
                    )
                    continue
                if math.isnan(parsed):
                    issues.append(
                        AuditIssue(
                            "warning" if spec.allow_missing else "error",
                            "missing_value",
                            f"Missing value in {spec.indicator_id} at row {row}.",
                            indicator_id=spec.indicator_id,
                            object_id=_object_at(object_ids, row),
                        )
                    )
                    continue
                numeric[row, column] = parsed
        finite_column = numeric[:, column]
        infinite_rows = np.where(np.isinf(finite_column))[0]
        for row in infinite_rows:
            issues.append(
                AuditIssue(
                    "error",
                    "infinite_value",
                    f"Infinite value in {spec.indicator_id} at row {row}.",
                    indicator_id=spec.indicator_id,
                    object_id=_object_at(object_ids, int(row)),
                )
            )
        finite = finite_column[np.isfinite(finite_column)]
        if finite.size == 0:
            continue
        if spec.reasonable_min is not None:
            count = int(np.sum(finite < spec.reasonable_min))
            if count:
                issues.append(
                    AuditIssue(
                        "warning",
                        "below_reasonable_range",
                        f"{count} value(s) fall below the recorded reasonable range.",
                        indicator_id=spec.indicator_id,
                        details={"minimum": spec.reasonable_min, "count": count},
                    )
                )
        if spec.reasonable_max is not None:
            count = int(np.sum(finite > spec.reasonable_max))
            if count:
                issues.append(
                    AuditIssue(
                        "warning",
                        "above_reasonable_range",
                        f"{count} value(s) exceed the recorded reasonable range.",
                        indicator_id=spec.indicator_id,
                        details={"maximum": spec.reasonable_max, "count": count},
                    )
                )
        spread = float(np.max(finite) - np.min(finite))
        scale = max(1.0, float(np.max(np.abs(finite))))
        if spread == 0:
            severity = "error" if constant_strategy == "reject" else "warning"
            issues.append(
                AuditIssue(
                    severity,
                    "constant_indicator",
                    f"All finite values of {spec.indicator_id} are equal.",
                    indicator_id=spec.indicator_id,
                )
            )
        elif spread <= near_constant_relative_tolerance * scale:
            issues.append(
                AuditIssue(
                    "warning",
                    "near_constant_indicator",
                    f"{spec.indicator_id} has negligible variation.",
                    indicator_id=spec.indicator_id,
                    details={"range": spread, "scale": scale},
                )
            )
        if finite.size >= 4:
            q1, q3 = np.quantile(finite, [0.25, 0.75])
            iqr = float(q3 - q1)
            if iqr > 0:
                lower = q1 - outlier_iqr_multiplier * iqr
                upper = q3 + outlier_iqr_multiplier * iqr
                count = int(np.sum((finite < lower) | (finite > upper)))
                if count:
                    issues.append(
                        AuditIssue(
                            "warning",
                            "iqr_outlier",
                            f"{count} potential IQR outlier(s) in {spec.indicator_id}.",
                            indicator_id=spec.indicator_id,
                            details={
                                "count": count,
                                "lower_fence": float(lower),
                                "upper_fence": float(upper),
                            },
                        )
                    )
    complete = np.all(np.isfinite(numeric), axis=0)
    nonconstant = np.asarray(
        [
            bool(
                finite.size
                and float(np.max(finite) - np.min(finite)) > 0
            )
            for finite in (
                numeric[np.isfinite(numeric[:, column]), column]
                for column in range(columns)
            )
        ],
        dtype=bool,
    )
    usable = np.where(complete & nonconstant)[0]
    correlation: np.ndarray | None = None
    if usable.size:
        correlation = np.full((columns, columns), np.nan, dtype=float)
        correlation[np.ix_(usable, usable)] = np.atleast_2d(
            np.corrcoef(numeric[:, usable], rowvar=False)
        )
        for left_pos, left in enumerate(usable):
            for right in usable[left_pos + 1 :]:
                corr = float(correlation[left, right])
                if np.allclose(numeric[:, left], numeric[:, right], rtol=0, atol=1e-12):
                    issues.append(
                        AuditIssue(
                            "warning",
                            "duplicate_indicator_values",
                            f"{indicator_ids[left]} and {indicator_ids[right]} are identical.",
                            details={
                                "left": indicator_ids[left],
                                "right": indicator_ids[right],
                                "correlation": corr,
                            },
                        )
                    )
                elif abs(corr) >= high_correlation_threshold:
                    issues.append(
                        AuditIssue(
                            "warning",
                            "high_indicator_correlation",
                            f"{indicator_ids[left]} and {indicator_ids[right]} have "
                            f"correlation {corr:.6g}; review redundancy, do not delete "
                            "automatically.",
                            details={
                                "left": indicator_ids[left],
                                "right": indicator_ids[right],
                                "correlation": corr,
                            },
                        )
                    )
        rank = int(np.linalg.matrix_rank(numeric[:, usable]))
        if rank < usable.size:
            issues.append(
                AuditIssue(
                    "warning",
                    "linear_dependence",
                    f"Usable indicator matrix rank {rank} is below {usable.size}.",
                    details={"rank": rank, "usable_indicator_count": int(usable.size)},
                )
            )
    if columns >= rows:
        severity = "error" if pca_requested and not allow_small_sample_pca else "warning"
        issues.append(
            AuditIssue(
                severity,
                "sample_indicator_ratio",
                f"Indicator count {columns} is not below object count {rows}; "
                "uncontrolled PCA is not allowed.",
                details={"object_count": rows, "indicator_count": columns},
            )
        )
    return AuditReport(
        object_count=rows,
        indicator_count=columns,
        issues=issues,
        correlation_matrix=correlation,
        indicator_ids=indicator_ids,
    )


def require_audit_pass(report: AuditReport) -> None:
    """Raise with audit codes when fatal/error issues remain."""
    if report.blocking:
        codes = sorted(
            {
                issue.code
                for issue in report.issues
                if issue.severity in {"fatal", "error"}
            }
        )
        raise ValueError(f"Evaluation audit blocked by: {', '.join(codes)}")


def _duplicates(values: Sequence[str]) -> list[str]:
    return sorted(key for key, count in Counter(values).items() if count > 1)


def _object_at(object_ids: Sequence[str] | None, row: int) -> str | None:
    return None if object_ids is None else str(object_ids[row])


def _is_missing_scalar(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (float, np.floating)):
        return math.isnan(float(value))
    return type(value).__name__ == "NAType"
