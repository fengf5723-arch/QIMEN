from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.evaluation.fuzzy import (
    fuzzy_evaluate,
    fuzzy_evaluate_two_level,
    piecewise_linear_membership,
    trapezoidal_membership,
    triangular_membership,
    validate_fuzzy_relation,
)
from src.cumcm_lab.evaluation.pca_score import pca_composite_score
from src.cumcm_lab.evaluation.topsis import topsis
from src.cumcm_lab.evaluation.validation import validate_ranking
from src.cumcm_lab.evaluation.weighted_score import weighted_score


class EvaluationMethodTests(unittest.TestCase):
    def test_weighted_score_records_contributions_and_ties(self) -> None:
        result = weighted_score(
            [[1.0, 0.0], [0.0, 1.0], [0.8, 0.8]],
            [0.5, 0.5],
        )

        np.testing.assert_allclose(result.scores, [0.5, 0.5, 0.8])
        np.testing.assert_allclose(result.contributions[2], [0.4, 0.4])
        np.testing.assert_allclose(result.ranks, [2.5, 2.5, 1.0])
        self.assertEqual(set(result.tie_groups[0]), {0, 1})
        validate_ranking(result.scores, result.ranks)

    def test_topsis_distances_closeness_and_ranking(self) -> None:
        result = topsis(
            [[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]],
            [0.5, 0.5],
        )

        np.testing.assert_allclose(result.closeness, [0.0, 0.5, 1.0], atol=1e-12)
        np.testing.assert_allclose(result.ranks, [3.0, 2.0, 1.0])
        np.testing.assert_allclose(
            result.distance_to_positive + result.distance_to_negative,
            np.repeat(result.distance_to_positive[0], 3),
            atol=1e-12,
        )
        with self.assertRaisesRegex(ValueError, "coincide"):
            topsis([[1.0, 1.0], [1.0, 1.0]], [0.5, 0.5])

    def test_fuzzy_relation_composition_and_grade_score(self) -> None:
        relation = [[0.7, 0.3, 0.0], [0.2, 0.5, 0.3]]
        result = fuzzy_evaluate(
            relation,
            [0.6, 0.4],
            ["excellent", "medium", "poor"],
            grade_scores=[100.0, 70.0, 40.0],
        )

        np.testing.assert_allclose(result.membership, [0.5, 0.38, 0.12])
        self.assertEqual(result.grade, "excellent")
        self.assertAlmostEqual(result.score or 0.0, 81.4)
        with self.assertRaisesRegex(ValueError, "sum to one"):
            validate_fuzzy_relation([[0.8, 0.8], [0.4, 0.6]])

    def test_two_level_fuzzy_and_membership_functions(self) -> None:
        result = fuzzy_evaluate_two_level(
            [
                [[0.8, 0.2], [0.4, 0.6]],
                [[0.1, 0.9], [0.5, 0.5]],
            ],
            [[0.75, 0.25], [0.5, 0.5]],
            [0.6, 0.4],
            ["good", "poor"],
        )
        np.testing.assert_allclose(result.intermediate_memberships, [[0.7, 0.3], [0.3, 0.7]])
        np.testing.assert_allclose(result.membership, [0.54, 0.46])
        self.assertAlmostEqual(triangular_membership(5, 0, 5, 10), 1.0)
        self.assertAlmostEqual(trapezoidal_membership(5, 0, 3, 7, 10), 1.0)
        self.assertAlmostEqual(
            piecewise_linear_membership(2.5, [[0, 0], [5, 1], [10, 0]]),
            0.5,
        )

    def test_pca_contribution_ratios_and_composite_ranking(self) -> None:
        values = [
            [1.0, 1.0, 4.0],
            [2.0, 2.2, 3.0],
            [3.0, 2.8, 6.0],
            [4.0, 4.1, 2.0],
            [5.0, 4.9, 5.0],
            [6.0, 6.2, 1.0],
        ]
        result = pca_composite_score(values, cumulative_threshold=0.8)

        self.assertAlmostEqual(float(result.explained_variance_ratio.sum()), 1.0)
        self.assertGreaterEqual(
            float(result.cumulative_variance_ratio[result.selected_component_count - 1]),
            0.8,
        )
        self.assertAlmostEqual(float(result.composite_weights.sum()), 1.0)
        self.assertEqual(result.ranks.shape, (6,))
        self.assertTrue(any("not automatically" in item for item in result.warnings))
        with self.assertRaisesRegex(ValueError, "Uncontrolled PCA"):
            pca_composite_score([[1, 2, 3], [2, 3, 4], [3, 4, 5]])


if __name__ == "__main__":
    unittest.main()
