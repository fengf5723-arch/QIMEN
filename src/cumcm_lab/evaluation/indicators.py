"""Indicator metadata parsing and controlled qualitative encoding."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from .types import IndicatorDirection, IndicatorSpec


DIRECTIONS = {item.value for item in IndicatorDirection}


def indicator_from_mapping(payload: Mapping[str, Any]) -> IndicatorSpec:
    """Build and validate an :class:`IndicatorSpec` from configuration data."""
    if not isinstance(payload, Mapping):
        raise ValueError("Each indicator definition must be an object.")
    unknown_direction = payload.get("direction")
    if unknown_direction not in DIRECTIONS:
        raise ValueError(
            f"Indicator {payload.get('indicator_id', payload.get('id', ''))!r} "
            f"has unknown direction {unknown_direction!r}."
        )
    interval = payload.get("reasonable_interval", payload.get("interval"))
    interval_lower = payload.get("interval_lower")
    interval_upper = payload.get("interval_upper")
    if interval is not None:
        if not isinstance(interval, Sequence) or isinstance(interval, (str, bytes)):
            raise ValueError("Indicator interval must be a two-element array.")
        if len(interval) != 2:
            raise ValueError("Indicator interval must contain exactly two bounds.")
        interval_lower, interval_upper = interval
    reasonable_range = payload.get("reasonable_range")
    reasonable_min = payload.get("reasonable_min")
    reasonable_max = payload.get("reasonable_max")
    if reasonable_range is not None:
        if (
            not isinstance(reasonable_range, Sequence)
            or isinstance(reasonable_range, (str, bytes))
            or len(reasonable_range) != 2
        ):
            raise ValueError("reasonable_range must contain exactly two bounds.")
        reasonable_min, reasonable_max = reasonable_range
    mapping = payload.get("qualitative_mapping", payload.get("encoding"))
    if mapping is not None and not isinstance(mapping, Mapping):
        raise ValueError("qualitative_mapping must be an object.")
    return IndicatorSpec(
        indicator_id=str(payload.get("indicator_id", payload.get("id", ""))),
        name=str(payload.get("name", "")),
        direction=IndicatorDirection(str(unknown_direction)),
        unit=_optional_string(payload.get("unit")),
        data_type=str(payload.get("data_type", "numeric")),
        target_value=_optional_float(
            payload.get("target_value", payload.get("optimal_value"))
        ),
        interval_lower=_optional_float(interval_lower),
        interval_upper=_optional_float(interval_upper),
        maximum_deviation=_optional_float(payload.get("maximum_deviation")),
        level=_optional_string(payload.get("level")),
        data_source=_optional_string(payload.get("data_source")),
        allow_missing=bool(payload.get("allow_missing", False)),
        include=bool(payload.get("include", payload.get("include_in_evaluation", True))),
        exclusion_reason=_optional_string(payload.get("exclusion_reason")),
        qualitative_mapping=(
            None
            if mapping is None
            else {str(key): float(value) for key, value in mapping.items()}
        ),
        reasonable_min=_optional_float(reasonable_min),
        reasonable_max=_optional_float(reasonable_max),
    )


def parse_indicators(payloads: Sequence[Mapping[str, Any]]) -> list[IndicatorSpec]:
    """Parse a non-empty, duplicate-free indicator list."""
    if not isinstance(payloads, Sequence) or isinstance(payloads, (str, bytes)):
        raise ValueError("Indicator metadata must be an array.")
    specs = [indicator_from_mapping(payload) for payload in payloads]
    if not specs:
        raise ValueError("At least one indicator is required.")
    ids = [item.indicator_id for item in specs]
    if len(set(ids)) != len(ids):
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        raise ValueError(f"Duplicate indicator IDs: {duplicates}")
    names = [item.name for item in specs]
    if len(set(names)) != len(names):
        duplicates = sorted({item for item in names if names.count(item) > 1})
        raise ValueError(f"Duplicate indicator names: {duplicates}")
    included = [item for item in specs if item.include]
    if not included:
        raise ValueError("At least one indicator must enter the final evaluation.")
    return specs


def included_indicators(specs: Sequence[IndicatorSpec]) -> list[IndicatorSpec]:
    """Return indicators selected for evaluation without changing their order."""
    return [spec for spec in specs if spec.include]


def encode_qualitative_column(
    values: Sequence[Any],
    mapping: Mapping[str, float],
) -> np.ndarray:
    """Encode qualitative grades using an explicit, exhaustive mapping."""
    if not mapping:
        raise ValueError("Qualitative encoding mapping must not be empty.")
    encoded: list[float] = []
    unknown: list[str] = []
    normalized_mapping = {str(key): float(value) for key, value in mapping.items()}
    for value in values:
        key = str(value)
        if key not in normalized_mapping:
            unknown.append(key)
        else:
            encoded.append(normalized_mapping[key])
    if unknown:
        raise ValueError(
            "Qualitative indicator contains unmapped level(s): "
            + ", ".join(sorted(set(unknown)))
        )
    result = np.asarray(encoded, dtype=float)
    if not np.all(np.isfinite(result)):
        raise ValueError("Qualitative encodings must be finite.")
    return result


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Expected a numeric value, got {value!r}.") from exc
    if not np.isfinite(converted):
        raise ValueError("Indicator metadata numeric values must be finite.")
    return converted


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    converted = str(value).strip()
    return converted or None
