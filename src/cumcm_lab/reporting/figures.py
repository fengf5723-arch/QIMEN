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
    plt.savefig(path, dpi=180, bbox_inches="tight")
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
) -> list[Path]:
    """Generate the six required figures with stable names."""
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
    plt.title("Observed time series")
    plt.xlabel("Time")
    plt.ylabel(y_label)
    plt.grid(alpha=0.25)
    _finish(paths["series"])

    plt.figure(figsize=(8, 4.5))
    plt.plot(time_values, target_values, color="#4c78a8", linewidth=1.4)
    plt.axvline(split_time, color="#e45756", linestyle="--", label="Latest test origin")
    plt.title("Time-ordered train/test split")
    plt.xlabel("Time")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["split"])

    plot_frame = selected_backtest.sort_values(["row_index", "fold"])
    plt.figure(figsize=(8, 4.5))
    plt.plot(
        pd.to_datetime(plot_frame["time"]),
        plot_frame["actual"],
        marker="o",
        markersize=3,
        linewidth=1,
        label="Actual",
    )
    plt.plot(
        pd.to_datetime(plot_frame["time"]),
        plot_frame["predicted"],
        marker="x",
        markersize=3,
        linewidth=1,
        label=f"Backtest: {selected_model}",
    )
    plt.title("Out-of-sample actual vs predicted")
    plt.xlabel("Time")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["backtest"])

    metric_frame = comparison.dropna(subset=["rmse"]).sort_values("rmse")
    plt.figure(figsize=(8, 4.5))
    plt.bar(metric_frame["model"], metric_frame["rmse"], color="#72b7b2")
    plt.title("Rolling backtest RMSE by model")
    plt.xlabel("Model")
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
    plt.title(f"Backtest residuals: {selected_model}")
    plt.xlabel("Out-of-sample prediction index")
    plt.ylabel(f"Residual ({unit})" if unit else "Residual")
    plt.grid(alpha=0.25)
    _finish(paths["residuals"])

    history_count = min(36, len(time_values))
    plt.figure(figsize=(8, 4.5))
    plt.plot(
        list(time_values)[-history_count:],
        list(target_values)[-history_count:],
        color="#4c78a8",
        label="Observed",
    )
    plt.plot(
        future_times,
        future_values,
        marker="o",
        color="#e45756",
        label="Future prediction",
    )
    plt.title(f"Future forecast: {selected_model}")
    plt.xlabel("Time")
    plt.ylabel(y_label)
    plt.legend()
    plt.grid(alpha=0.25)
    _finish(paths["future"])
    return list(paths.values())
