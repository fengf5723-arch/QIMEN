"""Authority-derived P0 finalization attacks.

These tests exercise only the Revised Authority Freeze: one publication truth
source, runtime contract integrity, unique selected identity, and an explicit
fail-closed legacy boundary.  They intentionally do not exercise P0.5 quality
hardening, live binding, STALE propagation, or domain validators.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.validate_state import validate_modeling_reasoning
from src.cumcm_lab.reasoning import (
    evaluate_modeling_reasoning_gate,
    evaluate_reasoning_contract,
    project_mode,
    reasoning_consumable,
    reasoning_contract_path,
)
from src.cumcm_lab.experiments.manifest import update_prediction_manifest
from src.cumcm_lab.reporting.paper_renderer import render_prediction_fragments
from tests.test_modeling_reasoning_failure_driven import _base_contract


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _write_contract(project: Path, contract: dict[str, object]) -> None:
    _write_json(reasoning_contract_path(project, "Q1"), contract)


class ModelingReasoningP0FinalizationTests(unittest.TestCase):
    @staticmethod
    def _warning_report() -> dict[str, object]:
        return {
            "status": "WARN",
            "can_approve": True,
            "can_publish": False,
            "findings": [
                {"code": "MR_WARNING", "severity": "WARN", "message": "review"}
            ],
            "mode": "managed",
            "contract_fresh": True,
        }

    def test_runtime_schema_rejects_malformed_nested_types(self) -> None:
        mutations = {
            "objectives-list-to-string": ("problem", "objectives", "not-a-list"),
            "validation-refs-list-to-string": (
                "validation",
                "evidence_refs",
                "not-a-list",
            ),
            "interpretation-alternatives-list-to-dict": (
                "interpretation",
                "alternatives",
                {},
            ),
            "assumptions-list-to-dict": (None, "assumptions", {}),
        }
        for label, (section, field, malformed) in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary)
                contract = _base_contract()
                if section is None:
                    contract[field] = malformed
                else:
                    contract[section][field] = malformed
                _write_contract(project, contract)
                report = evaluate_modeling_reasoning_gate(
                    project,
                    "Q1",
                    {"source_experiment": "EXP-Q1-001"},
                )
                self.assertEqual(report["status"], "BLOCK")
                self.assertFalse(report["can_publish"])
                self.assertIn(
                    "MR_CONTRACT_SCHEMA_INVALID",
                    {finding["code"] for finding in report["findings"]},
                )

    def test_runtime_schema_rejects_malformed_objective_and_provenance(self) -> None:
        contracts: list[dict[str, object]] = []
        objective = _base_contract()
        objective["problem"]["objectives"] = [{"objective_id": "OBJ-ONLY"}]
        contracts.append(objective)

        provenance = _base_contract()
        provenance["assumptions"] = [
            {
                "assumption_id": [],
                "statement": "registered assumption",
                "material": True,
                "provenance": {"source": "problem"},
                "evidence_refs": [],
            }
        ]
        contracts.append(provenance)

        for contract in contracts:
            with self.subTest(contract=contract), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary)
                _write_contract(project, contract)
                report = evaluate_modeling_reasoning_gate(project, "Q1")
                self.assertEqual(report["status"], "BLOCK")
                self.assertFalse(report["can_publish"])

    def test_duplicate_candidate_ids_fail_closed(self) -> None:
        contract = _base_contract()
        contract["candidate_models"][1]["model_id"] = contract["candidate_models"][0][
            "model_id"
        ]
        contract["selection"]["selected_model_id"] = contract["candidate_models"][0][
            "model_id"
        ]
        report = evaluate_reasoning_contract(contract)
        self.assertEqual(report["status"], "BLOCK")
        self.assertIn(
            "MR_DUPLICATE_CANDIDATE_ID",
            {finding["code"] for finding in report["findings"]},
        )

    def test_selected_identity_and_status_must_be_unique_and_consistent(self) -> None:
        attacks = []
        two_selected = _base_contract()
        two_selected["candidate_models"][0]["status"] = "SELECTED"
        attacks.append(two_selected)

        contradictory = _base_contract()
        contradictory["candidate_models"][1]["status"] = "REJECTED"
        attacks.append(contradictory)

        for contract in attacks:
            with self.subTest(contract=contract):
                report = evaluate_reasoning_contract(contract)
                self.assertEqual(report["status"], "BLOCK")
                self.assertFalse(report["can_publish"])
                self.assertIn(
                    "MR_SELECTED_IDENTITY_CONTRADICTION",
                    {finding["code"] for finding in report["findings"]},
                )

    def test_publication_consumption_uses_can_publish_not_can_approve(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, patch(
            "src.cumcm_lab.reasoning.gate.evaluate_modeling_reasoning_gate",
            return_value=self._warning_report(),
        ):
            self.assertFalse(reasoning_consumable(Path(temporary), "Q1"))

    def test_official_manifest_consumes_can_publish(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _write_json(
                project / "outputs" / "results-manifest.json",
                {
                    "manifest_version": 1,
                    "project": {"name": "test", "updated_at": ""},
                    "questions": {},
                    "change_log": [],
                },
            )
            with patch(
                "src.cumcm_lab.experiments.manifest.evaluate_modeling_reasoning_gate",
                return_value=self._warning_report(),
            ), self.assertRaisesRegex(ValueError, "MR_WARNING"):
                update_prediction_manifest(
                    project=project,
                    question_id="Q1",
                    experiment_id="EXP-Q1-001",
                    selected_model="model",
                    forecast_horizon=1,
                    metrics={},
                    selection={},
                    future_predictions=project / "missing-future.csv",
                    backtest_predictions=project / "missing-backtest.csv",
                    comparison_table=project / "missing-comparison.csv",
                    figures=[],
                    validation_files=[],
                    future_values=[],
                )

    def test_paper_renderer_consumes_can_publish(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            manifest_path = project / "outputs" / "results-manifest.json"
            _write_json(
                manifest_path,
                {
                    "questions": {
                        "Q1": {"source_experiment": "EXP-Q1-001"}
                    }
                },
            )
            with patch(
                "src.cumcm_lab.reasoning.evaluate_modeling_reasoning_gate",
                return_value=self._warning_report(),
            ), self.assertRaisesRegex(ValueError, "MR_WARNING"):
                render_prediction_fragments(
                    manifest_path=manifest_path,
                    question_id="Q1",
                    output_directory=project / "paper" / "generated",
                    review_directory=project / "review",
                )

    def test_validate_state_consumes_the_canonical_publish_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _write_contract(project, _base_contract())
            with patch(
                "scripts.validate_state.evaluate_modeling_reasoning_gate",
                return_value=self._warning_report(),
                create=True,
            ):
                errors = validate_modeling_reasoning(project)
        self.assertTrue(errors)
        self.assertTrue(any("MR_WARNING" in error for error in errors), errors)

    def test_valid_legacy_is_readable_but_canonical_gate_never_publishes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _write_json(
                project / "state" / "legacy-identity.json",
                {"schema_version": 1, "legacy": True, "reason": "archived project"},
            )
            _write_contract(project, _base_contract())
            self.assertEqual(project_mode(project), "legacy")
            report = evaluate_modeling_reasoning_gate(
                project,
                "Q1",
                {"source_experiment": "EXP-Q1-001"},
            )
            self.assertFalse(report["can_publish"])
            self.assertIn(
                "MR_LEGACY_PUBLICATION_BLOCK",
                {finding["code"] for finding in report["findings"]},
            )

    def test_fake_legacy_identities_never_grant_legacy(self) -> None:
        identities = [
            {},
            {"schema_version": "", "legacy": True, "reason": "archived"},
            {"schema_version": None, "legacy": True, "reason": "archived"},
            {"schema_version": 999, "legacy": True, "reason": "archived"},
            {"schema_version": 1, "legacy": None, "reason": "archived"},
            {"schema_version": 1, "legacy": True},
            {"schema_version": 1, "legcy": True, "reason": "archived"},
        ]
        for identity in identities:
            with self.subTest(identity=identity), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary)
                _write_json(project / "state" / "legacy-identity.json", identity)
                _write_contract(project, _base_contract())
                self.assertEqual(project_mode(project), "managed")
                report = evaluate_modeling_reasoning_gate(project, "Q1")
                self.assertFalse(report["can_publish"])
                self.assertIn(
                    "MR_LEGACY_IDENTITY_INVALID",
                    {finding["code"] for finding in report["findings"]},
                )

    def test_malformed_legacy_json_never_grants_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            path = project / "state" / "legacy-identity.json"
            path.parent.mkdir(parents=True)
            path.write_text("{malformed", encoding="utf-8")
            _write_contract(project, _base_contract())
            self.assertEqual(project_mode(project), "managed")
            report = evaluate_modeling_reasoning_gate(project, "Q1")
            self.assertFalse(report["can_publish"])
            self.assertIn(
                "MR_LEGACY_IDENTITY_INVALID",
                {finding["code"] for finding in report["findings"]},
            )


if __name__ == "__main__":
    unittest.main()
