"""Load defaults and validate JSON-compatible YAML prediction configuration."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.evidence import canonical_json_hash


MODEL_NAMES = {
    "last_value",
    "historical_mean",
    "drift",
    "seasonal_naive",
    "moving_average",
    "linear_trend",
    "polynomial_trend",
    "exponential_smoothing",
    "holt",
    "holt_winters",
    "ar",
    "arima",
    "sarima",
    "sarimax",
    "ridge",
    "lasso",
    "random_forest",
    "gradient_boosting",
    "svr",
}
METRICS = {"mae", "rmse", "smape", "mape", "r2", "mase"}
PRIMARY_METRICS = {"mae", "rmse", "smape", "mase"}
SEASONAL_MODELS = {"seasonal_naive", "holt_winters", "sarima", "sarimax"}

DEFAULT_CONFIG: dict[str, Any] = {
    "task": {
        "question_id": "Q1",
        "type": "time_series",
        "forecast_horizon": 6,
        "unit": None,
    },
    "data": {
        "file": "",
        "time_column": "",
        "target_column": "",
        "feature_columns": [],
        "future_feature_file": None,
        "frequency": "auto",
        "seasonal_period": None,
    },
    "split": {
        "method": "rolling_origin",
        "initial_train_size": None,
        "test_size": None,
        "folds": 5,
        "step": 1,
        "window_size": None,
    },
    "preprocessing": {
        "missing_strategy": "report",
        "outlier_strategy": "report",
        "scaling": "none",
        "transform": "none",
    },
    "models": {
        "enabled": [
            "last_value",
            "historical_mean",
            "drift",
            "moving_average",
            "linear_trend",
        ],
        "optional": [],
        "parameters": {},
    },
    "selection": {
        "primary_metric": "rmse",
        "secondary_metrics": ["mae", "smape"],
        "complexity_penalty": False,
        "minimum_improvement": 0.01,
    },
    "output": {
        "save_predictions": True,
        "save_figures": True,
        "save_tables": True,
        "update_manifest": True,
        "render_paper": True,
        "update_state": True,
    },
}


def _merge(default: dict[str, Any], supplied: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(default)
    for key, value in supplied.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def _positive_integer(value: Any, label: str, *, allow_none: bool = False) -> None:
    if value is None and allow_none:
        return
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer.")


def _manual_validate(config: dict[str, Any]) -> None:
    for section in DEFAULT_CONFIG:
        if not isinstance(config.get(section), dict):
            raise ValueError(f"Configuration section {section!r} must be an object.")
    task = config["task"]
    if not re.fullmatch(r"Q[A-Za-z0-9_-]*", str(task.get("question_id", ""))):
        raise ValueError("task.question_id must start with Q and contain safe characters.")
    if task.get("type") not in {"time_series", "regression"}:
        raise ValueError("task.type must be time_series or regression.")
    _positive_integer(task.get("forecast_horizon"), "task.forecast_horizon")

    data = config["data"]
    for key in ("file", "time_column", "target_column"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"data.{key} is required.")
    if not isinstance(data.get("feature_columns"), list):
        raise ValueError("data.feature_columns must be an array.")
    if data["target_column"] in data["feature_columns"]:
        raise ValueError("target_column must not appear in feature_columns (target leakage).")
    period = data.get("seasonal_period")
    if period is not None and (not isinstance(period, int) or period < 2):
        raise ValueError("data.seasonal_period must be null or an integer >= 2.")

    split = config["split"]
    if split.get("method") not in {
        "holdout",
        "rolling_origin",
        "expanding_window",
        "sliding_window",
    }:
        raise ValueError("split.method is not supported.")
    for key in ("folds", "step"):
        _positive_integer(split.get(key), f"split.{key}")
    for key in ("initial_train_size", "test_size", "window_size"):
        _positive_integer(split.get(key), f"split.{key}", allow_none=True)
    if (
        split.get("test_size") is not None
        and split["test_size"] != task["forecast_horizon"]
    ):
        raise ValueError(
            "split.test_size must equal task.forecast_horizon so backtesting "
            "matches the real forecast task."
        )
    if split["method"] == "sliding_window" and split.get("window_size") is None:
        raise ValueError("split.window_size is required for sliding_window.")

    preprocessing = config["preprocessing"]
    if preprocessing.get("missing_strategy") not in {"report", "forward_fill"}:
        raise ValueError("preprocessing.missing_strategy is not supported.")
    if preprocessing.get("outlier_strategy") != "report":
        raise ValueError(
            "v0.2.0 supports outlier_strategy='report' only; no automatic deletion "
            "or global winsorization is performed."
        )
    if preprocessing.get("scaling") != "none":
        raise ValueError(
            "Global scaling is disabled; ML scaling is fitted inside each training fold."
        )
    if preprocessing.get("transform") != "none":
        raise ValueError(
            "Target transforms are disabled until inverse-scale metric tests are available."
        )

    models = config["models"]
    enabled = models.get("enabled")
    optional = models.get("optional")
    if not isinstance(enabled, list) or not enabled:
        raise ValueError("models.enabled must be a non-empty array.")
    if not isinstance(optional, list):
        raise ValueError("models.optional must be an array.")
    unknown = (set(enabled) | set(optional)) - MODEL_NAMES
    if unknown:
        raise ValueError(f"Unsupported model(s): {', '.join(sorted(unknown))}")
    if period is None and set(enabled) & SEASONAL_MODELS:
        seasonal = ", ".join(sorted(set(enabled) & SEASONAL_MODELS))
        raise ValueError(
            f"Seasonal model(s) {seasonal} require an explicit data.seasonal_period."
        )
    degree = models.get("parameters", {}).get("polynomial_trend", {}).get("degree", 2)
    if not isinstance(degree, int) or not 1 <= degree <= 3:
        raise ValueError("polynomial_trend.degree must be an integer from 1 to 3.")

    selection = config["selection"]
    if selection.get("primary_metric") not in PRIMARY_METRICS:
        raise ValueError(
            "selection.primary_metric must be mae, rmse, smape, or mase; "
            "MAPE has a zero-value failure mode and R² is supplementary only."
        )
    secondary = selection.get("secondary_metrics")
    if not isinstance(secondary, list) or not set(secondary).issubset(METRICS):
        raise ValueError("selection.secondary_metrics contains an unsupported metric.")
    improvement = selection.get("minimum_improvement")
    if not isinstance(improvement, (int, float)) or not 0 <= float(improvement) <= 1:
        raise ValueError("selection.minimum_improvement must be between 0 and 1.")
    for key in ("save_predictions", "save_figures", "save_tables", "update_manifest"):
        if config["output"].get(key) is not True:
            raise ValueError(
                f"output.{key} must remain true for the v0.2.0 prediction closed loop."
            )


def load_prediction_config(
    path: Path,
    schema_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Load JSON-compatible YAML, apply defaults, and validate against the schema."""
    try:
        supplied = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Prediction config must use JSON-compatible YAML 1.2. "
            f"Invalid content at line {exc.lineno}, column {exc.colno}."
        ) from exc
    if not isinstance(supplied, dict):
        raise ValueError("Prediction config root must be an object.")
    assert_supported_version(supplied, DocumentKind.PREDICTION_CONFIG)
    config = _merge(DEFAULT_CONFIG, supplied)
    config["schema_version"] = 1
    _manual_validate(config)
    validator = "built-in schema-compatible validation"
    if schema_path is not None:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:
            if schema.get("title") != "CUMCM prediction configuration":
                raise ValueError("Unexpected prediction schema.")
        else:
            jsonschema.validate(config, schema)
            validator = "jsonschema Draft 2020-12"
    return config, validator


def config_sha256(config: dict[str, Any]) -> str:
    """Return the shared canonical configuration hash."""
    return canonical_json_hash(config)


def resolve_project_file(project: Path, configured: str) -> Path:
    """Resolve a configured path and require it to remain within the project."""
    candidate = (project / configured).resolve()
    try:
        candidate.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError(f"Configured path escapes the project workspace: {configured}") from exc
    return candidate
