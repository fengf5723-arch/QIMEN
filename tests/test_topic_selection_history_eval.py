from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionHistoryEvalTests(unittest.TestCase):
    def test_17_isolated_cases_pass_without_papers_answers_or_awards(self) -> None:
        root = ROOT / "evals/topic-selection"
        summary = json.loads((root / "results/summary.json").read_text(encoding="utf-8"))
        self.assertEqual((summary["case_count"], summary["passed"], summary["failed"]), (17, 17, 0))
        self.assertEqual(summary["scoring_errors"], 0)
        self.assertFalse(summary["papers_answers_awards_used"])
        self.assertEqual(len(list((root / "fixtures").glob("*.json"))), 17)
        self.assertEqual(len(list((root / "expected").glob("*.json"))), 17)


if __name__ == "__main__":
    unittest.main()
