"""Controlled variable metadata and train-fitted missing-value processing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from .types import VariableSpec, VariableType


VARIABLE_TYPES = {"continuous", "count", "binary", "nominal", "ordinal", "datetime"}
VARIABLE_ROLES = {
    "outcome",
    "predictor",
    "control",
    "group",
    "time",
    "identifier",
    "weight",
    "stratum",
}
ENCODINGS = {"none", "numeric", "one_hot", "ordinal", "binary"}
TRANSFORMATIONS = {"none", "log1p", "sqrt", "standardize"}
CATEGORICAL_VARIABLE_TYPES = {"binary", "nominal", "ordinal"}


def _validate_declared_levels(
    *,
    name: str,
    variable_type: str,
    levels: list[Any] | tuple[Any, ...],
    require_levels: bool,
) -> None:
    """Validate the finite, unique category universe used by model matrices."""
    if require_levels and not levels:
        raise ValueError(
            f"Included categorical variable {name!r} must declare all levels."
        )
    for index, level in enumerate(levels):
        if not isinstance(level, (str, int, float, bool)) or level is None:
            raise ValueError(
                f"Variable {name!r}.levels[{index}] must be a non-null scalar."
            )
        if isinstance(level, float) and not np.isfinite(level):
            raise ValueError(
                f"Variable {name!r}.levels[{index}] must be finite."
            )
        if any(level == previous for previous in levels[:index]):
            raise ValueError(f"Variable {name!r}.levels must not contain duplicates.")
    if require_levels and variable_type == "binary" and len(levels) != 2:
        raise ValueError(
            f"Included binary variable {name!r} must declare exactly two levels."
        )
    if require_levels and variable_type in {"nominal", "ordinal"} and len(levels) < 2:
        raise ValueError(
            f"Included {variable_type} variable {name!r} must declare at least two levels."
        )


def _validate_observed_levels(
    *,
    name: str,
    series: pd.Series,
    levels: list[Any],
) -> None:
    """Reject values outside the declared category universe instead of zero coding."""
    observed = list(pd.unique(series.dropna()))
    unknown = [
        value
        for value in observed
        if not any(value == declared for declared in levels)
    ]
    if unknown:
        rendered = sorted((repr(value) for value in unknown))
        raise ValueError(
            f"Categorical variable {name!r} contains observed level(s) absent "
            f"from declared levels: {rendered}"
        )


def load_variable_specs(path: Path) -> list[VariableSpec]:
    """Load JSON-compatible YAML variable metadata with controlled values."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Statistics variable metadata must use JSON-compatible YAML 1.2."
        ) from exc
    rows = payload.get("variables") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows:
        raise ValueError("Variable metadata must contain a non-empty variables array.")
    specs: list[VariableSpec] = []
    names: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"variables[{index}] must be an object.")
        allowed = {
            "name",
            "display_name",
            "type",
            "role",
            "unit",
            "source",
            "reasonable_range",
            "reference_level",
            "encoding",
            "missing_strategy",
            "transformation",
            "include_in_model",
            "exclusion_reason",
            "levels",
        }
        unknown = set(row) - allowed
        if unknown:
            raise ValueError(f"variables[{index}] has unknown field(s): {sorted(unknown)}")
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"variables[{index}].name must be non-empty.")
        if name in names:
            raise ValueError(f"Duplicate variable metadata: {name}")
        names.add(name)
        variable_type = row.get("type")
        role = row.get("role")
        if variable_type not in VARIABLE_TYPES:
            raise ValueError(f"Variable {name!r} has unsupported type {variable_type!r}.")
        if role not in VARIABLE_ROLES:
            raise ValueError(f"Variable {name!r} has unsupported role {role!r}.")
        encoding = row.get("encoding", "none")
        if encoding not in ENCODINGS:
            raise ValueError(f"Variable {name!r} has unsupported encoding {encoding!r}.")
        transformation = row.get("transformation", "none")
        if transformation not in TRANSFORMATIONS:
            raise ValueError(
                f"Variable {name!r} has unsupported transformation {transformation!r}."
            )
        levels_value = row.get("levels", [])
        if not isinstance(levels_value, list):
            raise ValueError(f"Variable {name!r}.levels must be an array.")
        levels = tuple(levels_value)
        include = row.get("include_in_model", True)
        if not isinstance(include, bool):
            raise ValueError(f"Variable {name!r}.include_in_model must be boolean.")
        _validate_declared_levels(
            name=name,
            variable_type=variable_type,
            levels=levels,
            require_levels=include and variable_type in CATEGORICAL_VARIABLE_TYPES,
        )
        reference = row.get("reference_level")
        if reference is not None and levels and reference not in levels:
            raise ValueError(
                f"Variable {name!r} reference_level is absent from declared levels."
            )
        range_value = row.get("reasonable_range")
        reasonable_range: tuple[float | None, float | None] | None = None
        if range_value is not None:
            if (
                not isinstance(range_value, list)
                or len(range_value) != 2
                or any(
                    item is not None
                    and (
                        not isinstance(item, (int, float)) or isinstance(item, bool)
                    )
                    for item in range_value
                )
            ):
                raise ValueError(
                    f"Variable {name!r}.reasonable_range must be null or [min,max]."
                )
            reasonable_range = (
                None if range_value[0] is None else float(range_value[0]),
                None if range_value[1] is None else float(range_value[1]),
            )
            if (
                reasonable_range[0] is not None
                and reasonable_range[1] is not None
                and reasonable_range[0] > reasonable_range[1]
            ):
                raise ValueError(f"Variable {name!r} has a reversed reasonable_range.")
        exclusion_reason = row.get("exclusion_reason")
        if not include and not (
            isinstance(exclusion_reason, str) and exclusion_reason.strip()
        ):
            raise ValueError(
                f"Excluded variable {name!r} requires a recorded exclusion_reason."
            )
        specs.append(
            VariableSpec(
                name=name,
                display_name=str(row.get("display_name") or name),
                variable_type=variable_type,
                role=role,
                unit=None if row.get("unit") is None else str(row["unit"]),
                data_source=str(row.get("source", "")),
                reasonable_min=(
                    None if reasonable_range is None else reasonable_range[0]
                ),
                reasonable_max=(
                    None if reasonable_range is None else reasonable_range[1]
                ),
                reference_level=reference,
                encoding=encoding,
                missing_strategy=str(row.get("missing_strategy", "report")),
                transformation=transformation,
                include=include,
                exclusion_reason=exclusion_reason,
                levels=levels,
            )
        )
    return specs


def specs_by_name(specs: Iterable[VariableSpec]) -> dict[str, VariableSpec]:
    """Return a unique name-to-spec mapping."""
    items = list(specs)
    result = {spec.name: spec for spec in items}
    if len(result) != len(items):
        raise ValueError("Variable specifications contain duplicate names.")
    return result


def variable_spec_to_dict(spec: VariableSpec) -> dict[str, Any]:
    """Serialize metadata using the public configuration field names."""
    return {
        "name": spec.name,
        "display_name": spec.display_name,
        "type": str(spec.variable_type.value),
        "role": str(spec.role.value),
        "unit": spec.unit,
        "source": spec.source,
        "reasonable_range": (
            list(spec.reasonable_range) if spec.reasonable_range is not None else None
        ),
        "reference_level": spec.reference_level,
        "encoding": spec.encoding,
        "missing_strategy": spec.missing_strategy,
        "transformation": spec.transformation,
        "include_in_model": spec.include_in_model,
        "exclusion_reason": spec.exclusion_reason,
        "levels": list(spec.levels),
    }


class MissingValueProcessor:
    """Fit imputation values on training rows and reuse them without leakage."""

    def __init__(
        self,
        *,
        strategy: str,
        group_column: str | None = None,
        user_values: dict[str, Any] | None = None,
    ) -> None:
        self.strategy = strategy
        self.group_column = group_column
        self.user_values = dict(user_values or {})
        self.values_: dict[str, Any] = {}
        self.group_values_: dict[str, dict[Any, Any]] = {}
        self.fitted_ = False

    def fit(
        self,
        frame: pd.DataFrame,
        *,
        columns: Iterable[str],
        categorical: Iterable[str] = (),
    ) -> "MissingValueProcessor":
        columns = list(columns)
        categorical_set = set(categorical)
        if self.strategy == "group" and (
            self.group_column is None or self.group_column not in frame.columns
        ):
            raise ValueError("Group imputation requires a present group column.")
        for column in columns:
            if column not in frame.columns:
                raise ValueError(f"Imputation column does not exist: {column}")
            observed = frame[column].dropna()
            if self.strategy in {"median", "group"} and column not in categorical_set:
                numeric = pd.to_numeric(observed, errors="coerce").dropna()
                if numeric.empty:
                    raise ValueError(f"Cannot estimate a median for {column}.")
                self.values_[column] = float(numeric.median())
            elif self.strategy in {"mode", "group"} or column in categorical_set:
                mode = observed.mode(dropna=True)
                if mode.empty:
                    raise ValueError(f"Cannot estimate a mode for {column}.")
                self.values_[column] = mode.iloc[0]
            elif self.strategy == "user_value":
                if column not in self.user_values:
                    raise ValueError(f"Missing user-provided imputation value for {column}.")
                self.values_[column] = self.user_values[column]
            if self.strategy == "group":
                mapping: dict[Any, Any] = {}
                for group, subset in frame.groupby(self.group_column, dropna=False):
                    values = subset[column].dropna()
                    if values.empty:
                        continue
                    if column in categorical_set:
                        mapping[group] = values.mode(dropna=True).iloc[0]
                    else:
                        mapping[group] = float(
                            pd.to_numeric(values, errors="coerce").dropna().median()
                        )
                self.group_values_[column] = mapping
        self.fitted_ = True
        return self

    def transform(
        self,
        frame: pd.DataFrame,
        *,
        columns: Iterable[str],
    ) -> tuple[pd.DataFrame, dict[str, int]]:
        if not self.fitted_:
            raise RuntimeError("MissingValueProcessor must be fit before transform.")
        result = frame.copy()
        affected: dict[str, int] = {}
        if self.strategy == "complete_case":
            before = len(result)
            result = result.dropna(subset=list(columns)).copy()
            affected["__rows_dropped__"] = before - len(result)
            return result, affected
        if self.strategy == "report":
            return result, {column: int(result[column].isna().sum()) for column in columns}
        for column in columns:
            mask = result[column].isna()
            affected[column] = int(mask.sum())
            if not mask.any():
                continue
            if self.strategy == "group":
                mapping = self.group_values_.get(column, {})
                mapped = result.loc[mask, self.group_column].map(mapping)
                result.loc[mask, column] = mapped
                mask = result[column].isna()
            if mask.any():
                result.loc[mask, column] = self.values_[column]
        return result, affected

    def fit_transform(
        self,
        frame: pd.DataFrame,
        *,
        columns: Iterable[str],
        categorical: Iterable[str] = (),
    ) -> tuple[pd.DataFrame, dict[str, int]]:
        columns = list(columns)
        if self.strategy in {"report", "complete_case"}:
            self.fitted_ = True
        else:
            self.fit(frame, columns=columns, categorical=categorical)
        return self.transform(frame, columns=columns)


def build_design_matrix(
    frame: pd.DataFrame,
    *,
    specs: dict[str, VariableSpec],
    columns: list[str],
    reference_levels: dict[str, Any] | None = None,
    polynomial_terms: Sequence[Mapping[str, Any]] = (),
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Encode controlled predictors, powers, and fitted category references.

    Polynomial expansion accepts only structured ``{"variable", "degree"}``
    records.  It never parses or evaluates a formula string.
    """
    pieces: list[pd.DataFrame] = []
    fitted_references = dict(reference_levels or {})
    for column in columns:
        if column not in frame.columns or column not in specs:
            raise ValueError(f"Design variable is missing from data/metadata: {column}")
        spec = specs[column]
        series = frame[column]
        if spec.variable_type in CATEGORICAL_VARIABLE_TYPES:
            levels = list(spec.levels)
            _validate_declared_levels(
                name=column,
                variable_type=str(spec.variable_type.value),
                levels=levels,
                require_levels=True,
            )
            _validate_observed_levels(name=column, series=series, levels=levels)
        if spec.variable_type in {"continuous", "count"} and (
            spec.encoding in {"none", "numeric"}
        ):
            numeric = pd.to_numeric(series, errors="coerce")
            pieces.append(pd.DataFrame({column: numeric}, index=frame.index))
            continue
        if spec.variable_type == VariableType.BINARY and spec.encoding == "binary":
            levels = list(spec.levels)
            reference = fitted_references.get(column, spec.reference_level)
            if reference is None:
                reference = levels[0]
            if reference not in levels:
                raise ValueError(
                    f"Reference level {reference!r} is invalid for {column}."
                )
            event_levels = [level for level in levels if level != reference]
            if len(event_levels) != 1:
                raise ValueError(
                    f"Binary variable {column!r} requires exactly one event level."
                )
            fitted_references[column] = reference
            encoded = series.map({reference: 0.0, event_levels[0]: 1.0})
            pieces.append(pd.DataFrame({column: encoded}, index=frame.index))
            continue
        if spec.variable_type == VariableType.ORDINAL and spec.encoding == "ordinal":
            levels = list(spec.levels)
            encoded = series.map(
                {level: float(index) for index, level in enumerate(levels)}
            )
            pieces.append(pd.DataFrame({column: encoded}, index=frame.index))
            continue
        if spec.variable_type in {VariableType.BINARY, VariableType.ORDINAL} and (
            spec.encoding in {"none", "numeric"}
        ):
            numeric = pd.to_numeric(series, errors="coerce")
            pieces.append(pd.DataFrame({column: numeric}, index=frame.index))
            continue
        levels = list(spec.levels) or list(pd.Series(series.dropna().unique()).sort_values())
        if not levels:
            raise ValueError(f"Categorical variable {column!r} has no observed levels.")
        reference = fitted_references.get(column, spec.reference_level)
        if reference is None:
            reference = levels[0]
        if reference not in levels:
            raise ValueError(f"Reference level {reference!r} is invalid for {column}.")
        fitted_references[column] = reference
        categorical = pd.Categorical(series, categories=levels)
        dummy = pd.get_dummies(categorical, prefix=column, dtype=float)
        reference_name = f"{column}_{reference}"
        if reference_name in dummy.columns:
            dummy = dummy.drop(columns=[reference_name])
        dummy.index = frame.index
        pieces.append(dummy)
    design = pd.concat(pieces, axis=1) if pieces else pd.DataFrame(index=frame.index)
    design = add_polynomial_terms(
        design,
        specs=specs,
        polynomial_terms=polynomial_terms,
    )
    values = design.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Design matrix contains missing or non-finite values.")
    return design, fitted_references


def add_polynomial_terms(
    design: pd.DataFrame,
    *,
    specs: Mapping[str, VariableSpec],
    polynomial_terms: Sequence[Mapping[str, Any]] = (),
) -> pd.DataFrame:
    """Append finite powers two through a controlled maximum degree.

    Source variables must already be numeric design columns backed by continuous
    or count metadata.  The strict record contract intentionally excludes
    arbitrary expressions, calls, operators, or formula-language evaluation.
    """
    result = design.copy()
    seen: set[str] = set()
    for index, specification in enumerate(polynomial_terms):
        if not isinstance(specification, Mapping) or set(specification) != {
            "variable",
            "degree",
        }:
            raise ValueError(
                f"polynomial_terms[{index}] must contain only variable and degree."
            )
        variable = specification["variable"]
        degree = specification["degree"]
        if not isinstance(variable, str) or not variable.strip():
            raise ValueError(
                f"polynomial_terms[{index}].variable must be non-empty."
            )
        if (
            not isinstance(degree, int)
            or isinstance(degree, bool)
            or not 2 <= degree <= 5
        ):
            raise ValueError(
                f"Polynomial degree for {variable!r} must be an integer from 2 to 5."
            )
        if variable in seen:
            raise ValueError(
                f"Polynomial variable {variable!r} is declared more than once."
            )
        seen.add(variable)
        if variable not in specs or variable not in result.columns:
            raise ValueError(
                f"Polynomial variable {variable!r} is absent from the design matrix."
            )
        variable_type = specs[variable].variable_type
        if variable_type not in {VariableType.CONTINUOUS, VariableType.COUNT}:
            raise ValueError(
                f"Polynomial variable {variable!r} must be continuous or count."
            )
        source = pd.to_numeric(result[variable], errors="raise").to_numpy(
            dtype=float
        )
        if not np.isfinite(source).all():
            raise ValueError(
                f"Polynomial variable {variable!r} contains non-finite values."
            )
        for power in range(2, degree + 1):
            name = f"{variable}^{power}"
            if name in result.columns:
                raise ValueError(
                    f"Polynomial expansion would duplicate design term {name!r}."
                )
            values = np.power(source, power)
            if not np.isfinite(values).all():
                raise ValueError(
                    f"Polynomial term {name!r} overflowed or became non-finite."
                )
            result[name] = values
    return result
