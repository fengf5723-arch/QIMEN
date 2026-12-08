from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.reporting.statistics_outputs import estimate_density_curve


class StatisticsReportingTests(unittest.TestCase):
    def test_density_curve_is_finite_nonnegative_and_controlled(self) -> None:
        values = np.asarray([-1.2, -0.5, -0.1, 0.0, 0.4, 0.9, 1.5])
        grid, density = estimate_density_curve(values, points=80)
        self.assertEqual(grid.shape, (80,))
        self.assertEqual(density.shape, (80,))
        self.assertTrue(np.isfinite(density).all())
        self.assertTrue((density >= 0).all())
        with self.assertRaisesRegex(ValueError, "constant"):
            estimate_density_curve([1.0, 1.0, 1.0])
        with self.assertRaisesRegex(ValueError, "at least 20"):
            estimate_density_curve(values, points=5)


if __name__ == "__main__":
    unittest.main()
