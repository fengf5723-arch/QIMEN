from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.interpretation import write_interpretation


class InterpretationTests(unittest.TestCase):
    def test_five_layers_and_source_labels_are_rendered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            path, _ = write_interpretation(project, "Q1", {"conclusions": [{"text": "fact"}], "limitations": ["limit"], "validation": ["v"]}, ["author view"])
            text = path.read_text(encoding="utf-8")
            for heading in ("事实", "比较", "机制", "稳定性", "边界"):
                self.assertIn(heading, text)
            self.assertIn("author_interpretation", text)


if __name__ == "__main__":
    unittest.main()
