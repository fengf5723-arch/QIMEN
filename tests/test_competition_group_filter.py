from __future__ import annotations

import csv
import json
import unittest
from collections import Counter
from pathlib import Path

from cumcm_lab.history.competition import CompetitionGroup, classify_competition_group


ROOT = Path(__file__).resolve().parents[1]


class CompetitionGroupFilterTests(unittest.TestCase):
    def test_canonical_rules_do_not_project_modern_groups_backwards(self) -> None:
        self.assertEqual(classify_competition_group(1992, "A"), CompetitionGroup.HISTORICAL_MIXED)
        self.assertEqual(classify_competition_group(2005, "A"), CompetitionGroup.UNDERGRADUATE)
        self.assertEqual(classify_competition_group(2005, "C"), CompetitionGroup.VOCATIONAL_COLLEGE)
        self.assertEqual(classify_competition_group(2025, "C"), CompetitionGroup.UNDERGRADUATE)
        self.assertEqual(classify_competition_group(2025, "E"), CompetitionGroup.VOCATIONAL_COLLEGE)

    def test_all_records_and_candidates_obey_group_contract(self) -> None:
        groups = Counter()
        for path in (ROOT / "knowledge/cumcm-history/problems").glob("*/*/problem-metadata.json"):
            groups[json.loads(path.read_text(encoding="utf-8"))["competition_group"]] += 1
        self.assertEqual(groups, {"undergraduate": 61, "vocational_college": 54, "historical_mixed": 14})
        with (ROOT / "knowledge/cumcm-history/v0.7.0-candidates.csv").open(encoding="utf-8-sig", newline="") as handle:
            self.assertTrue(all(row["group"] == "undergraduate" for row in csv.DictReader(handle)))


if __name__ == "__main__":
    unittest.main()
