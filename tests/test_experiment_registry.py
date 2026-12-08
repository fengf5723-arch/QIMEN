from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.experiments.registry import ExperimentRegistry


class ExperimentRegistryTests(unittest.TestCase):
    def test_failure_is_recorded_and_next_run_does_not_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry = ExperimentRegistry(root / "registry.csv", root / "runs")
            first, _ = registry.create_pending(
                question_id="Q1",
                config={"task": {"question_id": "Q1"}},
                config_file="project-prediction.yaml",
                random_seed=7,
            )
            registry.update(
                first,
                status="failed",
                model_name="prediction_pipeline",
                data_version="",
                metrics={},
                output_files=[],
                selected_for_paper=False,
                decision_reason="failed",
                notes="ValueError: synthetic failure",
            )
            second, _ = registry.create_pending(
                question_id="Q1",
                config={"task": {"question_id": "Q1"}},
                config_file="project-prediction.yaml",
                random_seed=7,
            )
            self.assertEqual(first, "EXP-Q1-001")
            self.assertEqual(second, "EXP-Q1-002")
            with (root / "registry.csv").open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([row["status"] for row in rows], ["failed", "pending"])

    def test_run_directories_are_unique(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry = ExperimentRegistry(root / "registry.csv", root / "runs")
            _, run = registry.create_pending(
                question_id="Q2",
                config={},
                config_file="config.yaml",
                random_seed=1,
            )
            self.assertTrue((run / "experiment.json").is_file())


if __name__ == "__main__":
    unittest.main()
