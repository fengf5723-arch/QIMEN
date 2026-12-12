"""Paper-ready, traceable prediction figures with a non-interactive backend."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd


def _finish(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(path, dpi=300, bbox_inches="tight")
    plt.close()


def generate_prediction_figures(
    *,
    output_directory: Path,
    prefix: str,
    time_values: Sequence[Any],
    target_values: Sequence[float],
    split_time: Any,
    selected_backtest: pd.DataFrame,
    comparison: pd.DataFrame,
    future_times: Sequence[Any],
    future_values: Sequence[float],
    selected_model: str,
    target_name: str,
    unit: str | None,
    language: str = "zh",
) -> list[Path]:
    """Generate the six required figures with stable names."""
    en = language == "en"
    y_label = f"{target_name} ({unit})" if unit else target_name
    paths = {
        "series": output_directory / f"{prefix}-original-series.png",
        "split": output_directory / f"{prefix}-train-test-split.png",
        "backtest": output_directory / f"{prefix}-actual-vs-predicted.png",
        "metrics": output_directory / f"{prefix}-model-metrics.png",
        "residuals": output_directory / f"{prefix}-residuals.png",
        "future": output_directory / f"{prefix}-future-forecast.png",
    }

    plt.figure(figsize=(8, 4.5))
    plt.plot(time_values, target_values, color="#1f77b4", linewidth=1.5)
    plt.title("Observed time series" if en else "原始时间序列")
    plt.xlabel("Time" if en else "时间")
    plt.ylabel(y_label)
    plt.grid(alpha=0.25)
    _finish(paths["series"])

    plt.figure(figsize=(8, 4.5))
    plt.plot(time_values, target_values, color="#4c78a8", linewidth=1.4)
    plt.axvline(split_time, color="#e45756", linestyle="--", label="Latest test origin" if en else "最近一次测试开始时间")
    plt.title("Time-ordered train/test split" if en else "训练集与测试集划分")
    plt.xlabel("Time" if en else "时间")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["split"])

    plot_frame = selected_backtest.sort_values(["row_index", "fold"])
    plt.figure(figsize=(8, 4.5))
    observations = plot_frame.drop_duplicates("row_index")
    plt.plot(
        pd.to_datetime(observations["time"]),
        observations["actual"],
        marker="o",
        markersize=3,
        linewidth=1,
        label="Actual" if en else "实际值",
    )
    # Connect the same lead across origins, never several forecasts of one date.
    lead = plot_frame.groupby("fold").cumcount() + 1
    for step, rows in plot_frame.groupby(lead):
        if lead.max() > 6 and step not in (1, lead.max()):
            continue
        label = f"{selected_model} (lead {step})" if en else f"{selected_model}（提前 {step} 期）"
        plt.plot(pd.to_datetime(rows["time"]), rows["predicted"], marker="x",
                 markersize=4, linewidth=1, label=label)
    plt.title("Out-of-sample actual vs predicted" if en else "回测预测值与实际值")
    plt.xlabel("Time" if en else "时间")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["backtest"])

    metric_frame = comparison.dropna(subset=["rmse"]).sort_values("rmse")
    plt.figure(figsize=(8, 4.5))
    plt.bar(metric_frame["model"], metric_frame["rmse"], color="#72b7b2")
    plt.title("Rolling backtest RMSE by model" if en else "各模型回测误差")
    plt.xlabel("Model" if en else "模型")
    plt.ylabel("RMSE")
    plt.xticks(rotation=30, ha="right")
    plt.grid(axis="y", alpha=0.25)
    _finish(paths["metrics"])

    plt.figure(figsize=(8, 4.5))
    plt.scatter(
        range(len(plot_frame)),
        plot_frame["residual"],
        s=18,
        color="#f58518",
        alpha=0.8,
    )
    plt.axhline(0.0, color="black", linewidth=1)
    plt.title(f"Backtest residuals: {selected_model}" if en else f"{selected_model} 回测残差")
    plt.xlabel("Out-of-sample prediction index" if en else "回测预测序号")
    plt.ylabel(("Residual" if en else "残差") + (f" ({unit})" if unit else ""))
    plt.grid(alpha=0.25)
    _finish(paths["residuals"])

    history_count = min(36, len(time_values))
    plt.figure(figsize=(8, 4.5))
    plt.plot(
        list(time_values)[-history_count:],
        list(target_values)[-history_count:],
        color="#4c78a8",
        label="Observed" if en else "已观测值",
    )
    plt.plot(
        future_times,
        future_values,
        marker="o",
        color="#e45756",
        label="Future prediction" if en else "未来预测",
    )
    plt.title(f"Future forecast: {selected_model}" if en else f"{selected_model} 未来预测")
    plt.xlabel("Time" if en else "时间")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["future"])
    return list(paths.values())
