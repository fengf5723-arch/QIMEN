from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import load_team_profile


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionProfileTests(unittest.TestCase):
    def test_profile_separates_author_system_and_combined_capability(self) -> None:
        profile = load_team_profile(ROOT / "human/team-profile.yaml")
        self.assertEqual(set(profile) & {"author_understanding", "system_execution", "combined_capability"}, {"author_understanding", "system_execution", "combined_capability"})
        self.assertEqual(profile["combined_capability"]["confirmation_owner"], "author")

    def test_missing_separation_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "profile.yaml"
            path.write_text(json.dumps({"author_understanding": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_team_profile(path)


if __name__ == "__main__":
    unittest.main()
