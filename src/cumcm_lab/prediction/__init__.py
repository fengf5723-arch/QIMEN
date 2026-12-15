"""QIMEN v2.0 time-series forecasting engine (Python API + CLI)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from ..core.io import atomic_write_json, read_json, write_text
from .engine import (
    BASELINE_MODELS, ArimaForecaster, DriftForecaster, ExpSmoothingForecaster, Fold, Forecaster,
    LagRegressorForecaster, MeanForecaster, NaiveForecaster, SeasonalNaiveForecaster,
    align_future_exog, audit_time_series, backtest_model, build_forecaster, check_target_leakage,
    infer_frequency, make_folds, metric_bundle, parse_timestamps, run_forecast, select_model, write_audit,
)

__all__ = [
    "BASELINE_MODELS", "ArimaForecaster", "DriftForecaster", "ExpSmoothingForecaster", "Fold", "Forecaster",
    "LagRegressorForecaster", "MeanForecaster", "NaiveForecaster", "SeasonalNaiveForecaster",
    "align_future_exog", "audit_time_series", "backtest_model", "build_forecaster", "check_target_leakage",
    "infer_frequency", "main", "make_folds", "metric_bundle", "parse_timestamps", "run_forecast", "select_model", "write_audit",
]


def _clean(v: Any) -> Any:
    if hasattr(v, "tolist"): v = v.tolist()
    if isinstance(v, dict): return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return None if (isinstance(v, float) and not math.isfinite(v)) else v


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen prediction", description="Time-series audit, baseline comparison, and forecasting.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="Run leakage-safe backtest and forecast on CSV + optional JSON config.")
    p.add_argument("--data", type=Path); p.add_argument("--config", type=Path)
    p.add_argument("--out", "--output", dest="out", type=Path, default=Path("prediction-output"))
    p.add_argument("--time-col", default=None); p.add_argument("--target-col", default=None); p.add_argument("--horizon", type=int, default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    if args.cmd != "run":
        parser.print_help(); return 0
    try:
        cfg: dict[str, Any] = dict(read_json(args.config)) if args.config else {}
        data_path = args.data or (Path(cfg["data"]) if "data" in cfg else None)
        if data_path is None: raise ValueError("Provide --data <csv> or 'data' in --config.")
        df = pd.read_csv(data_path)
        res = run_forecast(
            df, time_column=args.time_col or cfg.get("time_column") or df.columns[0],
            target_column=args.target_col or cfg.get("target_column") or df.columns[1],
            horizon=int(args.horizon or cfg.get("horizon", 3)), feature_columns=cfg.get("feature_columns", ()),
            future_features=pd.read_csv(cfg["future_features"]) if cfg.get("future_features") else None,
            models=cfg.get("models"), split_method=cfg.get("split_method", "expanding_window"),
            folds=int(cfg.get("folds", 3)), step=int(cfg.get("step", 1)), window_size=cfg.get("window_size"),
            frequency=cfg.get("frequency", "auto"), seasonal_period=cfg.get("seasonal_period"),
            primary_metric=cfg.get("primary_metric", "rmse"), minimum_improvement=float(cfg.get("minimum_improvement", 0.01)),
            missing_strategy=cfg.get("missing_strategy", "report"), lags=int(cfg.get("lags", 4)),
            strict_future_order=bool(cfg.get("strict_future_order", False)),
        )
    except (ValueError, KeyError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr); return 1
    args.out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out / "result.json", _clean(res), allow_nan=False)
    sdf = pd.DataFrame(res["selection"]["ranking"]); sdf.to_csv(args.out / "summary.csv", index=False)
    pd.DataFrame(res["forecast"]).to_csv(args.out / "forecast.csv", index=False)
    write_text(args.out / "summary.md", f"# Prediction Summary (`{res['selected_model']}` vs `{res['baseline_model']}`)\n\n" + sdf.to_string(index=False) + "\n")
    print(json.dumps({"selected_model": res["selected_model"], "baseline_model": res["baseline_model"], "baseline_retained": res["baseline_retained"], "out": str(args.out)}, ensure_ascii=False))
    return 0
