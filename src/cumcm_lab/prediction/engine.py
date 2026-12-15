"""Compact leakage-free time-series audit, baselines, backtesting, and forecasting engine."""

from __future__ import annotations

import math
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..core.io import atomic_write_json, write_text

try:
    from statsmodels.tsa.ar_model import AutoReg
    from statsmodels.tsa.arima.model import ARIMA
    from statsmodels.tsa.holtwinters import ExponentialSmoothing, Holt, SimpleExpSmoothing
    STATSMODELS_AVAILABLE = True
except ImportError:  # pragma: no cover
    AutoReg = ARIMA = ExponentialSmoothing = Holt = SimpleExpSmoothing = None
    STATSMODELS_AVAILABLE = False

BASELINE_MODELS = {"naive", "drift", "mean", "seasonal_naive"}
_ALIASES = {"last_value": "naive", "historical_mean": "mean"}
_SUSPICIOUS = ("future", "lead", "next", "target")


def normalize_model_name(name: str) -> str:
    return _ALIASES.get(name.strip().lower(), name.strip().lower())


def parse_timestamps(series: pd.Series | Sequence[Any]) -> pd.Series:
    """Safely parse dates: 4/6/8-digit ints become YYYY/YYYYMM/YYYYMMDD, never 1970 epoch ns."""
    s = series.copy() if isinstance(series, pd.Series) else pd.Series(list(series))
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    if pd.api.types.is_bool_dtype(s):
        raise ValueError("Boolean values are not valid timestamps.")
    non_na = s.dropna()
    is_num_obj = s.dtype == object and len(non_na) > 0 and all(isinstance(v, (int, float, np.number)) and not isinstance(v, bool) for v in non_na)
    if pd.api.types.is_numeric_dtype(s) or is_num_obj:
        if len(non_na) == 0:
            return pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
        fv = pd.to_numeric(non_na, errors="coerce")
        if fv.isna().any() or not bool(np.all(np.isfinite(fv))) or not bool((fv % 1 == 0).all()):
            raise ValueError("Numeric dates must be whole years (YYYY), YYYYMM, or YYYYMMDD.")
        digits = fv.astype("int64").astype(str)
        for width, fmt in ((4, "%Y"), (6, "%Y%m"), (8, "%Y%m%d")):
            if bool(digits.str.len().eq(width).all()):
                parsed = pd.to_datetime(digits, format=fmt, errors="coerce")
                if parsed.isna().any():
                    raise ValueError(f"Invalid calendar date(s) in numeric column for {fmt}.")
                out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
                out.loc[non_na.index] = parsed
                return out
        raise ValueError("Numeric time column must use 4-digit years, YYYYMM, or YYYYMMDD.")
    if s.dtype == object and len(non_na) > 0:
        txt = non_na.astype(str).str.strip()
        for width, fmt in ((4, "%Y"), (6, "%Y%m"), (8, "%Y%m%d")):
            if bool(txt.str.fullmatch(rf"\d{{{width}}}").all()):
                out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
                out.loc[non_na.index] = pd.to_datetime(txt, format=fmt, errors="coerce")
                return out
    return pd.to_datetime(s, errors="coerce")


def _to_freq(freq: Any) -> Any:
    try:
        return pd.tseries.frequencies.to_offset(freq)
    except (TypeError, ValueError):
        return pd.to_timedelta(freq)


def _sf(val: Any) -> float | None:
    x = float(val)
    return x if math.isfinite(x) else None


def _autocorr(vals: np.ndarray, lag: int) -> float | None:
    if lag <= 0 or len(vals) <= lag + 2:
        return None
    a, b = vals[:-lag], vals[lag:]
    m = np.isfinite(a) & np.isfinite(b)
    if int(m.sum()) < 3 or float(np.std(a[m])) <= 1e-12 or float(np.std(b[m])) <= 1e-12:
        return None
    return _sf(np.corrcoef(a[m], b[m])[0, 1])


def check_target_leakage(frame: pd.DataFrame, target_column: str, feature_columns: Sequence[str]) -> None:
    """Reject target column included in, identically duplicated by, or future-shifted into feature_columns."""
    tgt = pd.to_numeric(frame[target_column], errors="coerce").to_numpy(dtype=float)
    has_fin = bool(np.isfinite(tgt).any())
    for col in feature_columns:
        if col == target_column:
            raise ValueError(f"Target leakage: target column {col!r} appears in feature_columns.")
        fc = pd.to_numeric(frame[col], errors="coerce").to_numpy(dtype=float)
        if frame[col].equals(frame[target_column]) or (has_fin and len(fc) == len(tgt) and np.allclose(fc, tgt, rtol=1e-12, atol=1e-12, equal_nan=True)):
            raise ValueError(f"Target leakage: feature {col!r} identically duplicates target {target_column!r}.")
        for k in (1, 2, 3):
            if len(tgt) >= k + 5 and np.isfinite(tgt[k:]).all() and np.isfinite(fc[:-k]).all() and float(np.std(tgt[k:])) > 1e-12 and np.allclose(fc[:-k], tgt[k:], rtol=1e-12, atol=1e-12):
                raise ValueError(f"Target leakage: feature {col!r} equals future target shifted by -{k}.")


def infer_frequency(timestamps: pd.Series, requested: str = "auto") -> dict[str, Any]:
    valid = pd.DatetimeIndex(timestamps.dropna().drop_duplicates().sort_values())
    rep: dict[str, Any] = {"requested": requested, "detected": None, "source": "unavailable", "regular": None, "missing_time_points_count": None}
    if len(valid) < 3:
        return rep
    deltas = np.diff(valid.asi8)
    vals, cnts = np.unique(deltas, return_counts=True)
    if requested != "auto":
        freq: str | pd.Timedelta = requested; rep["detected"], rep["source"] = requested, "user"
    elif (inf := pd.infer_freq(valid)) is not None:
        freq, rep["detected"], rep["source"] = inf, inf, "pandas_infer_freq"
    else:
        freq = pd.to_timedelta(int(vals[int(np.argmax(cnts))]), unit="ns")
        rep["detected"], rep["source"] = str(freq), "modal_interval"
    try:
        exp = pd.date_range(valid.min(), valid.max(), freq=freq)
        miss = exp.difference(valid)
        rep["missing_time_points_count"] = int(len(miss))
        rep["regular"] = bool(len(miss) == 0 and len(exp) == len(valid) and len(valid.difference(exp)) == 0)
    except (TypeError, ValueError):
        rep["regular"] = bool(float(np.max(cnts) / len(deltas)) >= 0.95)
    return rep


def audit_time_series(frame: pd.DataFrame, *, time_column: str, target_column: str, feature_columns: Sequence[str] = (), frequency: str = "auto", seasonal_period: int | None = None, reject_leakage: bool = True) -> dict[str, Any]:
    """Audit timestamp integrity, target quality, structure signals, and leakage risks."""
    missing = [c for c in [time_column, target_column, *feature_columns] if c not in frame.columns]
    if missing: raise ValueError(f"Missing column(s): {', '.join(missing)}")
    if reject_leakage and feature_columns: check_target_leakage(frame, target_column, feature_columns)
    times, target = parse_timestamps(frame[time_column]), pd.to_numeric(frame[target_column], errors="coerce")
    vals = target.to_numpy(dtype=float); fin = vals[np.isfinite(vals)]
    ordered = bool(times.dropna().is_monotonic_increasing)
    sv = pd.DataFrame({"_t": times, "_v": target}).sort_values("_t", kind="stable")["_v"].to_numpy(float) if (times.notna().any() and not ordered) else vals
    t_det, t_str = False, None
    if len(fin) >= 6:
        idx, m = np.arange(len(sv), dtype=float), np.isfinite(sv)
        t_str = abs(float(np.polyfit(idx[m], sv[m], 1)[0])) * max(len(sv) - 1, 1) / max(float(np.std(fin)), 1e-12)
        t_det = bool(t_str >= 0.5)
    q1, q3 = (np.quantile(fin, [0.25, 0.75]) if len(fin) else (np.nan, np.nan))
    iqr = float(q3 - q1) if len(fin) else math.nan
    out_n = int(((target < q1 - 1.5 * iqr) | (target > q3 + 1.5 * iqr)).sum()) if (len(fin) and iqr > 0) else 0
    return {
        "rows": int(len(frame)),
        "time": {"invalid_count": int(times.isna().sum()), "ordered": ordered, "duplicate_timestamp_rows": int(times.duplicated(keep=False).sum()), "start": times.min().isoformat() if times.notna().any() else None, "end": times.max().isoformat() if times.notna().any() else None, **infer_frequency(times, frequency)},
        "target": {"missing_count": int(target.isna().sum()), "zero_count": int(np.sum(fin == 0)), "negative_count": int(np.sum(fin < 0)), "mean": _sf(np.mean(fin)) if len(fin) else None, "std": _sf(np.std(fin)) if len(fin) else None, "outlier_count_iqr": out_n},
        "structure": {"trend_detected": t_det, "trend_strength": t_str, "lag1_autocorrelation": _autocorr(sv, 1), "seasonal_period": seasonal_period, "seasonal_autocorrelation": _autocorr(sv, int(seasonal_period)) if (seasonal_period and seasonal_period >= 2) else None},
        "leakage": {"suspicious_feature_names": [c for c in feature_columns if any(t in c.lower() for t in _SUSPICIOUS)], "target_in_features": target_column in feature_columns},
    }


def align_future_exog(future_frame: pd.DataFrame, *, time_column: str, feature_columns: Sequence[str], future_times: pd.DatetimeIndex, strict_order: bool = False) -> np.ndarray:
    """Strictly align future exogenous features to forecast timestamps; reject missing/dup/misaligned dates."""
    missing = [c for c in [time_column, *feature_columns] if c not in future_frame.columns]
    if missing: raise ValueError(f"Future feature table missing column(s): {', '.join(missing)}")
    dates = pd.DatetimeIndex(parse_timestamps(future_frame[time_column]))
    if dates.hasnans or not dates.is_unique or len(dates) != len(future_times) or not bool(future_times.isin(dates).all()):
        raise ValueError("Future feature dates must match every forecast timestamp exactly once (no missing, duplicate, or misaligned dates).")
    if strict_order and not dates.equals(future_times):
        raise ValueError("Future feature timestamps are out of chronological order.")
    vals = future_frame.set_index(dates).loc[future_times, list(feature_columns)].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    if not bool(np.all(np.isfinite(vals))): raise ValueError("Future feature table contains missing or non-numeric values.")
    return vals


def write_audit(report: dict[str, Any], json_path: Path, markdown_path: Path) -> None:
    atomic_write_json(json_path, report)
    t, tgt = report["time"], report["target"]
    write_text(markdown_path, f"# Time-Series Audit\n- Rows: {report['rows']} | {t['start']} -> {t['end']} | Freq: {t['detected']}\n- Ordered: {t['ordered']} | Dup times: {t['duplicate_timestamp_rows']} | Target missing: {tgt['missing_count']}\n")


def metric_bundle(actual: Iterable[float], predicted: Iterable[float], *, insample: Iterable[float] | None = None, seasonal_period: int | None = None) -> dict[str, float | int | None]:
    """Compute MAE, RMSE, sMAPE, MAPE (None near zero), R2, and MASE."""
    a, p = np.asarray(list(actual), float), np.asarray(list(predicted), float)
    if a.ndim != 1 or p.ndim != 1 or len(a) != len(p): raise ValueError("actual/predicted must be equal-length 1D.")
    a_ok, p_ok = np.isfinite(a), np.isfinite(p)
    if int(np.sum(a_ok & ~p_ok)) > 0: raise ValueError("Non-finite prediction on finite actual target.")
    m = a_ok & p_ok
    if not np.any(m): raise ValueError("No finite actual/predicted pairs.")
    a, p = a[m], p[m]; err = a - p
    mae_v, rmse_v = float(np.mean(np.abs(err))), float(np.sqrt(np.mean(err * err)))
    den = np.abs(a) + np.abs(p)
    smape_v = float(100.0 * np.mean(np.where(den > 1e-12, 2.0 * np.abs(err) / np.where(den > 1e-12, den, 1.0), 0.0)))
    mape_v = None if bool(np.any(np.abs(a) <= 1e-8)) else float(100.0 * np.mean(np.abs(err / a)))
    ss_tot = float(np.sum((a - np.mean(a)) ** 2))
    r2_v = None if (len(a) < 2 or ss_tot <= 1e-12) else float(1.0 - float(np.sum(err * err)) / ss_tot)
    mase_v: float | None = None
    if insample is not None:
        ins = np.asarray(list(insample), float); ins = ins[np.isfinite(ins)]; per = max(1, int(seasonal_period or 1))
        if len(ins) > per and (sc := float(np.mean(np.abs(ins[per:] - ins[:-per])))) > 1e-12: mase_v = mae_v / sc
    return {"mae": mae_v, "rmse": rmse_v, "smape": smape_v, "mape": mape_v, "r2": r2_v, "mase": mase_v, "valid_count": int(len(a))}


def _cy(y: Sequence[float] | np.ndarray, n_min: int = 1) -> np.ndarray:
    a = np.asarray(y, float).reshape(-1)
    if len(a) < n_min or not bool(np.all(np.isfinite(a))): raise ValueError(f"Need >= {n_min} finite target observations.")
    return a


class Forecaster:
    name, complexity, supports_exogenous = "base", 0, False
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "Forecaster": raise NotImplementedError
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray: raise NotImplementedError


class NaiveForecaster(Forecaster):
    name, complexity = "naive", 0
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "NaiveForecaster": self._v = float(_cy(y, 1)[-1]); return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray: return np.full(horizon, self._v, float)


class MeanForecaster(Forecaster):
    name, complexity = "mean", 0
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "MeanForecaster": self._v = float(np.mean(_cy(y, 1))); return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray: return np.full(horizon, self._v, float)


class DriftForecaster(Forecaster):
    name, complexity = "drift", 1
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "DriftForecaster":
        v = _cy(y, 2); self._last, self._slope = float(v[-1]), float((v[-1] - v[0]) / (len(v) - 1)); return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray:
        return self._last + self._slope * np.arange(1, horizon + 1, dtype=float)


class SeasonalNaiveForecaster(Forecaster):
    name, complexity = "seasonal_naive", 1
    def __init__(self, seasonal_period: int) -> None:
        if seasonal_period < 2: raise ValueError("seasonal_naive requires seasonal_period >= 2.")
        self.seasonal_period = int(seasonal_period)
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "SeasonalNaiveForecaster":
        self._s = _cy(y, self.seasonal_period)[-self.seasonal_period:].copy(); return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray:
        return self._s[np.arange(horizon) % self.seasonal_period].astype(float)


class ExpSmoothingForecaster(Forecaster):
    complexity = 3
    def __init__(self, kind: str = "holt", seasonal_period: int | None = None) -> None:
        if kind == "holt_winters" and (not seasonal_period or seasonal_period < 2): raise ValueError("holt_winters requires seasonal_period >= 2.")
        self.name, self.seasonal_period = kind, seasonal_period
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "ExpSmoothingForecaster":
        if not STATSMODELS_AVAILABLE: raise RuntimeError("statsmodels not installed.")
        v = _cy(y, 2 * int(self.seasonal_period) if (self.name == "holt_winters" and self.seasonal_period) else 4)
        if self.name == "exponential_smoothing": self._r = SimpleExpSmoothing(v, initialization_method="estimated").fit(optimized=True)
        elif self.name == "holt": self._r = Holt(v, damped_trend=True, initialization_method="estimated").fit(optimized=True)
        else: self._r = ExponentialSmoothing(v, trend="add", seasonal="add", seasonal_periods=self.seasonal_period, initialization_method="estimated").fit(optimized=True)
        return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray: return np.asarray(self._r.forecast(horizon), float)


class ArimaForecaster(Forecaster):
    complexity = 4
    def __init__(self, kind: str = "arima", *, lags: int = 3, order: tuple[int, int, int] = (1, 1, 0)) -> None:
        self.name, self.lags, self.order, self.supports_exogenous = kind, int(lags), order, (kind == "arimax")
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "ArimaForecaster":
        if not STATSMODELS_AVAILABLE: raise RuntimeError("statsmodels not installed.")
        if self.name == "ar":
            v = _cy(y, max(8, 2 * self.lags + 2)); self._r, self._n, self._ew = AutoReg(v, lags=self.lags, old_names=False, trend="ct").fit(), len(v), 0
        else:
            v = _cy(y, 12); ex = np.asarray(exog, float) if (self.supports_exogenous and exog is not None) else None
            self._ew, self._r = (0 if ex is None else int(ex.shape[1])), ARIMA(v, exog=ex, order=self.order).fit()
        return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray:
        if self.name == "ar": return np.asarray(self._r.predict(start=self._n, end=self._n + horizon - 1, dynamic=False), float)
        ex = np.asarray(exog_future, float) if self._ew else None
        if self._ew and (ex is None or ex.shape != (horizon, self._ew)): raise ValueError("Future exogenous shape mismatch.")
        return np.asarray(self._r.forecast(steps=horizon, exog=ex), float)


class LagRegressorForecaster(Forecaster):
    complexity, supports_exogenous = 4, True
    def __init__(self, kind: str = "ridge", *, lags: int = 4, seed: int = 20260726) -> None:
        self.name, self.lags = kind, int(lags)
        m_map: dict[str, Any] = {"ridge": make_pipeline(StandardScaler(), Ridge(alpha=1.0)), "random_forest": RandomForestRegressor(n_estimators=100, random_state=seed, n_jobs=1), "gradient_boosting": GradientBoostingRegressor(n_estimators=80, max_depth=3, random_state=seed)}
        if kind not in m_map: raise ValueError(f"Unsupported ML forecaster: {kind}")
        self._m = m_map[kind]
    def fit(self, y: np.ndarray, exog: np.ndarray | None = None) -> "LagRegressorForecaster":
        v, ex = _cy(y, self.lags + 4), (None if exog is None else np.asarray(exog, float))
        X = np.asarray([[float(v[t - k]) for k in range(1, self.lags + 1)] + ([] if ex is None else [float(z) for z in ex[t]]) for t in range(self.lags, len(v))], float)
        self._m.fit(X, v[self.lags:]); self._hist, self._ew = v.tolist(), (0 if ex is None else int(ex.shape[1])); return self
    def predict(self, horizon: int, exog_future: np.ndarray | None = None) -> np.ndarray:
        ex = np.asarray(exog_future, float) if self._ew else None
        if self._ew and (ex is None or ex.shape != (horizon, self._ew)): raise ValueError("Future exogenous shape mismatch.")
        hist, out = list(self._hist), []
        for s in range(horizon):
            row = np.asarray([float(hist[-k]) for k in range(1, self.lags + 1)] + ([] if ex is None else [float(z) for z in ex[s]]), float).reshape(1, -1)
            val = float(self._m.predict(row)[0]); out.append(val); hist.append(val)
        return np.asarray(out, float)


def build_forecaster(name: str, *, seasonal_period: int | None = None, lags: int = 4, arima_order: tuple[int, int, int] = (1, 1, 0), seed: int = 20260726) -> Forecaster:
    norm = normalize_model_name(name)
    if norm == "naive": return NaiveForecaster()
    if norm == "mean": return MeanForecaster()
    if norm == "drift": return DriftForecaster()
    if norm == "seasonal_naive":
        if seasonal_period is None: raise ValueError("seasonal_naive requires seasonal_period >= 2.")
        return SeasonalNaiveForecaster(int(seasonal_period))
    if norm in {"exponential_smoothing", "holt", "holt_winters"}: return ExpSmoothingForecaster(norm, seasonal_period=seasonal_period)
    if norm in {"ar", "arima", "arimax"}: return ArimaForecaster(norm, lags=lags, order=arima_order)
    if norm in {"ridge", "random_forest", "gradient_boosting"}: return LagRegressorForecaster(norm, lags=lags, seed=seed)
    raise ValueError(f"Unknown model: {name!r}")


@dataclass(frozen=True)
class Fold:
    fold: int; train_start: int; train_end: int; test_start: int; test_end: int


def make_folds(length: int, *, method: str = "expanding_window", forecast_horizon: int = 1, folds: int = 3, step: int = 1, initial_train_size: int | None = None, test_size: int | None = None, window_size: int | None = None, minimum_train_size: int = 6) -> list[Fold]:
    size = int(test_size or forecast_horizon)
    if length < 2 or size < 1 or folds < 1 or step < 1: raise ValueError("Invalid fold settings.")
    if method == "holdout":
        if length - size < minimum_train_size: raise ValueError("Insufficient length for holdout.")
        return [Fold(1, 0, length - size, length - size, length)]
    if method not in {"expanding_window", "rolling_origin", "sliding_window"}: raise ValueError(f"Unsupported split method: {method!r}")
    init = (length - size - step * (folds - 1)) if initial_train_size is None else int(initial_train_size)
    if init < minimum_train_size: raise ValueError(f"Insufficient history ({length}) for {folds} folds.")
    out: list[Fold] = []
    for i in range(folds):
        ts, te = init + i * step, init + i * step + size
        if te > length: raise ValueError(f"Fold {i + 1} exceeds length {length}.")
        if method == "sliding_window" or (method == "rolling_origin" and window_size is not None):
            if window_size is None or int(window_size) < minimum_train_size: raise ValueError(f"{method} requires window_size >= minimum_train_size.")
            tr0 = max(0, ts - int(window_size))
        else:
            tr0 = 0
        if ts - tr0 < minimum_train_size: raise ValueError(f"Fold {i + 1} training window too small.")
        out.append(Fold(i + 1, tr0, ts, ts, te))
    return out


def _causal_fold(y: np.ndarray, exog: np.ndarray | None, fold: Fold, missing_strategy: str) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    tr_y, te_y = y[fold.train_start:fold.train_end].copy(), y[fold.test_start:fold.test_end].copy()
    if np.isnan(tr_y).any():
        if missing_strategy != "forward_fill": raise ValueError("Missing values in training target.")
        tr_y = pd.Series(tr_y).ffill().to_numpy(float)
        if not bool(np.all(np.isfinite(tr_y))): raise ValueError("Leading NaNs cannot be forward-filled.")
    if exog is None: return tr_y, te_y, None, None
    tr_x, te_x = exog[fold.train_start:fold.train_end].copy(), exog[fold.test_start:fold.test_end].copy()
    if np.isnan(tr_x).any() or np.isnan(te_x).any():
        if missing_strategy != "forward_fill": raise ValueError("Missing values in exogenous features.")
        tr_x = pd.DataFrame(tr_x).ffill().to_numpy(float)
        if not bool(np.all(np.isfinite(tr_x))): raise ValueError("Leading exogenous NaNs cannot be forward-filled.")
        te_x = np.where(np.isnan(te_x), tr_x[-1:], te_x)
    return tr_y, te_y, tr_x, te_x


def backtest_model(model_name: str, *, y: np.ndarray, times: pd.DatetimeIndex, folds: Sequence[Fold], exog: np.ndarray | None = None, seasonal_period: int | None = None, lags: int = 4, missing_strategy: str = "report", seed: int = 20260726) -> dict[str, Any]:
    norm = normalize_model_name(model_name)
    probe = build_forecaster(norm, seasonal_period=seasonal_period, lags=lags, seed=seed)
    res: dict[str, Any] = {"model": norm, "is_baseline": norm in BASELINE_MODELS, "complexity": probe.complexity, "status": "running", "folds": [], "metrics": {}, "error": None}
    all_a, all_p, rmses = [], [], []
    try:
        for fold in folds:
            m = build_forecaster(norm, seasonal_period=seasonal_period, lags=lags, seed=seed)
            tr_y, te_y, tr_x, te_x = _causal_fold(y, exog, fold, missing_strategy)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore"); m.fit(tr_y, tr_x); pred = np.asarray(m.predict(len(te_y), te_x), float)
            if pred.shape != (len(te_y),) or not bool(np.all(np.isfinite(pred))): raise ValueError("Invalid/non-finite predictions.")
            fm = metric_bundle(te_y, pred, insample=tr_y, seasonal_period=seasonal_period)
            if fm["rmse"] is not None: rmses.append(float(fm["rmse"]))
            res["folds"].append({**asdict(fold), "train_size": len(tr_y), "metrics": fm})
            for av, pv in zip(te_y, pred, strict=True):
                if math.isfinite(float(av)): all_a.append(float(av)); all_p.append(float(pv))
        ft, _, _, _ = _causal_fold(y, exog, folds[0], missing_strategy)
        res["metrics"] = metric_bundle(all_a, all_p, insample=ft, seasonal_period=seasonal_period)
        res["fold_rmse_mean"], res["fold_rmse_std"] = (float(np.mean(rmses)), float(np.std(rmses))) if rmses else (None, None)
        res["status"] = "succeeded"
    except Exception as exc:
        res["status"], res["error"] = "failed", f"{type(exc).__name__}: {exc}"
    return res


def select_model(results: Sequence[dict[str, Any]], *, primary_metric: str = "rmse", minimum_improvement: float = 0.01) -> dict[str, Any]:
    if primary_metric not in {"rmse", "mae", "smape", "mape", "mase", "r2"}:
        raise ValueError(f"Unsupported primary_metric: {primary_metric!r}")
    sgn = -1.0 if primary_metric == "r2" else 1.0
    _raw = lambda r: float(x) if isinstance((x := r.get("metrics", {}).get(primary_metric)), (int, float)) and math.isfinite(float(x)) else None
    _key = lambda r: (sgn * float(v) if (v := _raw(r)) is not None else math.inf)
    ok = [r for r in results if r.get("status") == "succeeded" and _raw(r) is not None]
    if not ok: raise ValueError("No forecasting model succeeded.")
    bases = [r for r in ok if r.get("is_baseline")]
    if not bases: raise ValueError("At least one simple baseline must succeed.")
    best_b = min(bases, key=lambda r: (_key(r), r["complexity"], r["model"]))
    ranked = sorted(ok, key=lambda r: (_key(r), r["complexity"], r["model"]))
    raw_b, bv, mv = ranked[0], float(_raw(best_b)), float(_raw(ranked[0]))  # type: ignore[arg-type]
    gain = (mv - bv) if primary_metric == "r2" else (bv - mv)
    denom = max(abs(bv), 1.0) if primary_metric == "r2" else abs(bv)
    improv = (gain / denom) if denom > 1e-12 else (0.0 if gain >= -1e-12 else -1.0)
    retain = (not raw_b["is_baseline"]) and (improv < float(minimum_improvement) or gain <= 1e-12)
    sel = best_b if retain else raw_b
    sv = float(_raw(sel))  # type: ignore[arg-type]
    ranking = [{"rank": i + 1, "model": r["model"], "is_baseline": r["is_baseline"], "primary_metric": float(_raw(r)), "relative_improvement_vs_baseline": (((float(_raw(r)) - bv) if primary_metric == "r2" else (bv - float(_raw(r)))) / denom if denom > 1e-12 else 0.0), **r["metrics"]} for i, r in enumerate(ranked)]  # type: ignore[arg-type]
    return {"selected_model": sel["model"], "baseline_model": best_b["model"], "baseline_retained": bool(retain or sel["is_baseline"]), "primary_metric": primary_metric, "baseline_metric": bv, "selected_metric": sv, "relative_improvement": (((sv - bv) if primary_metric == "r2" else (bv - sv)) / denom if denom > 1e-12 else 0.0), "ranking": ranking, "failed_models": [{"model": r["model"], "error": r["error"]} for r in results if r.get("status") != "succeeded"]}


def run_forecast(
    frame: pd.DataFrame, *, time_column: str, target_column: str, horizon: int = 3,
    feature_columns: Sequence[str] = (), future_features: pd.DataFrame | None = None,
    models: Sequence[str] | None = None, split_method: str = "expanding_window",
    folds: int = 3, step: int = 1, window_size: int | None = None, frequency: str = "auto",
    seasonal_period: int | None = None, primary_metric: str = "rmse",
    minimum_improvement: float = 0.01, missing_strategy: str = "report",
    lags: int = 4, strict_future_order: bool = False, seed: int = 20260726,
) -> dict[str, Any]:
    """Audit, backtest baselines vs candidates, fit final model with consistent window, and forecast."""
    if horizon < 1: raise ValueError("horizon must be >= 1.")
    audit = audit_time_series(frame, time_column=time_column, target_column=target_column, feature_columns=feature_columns, frequency=frequency, seasonal_period=seasonal_period, reject_leakage=True)
    work = frame.copy(deep=True); work[time_column] = parse_timestamps(work[time_column])
    if work[time_column].isna().any() or work[time_column].duplicated().any(): raise ValueError("Time column has unparseable or duplicate timestamps.")
    work[target_column] = pd.to_numeric(work[target_column], errors="coerce")
    for c in feature_columns: work[c] = pd.to_numeric(work[c], errors="coerce")
    work = work.sort_values(time_column, kind="stable").reset_index(drop=True)
    times, y = pd.DatetimeIndex(work[time_column]), work[target_column].to_numpy(float)
    exog = work[list(feature_columns)].to_numpy(float) if feature_columns else None
    if missing_strategy == "report" and (np.isnan(y).any() or (exog is not None and np.isnan(exog).any())):
        raise ValueError("Missing values present; clean data or set missing_strategy='forward_fill'.")
    fold_list = make_folds(len(y), method=split_method, forecast_horizon=horizon, folds=folds, step=step, window_size=window_size, minimum_train_size=max(6, 2 * int(seasonal_period)) if seasonal_period else 6)
    req_base = ["naive", "drift", "mean"] + (["seasonal_naive"] if (seasonal_period and seasonal_period >= 2) else [])
    cands = list(models) if models is not None else ["ridge", "exponential_smoothing", "holt", "ar", "arima", "random_forest"]
    results = [backtest_model(m, y=y, times=times, folds=fold_list, exog=exog, seasonal_period=seasonal_period, lags=lags, missing_strategy=missing_strategy, seed=seed) for m in list(dict.fromkeys(normalize_model_name(m) for m in [*req_base, *cands]))]
    sel = select_model(results, primary_metric=primary_metric, minimum_improvement=minimum_improvement)
    sel_name = sel["selected_model"]
    fit_w = min(len(y), int(window_size)) if (split_method in {"sliding_window", "rolling_origin"} and window_size is not None) else len(y)
    fit_y, fit_x = y[-fit_w:].copy(), (exog[-fit_w:].copy() if exog is not None else None)
    if missing_strategy == "forward_fill":
        fit_y = pd.Series(fit_y).ffill().to_numpy(float)
        if fit_x is not None: fit_x = pd.DataFrame(fit_x).ffill().to_numpy(float)
    final_m = build_forecaster(sel_name, seasonal_period=seasonal_period, lags=lags, seed=seed)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore"); final_m.fit(fit_y, fit_x)
    freq = frequency if frequency != "auto" else audit["time"].get("detected")
    if not freq: raise ValueError("Cannot infer frequency for future timestamps; set frequency explicitly.")
    f_times = pd.date_range(start=times[-1], periods=horizon + 1, freq=_to_freq(freq))[1:]
    f_exog: np.ndarray | None = None
    if feature_columns and (future_features is not None or final_m.supports_exogenous):
        if future_features is None: raise ValueError(f"Selected model {sel_name!r} needs future_features.")
        f_exog = align_future_exog(future_features, time_column=time_column, feature_columns=feature_columns, future_times=f_times, strict_order=strict_future_order)
    preds = final_m.predict(horizon, f_exog)
    return {"selected_model": sel_name, "baseline_model": sel["baseline_model"], "baseline_retained": sel["baseline_retained"], "split_method": split_method, "final_fit_window_size": int(len(fit_y)), "selection": sel, "audit": audit, "forecast": [{"step": i + 1, "time": ts.isoformat(), "predicted": float(v)} for i, (ts, v) in enumerate(zip(f_times, preds, strict=True))], "backtest_models": results}
