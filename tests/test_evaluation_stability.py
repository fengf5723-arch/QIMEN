from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.evaluation.comparison import (
    compare_rankings,
    kendall_rank_correlation,
    spearman_rank_correlation,
    top_k_consistency,
)
from src.cumcm_lab.evaluation.stability import (
    bootstrap_rank_stability,
    normalization_rank_stability,
    weight_perturbation_stability,
)
from src.cumcm_lab.evaluation.validation import validate_closed_loop_evidence


class EvaluationStabilityTests(unittest.TestCase):
    def test_spearman_kendall_and_top_k_exact_values(self) -> None:
        ascending = [1, 2, 3, 4]
        reversed_ranks = [4, 3, 2, 1]

        self.assertAlmostEqual(spearman_rank_correlation(ascending, reversed_ranks), -1.0)
        self.assertAlmostEqual(kendall_rank_correlation(ascending, reversed_ranks), -1.0)
        self.assertEqual(top_k_consistency(ascending, reversed_ranks, 2), 0.0)
        comparison = compare_rankings(
            ascending,
            {"reverse": reversed_ranks},
            top_k=2,
        )[0]
        self.assertFalse(comparison.first_place_same)
        self.assertEqual(comparison.maximum_rank_change, 3.0)

    def test_weight_perturbation_is_seeded_and_reports_rank_statistics(self) -> None:
        values = [
            [1.00, 0.90],
            [0.90, 1.00],
            [0.60, 0.60],
            [0.20, 0.30],
        ]
        first = weight_perturbation_stability(
            values,
            [0.5, 0.5],
            iterations=80,
            perturbation_scale=0.25,
            top_k=2,
            random_seed=19,
        )
        second = weight_perturbation_stability(
            values,
            [0.5, 0.5],
            iterations=80,
            perturbation_scale=0.25,
            top_k=2,
            random_seed=19,
        )

        np.testing.assert_allclose(first.simulated_ranks, second.simulated_ranks)
        self.assertEqual(first.random_seed, 19)
        self.assertLess(first.first_place_retention, 1.0)
        self.assertEqual(first.mean_rank.shape, (4,))
        self.assertGreaterEqual(first.mean_top_k_consistency, 0.0)

    def test_object_and_observation_bootstraps_are_seeded(self) -> None:
        values = [[0.9, 0.8], [0.7, 0.9], [0.4, 0.5], [0.2, 0.1]]
        object_first = bootstrap_rank_stability(
            values,
            [0.5, 0.5],
            iterations=20,
            top_k=2,
            random_seed=5,
            resample_unit="objects",
        )
        object_second = bootstrap_rank_stability(
            values,
            [0.5, 0.5],
            iterations=20,
            top_k=2,
            random_seed=5,
            resample_unit="objects",
        )
        np.testing.assert_allclose(
            object_first.simulated_ranks,
            object_second.simulated_ranks,
        )
        observations = np.asarray(
            [
                [[0.9, 0.7], [1.0, 0.8], [0.8, 0.9]],
                [[0.7, 0.9], [0.6, 1.0], [0.8, 0.8]],
                [[0.3, 0.4], [0.4, 0.3], [0.2, 0.5]],
            ]
        )
        observation = bootstrap_rank_stability(
            observations,
            [0.5, 0.5],
            iterations=10,
            top_k=2,
            random_seed=8,
            resample_unit="observations",
        )
        self.assertEqual(
            observation.metadata["resampling_unit"],
            "repeated observations within each object",
        )

    def test_normalization_comparison_and_validation_gate(self) -> None:
        normalization = normalization_rank_stability(
            {
                "minmax": [1, 2, 3, 4],
                "vector": [1, 2, 4, 3],
                "zscore": [1, 3, 2, 4],
            },
            reference_method="minmax",
            top_k=2,
        )
        self.assertEqual(set(normalization), {"vector", "zscore"})
        stability = weight_perturbation_stability(
            [[1.0, 0.8], [0.8, 1.0], [0.2, 0.2], [0.1, 0.0]],
            [0.5, 0.5],
            iterations=10,
            top_k=2,
            random_seed=2,
        )
        valid = validate_closed_loop_evidence(
            weights=[0.5, 0.5],
            baseline_ranks=[1, 2, 3, 4],
            selected_ranks=[1, 2, 3, 4],
            normalization_rankings={
                "minmax": [1, 2, 3, 4],
                "vector": [1, 2, 4, 3],
            },
            stability=stability,
            unresolved_high_warnings=0,
            top_k=2,
        )
        self.assertTrue(valid.valid)
        blocked = validate_closed_loop_evidence(
            weights=[0.5, 0.5],
            baseline_ranks=[1, 2, 3, 4],
            selected_ranks=[1, 2, 3, 4],
            normalization_rankings={
                "minmax": [1, 2, 3, 4],
                "vector": [1, 2, 4, 3],
            },
            stability=stability,
            unresolved_high_warnings=1,
            top_k=2,
        )
        self.assertFalse(blocked.valid)
        self.assertIn("no_unresolved_high_warnings", blocked.checks)

    def test_fuzzy_stability_duplicate_rows_and_tied_first_place_rate(self) -> None:
        from src.cumcm_lab.evaluation._workflow_methods import stability_evaluator
        from src.cumcm_lab.evaluation._workflow_stability import _stability_rows

        ref_mat = np.array([[0.5, 0.5], [0.5, 0.5], [0.2, 0.8]])
        fuzzy_rel = np.array([
            [[1.0, 0.0], [1.0, 0.0]],
            [[0.0, 1.0], [0.0, 1.0]],
            [[0.5, 0.5], [0.5, 0.5]],
        ])
        fuzzy_cfg = {"grades": ["G1", "G2"], "grade_scores": [100.0, 0.0], "operator": "weighted_average"}
        evaluator = stability_evaluator(
            "fuzzy",
            fuzzy_relations=fuzzy_rel,
            fuzzy_config=fuzzy_cfg,
            reference_matrix=ref_mat,
            pca_config=None,
        )
        scores = evaluator(ref_mat, np.array([0.5, 0.5]))
        np.testing.assert_allclose(scores, [100.0, 0.0, 50.0])

        boot_obj = bootstrap_rank_stability(
            ref_mat,
            [0.5, 0.5],
            evaluator=evaluator,
            iterations=50,
            top_k=1,
            random_seed=20260726,
            resample_unit="objects",
        )
        self.assertEqual(boot_obj.reference_ranks.tolist(), [1.0, 3.0, 2.0])
        self.assertLessEqual(int(np.sum(boot_obj.simulated_ranks[:, 1] == 1.0)), 3)

        obs_tensor = np.repeat(ref_mat[:, None, :], 4, axis=1) + np.random.default_rng(7).normal(
            0.0, 0.01, size=(3, 4, 2)
        )
        boot_obs = bootstrap_rank_stability(
            obs_tensor,
            [0.5, 0.5],
            evaluator=evaluator,
            iterations=20,
            top_k=1,
            random_seed=20260726,
            resample_unit="observations",
        )
        self.assertEqual(boot_obs.reference_ranks.tolist(), [1.0, 3.0, 2.0])

        tied_stability = weight_perturbation_stability(
            [[1.0, 1.0], [1.0, 1.0], [0.2, 0.2]],
            [0.5, 0.5],
            iterations=10,
            top_k=1,
            random_seed=42,
        )
        rows = _stability_rows(tied_stability, ["O1", "O2", "O3"], ["Obj1", "Obj2", "Obj3"])
        self.assertEqual(tied_stability.first_place_retention, 1.0)
        self.assertEqual(rows[0]["first_place_rate"], 1.0)
        self.assertEqual(rows[1]["first_place_rate"], 1.0)
        self.assertEqual(rows[2]["first_place_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
