from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from src.cumcm_lab.prediction.backtesting import backtest_model, make_folds
from src.cumcm_lab.prediction.baselines import LastValueForecaster
from src.cumcm_lab.prediction.selection import select_model


class BacktestingTests(unittest.TestCase):
    def test_rolling_origin_never_uses_future_rows(self) -> None:
        folds = make_folds(
            30,
            method="rolling_origin",
            forecast_horizon=3,
            folds=4,
            step=1,
        )
        self.assertEqual(len(folds), 4)
        for fold in folds:
            self.assertLessEqual(fold.train_end, fold.test_start)
            self.assertEqual(fold.train_end, fold.test_start)
            self.assertLess(fold.test_start, fold.test_end)
        self.assertTrue(
            all(left.test_start < right.test_start for left, right in zip(folds, folds[1:]))
        )

    def test_sliding_window_keeps_fixed_history(self) -> None:
        folds = make_folds(
            30,
            method="sliding_window",
            forecast_horizon=2,
            folds=3,
            step=2,
            window_size=12,
        )
        self.assertTrue(all(fold.train_end - fold.train_start == 12 for fold in folds))

    def test_short_training_windows_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "too short|leave only"):
            make_folds(
                10,
                method="rolling_origin",
                forecast_horizon=4,
                folds=4,
                minimum_train_size=8,
            )

    def test_backtest_records_time_ranges_and_metrics(self) -> None:
        y = np.arange(1, 25, dtype=float)
        times = pd.date_range("2024-01-01", periods=len(y), freq="D")
        folds = make_folds(
            len(y),
            method="holdout",
            forecast_horizon=4,
        )
        result = backtest_model(
            LastValueForecaster,
            y=y,
            times=times,
            folds=folds,
            seasonal_period=None,
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(result["predictions"]), 4)
        self.assertGreater(result["metrics"]["rmse"], 0)

    def test_selection_retains_baseline_when_complex_gain_is_too_small(self) -> None:
        common_predictions = [{"residual": -1.0}, {"residual": 1.0}]
        results = [
            {
                "model": "last_value",
                "status": "succeeded",
                "metrics": {"rmse": 10.0, "mae": 8.0, "smape": 9.0},
                "complexity": 0,
                "parameter_count": 1,
                "requires_extra_dependency": False,
                "stability": {"fold_rmse_mean": 10.0, "fold_rmse_std": 0.1},
                "predictions": common_predictions,
                "warnings": [],
            },
            {
                "model": "candidate",
                "status": "succeeded",
                "metrics": {"rmse": 9.95, "mae": 7.9, "smape": 8.9},
                "complexity": 3,
                "parameter_count": 10,
                "requires_extra_dependency": True,
                "stability": {"fold_rmse_mean": 9.95, "fold_rmse_std": 0.1},
                "predictions": common_predictions,
                "warnings": [],
            },
        ]
        selection = select_model(
            results,
            primary_metric="rmse",
            secondary_metrics=["mae", "smape"],
            minimum_improvement=0.01,
            complexity_penalty=False,
        )
        self.assertEqual(selection["selected_model"], "last_value")
        self.assertTrue(selection["retention_rule_applied"])
        self.assertIn("fold_stability", selection["selection_criteria"])
        self.assertIn("selection_score", selection["ranking"][0])


if __name__ == "__main__":
    unittest.main()
