from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.evaluation.ahp import (
    AHPConsistencyError,
    calculate_ahp,
    perturb_ahp_matrix,
    validate_ahp_matrix,
)
from src.cumcm_lab.evaluation.critic import critic_weights
from src.cumcm_lab.evaluation.entropy import entropy_weights
from src.cumcm_lab.evaluation.weights import (
    alpha_weight_path,
    combine_weights,
    equal_weights,
    validate_weights,
)


class EvaluationWeightTests(unittest.TestCase):
    def test_equal_and_entropy_weights_sum_to_one_with_zero_values(self) -> None:
        equal = equal_weights(3)
        entropy = entropy_weights(
            [[0.0, 1.0, 2.0], [1.0, 1.0, 3.0], [2.0, 1.0, 9.0]],
            indicator_ids=["I1", "constant", "I3"],
        )

        self.assertAlmostEqual(float(equal.weights.sum()), 1.0)
        self.assertAlmostEqual(float(entropy.weights.sum()), 1.0)
        self.assertEqual(float(entropy.weights[1]), 0.0)
        self.assertEqual(entropy.details["zero_value_count"][0], 1)
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            entropy_weights([[1.0, -0.1], [2.0, 0.2]])

    def test_entropy_rejects_no_information_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "zero information divergence"):
            entropy_weights([[1.0, 2.0], [1.0, 2.0]])

    def test_critic_uses_variability_and_correlation_conflict(self) -> None:
        result = critic_weights(
            [
                [1.0, 2.0, 1.0],
                [2.0, 4.0, 4.0],
                [3.0, 6.0, 2.0],
                [4.0, 8.0, 5.0],
                [5.0, 10.0, 0.0],
            ],
            indicator_ids=["I1", "I2", "I3"],
        )

        self.assertAlmostEqual(float(result.weights.sum()), 1.0)
        self.assertTrue(any("highly positively correlated" in item for item in result.warnings))
        self.assertAlmostEqual(float(result.details["correlation_matrix"][0, 1]), 1.0)
        self.assertGreater(float(result.weights[2]), float(result.weights[0]))

    def test_ahp_consistent_ratio_matrix_and_geometric_check(self) -> None:
        expected = np.asarray([0.5, 0.3, 0.2])
        matrix = expected[:, None] / expected[None, :]
        unconfirmed = calculate_ahp(
            matrix,
            source="synthetic fixture C expert judgments",
        )
        self.assertFalse(unconfirmed.to_weight_result().human_confirmed)
        result = calculate_ahp(
            matrix,
            source="synthetic fixture C expert judgments",
            human_confirmed=True,
        )

        self.assertTrue(result.consistent)
        self.assertAlmostEqual(result.consistency_ratio, 0.0, places=12)
        np.testing.assert_allclose(result.weights, expected, atol=1e-12)
        np.testing.assert_allclose(result.geometric_mean_weights, expected, atol=1e-12)
        self.assertTrue(result.to_weight_result().human_confirmed)

    def test_ahp_reciprocity_and_inconsistency_are_hard_failures(self) -> None:
        with self.assertRaisesRegex(ValueError, "positive reciprocal"):
            validate_ahp_matrix([[1.0, 2.0], [0.4, 1.0]])
        inconsistent = [
            [1.0, 9.0, 1.0 / 9.0],
            [1.0 / 9.0, 1.0, 9.0],
            [9.0, 1.0 / 9.0, 1.0],
        ]
        with self.assertRaises(AHPConsistencyError) as caught:
            calculate_ahp(inconsistent, source="synthetic fixture D")
        self.assertGreater(caught.exception.result.consistency_ratio, 0.1)
        self.assertIn("not automatically repaired", str(caught.exception))

    def test_combination_alpha_and_ahp_perturbation_are_reproducible(self) -> None:
        combined = combine_weights(
            [0.6, 0.4],
            [0.2, 0.8],
            0.25,
            alpha_source="competition scenario assumption",
        )
        np.testing.assert_allclose(combined.weights, [0.3, 0.7])
        path = alpha_weight_path([0.6, 0.4], [0.2, 0.8], [0.0, 0.5, 1.0])
        np.testing.assert_allclose(path[0.5], [0.4, 0.6])
        with self.assertRaisesRegex(ValueError, "sum to one"):
            validate_weights([0.2, 0.2])

        matrix = [[1.0, 2.0], [0.5, 1.0]]
        first = perturb_ahp_matrix(matrix, iterations=5, random_seed=7)
        second = perturb_ahp_matrix(matrix, iterations=5, random_seed=7)
        np.testing.assert_allclose(first["weights"], second["weights"])


if __name__ == "__main__":
    unittest.main()
