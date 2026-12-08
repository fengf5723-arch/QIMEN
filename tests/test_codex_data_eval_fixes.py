"""Regression tests for Codex audit fixes #3, #11, #12, #13, #14, #15."""

from __future__ import annotations

import importlib.util
import itertools
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from cumcm_lab.evaluation.comparison import compare_rankings, top_k_consistency
from cumcm_lab.prediction.metrics import mae, metric_bundle, rmse, smape
from cumcm_lab.statistics import tabular_ml
from cumcm_lab.statistics.tabular_ml import (
    evaluate_clustering_stability,
    evaluate_tabular_classifiers,
)

SKLEARN_AVAILABLE = importlib.util.find_spec("sklearn") is not None


@unittest.skipUnless(SKLEARN_AVAILABLE, "scikit-learn is required for tabular ML tests")
class CodexTabularMlFixesTests(unittest.TestCase):
    def test_fix03_majority_baseline_retained_on_imbalanced_noise(self) -> None:
        rng = np.random.default_rng(8)
        y = np.array([0] * 45 + [1] * 15)
        X = rng.normal(size=(60, 12))

        res = evaluate_tabular_classifiers(
            X,
            y,
            selection_metric="accuracy",
            cv_splits=3,
            n_repeats_importance=1,
        )
        maj_acc = res["models"]["majority_class"]["accuracy"]
        log_acc = res["models"]["logistic_l2"]["accuracy"]
        self.assertGreater(maj_acc, log_acc)
        self.assertEqual(res["selected_model"], "majority_class")
        self.assertEqual(res["best_baseline_model"], "majority_class")
        self.assertTrue(res["baseline_retained"])
        self.assertIn("majority_class", res["selection_reason"])
        self.assertIn("majority_class", res["feature_importance_by_model"])
        self.assertIn("logistic_l2", res["feature_importance_by_model"])
        self.assertTrue(any("majority_class" in w for w in res["warnings"]))

    def test_fix11_group_and_time_cv_split_strategies(self) -> None:
        rng = np.random.default_rng(42)
        n_groups = 12
        rows_per_group = 6
        groups = np.repeat(np.arange(n_groups), rows_per_group)
        group_labels = np.array([i % 2 for i in range(n_groups)])
        y = np.repeat(group_labels, rows_per_group)
        # Pure entity-ID signal memorized under row-random CV but impossible under group CV
        entity_signature = np.repeat(rng.normal(0.0, 5.0, size=(n_groups, 2)), rows_per_group, axis=0)
        X = entity_signature + rng.normal(0.0, 0.01, size=entity_signature.shape)

        res_group = evaluate_tabular_classifiers(
            X,
            y,
            groups=groups,
            split_strategy="group",
            cv_splits=4,
            seed=20261123,
            n_repeats_importance=1,
        )
        self.assertEqual(res_group["split_strategy"], "group")
        self.assertEqual(res_group["evaluated_row_count"], len(y))
        self.assertEqual(res_group["leakage_audit"]["split_strategy"], "group")
        # Group-level holdout prevents entity memorization (unlike row-shuffled stratified CV)
        self.assertLess(res_group["models"]["random_forest"]["accuracy"], 0.85)

        # Providing groups with default split_strategy="stratified" automatically switches to group CV
        res_auto_group = evaluate_tabular_classifiers(
            X,
            y,
            groups=groups,
            cv_splits=4,
            seed=20261123,
            n_repeats_importance=1,
        )
        self.assertEqual(res_auto_group["split_strategy"], "group")

        # Chronological TimeSeriesSplit
        n_time = 60
        x_time = rng.normal(size=(n_time, 3))
        y_time = (x_time[:, 0] + rng.normal(0.0, 0.3, size=n_time) > 0.0).astype(int)
        res_time = evaluate_tabular_classifiers(
            x_time,
            y_time,
            split_strategy="time",
            cv_splits=4,
            seed=20261123,
            n_repeats_importance=1,
        )
        self.assertEqual(res_time["split_strategy"], "time")
        self.assertLess(res_time["evaluated_row_count"], n_time)
        self.assertGreater(res_time["evaluated_row_count"], 0)
        self.assertEqual(res_time["leakage_audit"]["split_strategy"], "time")

        with self.assertRaisesRegex(ValueError, "split_strategy"):
            evaluate_tabular_classifiers(x_time, y_time, split_strategy="invalid_mode")
        with self.assertRaisesRegex(ValueError, "groups"):
            evaluate_tabular_classifiers(x_time, y_time, split_strategy="group")

    def test_fix12_all_null_categorical_and_numeric_columns_do_not_crash(self) -> None:
        df_cat = pd.DataFrame({"x": list(range(20)), "channel": [None] * 20})
        y = [0, 1] * 10
        res_cat = evaluate_tabular_classifiers(
            df_cat,
            y,
            cv_splits=2,
            n_repeats_importance=1,
        )
        self.assertIn(res_cat["selected_model"], res_cat["models"])
        self.assertEqual(res_cat["feature_names"], ["x", "channel"])
        self.assertTrue(any("channel" in w for w in res_cat["warnings"]))

        df_num = pd.DataFrame({"x": np.linspace(0.0, 1.0, 20), "empty_num": [np.nan] * 20})
        res_num = evaluate_tabular_classifiers(
            df_num,
            y,
            cv_splits=2,
            n_repeats_importance=1,
        )
        self.assertIn(res_num["selected_model"], res_num["models"])
        self.assertTrue(any("empty_num" in w for w in res_num["warnings"]))

    def test_fix13_constant_rows_no_cluster_and_resample_preprocessing(self) -> None:
        res_const = evaluate_clustering_stability(
            np.ones((16, 2)),
            k_range=[2, 3],
            n_bootstrap=3,
        )
        self.assertFalse(res_const["clustering_supported"])
        self.assertIsNone(res_const["recommended_k"])
        self.assertIsNone(res_const["recommended_algorithm"])
        self.assertEqual(len(set(res_const["recommended_labels"])), 1)
        self.assertEqual(res_const["recommended_labels"], [0] * 16)
        self.assertTrue(any("Constant or degenerate" in w for w in res_const["warnings"]))

        # Verify preprocessing is refit inside each bootstrap resample rather than only once globally
        rng = np.random.default_rng(123)
        X_blobs = np.vstack([
            rng.normal(0.0, 0.3, size=(12, 2)),
            rng.normal(5.0, 0.3, size=(12, 2)),
        ])
        with patch.object(
            tabular_ml,
            "_preprocess_cluster_matrix",
            wraps=tabular_ml._preprocess_cluster_matrix,
        ) as spy_pre:
            res_blobs = evaluate_clustering_stability(
                X_blobs,
                k_range=[2],
                n_bootstrap=4,
                seed=20261123,
            )
        self.assertTrue(res_blobs["clustering_supported"])
        self.assertEqual(res_blobs["recommended_k"], 2)
        self.assertEqual(res_blobs["bootstrap_preprocessing_scope"], "resample_only")
        # 1 full-data call + 2 algorithms * 4 bootstrap pairs (each calling preprocess on 2 resamples)
        self.assertGreaterEqual(spy_pre.call_count, 1 + 2 * 4)


class CodexEvaluationAndPredictionFixesTests(unittest.TestCase):
    def test_fix14_top_k_consistency_tie_aware_and_permutation_invariant(self) -> None:
        c1 = top_k_consistency([1.5, 1.5, 3.0], [1.0, 2.0, 3.0], 1)
        c2 = top_k_consistency([1.5, 1.5, 3.0], [2.0, 1.0, 3.0], 1)
        self.assertAlmostEqual(c1, 0.5, places=12)
        self.assertAlmostEqual(c2, 0.5, places=12)
        self.assertEqual(c1, c2)

        # Strict invariance across all 24 permutations for multi-tie rankings
        ref = np.array([1.0, 2.5, 2.5, 4.0])
        cand = np.array([2.0, 1.0, 3.5, 3.5])
        base_k2 = top_k_consistency(ref, cand, 2)
        for perm in itertools.permutations(range(4)):
            idx = list(perm)
            self.assertAlmostEqual(
                top_k_consistency(ref[idx], cand[idx], 2),
                base_k2,
                places=12,
            )

        # Untied rankings remain exact
        self.assertEqual(top_k_consistency([1, 2, 3, 4], [1, 2, 4, 3], 2), 1.0)
        self.assertEqual(top_k_consistency([1, 2, 3, 4], [4, 3, 2, 1], 2), 0.0)

        # compare_rankings first_place_same is also order-invariant under first-place ties
        cmp_a = compare_rankings([1.5, 1.5, 3.0], {"c": [1.0, 2.0, 3.0]}, top_k=1)[0]
        cmp_b = compare_rankings([1.5, 1.5, 3.0], {"c": [2.0, 1.0, 3.0]}, top_k=1)[0]
        self.assertEqual(cmp_a.top_k_consistency, cmp_b.top_k_consistency)
        self.assertEqual(cmp_a.first_place_same, cmp_b.first_place_same)

    def test_fix15_metric_bundle_rejects_missing_predictions_by_default_and_reports_coverage(self) -> None:
        actual = [1.0, 3.0, 8.0]
        partial_pred = [1.0, np.nan, np.nan]
        full_pred = [1.0, 3.0, 7.0]

        with self.assertRaisesRegex(ValueError, "non-finite"):
            metric_bundle(actual, partial_pred, insample=[1, 2, 3], seasonal_period=1)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            mae(actual, partial_pred)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            rmse(actual, partial_pred)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            smape(actual, partial_pred)

        partial_res = metric_bundle(
            actual,
            partial_pred,
            insample=[1, 2, 3],
            seasonal_period=1,
            allow_missing_predictions=True,
        )
        self.assertAlmostEqual(float(partial_res["mae"]), 0.0)
        self.assertEqual(partial_res["valid_count"], 1)
        self.assertEqual(partial_res["total_count"], 3)
        self.assertEqual(partial_res["missing_prediction_count"], 2)
        self.assertAlmostEqual(float(partial_res["prediction_coverage"]), 1.0 / 3.0)

        full_res = metric_bundle(actual, full_pred, insample=[1, 2, 3], seasonal_period=1)
        self.assertAlmostEqual(float(full_res["mae"]), 1.0 / 3.0)
        self.assertEqual(full_res["valid_count"], 3)
        self.assertEqual(full_res["total_count"], 3)
        self.assertEqual(full_res["missing_prediction_count"], 0)
        self.assertAlmostEqual(float(full_res["prediction_coverage"]), 1.0)

        # Missing actual target with finite predictions is allowed and distinguished from missing predictions
        missing_actual_res = metric_bundle(
            [1.0, np.nan, 8.0],
            [1.0, 3.0, 7.0],
            insample=[1, 2, 3],
            seasonal_period=1,
        )
        self.assertEqual(missing_actual_res["valid_count"], 2)
        self.assertEqual(missing_actual_res["total_count"], 3)
        self.assertEqual(missing_actual_res["missing_prediction_count"], 0)
        self.assertAlmostEqual(float(missing_actual_res["prediction_coverage"]), 1.0)


if __name__ == "__main__":
    unittest.main()
