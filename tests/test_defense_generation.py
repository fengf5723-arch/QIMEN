from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.defense import DEFENSE_FILES, generate_defense
from cumcm_lab.paper_strategy.types import GateAssessment


class DefenseGenerationTests(unittest.TestCase):
    def test_understanding_gaps_are_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            gates = {name: GateAssessment(name, name != "H3") for name in ("H1", "H2", "H3", "H4", "H5", "H6")}
            paths, gaps = generate_defense(project, "Q1", {"source_experiment": "EXP-Q1-001", "selected_model": "m"}, gates, {})
            self.assertEqual(len(paths), len(DEFENSE_FILES))
            self.assertEqual(gaps, 1)
            self.assertIn("AUTHOR_UNDERSTANDING_GAP", (project / "defense/author-understanding-check.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
