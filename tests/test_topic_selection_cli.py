from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionCliTests(unittest.TestCase):
    def test_module_cli_writes_ten_contract_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ROOT / "src")
            env["PYTHONUTF8"] = "1"
            completed = subprocess.run([
                sys.executable, "-m", "cumcm_lab.cli", "competition", "select-topic",
                "--project", str(project),
                "--problems", str(ROOT / "knowledge/cumcm-history/problems/2025"),
                "--group", "undergraduate",
                "--selection-mode", "training",
                "--profile", str(ROOT / "human/team-profile.yaml"),
            ], cwd=ROOT, env=env, text=True, encoding="utf-8", capture_output=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            payload = json.loads(completed.stdout)
            self.assertEqual(payload["status"], "awaiting_author_confirmation")
            self.assertEqual(payload["selection_mode"], "training")
            output = project / "analysis/topic-selection"
            expected = {"A-analysis.json", "B-analysis.json", "C-analysis.json", "comparison.csv", "comparison.md", "recommendation.md", "risks.md", "author-confirmation.yaml", "evidence-map.json", "score-saturation-audit.md"}
            self.assertEqual({path.name for path in output.iterdir()}, expected)


if __name__ == "__main__":
    unittest.main()
