"""Generate deterministic synthetic prediction fixtures for engineering tests only."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
SEED = 20260726


def month_label(start_year: int, start_month: int, offset: int) -> str:
    """Return an ISO first-of-month label."""
    absolute = start_year * 12 + (start_month - 1) + offset
    year, month_zero = divmod(absolute, 12)
    return f"{year:04d}-{month_zero + 1:02d}-01"


def write_rows(path: Path, rows: Iterable[dict[str, object]]) -> None:
    """Write a fixture CSV deterministically."""
    materialized = list(rows)
    if not materialized:
        raise ValueError("Fixture rows cannot be empty.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(materialized[0]))
        writer.writeheader()
        writer.writerows(materialized)


def generate(output_directory: Path) -> list[Path]:
    """Create four clearly labelled synthetic datasets and a manifest."""
    randomizer = random.Random(SEED)
    trend = [
        {
            "date": month_label(2020, 1, index),
            "value": round(20 + 0.8 * index + randomizer.gauss(0, 0.8), 6),
        }
        for index in range(60)
    ]
    seasonal = [
        {
            "date": month_label(2018, 1, index),
            "value": round(
                50
                + 0.55 * index
                + 8 * math.sin(2 * math.pi * index / 12)
                + randomizer.gauss(0, 0.9),
                6,
            ),
        }
        for index in range(72)
    ]
    quality: list[dict[str, object]] = []
    for index in range(30):
        if index == 9:
            continue
        value: object = round(30 + 0.4 * index + randomizer.gauss(0, 0.5), 6)
        if index == 5:
            value = ""
        if index == 20:
            value = 250.0
        quality.append({"date": month_label(2021, 1, index), "value": value})
    quality.insert(8, dict(quality[7]))
    zero_values = [
        {
            "date": month_label(2022, 1, index),
            "value": 0.0 if index % 7 == 0 else round(5 + 0.2 * index, 6),
        }
        for index in range(36)
    ]
    datasets = {
        "synthetic-trend.csv": trend,
        "synthetic-trend-seasonal.csv": seasonal,
        "synthetic-data-quality.csv": quality,
        "synthetic-zero-target.csv": zero_values,
    }
    paths: list[Path] = []
    for filename, rows in datasets.items():
        path = output_directory / filename
        write_rows(path, rows)
        paths.append(path)
    smoke_config = {
        "schema_version": 1,
        "task": {
            "question_id": "Q1",
            "type": "time_series",
            "forecast_horizon": 12,
            "unit": "synthetic_units",
        },
        "data": {
            "file": "data/raw/synthetic-trend-seasonal.csv",
            "time_column": "date",
            "target_column": "value",
            "feature_columns": [],
            "future_feature_file": None,
            "frequency": "MS",
            "seasonal_period": 12,
        },
        "split": {
            "method": "rolling_origin",
            "initial_train_size": 36,
            "test_size": 12,
            "folds": 3,
            "step": 12,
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
                "seasonal_naive",
                "moving_average",
                "linear_trend",
            ],
            "optional": ["holt_winters", "arima"],
            "parameters": {
                "moving_average": {"window": 3},
                "arima": {"order": [1, 1, 0]},
            },
        },
        "selection": {
            "primary_metric": "rmse",
            "secondary_metrics": ["mae", "smape", "mase"],
            "complexity_penalty": True,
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
    config_path = output_directory / "prediction-smoke-config.yaml"
    config_path.write_text(
        json.dumps(smoke_config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    paths.append(config_path)
    manifest = {
        "fixture_notice": "SYNTHETIC TEST DATA - NOT REAL COMPETITION DATA",
        "seed": SEED,
        "generated_at": "2026-07-26T00:00:00+00:00",
        "files": list(datasets),
        "smoke_config": config_path.name,
        "intended_uses": {
            "synthetic-trend.csv": "linear trend without seasonality",
            "synthetic-trend-seasonal.csv": "trend plus fixed period 12",
            "synthetic-data-quality.csv": "missing value, duplicate time, missing time, outlier",
            "synthetic-zero-target.csv": "MAPE zero-value warning",
        },
    }
    manifest_path = output_directory / "fixtures-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    paths.append(manifest_path)
    notice = output_directory / "README.md"
    notice.write_text(
        "# Synthetic prediction fixtures\n\n"
        "These files are deterministic engineering-test data generated with seed "
        f"`{SEED}`. They are not real competition data and must not be cited as "
        "evidence of real forecasting performance.\n",
        encoding="utf-8",
    )
    paths.append(notice)
    return paths


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "evals" / "fixtures")
    return parser.parse_args()


def main() -> int:
    """Generate fixtures and report only real written paths."""
    args = parse_args()
    try:
        generate(args.output_dir.resolve())
    except OSError as exc:
        print(f"[ERROR] {exc}")
        return 1
    print("[OK] Generated 4 synthetic CSV fixtures with seed 20260726.")
    print(f"[OK] Fixture directory: {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
