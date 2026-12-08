from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class HistoryEvaluationIsolationTests(unittest.TestCase):
    def test_fixtures_exclude_generated_problem_summaries(self) -> None:
        fixtures = sorted((ROOT / "evals/history-corpus/fixtures").glob("*/input.json"))
        self.assertEqual(len(fixtures), 9)
        for path in fixtures:
            payload = json.loads(path.read_text(encoding="utf-8"))
            serialized = json.dumps(payload, ensure_ascii=False).lower()
            self.assertNotIn("problem-summary", serialized)
            self.assertNotIn("problem_summary", serialized)
            self.assertIn("statement_sha256", payload)

    def test_after_improves_task_recall_without_model_piling(self) -> None:
        summary = json.loads((ROOT / "evals/history-corpus/results/summary.json").read_text(encoding="utf-8"))
        self.assertGreater(summary["after"]["task_identification_recall"], summary["before"]["task_identification_recall"])
        self.assertLessEqual(summary["after"]["model_piling_rate"], summary["before"]["model_piling_rate"])


if __name__ == "__main__":
    unittest.main()
