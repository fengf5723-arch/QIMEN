from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.nature_adapter import create_handoff


class NatureHandoffTests(unittest.TestCase):
    def test_handoff_contains_all_locked_files_and_no_invocation_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "analysis").mkdir()
            author = project / "author.md"
            author.write_text("author", encoding="utf-8")
            handoff_id, directory, request = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger={"claims": []},
                human_entries=[],
                figure_contracts=[],
            )
            self.assertTrue(handoff_id.startswith("HANDOFF-Q1"))
            for name in ("request.json", "technical-draft.md", "facts.md", "claims.json", "numbers.json", "human-input.md", "limitations.md", "terminology.yaml", "source-map.json", "instructions.md"):
                self.assertTrue((directory / name).is_file(), name)
            self.assertEqual(request["status"], "prepared")


if __name__ == "__main__":
    unittest.main()
