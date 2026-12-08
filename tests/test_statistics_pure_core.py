from __future__ import annotations

import unittest

import numpy as np
from scipy import stats

from src.cumcm_lab.statistics.bootstrap import bootstrap_statistic
from src.cumcm_lab.statistics.correlations import (
    correlation_matrix,
    correlation_test,
    partial_correlation,
)
from src.cumcm_lab.statistics.descriptive import (
    describe_by_group,
    describe_categorical,
    describe_continuous,
)
from src.cumcm_lab.statistics.intervals import (
    mean_confidence_interval,
    proportion_confidence_interval,
)
from src.cumcm_lab.statistics.multicollinearity import diagnose_multicollinearity
from src.cumcm_lab.statistics.multiple_testing import adjust_pvalues
from src.cumcm_lab.statistics.types import VariableRole, VariableSpec, VariableType


class StatisticsPureCoreTests(unittest.TestCase):
    def test_variable_spec_compatibility_properties(self) -> None:
        spec = VariableSpec(
            "outcome",
            "Outcome",
            VariableType.CONTINUOUS,
            VariableRole.OUTCOME,
            data_source="synthetic fixture",
            reasonable_min=0,
            reasonable_max=10,
            levels=(),
        )

        self.assertEqual(spec.source, "synthetic fixture")
        self.assertEqual(spec.reasonable_range, (0, 10))
        self.assertTrue(spec.include_in_model)
        with self.assertRaisesRegex(ValueError, "reference_level"):
            VariableSpec(
                "group",
                "Group",
                VariableType.NOMINAL,
                VariableRole.GROUP,
                levels=("A", "B"),
                reference_level="C",
            )

    def test_continuous_categorical_and_group_descriptives(self) -> None:
        summary = describe_continuous([1, 2, 3, 4, np.nan])
        self.assertEqual(summary.n, 4)
        self.assertEqual(summary.missing, 1)
        self.assertAlmostEqual(summary.mean, 2.5)
        self.assertAlmostEqual(summary.standard_deviation, np.std([1, 2, 3, 4], ddof=1))
        self.assertAlmostEqual(summary.iqr, 1.5)
        self.assertLess(summary.mean_confidence_interval.lower, summary.mean)
        self.assertGreater(summary.mean_confidence_interval.upper, summary.mean)

        categorical = describe_categorical(["b", "a", "b", None])
        self.assertEqual(categorical.n, 3)
        self.assertEqual(categorical.missing, 1)
        self.assertEqual(
            [(item.category, item.count) for item in categorical.categories],
            [("a", 1), ("b", 2)],
        )

        grouped = describe_by_group([1, 2, 10, 12], ["A", "A", "B", "B"])
        self.assertEqual([item.group for item in grouped], ["A", "B"])
        self.assertAlmostEqual(grouped[1].summary.mean, 11)

    def test_mean_and_wilson_intervals(self) -> None:
        mean_interval = mean_confidence_interval([1, 2, 3, 4, 5])
        self.assertLess(mean_interval.lower, 3)
        self.assertGreater(mean_interval.upper, 3)

        wilson = proportion_confidence_interval(0, 10)
        self.assertEqual(wilson.lower, 0)
        self.assertGreater(wilson.upper, 0)
        self.assertLess(wilson.upper, 0.5)

    def test_pearson_spearman_kendall_and_matrix_adjustment(self) -> None:
        first = np.arange(1, 11, dtype=float)
        second = first**2
        pearson = correlation_test(first, second, method="pearson")
        spearman = correlation_test(
            first,
            second,
            method="spearman",
            bootstrap_iterations=80,
            random_seed=9,
        )
        kendall = correlation_test(
            first,
            second,
            method="kendall",
            bootstrap_iterations=80,
            random_seed=9,
        )
        self.assertLess(pearson.coefficient, 1)
        self.assertAlmostEqual(spearman.coefficient, 1)
        self.assertAlmostEqual(kendall.coefficient, 1)
        self.assertIsNotNone(spearman.confidence_interval)

        matrix = correlation_matrix(
            np.column_stack([first, second, -first]),
            ["linear", "quadratic", "negative"],
            method="pearson",
            correction="holm",
        )
        np.testing.assert_allclose(matrix.coefficients, matrix.coefficients.T)
        np.testing.assert_allclose(matrix.adjusted_p_values, matrix.adjusted_p_values.T)
        self.assertFalse(np.any(np.diag(matrix.rejected)))
        self.assertEqual(matrix.correction, "holm")

    def test_partial_correlation_adjusts_listed_control(self) -> None:
        rng = np.random.default_rng(77)
        control = rng.normal(size=400)
        first = control + rng.normal(scale=0.5, size=400)
        second = control + rng.normal(scale=0.5, size=400)

        marginal = correlation_test(first, second)
        partial = partial_correlation(
            first,
            second,
            control[:, None],
            bootstrap_iterations=0,
        )

        self.assertGreater(marginal.coefficient, 0.6)
        self.assertLess(abs(partial.coefficient), 0.15)
        self.assertEqual(partial.method, "partial_pearson")
        self.assertEqual(
            partial.confidence_interval.method,
            "partial_fisher_z",
        )

    def test_partial_correlation_deducts_control_degrees_of_freedom(self) -> None:
        rng = np.random.default_rng(713)
        sample_size = 16
        controls = rng.normal(size=(sample_size, 8))
        first = rng.normal(size=sample_size)
        second = 0.45 * first + rng.normal(size=sample_size)
        result = partial_correlation(
            first,
            second,
            controls,
            bootstrap_iterations=0,
        )
        coefficient = result.coefficient
        degrees_of_freedom = sample_size - controls.shape[1] - 2
        statistic = coefficient * np.sqrt(
            degrees_of_freedom / (1 - coefficient**2)
        )
        expected = 2 * stats.t.sf(abs(statistic), degrees_of_freedom)
        self.assertAlmostEqual(result.p_value, expected)

    def test_partial_spearman_interval_deducts_control_degrees_of_freedom(self) -> None:
        rng = np.random.default_rng(911)
        sample_size = 40
        controls = rng.normal(size=(sample_size, 5))
        first = 0.8 * controls[:, 0] + rng.normal(size=sample_size)
        second = 0.4 * first - 0.5 * controls[:, 1] + rng.normal(size=sample_size)

        result = partial_correlation(
            first,
            second,
            controls,
            method="spearman",
            bootstrap_iterations=0,
        )

        interval = result.confidence_interval
        self.assertIsNotNone(interval)
        self.assertEqual(interval.method, "partial_fisher_z")
        transformed = np.arctanh(result.coefficient)
        critical = stats.norm.ppf(0.975)
        margin = critical / np.sqrt(sample_size - controls.shape[1] - 3)
        self.assertAlmostEqual(interval.lower, np.tanh(transformed - margin))
        self.assertAlmostEqual(interval.upper, np.tanh(transformed + margin))

    def test_vif_and_spectral_diagnostics_detect_collinearity(self) -> None:
        rng = np.random.default_rng(12)
        first = rng.normal(size=120)
        second = first + rng.normal(scale=0.01, size=120)
        third = rng.normal(size=120)
        result = diagnose_multicollinearity(
            np.column_stack([first, second, third]),
            ["first", "second", "third"],
        )

        self.assertGreater(result.vif[0], 100)
        self.assertGreater(result.vif[1], 100)
        self.assertTrue(result.near_linear_dependence)
        self.assertTrue(result.warnings)

    def test_multiple_testing_known_values_and_order(self) -> None:
        raw = [0.01, 0.04, 0.03, 0.20]
        bonferroni = adjust_pvalues(raw, method="bonferroni", family_id="primary")
        holm = adjust_pvalues(raw, method="holm", family_id="primary")
        bh = adjust_pvalues(raw, method="benjamini_hochberg", family_id="primary")

        np.testing.assert_allclose(bonferroni.adjusted_p_values, [0.04, 0.16, 0.12, 0.8])
        np.testing.assert_allclose(holm.adjusted_p_values, [0.04, 0.09, 0.09, 0.2])
        np.testing.assert_allclose(
            bh.adjusted_p_values,
            [0.04, 0.05333333333333334, 0.05333333333333334, 0.2],
        )

    def test_bootstrap_seed_pairing_and_time_series_guard(self) -> None:
        values = np.arange(10, dtype=float)
        first = bootstrap_statistic(
            values,
            np.mean,
            iterations=80,
            random_seed=123,
        )
        second = bootstrap_statistic(
            values,
            np.mean,
            iterations=80,
            random_seed=123,
        )
        np.testing.assert_allclose(first.lower, second.lower)
        np.testing.assert_allclose(first.upper, second.upper)

        paired = bootstrap_statistic(
            values,
            lambda left, right: np.mean(right - left),
            paired_arrays=(values + 5,),
            iterations=50,
            random_seed=5,
            resampling_unit="paired",
        )
        self.assertAlmostEqual(float(paired.estimate[0]), 5)
        self.assertAlmostEqual(float(paired.lower[0]), 5)
        with self.assertRaisesRegex(ValueError, "time_series"):
            bootstrap_statistic(
                values,
                np.mean,
                resampling_unit="time_series",
            )


if __name__ == "__main__":
    unittest.main()
