from __future__ import annotations

import math
import unittest
import warnings

from src.cumcm_lab.prediction.metrics import mae, mape, mase, r2, rmse, smape


class MetricTests(unittest.TestCase):
    def test_mae(self) -> None:
        self.assertAlmostEqual(mae([1, 2, 3], [2, 2, 4]), 2 / 3)

    def test_rmse(self) -> None:
        self.assertAlmostEqual(rmse([1, 2, 3], [2, 2, 4]), math.sqrt(2 / 3))

    def test_smape_handles_zero_pair(self) -> None:
        self.assertAlmostEqual(smape([0, 1], [0, 2]), 100 / 3)

    def test_mape_disables_near_zero_actual(self) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.assertIsNone(mape([0, 1], [0.2, 1.1]))
        self.assertTrue(any("disabled" in str(item.message) for item in caught))

    def test_mase_uses_configured_naive_scale(self) -> None:
        value = mase([5, 6], [4, 5], [1, 2, 3, 4], seasonal_period=1)
        self.assertAlmostEqual(value or 0.0, 1.0)

    def test_r2_is_supplementary_and_undefined_for_constant_actual(self) -> None:
        self.assertIsNone(r2([2, 2], [2, 2]))

    def test_length_mismatch_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "lengths differ"):
            mae([1, 2], [1])


if __name__ == "__main__":
    unittest.main()
