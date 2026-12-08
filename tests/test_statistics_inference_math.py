from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.statistics.anova import (
    kruskal_wallis,
    one_way_anova,
    tukey_hsd,
    welch_anova,
)
from src.cumcm_lab.statistics.effect_sizes import (
    cohens_d,
    cramers_v,
    hedges_g,
    odds_ratio,
    paired_effect_size,
    risk_difference,
)
from src.cumcm_lab.statistics.hypotheses import (
    chi_square_test,
    fisher_exact_test,
    mann_whitney_test,
    one_sample_t_test,
    paired_t_test,
    run_hypothesis_test,
    two_proportion_test,
    welch_t_test,
    wilcoxon_test,
)


class StatisticsInferenceMathTests(unittest.TestCase):
    def test_one_sample_interval_uses_mean_difference_scale(self) -> None:
        result = one_sample_t_test([8.0, 10.0, 12.0], population_mean=10.0)

        self.assertEqual(result.estimate, 0.0)
        self.assertLess(result.confidence_interval.lower, 0.0)
        self.assertGreater(result.confidence_interval.upper, 0.0)
        self.assertAlmostEqual(
            result.confidence_interval.lower,
            -result.confidence_interval.upper,
        )
        self.assertEqual(
            result.confidence_interval.method,
            "one_sample_t_mean_difference",
        )

    def test_parametric_and_nonparametric_two_group_tests(self) -> None:
        rng = np.random.default_rng(2)
        first = rng.normal(0, 1, size=50)
        second = rng.normal(1, 2, size=45)

        welch = welch_t_test(first, second)
        mann = mann_whitney_test(first, second)

        self.assertEqual(welch.test, "welch_t")
        self.assertLess(welch.p_value, 0.05)
        self.assertLess(welch.effect_size, 0)
        self.assertLess(mann.p_value, 0.05)
        self.assertEqual(mann.effect_size_name, "rank_biserial")

    def test_paired_tests_and_controlled_dispatcher(self) -> None:
        before = np.asarray([10, 12, 9, 13, 11, 8, 15, 14], dtype=float)
        after = before + np.asarray([2, 1, 2, 3, 1, 2, 1, 2], dtype=float)

        paired = paired_t_test(before, after)
        wilcoxon = wilcoxon_test(before, after)
        dispatched = run_hypothesis_test(
            "paired_t",
            before=before,
            after=after,
        )

        self.assertGreater(paired.statistic, 0)
        self.assertGreater(paired.effect_size, 0)
        self.assertLess(wilcoxon.p_value, 0.05)
        self.assertAlmostEqual(dispatched.statistic, paired.statistic)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            run_hypothesis_test("execute_arbitrary_code", sample=before)

    def test_contingency_fisher_and_two_proportion(self) -> None:
        table = [[30, 10], [12, 28]]
        chi_square = chi_square_test(table, correction=False)
        fisher = fisher_exact_test(table)
        proportions = two_proportion_test([30, 12], [40, 40])

        self.assertLess(chi_square.p_value, 0.01)
        self.assertGreater(chi_square.effect_size, 0)
        self.assertLess(fisher.p_value, 0.01)
        self.assertGreater(fisher.effect_size, 1)
        self.assertGreater(proportions.effect_size, 0)

    def test_fisher_zero_cells_preserve_exact_p_with_finite_reported_or(self) -> None:
        forward = fisher_exact_test([[10, 0], [5, 5]])
        reverse = fisher_exact_test([[5, 5], [10, 0]])
        for result in (forward, reverse):
            self.assertTrue(np.isfinite(result.statistic))
            self.assertTrue(np.isfinite(result.effect_size))
            self.assertEqual(
                result.details["haldane_anscombe_correction"],
                0.5,
            )
            self.assertTrue(result.details["exact_p_value_preserved"])
            self.assertTrue(
                any("Haldane-Anscombe" in warning for warning in result.warnings)
            )
        self.assertEqual(
            forward.details["exact_sample_odds_ratio"],
            "infinite",
        )
        self.assertAlmostEqual(
            forward.effect_size * reverse.effect_size,
            1.0,
        )

    def test_effect_sizes_known_directions(self) -> None:
        first = [2, 3, 4, 5, 6]
        second = [0, 1, 2, 3, 4]
        self.assertGreater(cohens_d(first, second), 0)
        self.assertLess(hedges_g(first, second), cohens_d(first, second))
        self.assertGreater(
            paired_effect_size(second, np.asarray(first) + [0, 0.2, -0.1, 0.3, 0]),
            0,
        )
        self.assertAlmostEqual(odds_ratio([[30, 10], [12, 28]]), 7)
        self.assertAlmostEqual(risk_difference(30, 40, 12, 40), 0.45)
        self.assertGreater(cramers_v([[30, 10], [12, 28]]), 0.3)

    def test_anova_welch_kruskal_and_tukey(self) -> None:
        rng = np.random.default_rng(18)
        first = rng.normal(0, 0.7, size=35)
        second = rng.normal(1.0, 1.2, size=30)
        third = rng.normal(2.0, 2.0, size=25)

        ordinary = one_way_anova([first, second, third])
        welch = welch_anova([first, second, third])
        kruskal = kruskal_wallis([first, second, third])
        values = np.concatenate([first, second, third])
        groups = np.repeat(["A", "B", "C"], [len(first), len(second), len(third)])
        posthoc = tukey_hsd(values, groups)

        self.assertLess(ordinary.p_value, 0.01)
        self.assertGreater(ordinary.effect_size, 0)
        self.assertAlmostEqual(
            ordinary.between_sum_squares + ordinary.within_sum_squares,
            ordinary.total_sum_squares,
        )
        self.assertLess(welch.p_value, 0.01)
        self.assertLess(kruskal.p_value, 0.01)
        self.assertEqual(len(posthoc), 3)
        self.assertTrue(any(item.rejected for item in posthoc))

    def test_tukey_posthoc_preserves_raw_p_and_exploratory_hypothesis_rows_complete(self) -> None:
        from src.cumcm_lab.statistics.workflows.evidence import _adjust_hypothesis_rows
        from src.cumcm_lab.statistics.workflows.posthoc import _tukey_posthoc_evidence

        vals = np.asarray([10.0, 11.0, 10.5, 12.0, 13.0, 12.5, 15.0, 16.0, 15.5])
        grps = np.asarray(["A", "A", "A", "B", "B", "B", "C", "C", "C"])
        comps = tukey_hsd(vals, grps, alpha=0.05)
        coeffs, hyps, _ = _tukey_posthoc_evidence(
            comps,
            vals,
            grps,
            alpha=0.05,
            family_id="fam1",
            hypothesis_prefix="H1",
        )
        for coeff, hyp in zip(coeffs, hyps, strict=True):
            self.assertIsNotNone(coeff["standard_error"])
            self.assertIsNotNone(coeff["statistic"])
            self.assertIsNotNone(hyp["statistic"])
            self.assertLess(coeff["p_value"], coeff["adjusted_p_value"])
            self.assertEqual(coeff["p_value"], hyp["p_value"])

        rng = np.random.default_rng(44)
        vals_k2 = np.concatenate([rng.normal(loc=i * 0.01, scale=1.0, size=5) for i in range(2)])
        grps_k2 = np.concatenate([np.repeat(f"G{i}", 5) for i in range(2)])
        comps_k2 = tukey_hsd(vals_k2, grps_k2, alpha=0.05)
        coeffs_k2, _, _ = _tukey_posthoc_evidence(
            comps_k2, vals_k2, grps_k2, alpha=0.05, family_id="fam2", hypothesis_prefix="H2"
        )
        self.assertLessEqual(coeffs_k2[0]["p_value"], coeffs_k2[0]["adjusted_p_value"])

        exploratory_rows = [
            {"hypothesis_id": "H-EXP-1", "p_value": 0.05, "alpha": 0.05, "multiplicity_role": "exploratory"},
            {"hypothesis_id": "H-EXP-2", "p_value": 0.20, "alpha": 0.05, "multiplicity_role": "exploratory"},
        ]
        adjusted = _adjust_hypothesis_rows(
            exploratory_rows,
            {"hypotheses": {"alpha": 0.05, "multiple_testing": "holm", "family_id": "fam1"}},
        )
        self.assertIsNone(adjusted[0]["adjusted_p_value"])
        self.assertTrue(adjusted[0]["rejected"])
        self.assertEqual(adjusted[0]["multiple_testing_method"], "not_a_separate_hypothesis")
        self.assertEqual(adjusted[0]["family_id"], "fam1")
        self.assertFalse(adjusted[1]["rejected"])


if __name__ == "__main__":
    unittest.main()
