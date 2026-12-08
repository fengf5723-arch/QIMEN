from __future__ import annotations

import json
import unittest
from pathlib import Path

from scripts.check_statistics_equivalence import run_equivalence


ROOT = Path(__file__).resolve().parents[1]


class StatisticsEquivalenceTests(unittest.TestCase):
    def test_golden_contracts_are_stable_and_current_execution_matches(self) -> None:
        golden = ROOT / "tests" / "golden" / "statistics"
        files = sorted(golden.glob("*-summary.json"))
        self.assertEqual(len(files), 5)
        for path in files:
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["source_release"], "v0.5.1")
            self.assertNotIn("timestamp", payload)
            self.assertNotIn("git_commit", payload)
        self.assertEqual(run_equivalence(), [])


if __name__ == "__main__":
    unittest.main()
