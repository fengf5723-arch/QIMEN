from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.experiments.registry import ExperimentRegistry
from src.cumcm_lab.workflows.artifacts import verify_artifact_index
from src.cumcm_lab.workflows.context import WorkflowContext


class WorkflowContextTests(unittest.TestCase):
    def test_context_is_immutable_and_round_trips(self) -> None:
        context = WorkflowContext(
            project_path=Path("/tmp/project"),
            question_id="Q1",
            experiment_id="EXP-Q1-001",
            task_type="test",
            config_path=Path("/tmp/project/config.yaml"),
            config_hash="a" * 64,
            data_hashes={"input": "b" * 64},
            package_version="0.5.1",
            git_commit=None,
            git_dirty=False,
            started_at="2026-07-30T00:00:00+00:00",
        )
        with self.assertRaises(TypeError):
            context.data_hashes["other"] = "c" * 64  # type: ignore[index]
        restored = WorkflowContext.from_dict(
            context.to_dict(project_relative=True),
            project_path=Path("/tmp/project"),
        )
        self.assertEqual(restored.to_dict(), context.to_dict())

    def test_unknown_context_version_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            WorkflowContext.from_dict({"schema_version": 2})

    def test_four_domains_share_terminal_snapshot_and_artifact_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            registry = ExperimentRegistry(
                project / "experiments" / "experiment-registry.csv",
                project / "experiments" / "runs",
            )
            config_path = project / "config.yaml"
            config_path.write_text("{}", encoding="utf-8")
            for suffix, domain in zip("POES", (
                "prediction",
                "optimization",
                "evaluation",
                "statistics",
            )):
                question_id = f"Q{suffix}"
                experiment_id, run = registry.create_pending(
                    question_id=question_id,
                    config={"task": {"type": domain}},
                    config_file="config.yaml",
                    random_seed=1,
                    model_name=f"{domain}_pipeline",
                )
                relative = f"outputs/{domain}-evidence.txt"
                artifact = project / relative
                artifact.parent.mkdir(parents=True, exist_ok=True)
                artifact.write_text(domain, encoding="utf-8")
                registry.write_detail(
                    run,
                    {
                        "status": "succeeded",
                        "data_hash": suffix.lower() * 64,
                        "output_files": [{"path": relative, "kind": "other"}],
                    },
                )

                detail = json.loads(
                    (run / "experiment.json").read_text(encoding="utf-8")
                )
                index = json.loads(
                    (run / "artifact-index.json").read_text(encoding="utf-8")
                )
                self.assertEqual(detail["schema_version"], 1)
                self.assertEqual(detail["experiment_id"], experiment_id)
                self.assertEqual(
                    detail["workflow_context"]["data_hashes"],
                    {"combined": suffix.lower() * 64},
                )
                self.assertTrue((run / "warnings-snapshot.json").is_file())
                self.assertFalse(verify_artifact_index(project, index))
                self.assertEqual(index["artifact_index_version"], 2)
                indexed = {
                    item["original_path"] for item in index["artifacts"]
                }
                self.assertIn(relative, indexed)
                self.assertIn(
                    f"experiments/runs/{experiment_id}/experiment.json",
                    indexed,
                )


if __name__ == "__main__":
    unittest.main()
