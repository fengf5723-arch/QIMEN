from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.statistics.comparison import (
    compare_binary_models,
    compare_continuous_models,
)
from src.cumcm_lab.statistics.diagnostics import (
    component_residuals,
    diagnose_linear_model,
)
from src.cumcm_lab.statistics.linear_regression import fit_ols, predict_ols
from src.cumcm_lab.statistics.logistic_regression import (
    evaluate_binary,
    fit_logistic,
)
from src.cumcm_lab.statistics.regularization import fit_regularized
from src.cumcm_lab.statistics._workflow_methods import _binary_baseline_oof


class StatisticsRegressionMathTests(unittest.TestCase):
    def test_ols_known_coefficients_hc3_and_prediction_intervals(self) -> None:
        rng = np.random.default_rng(2026)
        predictors = rng.normal(size=(250, 2))
        scale = 0.15 + 0.25 * np.abs(predictors[:, 0])
        outcome = (
            1.5
            + 2.0 * predictors[:, 0]
            - 0.75 * predictors[:, 1]
            + rng.normal(scale=scale)
        )

        fitted = fit_ols(predictors, outcome, ["x1", "x2"])
        estimates = {item.name: item for item in fitted.coefficients}
        self.assertAlmostEqual(estimates["intercept"].estimate, 1.5, delta=0.08)
        self.assertAlmostEqual(estimates["x1"].estimate, 2.0, delta=0.08)
        self.assertAlmostEqual(estimates["x2"].estimate, -0.75, delta=0.08)
        self.assertNotAlmostEqual(
            estimates["x1"].standard_error,
            estimates["x1"].robust_standard_error,
            places=6,
        )
        self.assertGreater(fitted.r_squared, 0.95)
        partial = component_residuals(fitted)
        self.assertEqual(set(partial), {"x1", "x2"})
        np.testing.assert_allclose(
            partial["x1"],
            fitted.residuals
            + fitted.coefficients[1].estimate * fitted.design_matrix[:, 1],
        )

        intervals = predict_ols(fitted, [[0, 0], [1, -1]])
        self.assertEqual(intervals.predicted_mean.shape, (2,))
        self.assertTrue(
            np.all(
                intervals.observation_upper - intervals.observation_lower
                > intervals.mean_upper - intervals.mean_lower
            )
        )

    def test_diagnostics_detect_influential_row_and_heteroskedasticity(self) -> None:
        rng = np.random.default_rng(41)
        x = rng.uniform(0, 5, size=180)
        outcome = 2 + 1.2 * x + rng.normal(scale=0.1 + x, size=x.size)
        x = np.append(x, 20)
        outcome = np.append(outcome, -30)
        fitted = fit_ols(x[:, None], outcome, ["x"])

        diagnostics = diagnose_linear_model(fitted)

        self.assertIn(180, diagnostics.influential_rows)
        self.assertLess(diagnostics.breusch_pagan_p_value, 0.05)
        self.assertEqual(diagnostics.dfbetas.shape, (181, 2))
        self.assertTrue(any("automatic deletion" in item for item in diagnostics.warnings))

    def test_ridge_lasso_and_fold_local_scaling(self) -> None:
        rng = np.random.default_rng(14)
        predictors = rng.normal(size=(90, 3))
        predictors[-1, 0] = 1000
        outcome = 3 * predictors[:, 0] - 2 * predictors[:, 1] + rng.normal(
            scale=0.2,
            size=90,
        )
        full_mean = float(np.mean(predictors[:, 0]))

        ridge = fit_regularized(
            predictors,
            outcome,
            ["x1", "x2", "x3"],
            kind="ridge",
            alphas=[0.001, 0.01, 0.1, 1],
            cv_folds=5,
            random_seed=8,
        )
        lasso = fit_regularized(
            predictors,
            outcome,
            ["x1", "x2", "x3"],
            kind="lasso",
            alphas=[0.001, 0.01, 0.1],
            cv_folds=5,
            random_seed=8,
        )

        self.assertGreater(ridge.coefficients[0], 2.5)
        self.assertLess(ridge.coefficients[1], -1.5)
        self.assertEqual(ridge.coefficient_path.shape, (4, 3))
        self.assertEqual(lasso.coefficient_path.shape, (3, 3))
        fold_means = [item["scaler_mean"][0] for item in ridge.fold_preprocessing]
        self.assertTrue(any(abs(value - full_mean) > 1 for value in fold_means))
        self.assertTrue(any(abs(value) < 1 for value in fold_means))

    def test_logistic_coefficients_or_auc_brier_and_separation_failure(self) -> None:
        rng = np.random.default_rng(99)
        predictors = rng.normal(size=(500, 2))
        linear = -0.2 + 1.4 * predictors[:, 0] - 0.9 * predictors[:, 1]
        probability = 1 / (1 + np.exp(-linear))
        outcome = rng.binomial(1, probability)

        fitted = fit_logistic(predictors, outcome, ["risk", "protective"])
        estimates = {item.name: item for item in fitted.coefficients}
        metrics = evaluate_binary(outcome, fitted.predicted_probabilities)

        self.assertGreater(estimates["risk"].estimate, 0)
        self.assertGreater(estimates["risk"].odds_ratio, 1)
        self.assertLess(estimates["protective"].estimate, 0)
        self.assertGreater(metrics.roc_auc, 0.75)
        self.assertLess(metrics.brier_score, 0.25)
        self.assertTrue(metrics.calibration)

        separated_x = np.arange(20, dtype=float)
        separated_y = (separated_x >= 10).astype(int)
        with self.assertRaisesRegex(ValueError, "[Ss]eparation|singular"):
            fit_logistic(separated_x[:, None], separated_y, ["split"])

    def test_continuous_and_binary_model_comparison_baselines(self) -> None:
        outcome = np.asarray([1.0, 2.0, 3.0, 4.0])
        rows = compare_continuous_models(
            outcome,
            {"candidate": [1.1, 2.1, 2.9, 3.9]},
            training_mean=2.0,
        )
        self.assertEqual([item.model for item in rows], ["mean_baseline", "candidate"])
        self.assertLess(rows[1].metrics["rmse"], rows[0].metrics["rmse"])

        binary = compare_binary_models(
            [0, 0, 1, 1],
            {"candidate": [0.1, 0.3, 0.7, 0.9]},
            majority_probability=0.5,
        )
        self.assertEqual(binary[0].model, "majority_baseline")
        self.assertGreater(binary[1].metrics["roc_auc"], binary[0].metrics["roc_auc"])

    def test_majority_baseline_is_independent_of_probability_threshold(self) -> None:
        outcome = np.asarray([0, 0, 0, 0, 1, 1, 0, 1, 0, 1], dtype=int)
        low, _, _ = _binary_baseline_oof(
            outcome,
            folds=2,
            random_seed=23,
            threshold=0.3,
        )
        high, _, _ = _binary_baseline_oof(
            outcome,
            folds=2,
            random_seed=23,
            threshold=0.7,
        )
        np.testing.assert_array_equal(low, high)
        np.testing.assert_array_equal(low, np.zeros_like(low))


if __name__ == "__main__":
    unittest.main()
