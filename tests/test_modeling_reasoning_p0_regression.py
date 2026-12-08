"""P0 Modeling Reasoning bypass-regression and legacy-identity tests.

These verify the four confirmed bypasses are closed, that legacy identity is
explicit, and that modeling reasoning is enforced by default (a managed
project without a contract is blocked, regardless of any marker).  They are
the P0-8 acceptance tests named in the authority-freeze DAG.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.validate_state import validate_state
from src.cumcm_lab.paper_strategy.config import (
    load_manifest_question,
    load_manifest_question_readonly,
)
from src.cumcm_lab.paper_strategy.model_choice import write_model_choice
from src.cumcm_lab.reasoning import (
    project_mode,
    reasoning_consumable,
    reasoning_contract_path,
)
from tests.test_modeling_reasoning_failure_driven import _base_contract


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _validated_manifest(project: Path) -> None:
    _write_json(
        project / "outputs" / "results-manifest.json",
        {
            "schema_version": 1,
            "project": {},
            "questions": {"Q1": {"status": "validated", "source_experiment": "EXP-Q1-001"}},
            "change_log": [],
        },
    )


def _write_contract(project: Path, contract: dict) -> None:
    _write_json(reasoning_contract_path(project, "Q1"), contract)


def _validated_state() -> dict:
    return {
        "schema_version": 1,
        "project_name": "managed-by-default",
        "current_state": "VALIDATED",
        "reason": "self-attested",
        "completion": {
            "materials_registered": True,
            "mode_confirmed": True,
            "questions_mapped": True,
            "constraints_recorded": True,
            "data_audit_recorded": True,
            "baseline_defined": True,
            "model_selected": True,
            "validation_designed": True,
            "code_run": True,
            "experiment_registered": True,
            "outputs_generated": True,
            "validation_completed": True,
        },
        "evidence": ["analysis/evidence.txt"],
        "history": [
            {"from_state": None, "to_state": "INTAKE", "timestamp": "2026-08-13T00:00:00+00:00", "reason": "start", "evidence": []},
            *[
                {"from_state": before, "to_state": after, "timestamp": f"2026-08-13T00:00:0{index}+00:00", "reason": "self-attested", "evidence": ["analysis/evidence.txt"]}
                for index, (before, after) in enumerate(
                    zip(
                        ["INTAKE", "PROBLEM_PARSED", "DATA_AUDITED", "BASELINE_READY", "MODEL_SELECTED", "IMPLEMENTED"],
                        ["PROBLEM_PARSED", "DATA_AUDITED", "BASELINE_READY", "MODEL_SELECTED", "IMPLEMENTED", "VALIDATED"],
                    ),
                    start=1,
                )
            ],
        ],
    }


class ModelingReasoningP0RegressionTests(unittest.TestCase):
    def test_bypass_b_model_choice_requires_reasoning(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            (project / "paper" / "strategy").mkdir(parents=True)
            (project / "paper" / "strategy" / "Q1-model-selection.md").write_text(
                "generated", encoding="utf-8"
            )
            # The model-choice file exists, but no reasoning authority backs it.
            self.assertFalse(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )

    def test_bypass_d_write_model_choice_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            with self.assertRaisesRegex(ValueError, "Modeling Reasoning"):
                write_model_choice(
                    project,
                    "Q1",
                    {"source_experiment": "EXP-Q1-001", "selected_model": "LINEAR"},
                    None,
                )

    def test_managed_cannot_downgrade_to_legacy_by_deleting_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _write_contract(project, _base_contract())
            self.assertEqual(project_mode(project), "managed")
            self.assertTrue(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )
            # Deleting the contract must not downgrade to legacy.
            reasoning_contract_path(project, "Q1").unlink()
            self.assertEqual(project_mode(project), "managed")
            self.assertFalse(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )

    def test_absence_grants_no_legacy_and_never_restores_consumability(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            self.assertEqual(project_mode(project), "managed")
            self.assertFalse(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )

    def test_legacy_read_compatibility_and_publication_block(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _validated_manifest(project)
            _write_json(
                project / "state" / "legacy-identity.json",
                {"schema_version": 1, "legacy": True, "reason": "archived"},
            )
            self.assertEqual(project_mode(project), "legacy")
            self.assertFalse(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )
            # Publication is blocked; read-only audit is allowed.
            with self.assertRaisesRegex(ValueError, "legacy"):
                load_manifest_question(project, "Q1")
            question = load_manifest_question_readonly(project, "Q1")
            self.assertEqual(question["status"], "validated")

    def test_managed_with_valid_contract_consumes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _validated_manifest(project)
            _write_contract(project, _base_contract())
            question = load_manifest_question(project, "Q1")
            self.assertEqual(question["status"], "validated")

    def test_new_managed_project_without_marker_or_contract_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _validated_manifest(project)
            (project / "analysis").mkdir(parents=True)
            (project / "analysis" / "evidence.txt").write_text("ran\n", encoding="utf-8")

            # 1. Not legacy: managed by default, no marker and no contract.
            self.assertEqual(project_mode(project), "managed")

            # 2. validate_state blocks a self-attested VALIDATED state.
            errors, _ = validate_state(
                _validated_state(), project / "state" / "project-state.yaml", True
            )
            self.assertTrue(
                any("Modeling Reasoning" in error for error in errors),
                f"managed VALIDATED incorrectly accepted: {errors}",
            )

            # 3. load_manifest_question blocks.
            with self.assertRaisesRegex(ValueError, "Modeling Reasoning"):
                load_manifest_question(project, "Q1")

            # 4. Paper publication path blocks.
            self.assertFalse(
                reasoning_consumable(project, "Q1", {"source_experiment": "EXP-Q1-001"})
            )
            with self.assertRaisesRegex(ValueError, "Modeling Reasoning"):
                write_model_choice(
                    project,
                    "Q1",
                    {"source_experiment": "EXP-Q1-001", "selected_model": "LINEAR"},
                    None,
                )


if __name__ == "__main__":
    unittest.main()
