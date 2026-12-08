from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import select_topics


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionCFallbackTests(unittest.TestCase):
    def test_c_can_outrank_unfinishable_a_and_b(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            problem_root = root / "problems"
            for code in ("A", "B", "C"):
                source = ROOT / f"knowledge/cumcm-history/problems/2025/{code}/problem-metadata.json"
                payload = json.loads(source.read_text(encoding="utf-8"))
                if code in {"A", "B"}:
                    payload.update(title=f"{code} 复杂PDE COMSOL", overall_skill_support="unsupported", competition_72h_risk="high")
                else:
                    payload.update(overall_skill_support="fully_supported", competition_72h_risk="low")
                target = problem_root / code / "problem-metadata.json"
                target.parent.mkdir(parents=True)
                target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            summary = select_topics(project=root / "project", problem_root=problem_root, group="undergraduate", profile_path=ROOT / "human/team-profile.yaml")
            self.assertEqual(summary["first_recommendation"]["problem_code"], "C")
            self.assertTrue(summary["author_confirmation_required"])


if __name__ == "__main__":
    unittest.main()
