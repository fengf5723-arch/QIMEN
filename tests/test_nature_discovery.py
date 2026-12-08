from __future__ import annotations

import unittest

from pathlib import Path

from cumcm_lab.paper_strategy.nature_adapter import NATURE_SKILLS, discover_nature_skills


class NatureDiscoveryTests(unittest.TestCase):
    def test_discovery_reports_every_requested_skill_without_fabricating_availability(self) -> None:
        payload = discover_nature_skills()
        records = {item["skill_name"]: item for item in payload["skills"]}
        self.assertEqual(set(records), set(NATURE_SKILLS))
        self.assertTrue(all(isinstance(item["available"], bool) for item in records.values()))
        shared = records["nature-shared"]
        if shared["available"]:
            self.assertIsNotNone(shared["location"])
            self.assertTrue(Path(shared["location"]).exists(), shared["location"])
            self.assertIn(shared.get("environment_status", "installed"), {"installed", "present"})
        else:
            self.assertIsNone(shared["location"])
            self.assertIn(shared.get("environment_status", "absent"), {"absent", "environment-dependent"})


if __name__ == "__main__":
    unittest.main()
