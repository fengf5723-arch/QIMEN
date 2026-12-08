"""Preference-direction transformations that never mutate raw input."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from .indicators import encode_qualitative_column
from .types import IndicatorDirection, IndicatorSpec, MatrixResult


def transform_indicators(
    values: Sequence[Sequence[Any]],
    indicators: Sequence[IndicatorSpec],
) -> MatrixResult:
    """Convert all included indicators to benefit orientation.

    Positive and negative indicators retain their original scale. Midpoint and
    interval indicators become explicit utility values in ``[0, 1]``. The raw
    matrix is copied and is never modified.
    """
    raw = np.asarray(values, dtype=object)
    if raw.ndim != 2:
        raise ValueError("Indicator values must be two-dimensional.")
    if raw.shape[1] != len(indicators):
        raise ValueError("Indicator metadata length does not match data columns.")
    output = np.empty(raw.shape, dtype=float)
    parameters: list[dict[str, Any]] = []
    notes: list[str] = []
    for column, spec in enumerate(indicators):
        source = raw[:, column]
        if spec.direction is IndicatorDirection.QUALITATIVE:
            encoded = encode_qualitative_column(
                source,
                spec.qualitative_mapping or {},
            )
            output[:, column] = encoded
            parameters.append(
                {
                    "indicator_id": spec.indicator_id,
                    "direction": spec.direction.value,
                    "formula": "explicit controlled qualitative mapping",
                    "mapping": dict(spec.qualitative_mapping or {}),
                }
            )
            continue
        try:
            numeric = np.asarray(source, dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Indicator {spec.indicator_id!r} contains nonnumeric values."
            ) from exc
        if not np.all(np.isfinite(numeric)):
            raise ValueError(
                f"Indicator {spec.indicator_id!r} contains unresolved NaN or infinity."
            )
        if spec.direction is IndicatorDirection.POSITIVE:
            transformed = numeric.copy()
            formula = "x"
            extra: dict[str, Any] = {}
        elif spec.direction is IndicatorDirection.NEGATIVE:
            minimum = float(np.min(numeric))
            maximum = float(np.max(numeric))
            transformed = maximum + minimum - numeric
            formula = "max(x) + min(x) - x"
            extra = {"observed_min": minimum, "observed_max": maximum}
        elif spec.direction is IndicatorDirection.MIDPOINT:
            if spec.target_value is None:
                raise ValueError(
                    f"Midpoint indicator {spec.indicator_id!r} requires target_value."
                )
            distances = np.abs(numeric - spec.target_value)
            scale, source_label = _deviation_scale(
                distances,
                spec.maximum_deviation,
                spec.indicator_id,
            )
            transformed = np.clip(1.0 - distances / scale, 0.0, 1.0)
            formula = "max(0, 1 - abs(x - target) / deviation)"
            extra = {
                "target_value": spec.target_value,
                "deviation": scale,
                "deviation_source": source_label,
            }
        elif spec.direction is IndicatorDirection.INTERVAL:
            if spec.interval_lower is None or spec.interval_upper is None:
                raise ValueError(
                    f"Interval indicator {spec.indicator_id!r} requires both bounds."
                )
            distances = np.maximum(
                np.maximum(spec.interval_lower - numeric, numeric - spec.interval_upper),
                0.0,
            )
            if np.all(distances == 0):
                transformed = np.ones_like(numeric)
                scale = spec.maximum_deviation
                source_label = (
                    "configured maximum_deviation"
                    if scale is not None
                    else "all observations inside interval"
                )
            else:
                scale, source_label = _deviation_scale(
                    distances,
                    spec.maximum_deviation,
                    spec.indicator_id,
                )
                transformed = np.clip(1.0 - distances / scale, 0.0, 1.0)
            formula = "1 inside interval; max(0, 1 - distance_to_interval / deviation) outside"
            extra = {
                "interval_lower": spec.interval_lower,
                "interval_upper": spec.interval_upper,
                "deviation": scale,
                "deviation_source": source_label,
            }
        else:  # pragma: no cover - Enum exhaustiveness
            raise ValueError(f"Unsupported indicator direction: {spec.direction}")
        output[:, column] = transformed
        parameters.append(
            {
                "indicator_id": spec.indicator_id,
                "direction": spec.direction.value,
                "formula": formula,
                **extra,
            }
        )
        if spec.direction in {IndicatorDirection.MIDPOINT, IndicatorDirection.INTERVAL}:
            notes.append(
                f"{spec.indicator_id} was converted to an explicit [0, 1] utility; "
                "the configured or observed deviation basis is recorded."
            )
    return MatrixResult(output, "direction_to_benefit", parameters, notes)


def _deviation_scale(
    distances: np.ndarray,
    configured: float | None,
    indicator_id: str,
) -> tuple[float, str]:
    if configured is not None:
        if configured <= 0:
            raise ValueError(
                f"maximum_deviation for {indicator_id!r} must be positive."
            )
        return float(configured), "configured maximum_deviation"
    observed = float(np.max(distances))
    if observed <= 0:
        raise ValueError(
            f"Cannot derive a positive deviation scale for {indicator_id!r}."
        )
    return observed, "observed data range"
