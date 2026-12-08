from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.validate_state import validate_state


class ModelingReasoningTimingTests(unittest.TestCase):
    def test_missing_contract_is_reported_at_model_selected_not_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            evidence = project / "analysis" / "model-selection.json"
            evidence.parent.mkdir(parents=True)
            evidence.write_text("{}\n", encoding="utf-8")
            state_path = project / "state" / "project-state.yaml"
            state_path.parent.mkdir(parents=True)
            states = [
                "INTAKE",
                "PROBLEM_PARSED",
                "DATA_AUDITED",
                "BASELINE_READY",
                "MODEL_SELECTED",
            ]
            history = []
            for index, state in enumerate(states):
                history.append(
                    {
                        "from_state": None if index == 0 else states[index - 1],
                        "to_state": state,
                        "timestamp": f"2026-08-14T00:00:0{index}+00:00",
                        "reason": "timing regression",
                        "evidence": [] if index == 0 else ["analysis/model-selection.json"],
                    }
                )
            value = {
                "project_name": "timing-regression",
                "current_state": "MODEL_SELECTED",
                "reason": "model selected",
                "completion": {
                    "materials_registered": True,
                    "mode_confirmed": True,
                    "questions_mapped": True,
                    "constraints_recorded": True,
                    "data_audit_recorded": True,
                    "baseline_defined": True,
                    "model_selected": True,
                    "validation_designed": True,
                },
                "evidence": ["analysis/model-selection.json"],
                "history": history,
            }

            errors, _ = validate_state(value, state_path, True)

            self.assertTrue(
                any("Modeling Reasoning contract is missing" in error for error in errors),
                errors,
            )


if __name__ == "__main__":
    unittest.main()
