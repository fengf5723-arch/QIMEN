from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.prediction.baselines import (
    DriftForecaster,
    HistoricalMeanForecaster,
    LastValueForecaster,
    LinearTrendForecaster,
    MovingAverageForecaster,
    SeasonalNaiveForecaster,
)


class BaselineTests(unittest.TestCase):
    def test_last_value(self) -> None:
        prediction = LastValueForecaster().fit(np.array([1.0, 2.0, 4.0])).predict(3)
        np.testing.assert_allclose(prediction, [4, 4, 4])

    def test_historical_mean(self) -> None:
        prediction = HistoricalMeanForecaster().fit(np.array([1.0, 2.0, 3.0])).predict(2)
        np.testing.assert_allclose(prediction, [2, 2])

    def test_drift(self) -> None:
        prediction = DriftForecaster().fit(np.array([1.0, 2.0, 3.0])).predict(2)
        np.testing.assert_allclose(prediction, [4, 5])

    def test_seasonal_naive_cycles_latest_period(self) -> None:
        prediction = SeasonalNaiveForecaster(3).fit(
            np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        ).predict(5)
        np.testing.assert_allclose(prediction, [4, 5, 6, 4, 5])

    def test_moving_average_is_recursive(self) -> None:
        prediction = MovingAverageForecaster(2).fit(np.array([1.0, 3.0, 5.0])).predict(2)
        np.testing.assert_allclose(prediction, [4.0, 4.5])

    def test_linear_trend_extrapolates(self) -> None:
        prediction = LinearTrendForecaster().fit(np.arange(1, 9, dtype=float)).predict(2)
        np.testing.assert_allclose(prediction, [9, 10], atol=1e-10)

    def test_seasonal_naive_requires_period_history(self) -> None:
        with self.assertRaisesRegex(ValueError, "at least"):
            SeasonalNaiveForecaster(4).fit(np.array([1.0, 2.0, 3.0]))


if __name__ == "__main__":
    unittest.main()
