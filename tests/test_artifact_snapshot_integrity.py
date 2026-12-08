from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.workflows.artifacts import (
    build_artifact_index,
    verify_artifact_index,
)


class ArtifactSnapshotIntegrityTests(unittest.TestCase):
    def test_shared_source_can_change_but_snapshot_tampering_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            experiment_id = "EXP-Q1-001"
            run = project / "experiments" / "runs" / experiment_id
            run.mkdir(parents=True)
            (run / "experiment.json").write_text("{}", encoding="utf-8")
            shared = project / "paper" / "generated" / "Q1-results.md"
            shared.parent.mkdir(parents=True)
            shared.write_text("experiment A", encoding="utf-8")
            index = build_artifact_index(
                project=project,
                experiment_id=experiment_id,
                question_id="Q1",
                outputs=[
                    {
                        "path": "paper/generated/Q1-results.md",
                        "kind": "other",
                    }
                ],
                destination=run / "artifact-index.json",
            )
            record = next(
                item
                for item in index["artifacts"]
                if item["original_path"] == "paper/generated/Q1-results.md"
            )
            snapshot = project / record["snapshot_path"]
            original_snapshot = snapshot.read_bytes()
            shared.write_text("experiment B", encoding="utf-8")
            self.assertEqual(verify_artifact_index(project, index), [])
            self.assertEqual(snapshot.read_bytes(), original_snapshot)
            snapshot.write_text("tampered", encoding="utf-8")
            errors = verify_artifact_index(project, index)
            self.assertTrue(
                any(record["snapshot_path"] in error for error in errors),
                errors,
            )

    def test_existing_different_snapshot_is_never_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            experiment_id = "EXP-Q1-001"
            run = project / "experiments" / "runs" / experiment_id
            run.mkdir(parents=True)
            (run / "experiment.json").write_text("{}", encoding="utf-8")
            shared = project / "outputs" / "results-manifest.json"
            shared.parent.mkdir(parents=True)
            shared.write_text("source", encoding="utf-8")
            target = run / "snapshots" / "outputs" / "results-manifest.json"
            target.parent.mkdir(parents=True)
            target.write_text("different", encoding="utf-8")
            with self.assertRaisesRegex(FileExistsError, "immutable snapshot"):
                build_artifact_index(
                    project=project,
                    experiment_id=experiment_id,
                    question_id="Q1",
                    outputs=[],
                    destination=run / "artifact-index.json",
                )
            self.assertEqual(target.read_text(encoding="utf-8"), "different")


if __name__ == "__main__":
    unittest.main()
