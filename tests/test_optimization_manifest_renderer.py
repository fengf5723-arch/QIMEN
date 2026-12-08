from __future__ import annotations

import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from scripts.init_project import create_workspace
from src.cumcm_lab.experiments.manifest import update_optimization_manifest
from src.cumcm_lab.optimization.config import load_optimization_config
from src.cumcm_lab.optimization.pipeline import (
    OptimizationPipelineError,
    run_optimization_pipeline,
)
from src.cumcm_lab.reporting.paper_renderer import render_optimization_fragments
from tests.modeling_reasoning_helpers import install_reasoning_contract


ROOT = Path(__file__).resolve().parents[1]
SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None


def _write_manifest(project: Path, questions: dict[str, object]) -> Path:
    path = project / "outputs" / "results-manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "manifest_version": 1,
                "project": {"name": "temporary-test", "updated_at": ""},
                "questions": questions,
                "change_log": [],
            }
        ),
        encoding="utf-8",
    )
    return path


def _artifacts(project: Path) -> dict[str, Path]:
    paths = {
        "decisions": project / "outputs" / "tables" / "decisions.csv",
        "constraints": project / "outputs" / "tables" / "constraints.csv",
        "comparison": project / "outputs" / "tables" / "comparison.csv",
        "figure": project / "outputs" / "figures" / "solution.png",
        "validation": project / "analysis" / "validation.json",
        "sensitivity": project / "outputs" / "tables" / "sensitivity.csv",
    }
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test", encoding="utf-8")
    return paths


def _update_kwargs(project: Path, question_id: str) -> dict[str, object]:
    install_reasoning_contract(project, question_id, f"EXP-{question_id}-001")
    paths = _artifacts(project)
    return {
        "project": project,
        "question_id": question_id,
        "experiment_id": f"EXP-{question_id}-001",
        "selected_model": "test_linear_model",
        "task_type": "linear_programming",
        "objective_sense": "minimize",
        "solve_result": {
            "status": "feasible",
            "solver_name": "test_solver",
            "solver_version": "1",
            "raw_status": "incumbent",
            "objective_value": 12.0,
            "best_bound": 10.0,
            "absolute_gap": 2.0,
            "relative_gap": 1.0 / 6.0,
            "runtime_seconds": 0.1,
            "has_feasible_solution": True,
            "proven_optimal": False,
        },
        "baseline_comparison": {
            "method": "greedy",
            "feasible": True,
            "objective_value": 14.0,
        },
        "formulation_summary": {
            "variable_count": 2,
            "integer_variable_count": 0,
            "binary_variable_count": 0,
            "constraint_count": 1,
        },
        "feasibility": {
            "feasible": True,
            "maximum_bound_violation": 0.0,
            "maximum_integrality_violation": 0.0,
            "maximum_constraint_violation": 0.0,
            "objective_value_recalculated": 12.0,
            "objective_recalculation_error": 0.0,
        },
        "decision_variables": paths["decisions"],
        "constraint_checks": paths["constraints"],
        "comparison_table": paths["comparison"],
        "figures": [paths["figure"]],
        "validation_files": [paths["validation"]],
        "sensitivity_files": [paths["sensitivity"]],
        "limitations": ["synthetic test limitation"],
    }


def _renderer_question(status: str) -> dict[str, object]:
    return {
        "result_type": "optimization",
        "selected_model": "test_model",
        "source_experiment": "EXP-Q1-001",
        "task_type": "mixed_integer_programming",
        "objective_sense": "minimize",
        "objective_value": 12.0,
        "solver": {"used": "test_solver"},
        "solution_status": status,
        "proven_optimal": False,
        "relative_gap": 0.2,
        "runtime_seconds": 0.1,
        "formulation_summary": {
            "variable_count": 2,
            "integer_variable_count": 1,
            "binary_variable_count": 1,
            "constraint_count": 2,
        },
        "feasibility": {
            "feasible": True,
            "maximum_bound_violation": 0.0,
            "maximum_integrality_violation": 0.0,
            "maximum_constraint_violation": 0.0,
            "objective_recalculation_error": 0.0,
        },
        "decision_variables_file": "outputs/tables/decisions.csv",
        "constraint_check_file": "outputs/tables/constraints.csv",
        "baseline_comparison": {
            "method": "greedy",
            "feasible": True,
            "objective_value": 14.0,
        },
        "sensitivity": [],
        "validation": ["analysis/validation.json"],
        "limitations": ["test limitation"],
    }


class OptimizationManifestRendererTests(unittest.TestCase):
    def test_optimization_update_preserves_legacy_prediction_question(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            legacy_prediction = {
                "selected_model": "drift",
                "source_experiment": "EXP-Q1-001",
                "forecast_horizon": 2,
            }
            _write_manifest(project, {"Q1": legacy_prediction})
            manifest, backup = update_optimization_manifest(
                **_update_kwargs(project, "Q2")
            )

            self.assertEqual(manifest["questions"]["Q1"], legacy_prediction)
            self.assertEqual(
                manifest["questions"]["Q2"]["result_type"],
                "optimization",
            )
            self.assertEqual(
                manifest["questions"]["Q2"]["solution_status"],
                "feasible",
            )
            self.assertFalse(manifest["questions"]["Q2"]["proven_optimal"])
            self.assertIsNotNone(backup)
            assert backup is not None
            self.assertTrue(backup.is_file())

    def test_optimization_update_refuses_to_overwrite_prediction(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            legacy_prediction = {
                "selected_model": "last_value",
                "source_experiment": "EXP-Q1-001",
                "forecast_horizon": 2,
            }
            manifest_path = _write_manifest(project, {"Q1": legacy_prediction})
            before = manifest_path.read_text(encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                update_optimization_manifest(**_update_kwargs(project, "Q1"))

            self.assertEqual(manifest_path.read_text(encoding="utf-8"), before)

    def test_renderer_does_not_claim_feasible_or_time_limit_is_optimal(self) -> None:
        for status in ("feasible", "time_limit"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                manifest_path = root / "outputs" / "results-manifest.json"
                manifest_path.parent.mkdir(parents=True)
                manifest_path.write_text(
                    json.dumps({"questions": {"Q1": _renderer_question(status)}}),
                    encoding="utf-8",
                )
                install_reasoning_contract(root, "Q1", "EXP-Q1-001")
                render_optimization_fragments(
                    manifest_path=manifest_path,
                    question_id="Q1",
                    output_directory=root / "paper",
                    review_directory=root / "review",
                    synthetic=True,
                )
                solution = (
                    root / "paper" / "Q1-optimization-solution.md"
                ).read_text(encoding="utf-8")
                review = (
                    root / "review" / "Q1-optimization-review.md"
                ).read_text(encoding="utf-8")

                self.assertIn(f"标准状态 `{status}`", solution)
                self.assertIn("现有证据不足以将其表述为已证明的全局最优解", solution)
                self.assertNotIn("求解器报告已证明最优", solution)
                self.assertIn("基于合成测试数据的工程验证结果。", review)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for pipeline tests")
    def test_infeasible_baseline_blocks_success_and_state_advance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "bad-baseline-project"
            create_workspace(project, project.name, "learning", "", None)
            payload = json.loads(
                (
                    ROOT
                    / "evals/fixtures/optimization/fixture-a-linear-production.json"
                ).read_text(encoding="utf-8")
            )
            payload["baseline"]["values"] = {
                "x_product_a": 10.0,
                "x_product_b": 10.0,
            }
            config_path = project / "bad-baseline.json"
            config_path.write_text(json.dumps(payload), encoding="utf-8")
            config, _ = load_optimization_config(
                config_path,
                ROOT / "schemas/optimization-config.schema.json",
            )
            state_path = project / "state/project-state.yaml"
            manifest_path = project / "outputs/results-manifest.json"
            state_before = state_path.read_bytes()
            manifest_before = manifest_path.read_bytes()

            with self.assertRaisesRegex(OptimizationPipelineError, "baseline"):
                run_optimization_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )

            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(manifest_path.read_bytes(), manifest_before)
            with (project / "experiments/experiment-registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["status"], "failed")
            self.assertEqual(rows[0]["selected_for_paper"], "false")
            detail = json.loads(
                (
                    project / "experiments/runs/EXP-Q1-001/experiment.json"
                ).read_text(encoding="utf-8")
            )
            self.assertFalse(detail["baseline_result"]["feasible"])
            self.assertIsNone(detail["baseline_result"]["objective_value"])
            self.assertEqual(detail["status"], "failed")

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for pipeline tests")
    def test_validated_state_contains_executed_sensitivity_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "sensitivity-evidence-project"
            create_workspace(project, project.name, "learning", "", None)
            payload = json.loads(
                (
                    ROOT
                    / "evals/fixtures/optimization/fixture-a-linear-production.json"
                ).read_text(encoding="utf-8")
            )
            payload["analysis"]["sensitivity"] = [
                {
                    "kind": "constraint_rhs",
                    "name": "resource_one",
                    "values": [8.0],
                }
            ]
            payload["analysis"]["scenarios"] = []
            payload["output"]["render_paper"] = False
            config_path = project / "sensitivity.json"
            config_path.write_text(json.dumps(payload), encoding="utf-8")
            config, _ = load_optimization_config(
                config_path,
                ROOT / "schemas/optimization-config.schema.json",
            )

            summary = run_optimization_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            refreshed = run_optimization_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )

            self.assertEqual(summary.project_state, "VALIDATED")
            self.assertEqual(refreshed.experiment_id, "EXP-Q1-002")
            self.assertEqual(refreshed.project_state, "VALIDATED")
            state = json.loads(
                (project / "state/project-state.yaml").read_text(encoding="utf-8")
            )
            sensitivity_evidence = [
                item for item in state["evidence"] if item.endswith("-sensitivity.csv")
            ]
            self.assertEqual(len(sensitivity_evidence), 2)
            for item in sensitivity_evidence:
                self.assertTrue((project / item).is_file())
            self.assertEqual(state["history"][-1]["from_state"], "VALIDATED")
            self.assertEqual(state["history"][-1]["to_state"], "VALIDATED")
            self.assertTrue(
                any(
                    item.endswith("EXP-Q1-002-Q1-sensitivity.csv")
                    for item in state["history"][-1]["evidence"]
                )
            )
            detail = json.loads(
                (
                    project / "experiments/runs/EXP-Q1-002/experiment.json"
                ).read_text(encoding="utf-8")
            )
            self.assertTrue(detail["baseline_result"]["feasible"])
            self.assertIsNotNone(detail["baseline_result"]["objective_value"])
            self.assertTrue(
                detail["baseline_result"]["feasibility_report"]["feasible"]
            )
            self.assertTrue(detail["sensitivity_completed"])
            for name in (
                "EXP-Q1-002-Q1-optimization-task.md",
                "EXP-Q1-002-Q1-optimization-audit.md",
            ):
                text = (project / "analysis" / name).read_text(encoding="utf-8")
                self.assertIn("基于合成测试数据的工程验证结果。", text)


if __name__ == "__main__":
    unittest.main()
