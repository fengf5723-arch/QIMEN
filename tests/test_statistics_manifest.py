from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import jsonschema

from scripts.validate_results import validate_manifest
from scripts.validate_state import validate_state
from src.cumcm_lab.experiments import update_statistics_manifest
from src.cumcm_lab.reporting.paper_renderer import render_statistics_fragments
from tests.modeling_reasoning_helpers import install_reasoning_contract


ROOT = Path(__file__).resolve().parents[1]


def _passed_validation() -> dict[str, object]:
    return {
        "status": "passed",
        "gates": {
            "baseline_present": True,
            "interval_present": True,
            "effect_size_present": True,
            "diagnostics_present": True,
            "multicollinearity_checked": True,
            "sample_out_validation": True,
            "robustness_present": True,
            "multiple_testing_completed": True,
            "no_unresolved_high_warnings": True,
            "artifacts_registered": True,
        },
        "details": {
            "task_type": "linear_relationship",
            "unresolved_high_warning_count": 0,
        },
    }


def _warning(
    experiment_id: str,
    question_id: str,
    *,
    severity: str = "warning",
    resolved: bool = False,
) -> dict[str, object]:
    return {
        "warning_id": f"WARN-{experiment_id.replace('-', '_')}",
        "experiment_id": experiment_id,
        "question_id": question_id,
        "code": "STAT_DIAGNOSTIC",
        "message": "A statistical diagnostic requires interpretation.",
        "severity": severity,
        "resolved": resolved,
    }


class StatisticsManifestTests(unittest.TestCase):
    def _project(self, root: Path) -> Path:
        project = root / "statistics-contract"
        for relative in (
            "outputs/tables",
            "outputs/figures",
            "outputs/history",
            "provenance",
            "experiments/runs",
            "state",
        ):
            (project / relative).mkdir(parents=True, exist_ok=True)
        (project / "outputs/results-manifest.json").write_text(
            json.dumps(
                {
                    "manifest_version": 1,
                    "project": {
                        "name": "statistics-contract",
                        "updated_at": "",
                    },
                    "questions": {},
                    "change_log": [],
                }
            ),
            encoding="utf-8",
        )
        (project / "provenance/data-manifest.json").write_text(
            json.dumps({"manifest_version": 1, "data_sources": []}),
            encoding="utf-8",
        )
        return project

    def _artifacts(
        self,
        project: Path,
        experiment_id: str,
        question_id: str = "Q1",
        *,
        warnings: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        install_reasoning_contract(project, question_id, experiment_id, selected_model="ols")
        files: dict[str, Path] = {}
        for name in (
            "coefficients",
            "diagnostics",
            "model-comparison",
            "hypothesis-results",
            "effect-sizes",
        ):
            path = project / "outputs" / "tables" / f"{experiment_id}-{name}.csv"
            path.write_text("field,value\nstatus,ok\n", encoding="utf-8")
            files[name] = path
        run_directory = project / "experiments" / "runs" / experiment_id
        run_directory.mkdir(parents=True, exist_ok=False)
        snapshot = run_directory / "warnings-snapshot.json"
        snapshot.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "updated_at": None,
                    "warnings": list(warnings or []),
                }
            ),
            encoding="utf-8",
        )
        return {
            "coefficients_file": files["coefficients"],
            "diagnostics_file": files["diagnostics"],
            "model_comparison_file": files["model-comparison"],
            "hypothesis_results_file": files["hypothesis-results"],
            "effect_sizes_file": files["effect-sizes"],
            "warning_snapshot_file": snapshot,
        }

    def _update(
        self,
        project: Path,
        experiment_id: str,
        *,
        warnings: list[dict[str, object]] | None = None,
    ) -> tuple[dict[str, object], Path | None]:
        artifacts = self._artifacts(
            project,
            experiment_id,
            warnings=warnings,
        )
        return update_statistics_manifest(
            project=project,
            question_id="Q1",
            experiment_id=experiment_id,
            analysis_objective="estimate an adjusted association",
            model_type="ols",
            sample_size=80,
            outcome="score",
            predictors=["exposure"],
            controls=["age"],
            primary_results={
                "exposure_coefficient": 1.25,
                "confidence_interval": [0.8, 1.7],
                "adjusted_p_value": 0.012,
            },
            validation=_passed_validation(),
            robustness={"hc3_coefficient": 1.2, "bootstrap_iterations": 200},
            figures=[],
            tables=[],
            conclusions=[
                {
                    "text": "Exposure is positively associated with score after adjustment.",
                    "supports": [
                        "primary_results.exposure_coefficient",
                        "primary_results.confidence_interval",
                    ],
                }
            ],
            limitations=["The observational design does not establish causality."],
            unresolved_warnings=list(warnings or []),
            **artifacts,
        )

    def test_statistics_manifest_is_schema_valid_and_traceable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            manifest, backup = self._update(project, "EXP-Q1-001")
            self.assertIsNone(backup)
            question = manifest["questions"]["Q1"]
            self.assertEqual(question["result_type"], "statistics")
            self.assertEqual(question["selected_model"], "ols")
            self.assertEqual(question["sample_size"], 80)
            self.assertEqual(question["status"], "validated")
            self.assertEqual(len(question["tables"]), 5)
            schema = json.loads(
                (ROOT / "schemas/result-manifest.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            jsonschema.Draft202012Validator(schema).validate(manifest)
            errors, _ = validate_manifest(
                manifest,
                {"EXP-Q1-001": "succeeded"},
                project,
            )
            self.assertEqual(errors, [])

    def test_high_warning_blocks_without_changing_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            before = (project / "outputs/results-manifest.json").read_bytes()
            warning = _warning("EXP-Q1-001", "Q1", severity="high")
            with self.assertRaisesRegex(ValueError, "high-severity"):
                self._update(project, "EXP-Q1-001", warnings=[warning])
            self.assertEqual(
                (project / "outputs/results-manifest.json").read_bytes(),
                before,
            )
            self.assertEqual(list((project / "outputs/history").iterdir()), [])

    def test_failed_validation_contract_is_rejected_everywhere(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            manifest, _ = self._update(project, "EXP-Q1-001")
            manifest_path = project / "outputs/results-manifest.json"
            question = manifest["questions"]["Q1"]
            failed_validation = _passed_validation()
            failed_validation["status"] = "failed"
            failed_validation["gates"]["interval_present"] = False
            question["validation"] = failed_validation

            schema = json.loads(
                (ROOT / "schemas/result-manifest.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.Draft202012Validator(schema).validate(manifest)

            errors, _ = validate_manifest(
                manifest,
                {"EXP-Q1-001": "succeeded"},
                project,
            )
            self.assertTrue(
                any("validation.status" in error for error in errors),
                errors,
            )
            self.assertTrue(
                any("failed gate" in error for error in errors),
                errors,
            )

            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            snapshot = (
                project
                / "experiments"
                / "runs"
                / "EXP-Q1-001"
                / "warnings-snapshot.json"
            )
            with self.assertRaisesRegex(ValueError, "validation.status"):
                render_statistics_fragments(
                    manifest_path=manifest_path,
                    question_id="Q1",
                    output_directory=project / "paper" / "generated",
                    review_directory=project / "review",
                    warnings_path=snapshot,
                    synthetic=True,
                )

    def test_manifest_updater_rejects_failed_validation_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            artifacts = self._artifacts(project, "EXP-Q1-001")
            before = (project / "outputs/results-manifest.json").read_bytes()
            validation = _passed_validation()
            validation["gates"]["baseline_present"] = False
            with self.assertRaisesRegex(ValueError, "failed validation gate"):
                update_statistics_manifest(
                    project=project,
                    question_id="Q1",
                    experiment_id="EXP-Q1-001",
                    analysis_objective="association",
                    model_type="ols",
                    sample_size=80,
                    outcome="score",
                    predictors=["exposure"],
                    controls=[],
                    primary_results={"coefficient": 1.0},
                    validation=validation,
                    robustness={"hc3": True},
                    figures=[],
                    tables=[],
                    conclusions=["The registered association was estimated."],
                    limitations=["No causal claim."],
                    unresolved_warnings=[],
                    **artifacts,
                )
            self.assertEqual(
                (project / "outputs/results-manifest.json").read_bytes(),
                before,
            )

    def test_same_type_update_backs_up_and_cross_type_update_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            self._update(project, "EXP-Q1-001")
            _, backup = self._update(project, "EXP-Q1-002")
            self.assertIsNotNone(backup)
            assert backup is not None
            self.assertTrue(backup.is_file())
            manifest_path = project / "outputs/results-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["questions"]["Q2"] = {
                "selected_model": "drift",
                "source_experiment": "EXP-Q2-001",
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            artifacts = self._artifacts(project, "EXP-Q2-002", "Q2")
            with self.assertRaisesRegex(ValueError, "prediction result"):
                update_statistics_manifest(
                    project=project,
                    question_id="Q2",
                    experiment_id="EXP-Q2-002",
                    analysis_objective="test",
                    model_type="welch_t",
                    sample_size=20,
                    outcome="score",
                    predictors=["group"],
                    controls=[],
                    primary_results={"effect_size": 0.4},
                    validation={"assumptions_checked": True},
                    robustness={"nonparametric_check": "consistent"},
                    figures=[],
                    tables=[],
                    conclusions=["The groups differ in the current sample."],
                    limitations=["This is not a causal estimate."],
                    unresolved_warnings=[],
                    **artifacts,
                )

    def test_statistics_experiment_schema_and_prediction_compatibility(self) -> None:
        experiment_schema = json.loads(
            (ROOT / "schemas/experiment.schema.json").read_text(encoding="utf-8")
        )
        experiment = {
            "experiment_id": "EXP-Q1-001",
            "question_id": "Q1",
            "timestamp": "2026-07-27T00:00:00+00:00",
            "model_name": "ols",
            "baseline_or_candidate": "candidate",
            "code_entry": "python -m cumcm_lab.cli statistics run",
            "code_version": "0.5.0",
            "data_version": "a" * 64,
            "parameters": {},
            "random_seed": 20260727,
            "runtime_environment": {},
            "solver": None,
            "status": "succeeded",
            "metrics": {},
            "output_files": [],
            "selected_for_paper": True,
            "decision_reason": "Diagnostics and validation passed.",
            "notes": "",
            "workflow": "statistics",
            "task_type": "relationship_analysis",
            "analysis_objective": "estimate an adjusted association",
            "configuration_hash": "b" * 64,
            "sample_size": 80,
            "outcome": "score",
            "predictors": ["exposure"],
            "controls": ["age"],
            "model_type": "ols",
            "baseline_type": "mean",
            "estimation_method": "ordinary_least_squares",
            "standard_error_type": "HC3",
            "alpha": 0.05,
            "multiple_testing_method": "holm",
            "coefficient_count": 3,
            "r_squared": 0.4,
            "adjusted_r_squared": 0.38,
            "rmse": 1.1,
            "mae": 0.8,
            "aic": 120.0,
            "bic": 130.0,
            "roc_auc": None,
            "brier_score": None,
            "maximum_vif": 1.8,
            "diagnostic_status": "passed",
            "bootstrap_iterations": 200,
            "unresolved_warning_count": 0,
            "warning_records": [],
            "warning_snapshot_file": (
                "experiments/runs/EXP-Q1-001/warnings-snapshot.json"
            ),
        }
        jsonschema.Draft202012Validator(experiment_schema).validate(experiment)

        result_schema = json.loads(
            (ROOT / "schemas/result-manifest.schema.json").read_text(
                encoding="utf-8"
            )
        )
        prediction_manifest = {
            "manifest_version": 1,
            "project": {"name": "old", "updated_at": ""},
            "questions": {
                "Q0": {
                    "selected_model": "last_value",
                    "source_experiment": "EXP-Q0-001",
                    "forecast_horizon": 1,
                    "metrics": {"rmse": 1.0, "mae": 0.8, "smape": 2.0},
                    "key_results": {},
                    "baseline_comparison": {},
                    "future_predictions_file": "outputs/future.csv",
                    "backtest_predictions_file": "outputs/backtest.csv",
                    "figures": [],
                    "tables": [],
                    "conclusions": [],
                    "validation": ["analysis/validation.json"],
                    "limitations": [],
                    "status": "validated",
                }
            },
            "change_log": [],
        }
        jsonschema.Draft202012Validator(result_schema).validate(prediction_manifest)

    def test_state_gate_applies_to_statistics_warning_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            experiment_id = "EXP-Q1-001"
            warning = _warning(experiment_id, "Q1", severity="high")
            artifacts = self._artifacts(
                project,
                experiment_id,
                warnings=[warning],
            )
            snapshot = artifacts["warning_snapshot_file"]
            assert isinstance(snapshot, Path)
            snapshot_relative = snapshot.relative_to(project).as_posix()
            manifest = json.loads(
                (project / "outputs/results-manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            manifest["questions"]["Q1"] = {
                "result_type": "statistics",
                "source_experiment": experiment_id,
                "status": "validated",
                "validation": _passed_validation(),
                "warning_snapshot_file": snapshot_relative,
            }
            (project / "outputs/results-manifest.json").write_text(
                json.dumps(manifest),
                encoding="utf-8",
            )
            states = [
                "INTAKE",
                "PROBLEM_PARSED",
                "DATA_AUDITED",
                "BASELINE_READY",
                "MODEL_SELECTED",
                "IMPLEMENTED",
                "VALIDATED",
            ]
            history = []
            for index, state_name in enumerate(states):
                history.append(
                    {
                        "timestamp": f"2026-07-27T00:00:0{index}+00:00",
                        "from_state": None if index == 0 else states[index - 1],
                        "to_state": state_name,
                        "reason": "test evidence",
                        "evidence": [] if index == 0 else [snapshot_relative],
                    }
                )
            state = {
                "state_version": 1,
                "project_name": "statistics-contract",
                "current_state": "VALIDATED",
                "updated_at": "2026-07-27T00:00:06+00:00",
                "reason": "test evidence",
                "evidence": [snapshot_relative],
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
                "history": history,
            }
            errors, _ = validate_state(
                state,
                project / "state/project-state.yaml",
                check_files=True,
            )
            self.assertTrue(
                any("unresolved high warning" in error for error in errors),
                errors,
            )
            warning["resolved"] = True
            snapshot.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "updated_at": None,
                        "warnings": [warning],
                    }
                ),
                encoding="utf-8",
            )
            errors, _ = validate_state(
                state,
                project / "state/project-state.yaml",
                check_files=True,
            )
            self.assertEqual(errors, [])
            manifest["questions"]["Q1"]["validation"]["gates"][
                "effect_size_present"
            ] = False
            (project / "outputs/results-manifest.json").write_text(
                json.dumps(manifest),
                encoding="utf-8",
            )
            errors, _ = validate_state(
                state,
                project / "state/project-state.yaml",
                check_files=True,
            )
            self.assertTrue(
                any("failed gate" in error for error in errors),
                errors,
            )


if __name__ == "__main__":
    unittest.main()
