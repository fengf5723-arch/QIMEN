from __future__ import annotations

import unittest
from pathlib import Path

import pandas as pd

from src.cumcm_lab.audit.time_series import audit_time_series


class DataAuditTests(unittest.TestCase):
    def test_duplicate_and_missing_time_points_are_reported(self) -> None:
        frame = pd.DataFrame(
            {
                "date": [
                    "2024-01-01",
                    "2024-02-01",
                    "2024-02-01",
                    "2024-04-01",
                ],
                "value": [1.0, 2.0, 2.1, 4.0],
            }
        )
        original = frame.copy(deep=True)
        report = audit_time_series(
            frame,
            source_path=Path("synthetic.csv"),
            encoding="utf-8",
            time_column="date",
            target_column="value",
            frequency="MS",
        )
        self.assertEqual(report["time"]["duplicate_timestamp_rows"], 2)
        self.assertEqual(report["time"]["missing_time_points_count"], 1)
        pd.testing.assert_frame_equal(frame, original)

    def test_trend_is_described_as_a_signal(self) -> None:
        frame = pd.DataFrame(
            {
                "date": pd.date_range("2020-01-01", periods=20, freq="MS"),
                "value": list(range(20)),
            }
        )
        report = audit_time_series(
            frame,
            source_path=Path("synthetic.csv"),
            encoding="utf-8",
            time_column="date",
            target_column="value",
        )
        self.assertIn("迹象", report["structure"]["trend"]["wording"])
        self.assertTrue(report["structure"]["trend"]["detected"])

    def test_calendar_monthly_frequency_is_regular_despite_day_lengths(self) -> None:
        frame = pd.DataFrame(
            {
                "date": pd.date_range("2020-01-01", periods=24, freq="MS"),
                "value": list(range(24)),
            }
        )
        report = audit_time_series(
            frame,
            source_path=Path("synthetic.csv"),
            encoding="utf-8",
            time_column="date",
            target_column="value",
            frequency="MS",
        )
        self.assertTrue(report["time"]["regular"])
        self.assertEqual(report["time"]["missing_time_points_count"], 0)


if __name__ == "__main__":
    unittest.main()
