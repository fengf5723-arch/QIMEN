from __future__ import annotations

import unittest
import warnings

import numpy as np

from src.cumcm_lab.evaluation.audit import audit_indicator_data, require_audit_pass
from src.cumcm_lab.evaluation.indicators import indicator_from_mapping, parse_indicators
from src.cumcm_lab.evaluation.normalization import normalize_matrix
from src.cumcm_lab.evaluation.transforms import transform_indicators
from src.cumcm_lab.evaluation.types import IndicatorDirection, IndicatorSpec


class EvaluationIndicatorTests(unittest.TestCase):
    def test_four_numeric_directions_and_qualitative_encoding(self) -> None:
        indicators = [
            IndicatorSpec("benefit", "Benefit", IndicatorDirection.POSITIVE, unit="u"),
            IndicatorSpec("cost", "Cost", IndicatorDirection.NEGATIVE, unit="u"),
            IndicatorSpec(
                "target",
                "Target",
                IndicatorDirection.MIDPOINT,
                unit="u",
                target_value=10.0,
                maximum_deviation=10.0,
            ),
            IndicatorSpec(
                "interval",
                "Interval",
                IndicatorDirection.INTERVAL,
                unit="u",
                interval_lower=2.0,
                interval_upper=4.0,
                maximum_deviation=2.0,
            ),
            IndicatorSpec(
                "grade",
                "Grade",
                IndicatorDirection.QUALITATIVE,
                unit="level",
                qualitative_mapping={"low": 0.2, "medium": 0.6, "high": 1.0},
            ),
        ]
        raw = [
            [1, 1, 0, 1, "low"],
            [2, 2, 10, 3, "high"],
            [3, 3, 20, 6, "medium"],
        ]

        result = transform_indicators(raw, indicators)

        np.testing.assert_allclose(result.values[:, 0], [1, 2, 3])
        np.testing.assert_allclose(result.values[:, 1], [3, 2, 1])
        np.testing.assert_allclose(result.values[:, 2], [0, 1, 0])
        np.testing.assert_allclose(result.values[:, 3], [0.5, 1, 0])
        np.testing.assert_allclose(result.values[:, 4], [0.2, 1.0, 0.6])
        self.assertEqual(raw[0][1], 1, "Raw input must not be modified.")

    def test_indicator_metadata_rejects_unknown_and_incomplete_directions(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown direction"):
            indicator_from_mapping(
                {"indicator_id": "bad", "name": "Bad", "direction": "unknown"}
            )
        with self.assertRaisesRegex(ValueError, "requires target_value"):
            indicator_from_mapping(
                {"indicator_id": "mid", "name": "Mid", "direction": "midpoint"}
            )
        with self.assertRaisesRegex(ValueError, "requires both bounds"):
            indicator_from_mapping(
                {"indicator_id": "interval", "name": "Interval", "direction": "interval"}
            )
        with self.assertRaisesRegex(ValueError, "requires a mapping"):
            indicator_from_mapping(
                {
                    "indicator_id": "grade",
                    "name": "Grade",
                    "direction": "qualitative",
                }
            )

    def test_duplicate_indicator_metadata_is_rejected(self) -> None:
        payload = {
            "indicator_id": "I1",
            "name": "Quality",
            "direction": "positive",
            "unit": "score",
        }
        with self.assertRaisesRegex(ValueError, "Duplicate indicator IDs"):
            parse_indicators([payload, {**payload, "name": "Other"}])

    def test_normalization_methods_and_constant_column_policy(self) -> None:
        values = [[1.0, 2.0], [2.0, 4.0], [3.0, 8.0]]
        minmax = normalize_matrix(values, "minmax")
        vector = normalize_matrix(values, "vector")
        zscore = normalize_matrix(values, "zscore")
        robust = normalize_matrix(values, "robust")

        np.testing.assert_allclose(minmax.values[:, 0], [0.0, 0.5, 1.0])
        self.assertAlmostEqual(float(np.linalg.norm(vector.values[:, 0])), 1.0)
        self.assertAlmostEqual(float(np.mean(zscore.values[:, 0])), 0.0)
        np.testing.assert_allclose(robust.values[:, 0], [-1.0, 0.0, 1.0])

        with self.assertRaisesRegex(ValueError, "constant"):
            normalize_matrix([[1.0, 2.0], [1.0, 3.0]], "minmax")
        explicit = normalize_matrix(
            [[1.0, 2.0], [1.0, 3.0]],
            "minmax",
            constant_strategy="zeros",
        )
        np.testing.assert_allclose(explicit.values[:, 0], [0.0, 0.0])

    def test_audit_blocks_missing_constant_and_duplicate_objects(self) -> None:
        indicators = [
            IndicatorSpec("I1", "One", IndicatorDirection.POSITIVE, unit="u"),
            IndicatorSpec("I2", "Two", IndicatorDirection.POSITIVE, unit="u"),
        ]
        report = audit_indicator_data(
            [[1.0, 4.0], [None, 4.0], [3.0, 4.0]],
            indicators,
            object_ids=["A", "A", "C"],
        )
        codes = {issue.code for issue in report.issues}
        self.assertTrue(report.blocking)
        self.assertIn("missing_value", codes)
        self.assertIn("constant_indicator", codes)
        self.assertIn("duplicate_object_id", codes)
        with self.assertRaisesRegex(ValueError, "Evaluation audit blocked"):
            require_audit_pass(report)

    def test_audit_reports_correlation_without_deleting_indicators(self) -> None:
        indicators = [
            IndicatorSpec("I1", "One", IndicatorDirection.POSITIVE, unit="u"),
            IndicatorSpec("I2", "Two", IndicatorDirection.POSITIVE, unit="u"),
            IndicatorSpec("I3", "Three", IndicatorDirection.POSITIVE, unit="u"),
        ]
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            report = audit_indicator_data(
                [[1, 2, 3], [2, 4, 2], [3, 6, 5], [4, 8, 1], [5, 10, 4]],
                indicators,
            )
        codes = {issue.code for issue in report.issues}
        self.assertFalse(report.blocking)
        self.assertIn("high_indicator_correlation", codes)
        self.assertEqual(report.indicator_count, 3)


if __name__ == "__main__":
    unittest.main()
