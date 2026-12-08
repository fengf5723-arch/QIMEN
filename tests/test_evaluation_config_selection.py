from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.evaluation.config import load_evaluation_config
from src.cumcm_lab.evaluation.selection import (
    SelectionContext,
    select_evaluation_methods,
)


class EvaluationConfigSelectionTests(unittest.TestCase):
    def test_config_requires_purpose_equal_baseline_and_positive_bootstrap(self) -> None:
        valid = {
            "task": {
                "question_id": "Q1",
                "type": "comprehensive_ranking",
                "output": "ranking",
                "purpose": "Rank synthetic engineering alternatives.",
            },
            "weighting": {
                "methods": ["equal", "entropy"],
                "selected_method": "entropy",
            },
            "evaluation": {
                "methods": ["weighted_score", "topsis"],
                "selected_method": "topsis",
            },
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "evaluation-config.json"
            path.write_text(json.dumps(valid), encoding="utf-8")
            config, validator = load_evaluation_config(path)
            self.assertEqual(config["weighting"]["selected_method"], "entropy")
            self.assertIn("built-in", validator)
            invalid = json.loads(json.dumps(valid))
            invalid["task"]["purpose"] = ""
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "task.purpose"):
                load_evaluation_config(path)
            invalid = json.loads(json.dumps(valid))
            invalid["weighting"]["methods"] = ["entropy"]
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mandatory equal baseline"):
                load_evaluation_config(path)
            invalid = json.loads(json.dumps(valid))
            invalid["stability"] = {"bootstrap_iterations": 0}
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "positive integer"):
                load_evaluation_config(path)

    def test_ahp_and_fuzzy_config_require_real_inputs(self) -> None:
        base = {
            "task": {
                "question_id": "Q1",
                "type": "grading",
                "output": "grading",
                "purpose": "Assign explicit synthetic grades.",
            },
            "weighting": {
                "methods": ["equal", "ahp"],
                "selected_method": "ahp",
                "ahp": {"matrix_file": "", "source": ""},
            },
            "evaluation": {
                "methods": ["fuzzy"],
                "selected_method": "fuzzy",
                "fuzzy": {"grades": ["good", "poor"]},
            },
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "evaluation-config.json"
            path.write_text(json.dumps(base), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "matrix_file"):
                load_evaluation_config(path)

            valid = json.loads(json.dumps(base))
            valid["weighting"]["ahp"] = {
                "matrix_file": "config/ahp.csv",
                "source": "synthetic fixture C",
                "confirmed_by_human": True,
            }
            path.write_text(json.dumps(valid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "membership_file or relation_matrix"):
                load_evaluation_config(path)

            unconfirmed = json.loads(json.dumps(valid))
            unconfirmed["weighting"]["ahp"]["confirmed_by_human"] = False
            path.write_text(json.dumps(unconfirmed), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "confirmed_by_human=true"):
                load_evaluation_config(path)

    def test_method_selection_is_structural_and_does_not_stack_everything(self) -> None:
        selected = select_evaluation_methods(
            SelectionContext(
                has_expert_judgment=True,
                expert_source_recorded=True,
                needs_ideal_point_distance=True,
                high_indicator_correlation=True,
                needs_dimension_reduction=True,
                object_count=10,
                indicator_count=4,
            )
        )
        self.assertEqual(selected.selected_weight_method, "ahp")
        self.assertEqual(selected.selected_evaluation_method, "topsis")
        self.assertEqual(selected.auxiliary_methods, ["pca"])
        self.assertLessEqual(len(selected.comparison_methods), 2)

        with self.assertRaisesRegex(ValueError, "source is not recorded"):
            select_evaluation_methods(
                SelectionContext(
                    has_expert_judgment=True,
                    expert_source_recorded=False,
                )
            )


if __name__ == "__main__":
    unittest.main()
