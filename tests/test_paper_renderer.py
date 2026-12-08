from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.reporting.paper_renderer import (
    render_prediction_fragments,
    render_template,
)
from tests.modeling_reasoning_helpers import install_reasoning_contract


class PaperRendererTests(unittest.TestCase):
    def test_missing_placeholder_raises(self) -> None:
        with self.assertRaisesRegex(KeyError, "Missing paper placeholder"):
            render_template("value={{Q1.metrics.rmse}}", {"Q1": {"metrics": {}}})

    def test_fragments_only_use_manifest_values(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = {
                "questions": {
                    "Q1": {
                        "selected_model": "drift",
                        "source_experiment": "EXP-Q1-001",
                        "forecast_horizon": 2,
                        "metrics": {"rmse": 1.2, "mae": 1.0, "smape": 4.5},
                        "baseline_comparison": {
                            "baseline_model": "last_value",
                            "primary_metric": "rmse",
                            "relative_improvement": 0.2,
                        },
                        "future_predictions_file": "outputs/tables/future.csv",
                        "backtest_predictions_file": "outputs/tables/backtest.csv",
                        "validation": ["analysis/validation.json"],
                        "limitations": ["synthetic limitation"],
                    }
                }
            }
            manifest_path = root / "outputs" / "results-manifest.json"
            manifest_path.parent.mkdir(parents=True)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            install_reasoning_contract(root, "Q1", "EXP-Q1-001", selected_model="drift")
            paths = render_prediction_fragments(
                manifest_path=manifest_path,
                question_id="Q1",
                output_directory=root / "paper",
                review_directory=root / "review",
            )
            self.assertEqual(len(paths), 5)
            results = (root / "paper/Q1-results.md").read_text(encoding="utf-8")
            self.assertIn("1.2", results)
            self.assertIn("EXP-Q1-001", results)
            self.assertIn("不表示对应事件已经发生", results)


if __name__ == "__main__":
    unittest.main()
