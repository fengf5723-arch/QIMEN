"""End-to-end, traceable prediction pipeline."""

from __future__ import annotations

import hashlib
import json
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from numpy.typing import NDArray

from .. import __version__
from ..audit.time_series import audit_time_series, parse_timestamps, write_audit
from ..experiments.manifest import update_prediction_manifest
from ..experiments.registry import ExperimentRegistry
from ..experiments.state import advance_state
from ..io.tabular import (
    atomic_write_json,
    file_metadata,
    read_csv_robust,
    update_data_manifest,
)
from ..figures.style import publication_style
from ..reporting._renderer_en import resolve_render_language
from ..reporting.figures import generate_prediction_figures
from ..reporting.paper_renderer import render_prediction_fragments
from ..reasoning import (
    build_minimal_reasoning_contract,
    restore_reasoning_contract,
    snapshot_reasoning_contract,
    write_reasoning_contract,
)
from ..reporting.tables import (
    write_backtest_table,
    write_comparison_markdown,
    write_comparison_table,
    write_future_table,
)
from .backtesting import backtest_models, make_folds
from .base import FloatArray, Forecaster
from .baselines import (
    DriftForecaster,
    HistoricalMeanForecaster,
    LastValueForecaster,
    LinearTrendForecaster,
    MovingAverageForecaster,
    PolynomialTrendForecaster,
    SeasonalNaiveForecaster,
)
from .config import config_sha256, resolve_project_file
from .ml_models import LagRegressorForecaster
from .selection import select_model
from .statistical import (
    STATSMODELS_AVAILABLE,
    ArimaForecaster,
    AutoRegressiveForecaster,
    ExponentialSmoothingForecaster,
)


RANDOM_SEED = 20260726
BASELINE_MODELS = {"last_value", "historical_mean", "drift", "seasonal_naive"}
ML_MODELS = {"ridge", "lasso", "random_forest", "gradient_boosting", "svr"}
STATISTICAL_MODELS = {
    "exponential_smoothing",
    "holt",
    "holt_winters",
    "ar",
    "arima",
    "sarima",
    "sarimax",
}


@dataclass(frozen=True)
class PredictionRunSummary:
    """Paths and identity returned by a successful prediction run."""

    experiment_id: str
    question_id: str
    selected_model: str
    project_state: str
    manifest_path: Path
    paper_paths: tuple[Path, ...]
    warning_count: int


def _relative(project: Path, path: Path) -> str:
    return path.resolve().relative_to(project.resolve()).as_posix()


def _model_factory(
    name: str,
    *,
    config: dict[str, Any],
) -> Callable[[], Forecaster]:
    parameters = config["models"].get("parameters", {}).get(name, {})
    period = config["data"].get("seasonal_period")
    if name == "last_value":
        return LastValueForecaster
    if name == "historical_mean":
        return HistoricalMeanForecaster
    if name == "drift":
        return DriftForecaster
    if name == "seasonal_naive":
        return partial(SeasonalNaiveForecaster, int(period))
    if name == "moving_average":
        return partial(MovingAverageForecaster, int(parameters.get("window", 3)))
    if name == "linear_trend":
        return LinearTrendForecaster
    if name == "polynomial_trend":
        return partial(PolynomialTrendForecaster, int(parameters.get("degree", 2)))
    if name in {"exponential_smoothing", "holt", "holt_winters"}:
        kind = {
            "exponential_smoothing": "simple",
            "holt": "holt",
            "holt_winters": "holt_winters",
        }[name]
        return partial(
            ExponentialSmoothingForecaster,
            kind,
            None if period is None else int(period),
        )
    if name == "ar":
        return partial(AutoRegressiveForecaster, int(parameters.get("lags", 3)))
    if name in {"arima", "sarima", "sarimax"}:
        order_values = parameters.get("order", [1, 1, 0])
        order = tuple(int(item) for item in order_values)
        if len(order) != 3:
            raise ValueError(f"{name}.order must contain three integers.")
        seasonal_order = None
        if name in {"sarima", "sarimax"}:
            if period is None:
                raise ValueError(f"{name} requires an explicit seasonal period.")
            seasonal_values = parameters.get("seasonal_order", [1, 0, 0, int(period)])
            seasonal_order = tuple(int(item) for item in seasonal_values)
            if len(seasonal_order) != 4 or seasonal_order[3] != int(period):
                raise ValueError(
                    f"{name}.seasonal_order must contain four integers ending in "
                    "data.seasonal_period."
                )
        return partial(
            ArimaForecaster,
            name=name,
            order=order,
            seasonal_order=seasonal_order,
        )
    if name in ML_MODELS:
        lags = int(parameters.get("lags", 6))
        return partial(
            LagRegressorForecaster,
            name,
            lags=lags,
            random_seed=RANDOM_SEED,
            parameters=parameters,
        )
    raise ValueError(f"Unknown model: {name}")


def _eligible_model_names(
    config: dict[str, Any],
    length: int,
    audit: Mapping[str, Any] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    enabled = list(config["models"]["enabled"])
    optional = list(config["models"].get("optional", []))
    period = config["data"].get("seasonal_period")
    names: list[str] = []
    skipped: list[dict[str, Any]] = []
    for name in enabled + optional:
        if name in names:
            continue
        is_optional = name in optional and name not in enabled
        reason: str | None = None
        if name in {"seasonal_naive", "holt_winters", "sarima", "sarimax"} and period is None:
            reason = "未提供季节周期，不能启用季节模型"
        elif name in {"seasonal_naive", "holt_winters", "sarima", "sarimax"} and (
            int(period) < 2 or length < 2 * int(period)
        ):
            reason = "季节周期无效或样本量不足两个完整周期，不能启用季节模型"
        elif (
            name in {"seasonal_naive", "holt_winters", "sarima", "sarimax"}
            and audit is not None
            and audit.get("structure", {}).get("seasonality", {}).get("candidate_period") is None
        ):
            reason = "季节周期无依据，不能启用季节模型"
        elif name in STATISTICAL_MODELS and not STATSMODELS_AVAILABLE:
            reason = "statsmodels 未安装"
        elif name in {"arima", "sarima", "sarimax"} and length < 24:
            reason = "数据少于 24 行，不进入 ARIMA 类候选"
        elif name in ML_MODELS:
            lags = int(
                config["models"].get("parameters", {}).get(name, {}).get("lags", 6)
            )
            if length < max(40, 5 * lags):
                reason = "样本量不足以支持受控机器学习候选"
        if reason is None:
            names.append(name)
        elif is_optional:
            skipped.append(
                {
                    "model": name,
                    "status": "skipped",
                    "error_type": "EligibilityGate",
                    "error_message": reason,
                }
            )
        else:
            raise ValueError(f"Enabled model {name!r} cannot run: {reason}")
    if not set(names) & BASELINE_MODELS:
        raise ValueError("At least one naive baseline must be enabled and eligible.")
    return names, skipped


def _prepare_data(
    frame: pd.DataFrame,
    *,
    config: dict[str, Any],
    audit: dict[str, Any],
    project: Path,
    experiment_id: str,
) -> tuple[pd.DataFrame, pd.DatetimeIndex, FloatArray, NDArray[np.float64] | None, Path | None]:
    data_config = config["data"]
    time_column = data_config["time_column"]
    target_column = data_config["target_column"]
    feature_columns = data_config["feature_columns"]
    work = frame.copy(deep=True)
    work[time_column] = parse_timestamps(work[time_column])
    if work[time_column].isna().any():
        raise ValueError("Time column contains values that cannot be parsed.")
    if work[time_column].duplicated().any():
        raise ValueError(
            "Duplicate timestamps were reported. Configure an explicit aggregation "
            "outside the pipeline; no silent aggregation is performed."
        )
    work[target_column] = pd.to_numeric(work[target_column], errors="coerce")
    for column in feature_columns:
        work[column] = pd.to_numeric(work[column], errors="coerce")
        if column == target_column or np.array_equal(
            work[column].to_numpy(dtype=float), work[target_column].to_numpy(dtype=float),
            equal_nan=True,
        ):
            raise ValueError(f"Feature {column!r} duplicates the target (target leakage).")
    work = work.sort_values(time_column, kind="stable").reset_index(drop=True)
    changed = not audit["time"]["ordered"]
    strategy = config["preprocessing"]["missing_strategy"]
    columns = [target_column, *feature_columns]
    if work[columns].isna().any().any():
        if strategy == "report":
            raise ValueError(
                "Missing target/feature values were reported. Set an explicit "
                "missing strategy or correct the data."
            )
        if strategy == "forward_fill":
            # Never run global ffill across the full series before fold splitting,
            # as doing so fabricates missing test targets and leaks post-origin values.
            # Validate only that causal forward-filling from row 0 has an initial anchor.
            if work[columns].iloc[0].isna().any():
                raise ValueError(
                    "Causal forward filling cannot fill leading missing values."
                )
        else:
            raise ValueError(f"Unsupported missing_strategy: {strategy!r}")
    gap_count = audit["time"].get("missing_time_points_count")
    if gap_count:
        raise ValueError(
            "Missing time points were detected. Provide a regularized input or an "
            "explicit preprocessing record; the pipeline will not silently create rows."
        )
    if config["preprocessing"]["outlier_strategy"] != "report":
        raise ValueError(
            "Only outlier_strategy='report' is implemented without leakage risk in v0.2.0."
        )
    if config["preprocessing"]["scaling"] != "none":
        raise ValueError(
            "Global scaling is prohibited; ML models fit scaling inside each training fold."
        )
    if config["preprocessing"]["transform"] != "none":
        raise ValueError(
            "Target transforms are not enabled until inverse-transform metrics are implemented."
        )
    if len(work) < 10:
        raise ValueError("Prediction pipeline requires at least 10 usable observations.")
    processed_path: Path | None = None
    if changed:
        processed_path = project / "data" / "processed" / f"{experiment_id}-prediction-input.csv"
        processed_path.parent.mkdir(parents=True, exist_ok=True)
        work.to_csv(processed_path, index=False, encoding="utf-8")
    times = pd.DatetimeIndex(work[time_column])
    y = work[target_column].to_numpy(dtype=float)
    exog = (
        work[feature_columns].to_numpy(dtype=float) if feature_columns else None
    )
    if np.any(np.isinf(y)) or (strategy != "forward_fill" and not np.all(np.isfinite(y))):
        raise ValueError("Target remains non-finite after explicit preprocessing.")
    if exog is not None and (
        np.any(np.isinf(exog))
        or (strategy != "forward_fill" and not np.all(np.isfinite(exog)))
    ):
        raise ValueError("Exogenous features remain non-finite after preprocessing.")
    return work, times, y, exog, processed_path


def _future_exog(
    project: Path,
    config: dict[str, Any],
    future_times: pd.DatetimeIndex,
) -> tuple[NDArray[np.float64], dict[str, Any]]:
    feature_columns = config["data"]["feature_columns"]
    time_column = config["data"]["time_column"]
    configured = config["data"].get("future_feature_file")
    if not configured:
        raise ValueError(
            "The selected model uses exogenous features, but data.future_feature_file "
            "is not configured."
        )
    path = resolve_project_file(project, configured)
    source = read_csv_robust(path)
    loaded = source.frame
    missing = [column for column in [time_column, *feature_columns] if column not in loaded]
    if missing:
        raise ValueError(f"Future feature file is missing: {', '.join(missing)}")
    dates = pd.DatetimeIndex(parse_timestamps(loaded[time_column]))
    if (dates.hasnans or not dates.is_unique or len(dates) != len(future_times)
            or not future_times.isin(dates).all()):
        raise ValueError("Future feature dates must match every forecast timestamp exactly once.")
    aligned = loaded.set_index(dates).loc[future_times, feature_columns]
    values = aligned.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Future feature file contains nonnumeric or missing values.")
    return values, file_metadata(path, loaded, source.encoding, project)


def _future_times(
    times: pd.DatetimeIndex,
    *,
    frequency: str,
    audit: dict[str, Any],
    horizon: int,
) -> pd.DatetimeIndex:
    selected_frequency = frequency
    if selected_frequency == "auto":
        selected_frequency = audit["time"].get("detected")
    if not selected_frequency:
        raise ValueError(
            "Future timestamps cannot be generated. Set data.frequency explicitly."
        )
    try:
        return pd.date_range(
            start=times[-1],
            periods=horizon + 1,
            freq=selected_frequency,
        )[1:]
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Cannot generate future timestamps with frequency {selected_frequency!r}."
        ) from exc


def _write_task_analysis(
    *,
    project: Path,
    config: dict[str, Any],
    audit: dict[str, Any],
) -> tuple[Path, Path]:
    question = config["task"]["question_id"]
    horizon = config["task"]["forecast_horizon"]
    features = config["data"]["feature_columns"]
    if features:
        task_type = "带外生变量的时间序列预测"
    elif config["data"].get("seasonal_period"):
        task_type = "已配置季节周期的单变量时间序列预测"
    else:
        task_type = "单变量时间序列预测"
    payload = {
        "question_id": question,
        "task_type": task_type,
        "forecast_target": config["data"]["target_column"],
        "forecast_horizon": horizon,
        "single_or_multi_step": "single_step" if horizon == 1 else "multi_step",
        "time_scale": audit["time"].get("detected"),
        "feature_columns": features,
        "scenario_forecast_required": False,
        "primary_metric": config["selection"]["primary_metric"],
        "reality_constraints": [
            "未来预测不是已发生事实",
            "结构突变可能削弱历史外推",
        ],
        "automatic_signals": {
            "trend": audit["structure"]["trend"]["wording"],
            "seasonality": audit["structure"]["seasonality"]["wording"],
        },
    }
    json_path = project / "analysis" / "prediction-task.json"
    markdown_path = project / "analysis" / "prediction-task.md"
    atomic_write_json(json_path, payload)
    lines = [
        "# 预测任务识别",
        "",
        f"- 小问：`{question}`",
        f"- 类型：{task_type}",
        f"- 预测对象：`{payload['forecast_target']}`",
        f"- 预测范围：未来 {horizon} 期",
        f"- 单步/多步：{payload['single_or_multi_step']}",
        f"- 数据时间尺度：{payload['time_scale']}",
        f"- 可能影响因素：{', '.join(features) if features else '未配置外生变量'}",
        f"- 主要指标：`{payload['primary_metric']}`",
        f"- 趋势判断：{payload['automatic_signals']['trend']}",
        f"- 周期判断：{payload['automatic_signals']['seasonality']}",
        "",
        "> 自动识别只表示建模迹象，需要结合题意和领域知识验证。",
    ]
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, markdown_path


def _validation_report(
    *,
    experiment_id: str | None = None,
    question_id: str | None = None,
    input_hashes: dict[str, str] | None = None,
    selected_result: dict[str, Any],
    selection: dict[str, Any],
    path_json: Path,
    path_markdown: Path,
) -> None:
    predictions = list(selected_result["predictions"])
    residuals = np.asarray(
        [
            float(item["residual"])
            for item in predictions
            if item.get("residual") is not None and np.isfinite(float(item["residual"]))
        ],
        dtype=float,
    )
    lag1 = None
    by_fold: dict[Any, list[float]] = {}
    for item in predictions:
        fold_key = item.get("fold")
        res_val = item.get("residual")
        if fold_key is not None and res_val is not None and np.isfinite(float(res_val)):
            by_fold.setdefault(fold_key, []).append(float(res_val))
    left_pairs: list[float] = []
    right_pairs: list[float] = []
    for fold_residuals in by_fold.values():
        if len(fold_residuals) >= 2:
            left_pairs.extend(fold_residuals[:-1])
            right_pairs.extend(fold_residuals[1:])
    if len(left_pairs) >= 2:
        left_arr = np.asarray(left_pairs, dtype=float)
        right_arr = np.asarray(right_pairs, dtype=float)
        if np.std(left_arr) > 1e-12 and np.std(right_arr) > 1e-12:
            lag1 = float(np.corrcoef(left_arr, right_arr)[0, 1])
    elif len(residuals) > 2 and np.std(residuals[:-1]) > 1e-12 and np.std(residuals[1:]) > 1e-12:
        lag1 = float(np.corrcoef(residuals[:-1], residuals[1:])[0, 1])
    payload = {
        "experiment_id": experiment_id,
        "question_id": question_id,
        "input_hashes": input_hashes,
        "selected_model": selected_result["model"],
        "fold_count": len(selected_result["folds"]),
        "rolling_or_holdout_metrics": selected_result["metrics"],
        "residual_mean": float(np.mean(residuals)),
        "residual_standard_deviation": float(np.std(residuals)),
        "residual_lag1_autocorrelation": lag1,
        "fold_stability": selected_result["stability"],
        "baseline_comparison": {
            "baseline_model": selection["baseline_model"],
            "relative_improvement": selection["relative_improvement"],
        },
        "wording": "基于时间顺序回测的工程验证，不代表未来结果已经发生",
    }
    atomic_write_json(path_json, payload)
    lines = [
        "# 预测验证摘要",
        "",
        f"- 选择模型：`{payload['selected_model']}`",
        f"- 回测折数：{payload['fold_count']}",
        f"- 残差均值：{payload['residual_mean']:.6g}",
        f"- 残差标准差：{payload['residual_standard_deviation']:.6g}",
        f"- 残差一阶自相关：{payload['residual_lag1_autocorrelation']}",
        f"- 相对 `{selection['baseline_model']}` 改善："
        f"{selection['relative_improvement']:.2%}",
        "",
        "> 以上是基于时间顺序回测的工程验证；仍需检查现实结构变化和预测区间。",
    ]
    path_markdown.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _advance_state(
    *,
    project: Path,
    evidence: dict[str, list[str]],
) -> str:
    return advance_state(
        project=project,
        target="VALIDATED",
        evidence=evidence,
        actor="cumcm_lab.prediction.pipeline",
        reason=(
            "Prediction pipeline completed rolling validation, provenance, "
            "and result-manifest gates."
        ),
    )


def run_prediction_pipeline(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
    independent_validator: Callable[[Path, str], Path] | None = None,
) -> PredictionRunSummary:
    """Run audit, backtesting, selection, forecast, provenance, paper, and state updates."""
    project = project.resolve()
    config_path = config_path.resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"Project workspace does not exist: {project}")
    try:
        config_relative = _relative(project, config_path)
    except ValueError as exc:
        raise ValueError("Prediction config must be stored inside the project workspace.") from exc
    configuration_hash = config_sha256(config)
    question_id = config["task"]["question_id"]
    horizon = int(config["task"]["forecast_horizon"])
    registry = ExperimentRegistry(
        project / "experiments" / "experiment-registry.csv",
        project / "experiments" / "runs",
    )
    experiment_id, run_directory = registry.create_pending(
        question_id=question_id,
        config=config,
        config_file=config_relative,
        random_seed=RANDOM_SEED,
    )
    original_manifest = json.loads(
        (project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
    )
    original_state = json.loads(
        (project / "state" / "project-state.yaml").read_text(encoding="utf-8")
    )
    reasoning_before = snapshot_reasoning_contract(project, question_id)
    manifest_touched = False
    state_touched = False
    reasoning_touched = False
    output_files: list[dict[str, str]] = []
    data_hash = ""
    try:
        data_path = resolve_project_file(project, config["data"]["file"])
        loaded = read_csv_robust(data_path)
        metadata = file_metadata(data_path, loaded.frame, loaded.encoding, project)
        data_hash = metadata["sha256"]
        data_manifest_path = project / "provenance" / "data-manifest.json"
        update_data_manifest(data_manifest_path, metadata)

        audit = audit_time_series(
            loaded.frame,
            source_path=Path(config["data"]["file"]),
            encoding=loaded.encoding,
            time_column=config["data"]["time_column"],
            target_column=config["data"]["target_column"],
            feature_columns=config["data"]["feature_columns"],
            frequency=config["data"]["frequency"],
            seasonal_period=config["data"]["seasonal_period"],
        )
        audit_json = project / "analysis" / "data-audit.json"
        audit_markdown = project / "analysis" / "data-audit.md"
        write_audit(audit, audit_json, audit_markdown)
        task_json, task_markdown = _write_task_analysis(
            project=project,
            config=config,
            audit=audit,
        )
        frame, times, y, exog, processed_path = _prepare_data(
            loaded.frame,
            config=config,
            audit=audit,
            project=project,
            experiment_id=experiment_id,
        )
        if processed_path is not None:
            derived = file_metadata(processed_path, frame, "utf-8", project)
            derived["derived_from_sha256"] = data_hash
            update_data_manifest(data_manifest_path, derived)

        period = config["data"]["seasonal_period"]
        minimum_train = max(8, 2 * int(period)) if period else 8
        folds = make_folds(
            len(y),
            method=config["split"]["method"],
            forecast_horizon=horizon,
            folds=int(config["split"]["folds"]),
            step=int(config["split"]["step"]),
            initial_train_size=config["split"]["initial_train_size"],
            test_size=config["split"]["test_size"],
            window_size=config["split"]["window_size"],
            minimum_train_size=minimum_train,
        )
        train_frame = frame.iloc[folds[0].train_start : folds[0].train_end]
        train_audit = audit_time_series(
            train_frame,
            source_path=Path(config["data"]["file"]),
            encoding=loaded.encoding,
            time_column=config["data"]["time_column"],
            target_column=config["data"]["target_column"],
            feature_columns=config["data"]["feature_columns"],
            frequency=config["data"]["frequency"],
            seasonal_period=config["data"]["seasonal_period"],
        )
        audit["structure"] = train_audit["structure"]
        write_audit(audit, audit_json, audit_markdown)
        task_json, task_markdown = _write_task_analysis(
            project=project,
            config=config,
            audit=audit,
        )
        train_length = min(fold.train_end - fold.train_start for fold in folds)
        model_names, skipped = _eligible_model_names(
            config,
            train_length,
            audit=train_audit,
        )
        factories = [_model_factory(name, config=config) for name in model_names]
        missing_strategy = config["preprocessing"]["missing_strategy"]
        model_results = backtest_models(
            factories,
            y=y,
            times=times,
            folds=folds,
            seasonal_period=period,
            exog=exog,
            missing_strategy=missing_strategy,
        )
        model_results.extend(skipped)
        selection = select_model(
            model_results,
            primary_metric=config["selection"]["primary_metric"],
            secondary_metrics=config["selection"]["secondary_metrics"],
            minimum_improvement=float(config["selection"]["minimum_improvement"]),
            complexity_penalty=bool(config["selection"]["complexity_penalty"]),
        )
        selected_name = selection["selected_model"]
        selected_result = next(
            item
            for item in model_results
            if item.get("model") == selected_name and item.get("status") == "succeeded"
        )
        final_model = _model_factory(selected_name, config=config)()
        window = config["split"]["window_size"] if config["split"]["method"] == "sliding_window" else len(y)
        fit_y = y[-window:]
        fit_exog = exog[-window:] if exog is not None else None
        if missing_strategy == "forward_fill":
            if np.isnan(fit_y).any():
                fit_y = pd.Series(fit_y, dtype=float).ffill().to_numpy(dtype=float)
                if not np.all(np.isfinite(fit_y)):
                    raise ValueError("Causal forward filling cannot fill leading missing values.")
            if fit_exog is not None and np.isnan(fit_exog).any():
                fit_exog = pd.DataFrame(fit_exog).ffill().to_numpy(dtype=float)
                if not np.all(np.isfinite(fit_exog)):
                    raise ValueError(
                        "Causal forward filling cannot fill leading missing values."
                    )
        final_model.fit(fit_y, fit_exog)
        future_times = _future_times(
            times,
            frequency=config["data"]["frequency"],
            audit=audit,
            horizon=horizon,
        )

        future_exog = None
        input_hashes = {"history": data_hash}
        if final_model.supports_exogenous and exog is not None:
            future_exog, future_meta = _future_exog(project, config, future_times)
            update_data_manifest(data_manifest_path, future_meta)
            input_hashes["future_features"] = future_meta["sha256"]
            data_hash = hashlib.sha256(
                (data_hash + future_meta["sha256"]).encode("ascii")
            ).hexdigest()
        future_values = final_model.predict(horizon, future_exog)
        if not np.all(np.isfinite(future_values)):
            raise ValueError("Final model produced non-finite future predictions.")

        prefix = f"{experiment_id}-{question_id}"
        backtest_path = project / "outputs" / "tables" / f"{prefix}-backtest-predictions.csv"
        comparison_path = project / "outputs" / "tables" / f"{prefix}-model-comparison.csv"
        comparison_md = project / "analysis" / "prediction-model-comparison.md"
        future_path = project / "outputs" / "tables" / f"{prefix}-future-predictions.csv"
        backtest_frame = write_backtest_table(
            model_results,
            backtest_path,
            experiment_id=experiment_id,
            question_id=question_id,
        )
        comparison_frame = write_comparison_table(selection, comparison_path)
        write_comparison_markdown(selection, comparison_md)
        write_future_table(
            future_times,
            future_values,
            future_path,
            experiment_id=experiment_id,
            question_id=question_id,
            model=selected_name,
        )
        selected_backtest = backtest_frame[backtest_frame["model"] == selected_name].copy()
        settings = project / "project.yaml"
        project_info = yaml.safe_load(settings.read_text(encoding="utf-8")) if settings.is_file() else {}
        language = resolve_render_language(
            contest=(project_info or {}).get("competition"), manifest=original_manifest,
        )
        with publication_style("competition_double_column", language=language):
            figure_paths = generate_prediction_figures(
                output_directory=project / "outputs" / "figures",
                prefix=prefix,
                time_values=times,
                target_values=y,
                split_time=times[folds[-1].test_start],
                selected_backtest=selected_backtest,
                comparison=comparison_frame,
                future_times=future_times,
                future_values=future_values,
                selected_model=selected_name,
                target_name=config["data"]["target_column"],
                unit=config["task"].get("unit"),
                language=language,
            )
        validation_json = project / "analysis" / experiment_id / "prediction-validation.json"
        validation_json.parent.mkdir(parents=True, exist_ok=True)
        validation_md = validation_json.with_suffix(".md")
        _validation_report(
            experiment_id=experiment_id,
            question_id=question_id,
            input_hashes=input_hashes,
            selected_result=selected_result,
            selection=selection,
            path_json=validation_json,
            path_markdown=validation_md,
        )
        output_paths = [
            audit_json,
            audit_markdown,
            task_json,
            task_markdown,
            backtest_path,
            comparison_path,
            comparison_md,
            future_path,
            validation_json,
            validation_md,
            *figure_paths,
        ]
        output_files = [
            {
                "path": _relative(project, path),
                "kind": (
                    "figure"
                    if path.suffix.lower() == ".png"
                    else "table"
                    if path.suffix.lower() == ".csv"
                    else "other"
                ),
            }
            for path in output_paths
        ]
        detail = {
            "experiment_id": experiment_id,
            "question_id": question_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model_name": selected_name,
            "baseline_or_candidate": (
                "baseline" if selected_name in BASELINE_MODELS else "candidate"
            ),
            "code_entry": "python -m cumcm_lab.cli prediction run",
            "code_version": __version__,
            "data_version": data_hash,
            "parameters": config,
            "random_seed": RANDOM_SEED,
            "runtime_environment": {"pandas": pd.__version__, "numpy": np.__version__},
            "solver": None,
            "status": "running",
            "metrics": selected_result["metrics"],
            "output_files": output_files,
            "selected_for_paper": True,
            "decision_reason": selection["selection_reason"],
            "notes": (
                "All metrics are out-of-sample time-ordered backtest metrics; "
                f"configuration_hash={configuration_hash}."
            ),
            "config_file": config_relative,
            "configuration_hash": configuration_hash,
            "data_hash": data_hash,
            "run_directory": _relative(project, run_directory),
            "error_type": None,
            "error_message": None,
            "model_results": model_results,
            "selection": selection,
        }
        registry.write_detail(run_directory, detail)
        # An agent may independently check computation before these numbers enter
        # the canonical manifest. A failed check follows the normal failed-run path.
        if independent_validator is not None:
            independent_report = independent_validator(project, experiment_id)
            output_files.append({"path": _relative(project, independent_report), "kind": "other"})

        succeeded_models = [
            str(item["model"])
            for item in model_results
            if item.get("status") == "succeeded" and isinstance(item.get("model"), str)
        ]
        unit = config["task"].get("unit")
        reasoning_contract = build_minimal_reasoning_contract(
            question_id=question_id,
            source_experiment=experiment_id,
            problem_type="PREDICTION",
            required_capability="PREDICTION",
            objective_statement=(
                f"forecast {config['data']['target_column']} for the registered "
                f"{horizon}-step horizon"
            ),
            objective_source_ref=config_relative,
            objective_model_mapping="future-prediction-output",
            selected_model_id=selected_name,
            model_class="PREDICTIVE",
            candidate_model_ids=succeeded_models,
            baseline_model_id=str(selection["baseline_model"]),
            selection_evidence_refs=[
                _relative(project, comparison_path),
                _relative(project, validation_json),
            ],
            validation_methods=[
                str(config["split"]["method"]).upper(),
                "BASELINE_COMPARISON",
            ],
            validation_evidence_refs=[
                _relative(project, backtest_path),
                _relative(project, comparison_path),
                _relative(project, validation_json),
            ],
            interpretation_statement=(
                "the registered target, horizon, frequency, and time-ordered split "
                "define the prediction task"
            ),
            interpretation_evidence_refs=[config_relative, _relative(project, task_json)],
            data_requirements=[config["data"]["target_column"]],
            units=(
                {
                    "applicable": True,
                    "status": "CONSISTENT",
                    "checks": [{"quantity": "prediction_target", "unit": str(unit)}],
                }
                if unit
                else None
            ),
        )
        reasoning_path = write_reasoning_contract(project, reasoning_contract)
        reasoning_touched = True
        output_files.append(
            {"path": _relative(project, reasoning_path), "kind": "other"}
        )

        manifest, backup = update_prediction_manifest(
            project=project,
            question_id=question_id,
            experiment_id=experiment_id,
            selected_model=selected_name,
            forecast_horizon=horizon,
            metrics=selected_result["metrics"],
            selection=selection,
            future_predictions=future_path,
            backtest_predictions=backtest_path,
            comparison_table=comparison_path,
            figures=figure_paths,
            validation_files=[backtest_path, comparison_path, validation_json, figure_paths[4]],
            future_values=[float(item) for item in future_values],
            feature_columns=config["data"]["feature_columns"] if future_exog is not None else [],
        )
        manifest_touched = True
        paper_paths: list[Path] = []
        if config["output"]["render_paper"]:
            paper_paths = render_prediction_fragments(
                manifest_path=project / "outputs" / "results-manifest.json",
                question_id=question_id,
                output_directory=project / "paper" / "generated",
                review_directory=project / "review",
                language=language,
            )
            output_files.extend(
                {"path": _relative(project, path), "kind": "other"}
                for path in paper_paths
            )

        evidence = {
            "PROBLEM_PARSED": [
                config_relative,
                _relative(project, task_markdown),
            ],
            "DATA_AUDITED": [
                _relative(project, audit_json),
                _relative(project, audit_markdown),
                _relative(project, data_manifest_path),
            ],
            "BASELINE_READY": [
                _relative(project, backtest_path),
                _relative(project, comparison_path),
            ],
            "MODEL_SELECTED": [
                _relative(project, comparison_path),
                _relative(project, comparison_md),
                _relative(project, validation_md),
                _relative(project, reasoning_path),
            ],
            "IMPLEMENTED": [
                config_relative,
                "experiments/experiment-registry.csv",
                _relative(project, future_path),
            ],
            "VALIDATED": [
                _relative(project, backtest_path),
                _relative(project, comparison_path),
                _relative(project, validation_json),
                _relative(project, reasoning_path),
                "outputs/results-manifest.json",
            ],
        }
        project_state = (
            _advance_state(project=project, evidence=evidence)
            if config["output"]["update_state"]
            else original_state["current_state"]
        )
        state_touched = bool(config["output"]["update_state"])
        warning_count = sum(
            len(item.get("warnings", []))
            for item in model_results
            if isinstance(item, dict)
        ) + len(selection.get("risks", []))
        run_summary_path = run_directory / "run-summary.json"
        atomic_write_json(
            run_summary_path,
            {
                "experiment_id": experiment_id,
                "status": "succeeded",
                "selected_model": selected_name,
                "metrics": selected_result["metrics"],
                "manifest": "outputs/results-manifest.json",
                "paper_paths": [_relative(project, path) for path in paper_paths],
                "project_state": project_state,
                "warning_count": warning_count,
            },
        )
        output_files.append(
            {"path": _relative(project, run_summary_path), "kind": "log"}
        )
        registry.update(
            experiment_id,
            status="succeeded",
            model_name=selected_name,
            data_version=data_hash,
            metrics=selected_result["metrics"],
            output_files=output_files,
            selected_for_paper=True,
            decision_reason=selection["selection_reason"],
            notes=(
                f"validated state={project_state}; "
                f"manifest_backup={_relative(project, backup) if backup else 'none'}"
            ),
        )
        detail["status"] = "succeeded"
        detail["output_files"] = output_files
        detail["project_state"] = project_state
        registry.write_detail(run_directory, detail)
        return PredictionRunSummary(
            experiment_id=experiment_id,
            question_id=question_id,
            selected_model=selected_name,
            project_state=project_state,
            manifest_path=project / "outputs" / "results-manifest.json",
            paper_paths=tuple(paper_paths),
            warning_count=warning_count,
        )
    except Exception as exc:
        if manifest_touched:
            atomic_write_json(project / "outputs" / "results-manifest.json", original_manifest)
        if state_touched:
            atomic_write_json(project / "state" / "project-state.yaml", original_state)
        if reasoning_touched:
            restore_reasoning_contract(project, question_id, reasoning_before)
        error_log = run_directory / "error.log"
        error_log.write_text(traceback.format_exc(), encoding="utf-8")
        failure_outputs = [
            {"path": _relative(project, error_log), "kind": "log"},
            *output_files,
        ]
        try:
            registry.update(
                experiment_id,
                status="failed",
                model_name="prediction_pipeline",
                data_version=data_hash,
                metrics={},
                output_files=failure_outputs,
                selected_for_paper=False,
                decision_reason="Pipeline failed; no result was selected.",
                notes=f"{type(exc).__name__}: {exc}",
            )
            registry.write_detail(
                run_directory,
                {
                    "experiment_id": experiment_id,
                    "question_id": question_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "model_name": "prediction_pipeline",
                    "baseline_or_candidate": "candidate",
                    "code_entry": "python -m cumcm_lab.cli prediction run",
                    "code_version": __version__,
                    "data_version": data_hash,
                    "parameters": config,
                    "random_seed": RANDOM_SEED,
                    "runtime_environment": {
                        "pandas": pd.__version__,
                        "numpy": np.__version__,
                    },
                    "solver": None,
                    "status": "failed",
                    "metrics": {},
                    "output_files": failure_outputs,
                    "selected_for_paper": False,
                    "decision_reason": "Pipeline failed; no result was selected.",
                    "notes": f"{type(exc).__name__}: {exc}",
                    "config_file": config_relative,
                    "configuration_hash": configuration_hash,
                    "run_directory": _relative(project, run_directory),
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                    "error_log": _relative(project, error_log),
                    "model_results": [],
                    "project_state": original_state["current_state"],
                    **({"data_hash": data_hash} if data_hash else {}),
                },
            )
        except Exception:
            pass
        raise
