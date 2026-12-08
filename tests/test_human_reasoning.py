from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.config import ensure_project_scaffold
from cumcm_lab.paper_strategy.human_reasoning import prepare_human_prompts


class HumanReasoningTests(unittest.TestCase):
    def test_prompts_are_blank_and_existing_author_content_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ensure_project_scaffold(project)
            paths = prepare_human_prompts(project, "Q1")
            self.assertTrue(paths)
            h1 = project / "human/problem-understanding/Q1.yaml"
            value = json.loads(h1.read_text(encoding="utf-8"))
            self.assertTrue(all(not item["author_response"] for item in value["entries"]))
            value["entries"][0]["author_response"] = "作者原文"
            h1.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            prepare_human_prompts(project, "Q1")
            self.assertIn("作者原文", h1.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
