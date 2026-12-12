"""Transparent time-series data audit without modifying the source frame."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from ..io.tabular import atomic_write_json


def parse_timestamps(series: pd.Series) -> pd.Series:
    """Read calendar years, YYYYMM and YYYYMMDD codes without interpreting them as epoch ns."""
    if pd.api.types.is_numeric_dtype(series):
        if series.isna().any() or not (series % 1 == 0).all():
            raise ValueError("Numeric dates must be whole years, YYYYMM or YYYYMMDD.")
        digits = series.astype("int64").astype(str)
        for width, fmt in ((4, "%Y"), (6, "%Y%m"), (8, "%Y%m%d")):
            if digits.str.len().eq(width).all():
                return pd.to_datetime(digits, format=fmt, errors="coerce")
        raise ValueError("Use full dates, four-digit years, YYYYMM or YYYYMMDD for the time column.")
    return pd.to_datetime(series, errors="coerce")


def _safe_float(value: float | np.floating[Any]) -> float | None:
    number = float(value)
    return number if math.isfinite(number) else None


def _autocorrelation(values: np.ndarray, lag: int) -> float | None:
    if lag <= 0 or len(values) <= lag + 2:
        return None
    left = values[:-lag]
    right = values[lag:]
    mask = np.isfinite(left) & np.isfinite(right)
    if int(mask.sum()) < 3:
        return None
    left = left[mask]
    right = right[mask]
    if np.std(left) <= 1e-12 or np.std(right) <= 1e-12:
        return None
    return _safe_float(np.corrcoef(left, right)[0, 1])


def _frequency_report(
    timestamps: pd.Series,
    requested_frequency: str,
) -> dict[str, Any]:
    valid = pd.DatetimeIndex(timestamps.dropna().drop_duplicates().sort_values())
    report: dict[str, Any] = {
        "requested": requested_frequency,
        "detected": None,
        "source": "unavailable",
        "regular": None,
        "regularity_ratio": None,
        "missing_time_points_count": None,
        "missing_time_points_preview": [],
    }
    if len(valid) < 3:
        return report
    deltas = np.diff(valid.asi8)
    values, counts = np.unique(deltas, return_counts=True)
    mode_delta = int(values[int(np.argmax(counts))])
    ratio = float(np.max(counts) / len(deltas))
    report["regularity_ratio"] = ratio
    frequency: str | pd.Timedelta
    if requested_frequency != "auto":
        frequency = requested_frequency
        report["source"] = "user"
        report["detected"] = requested_frequency
    else:
        inferred = pd.infer_freq(valid)
        if inferred is not None:
            frequency = inferred
            report["source"] = "pandas_infer_freq"
            report["detected"] = inferred
        else:
            frequency = pd.to_timedelta(mode_delta, unit="ns")
            report["source"] = "modal_interval_candidate"
            report["detected"] = str(frequency)
    try:
        expected = pd.date_range(valid.min(), valid.max(), freq=frequency)
        missing = expected.difference(valid)
        unexpected = valid.difference(expected)
        report["missing_time_points_count"] = int(len(missing))
        report["missing_time_points_preview"] = [
            item.isoformat() for item in missing[:10]
        ]
        report["regular"] = bool(
            len(missing) == 0
            and len(unexpected) == 0
            and len(expected) == len(valid)
        )
    except (TypeError, ValueError):
        report["missing_time_points_count"] = None
        report["regular"] = bool(ratio >= 0.95)
    return report


def _structure_report(
    values: np.ndarray,
    seasonal_period: int | None,
) -> dict[str, Any]:
    finite = values[np.isfinite(values)]
    result: dict[str, Any] = {
        "trend": {"detected": None, "strength": None, "wording": "数据不足以可靠判断"},
        "seasonality": {
            "configured_period": seasonal_period,
            "candidate_period": None,
            "candidate_correlation": None,
            "wording": "未确认季节周期",
        },
        "lag1_autocorrelation": _autocorrelation(values, 1),
        "variance_change_ratio": None,
        "structural_change_score": None,
    }
    if len(finite) < 6:
        return result
    x = np.arange(len(values), dtype=float)
    mask = np.isfinite(values)
    slope = float(np.polyfit(x[mask], values[mask], 1)[0])
    scale = float(np.std(finite))
    strength = abs(slope) * max(len(values) - 1, 1) / max(scale, 1e-12)
    result["trend"] = {
        "detected": bool(strength >= 0.5),
        "strength": strength,
        "slope_per_step": slope,
        "wording": "存在趋势迹象" if strength >= 0.5 else "未见强趋势迹象",
    }

    seasonal_series = values
    if result["trend"]["detected"]:
        intercept = float(np.polyfit(x[mask], values[mask], 1)[1])
        seasonal_series = np.where(mask, values - (slope * x + intercept), np.nan)
    candidate_period = seasonal_period
    candidate_source = "user" if seasonal_period is not None else "automatic_candidate"
    if candidate_period is None:
        upper = min(24, len(seasonal_series) // 3)
        candidates = [
            (lag, _autocorrelation(seasonal_series, lag))
            for lag in range(2, upper + 1)
        ]
        candidates = [(lag, corr) for lag, corr in candidates if corr is not None]
        if candidates:
            candidate_period, candidate_corr = max(candidates, key=lambda item: item[1])
        else:
            candidate_corr = None
    elif int(candidate_period) >= 2 and len(finite) >= 2 * int(candidate_period):
        candidate_corr = _autocorrelation(seasonal_series, int(candidate_period))
    else:
        candidate_corr = None
    if candidate_corr is not None and candidate_corr >= 0.5:
        result["seasonality"] = {
            "configured_period": seasonal_period,
            "candidate_period": int(candidate_period),
            "candidate_correlation": candidate_corr,
            "source": candidate_source,
            "wording": "可能存在周期性，需要进一步验证",
        }

    half = len(finite) // 2
    first = finite[:half]
    second = finite[-half:]
    if len(first) >= 3 and len(second) >= 3:
        first_var = float(np.var(first))
        second_var = float(np.var(second))
        result["variance_change_ratio"] = second_var / max(first_var, 1e-12)
        result["structural_change_score"] = abs(float(np.mean(second) - np.mean(first))) / max(
            scale,
            1e-12,
        )
    return result


def audit_time_series(
    frame: pd.DataFrame,
    *,
    source_path: Path,
    encoding: str,
    time_column: str,
    target_column: str,
    feature_columns: Sequence[str] = (),
    frequency: str = "auto",
    seasonal_period: int | None = None,
) -> dict[str, Any]:
    """Audit time integrity, target quality, structure signals, and leakage risks."""
    required = [time_column, target_column, *feature_columns]
    missing_columns = [column for column in required if column not in frame.columns]
    if missing_columns:
        raise ValueError(f"Missing configured column(s): {', '.join(missing_columns)}")
    work = frame.copy(deep=True)
    times = parse_timestamps(work[time_column])
    target = pd.to_numeric(work[target_column], errors="coerce")
    values = target.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    duplicate_times = int(times.duplicated(keep=False).sum())
    duplicate_records = int(work.duplicated().sum())
    q1, q3 = (np.quantile(finite, [0.25, 0.75]) if len(finite) else (np.nan, np.nan))
    iqr = float(q3 - q1) if len(finite) else math.nan
    outlier_mask = (
        (target < q1 - 1.5 * iqr) | (target > q3 + 1.5 * iqr)
        if len(finite) and iqr > 0
        else pd.Series(False, index=target.index)
    )
    feature_missing = {
        column: int(work[column].isna().sum()) for column in feature_columns
    }
    leakage_signals = [
        column
        for column in feature_columns
        if any(token in column.lower() for token in ("future", "lead", "next", "target"))
    ]
    report: dict[str, Any] = {
        "audit_version": 1,
        "source": {
            "path": str(source_path),
            "encoding": encoding,
            "rows": int(work.shape[0]),
            "columns": [str(item) for item in work.columns],
        },
        "configured_columns": {
            "time": time_column,
            "target": target_column,
            "features": list(feature_columns),
        },
        "time": {
            "invalid_count": int(times.isna().sum()),
            "ordered": bool(times.dropna().is_monotonic_increasing),
            "duplicate_timestamp_rows": duplicate_times,
            "start": times.min().isoformat() if times.notna().any() else None,
            "end": times.max().isoformat() if times.notna().any() else None,
            **_frequency_report(times, frequency),
        },
        "target": {
            "numeric": bool(int(target.notna().sum()) + int(work[target_column].isna().sum()) == len(work)),
            "missing_count": int(target.isna().sum()),
            "zero_count": int(np.sum(finite == 0)),
            "negative_count": int(np.sum(finite < 0)),
            "minimum": _safe_float(np.min(finite)) if len(finite) else None,
            "maximum": _safe_float(np.max(finite)) if len(finite) else None,
            "mean": _safe_float(np.mean(finite)) if len(finite) else None,
            "standard_deviation": _safe_float(np.std(finite)) if len(finite) else None,
            "outlier_count_iqr": int(outlier_mask.sum()),
            "outlier_row_preview": [int(item) for item in work.index[outlier_mask][:10]],
        },
        "records": {
            "duplicate_record_count": duplicate_records,
            "feature_missing_counts": feature_missing,
        },
        "structure": _structure_report(
            pd.DataFrame({"_t": times, "_v": target})
            .sort_values("_t", kind="stable", na_position="last")["_v"]
            .to_numpy(dtype=float)
            if times.notna().any() and not bool(times.dropna().is_monotonic_increasing)
            else values,
            seasonal_period,
        ),
        "leakage": {
            "suspicious_feature_names": leakage_signals,
            "risk": (
                "需要核对特征在预测时点是否真实可用"
                if feature_columns
                else "未配置外生特征"
            ),
        },
        "actions": {
            "automatic_deletion_performed": False,
            "source_modified": False,
            "recommendations": [],
        },
    }
    recommendations = report["actions"]["recommendations"]
    if report["time"]["invalid_count"]:
        recommendations.append("修正或明确处理无法解析的时间值")
    if duplicate_times:
        recommendations.append("核对重复时间并由用户确定聚合或保留规则")
    if report["time"]["missing_time_points_count"]:
        recommendations.append("核对缺失时间点；不得静默补值")
    if report["target"]["missing_count"]:
        recommendations.append("按显式配置处理目标缺失值")
    if report["target"]["outlier_count_iqr"]:
        recommendations.append("核对异常点来源并进行保留/稳健/情景比较")
    if leakage_signals:
        recommendations.append("核对疑似未来或目标衍生特征，排除泄漏")
    return report


def write_audit(report: dict[str, Any], json_path: Path, markdown_path: Path) -> None:
    """Write a structured audit and a human-readable summary."""
    atomic_write_json(json_path, report)
    time = report["time"]
    target = report["target"]
    structure = report["structure"]
    lines = [
        "# 时间序列数据审查",
        "",
        "自动检测只表示迹象，不构成确定统计结论。",
        "",
        "## 文件与字段",
        "",
        f"- 文件：`{report['source']['path']}`",
        f"- 编码：`{report['source']['encoding']}`",
        f"- 行数：{report['source']['rows']}",
        f"- 时间列：`{report['configured_columns']['time']}`",
        f"- 目标列：`{report['configured_columns']['target']}`",
        "",
        "## 时间完整性",
        "",
        f"- 起止：{time['start']} → {time['end']}",
        f"- 原始顺序有序：{time['ordered']}",
        f"- 重复时间行：{time['duplicate_timestamp_rows']}",
        f"- 检测频率：{time['detected']}（来源：{time['source']}）",
        f"- 时间间隔规则：{time['regular']}",
        f"- 缺失时间点：{time['missing_time_points_count']}",
        "",
        "## 目标质量",
        "",
        f"- 缺失：{target['missing_count']}",
        f"- 零值：{target['zero_count']}；负值：{target['negative_count']}",
        f"- IQR 异常点：{target['outlier_count_iqr']}（未自动删除）",
        "",
        "## 结构迹象",
        "",
        f"- 趋势：{structure['trend']['wording']}",
        f"- 周期：{structure['seasonality']['wording']}",
        f"- 一阶自相关：{structure['lag1_autocorrelation']}",
        f"- 方差变化比：{structure['variance_change_ratio']}",
        f"- 结构变化分数：{structure['structural_change_score']}",
        "",
        "## 泄漏与处理建议",
        "",
        f"- 泄漏风险：{report['leakage']['risk']}",
    ]
    for item in report["actions"]["recommendations"]:
        lines.append(f"- {item}")
    if not report["actions"]["recommendations"]:
        lines.append("- 未发现阻止基础回测的明显数据质量问题。")
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
