from __future__ import annotations

import csv
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class HistoryCandidateSelectionTests(unittest.TestCase):
    def test_exactly_five_ranked_candidates_stop_before_solving(self) -> None:
        path = ROOT / "knowledge/cumcm-history/v0.7.0-candidates.csv"
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 5)
        self.assertEqual([row["recommendation"] for row in rows], ["第一推荐", "第二推荐", "第三推荐", "备用一", "备用二"])
        self.assertTrue(all(int(row["question_count"]) >= 3 for row in rows))
        self.assertTrue(all(int(row["attachment_count"]) > 0 for row in rows))
        self.assertTrue(all("未自动求解" in row["reason"] for row in rows))


if __name__ == "__main__":
    unittest.main()
