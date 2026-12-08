from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.experiments.manifest import update_prediction_manifest
from tests.modeling_reasoning_helpers import install_reasoning_contract


class ResultManifestTests(unittest.TestCase):
    def _project(self, root: Path) -> Path:
        for relative in (
            "outputs/tables",
            "outputs/figures",
            "outputs/history",
            "analysis",
            "provenance",
        ):
            (root / relative).mkdir(parents=True, exist_ok=True)
        (root / "outputs/results-manifest.json").write_text(
            json.dumps(
                {
                    "manifest_version": 1,
                    "project": {"name": "test", "updated_at": ""},
                    "questions": {},
                    "change_log": [],
                }
            ),
            encoding="utf-8",
        )
        (root / "provenance/data-manifest.json").write_text("{}", encoding="utf-8")
        return root

    def test_manifest_links_actual_experiment_and_preserves_questions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            future = project / "outputs/tables/future.csv"
            backtest = project / "outputs/tables/backtest.csv"
            comparison = project / "outputs/tables/comparison.csv"
            figure = project / "outputs/figures/residual.png"
            validation = project / "analysis/validation.json"
            for path in (future, backtest, comparison, figure, validation):
                path.write_text("test", encoding="utf-8")
            selection = {
                "primary_metric": "rmse",
                "baseline_model": "last_value",
                "baseline_metric": 2.0,
                "selected_metric": 1.0,
                "relative_improvement": 0.5,
                "risks": [],
            }
            install_reasoning_contract(project, "Q1", "EXP-Q1-001", selected_model="drift")
            manifest, backup = update_prediction_manifest(
                project=project,
                question_id="Q1",
                experiment_id="EXP-Q1-001",
                selected_model="drift",
                forecast_horizon=2,
                metrics={"mae": 0.8, "rmse": 1.0, "smape": 5.0},
                selection=selection,
                future_predictions=future,
                backtest_predictions=backtest,
                comparison_table=comparison,
                figures=[figure],
                validation_files=[validation],
                future_values=[10.0, 11.0],
            )
            self.assertIsNone(backup)
            self.assertEqual(
                manifest["questions"]["Q1"]["source_experiment"],
                "EXP-Q1-001",
            )
            self.assertEqual(manifest["questions"]["Q1"]["status"], "validated")


if __name__ == "__main__":
    unittest.main()
