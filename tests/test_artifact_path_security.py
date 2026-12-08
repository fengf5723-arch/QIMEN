from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.workflows.artifacts import (
    build_artifact_index,
    verify_artifact_index,
)


class ArtifactPathSecurityTests(unittest.TestCase):
    def test_build_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            run = project / "experiments" / "runs" / "EXP-Q1-001"
            run.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "traversal"):
                build_artifact_index(
                    project=project,
                    experiment_id="EXP-Q1-001",
                    question_id="Q1",
                    outputs=[{"path": "../escape.txt", "kind": "other"}],
                    destination=run / "artifact-index.json",
                )

    def test_verify_rejects_snapshot_outside_experiment(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run = project / "experiments" / "runs" / "EXP-Q1-001"
            run.mkdir(parents=True)
            (run / "experiment.json").write_text("{}", encoding="utf-8")
            shared = project / "shared.txt"
            shared.write_text("shared", encoding="utf-8")
            index = build_artifact_index(
                project=project,
                experiment_id="EXP-Q1-001",
                question_id="Q1",
                outputs=[{"path": "shared.txt", "kind": "other"}],
                destination=run / "artifact-index.json",
            )
            forged = copy.deepcopy(index)
            record = next(
                item
                for item in forged["artifacts"]
                if item["original_path"] == "shared.txt"
            )
            record["snapshot_path"] = "shared.txt"
            errors = verify_artifact_index(project, forged)
            self.assertTrue(any("snapshot-path" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
