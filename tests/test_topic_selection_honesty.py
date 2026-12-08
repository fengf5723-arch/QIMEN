from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import analyze_topic, load_team_profile


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionHonestyTests(unittest.TestCase):
    def test_analysis_never_claims_award_probability_solution_or_confirmation(self) -> None:
        problem = json.loads((ROOT / "knowledge/cumcm-history/problems/2025/B/problem-metadata.json").read_text(encoding="utf-8"))
        result = analyze_topic(problem, load_team_profile(ROOT / "human/team-profile.yaml"))
        self.assertEqual(result["honesty_boundary"], {
            "award_probability_estimated": False,
            "problem_solved": False,
            "topic_confirmed": False,
            "requires_author_confirmation": True,
        })
        self.assertNotIn("award_probability", result)


if __name__ == "__main__":
    unittest.main()
