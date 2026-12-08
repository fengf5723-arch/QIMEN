from __future__ import annotations

import csv
import json
import shutil
import tempfile
try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]
import unittest
from pathlib import Path
from unittest.mock import patch

import jsonschema

from scripts.init_project import create_workspace
from scripts.validate_results import validate_evaluation_question
from scripts.validate_state import validate_state
from src.cumcm_lab.cli import _parser
from src.cumcm_lab.evaluation.config import load_evaluation_config
from src.cumcm_lab.evaluation.pipeline import (
    EvaluationPipelineError,
    _load_fuzzy_relations,
    run_evaluation_pipeline,
)
from src.cumcm_lab.experiments.manifest import update_evaluation_manifest
from src.cumcm_lab.experiments.warnings import WarningRegistry
from src.cumcm_lab.reporting.paper_renderer import render_evaluation_fragments
from tests.modeling_reasoning_helpers import install_reasoning_contract


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures" / "evaluation"
SCHEMA = ROOT / "schemas" / "evaluation-config.schema.json"
SYNTHETIC_LABEL = "基于合成测试数据的工程验证结果。"


def _write_artifact(project: Path, relative: str, content: str = "evidence\n") -> Path:
    path = project / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _manifest_arguments(project: Path, *, question_id: str = "QE") -> dict[str, object]:
    install_reasoning_contract(
        project,
        question_id,
        f"EXP-{question_id}",
        selected_model="entropy+topsis",
    )
    ranking = _write_artifact(
        project,
        f"outputs/tables/EXP-{question_id}-{question_id}-ranking.csv",
        "object_id,score,rank\nA,0.812345,1\nB,0.4,2\n",
    )
    scores = _write_artifact(
        project,
        f"outputs/tables/EXP-{question_id}-{question_id}-scores.csv",
        "object_id,score\nA,0.812345\nB,0.4\n",
    )
    weights = _write_artifact(
        project,
        f"outputs/tables/EXP-{question_id}-{question_id}-weights.csv",
        "indicator_id,weight\nquality,0.6\ncost,0.4\n",
    )
    stability = _write_artifact(
        project,
        f"outputs/tables/EXP-{question_id}-{question_id}-stability.csv",
        "object_id,mean_rank,rank_std\nA,1.0,0.0\nB,2.0,0.0\n",
    )
    validation = _write_artifact(
        project,
        f"experiments/runs/EXP-{question_id}/evaluation-validation.json",
        '{"valid": true}\n',
    )
    warning_snapshot = _write_artifact(
        project,
        f"experiments/runs/EXP-{question_id}/warnings-snapshot.json",
        '{"schema_version": 1, "updated_at": null, "warnings": []}\n',
    )
    return {
        "project": project,
        "question_id": question_id,
        "experiment_id": f"EXP-{question_id}",
        "task_type": "comprehensive_ranking",
        "task_purpose": "Test manifest and renderer integration.",
        "indicator_summary": [
            {
                "indicator_id": "quality",
                "name": "Quality",
                "direction": "positive",
                "unit": "index",
                "data_source": SYNTHETIC_LABEL,
            },
            {
                "indicator_id": "cost",
                "name": "Cost",
                "direction": "negative",
                "unit": "yuan",
                "data_source": SYNTHETIC_LABEL,
            },
        ],
        "preprocessing_summary": {
            "direction_transform": "recorded",
            "normalization": "minmax",
        },
        "selected_weight_method": "entropy",
        "selected_evaluation_method": "topsis",
        "normalization_method": "minmax",
        "ahp_consistency_ratio": None,
        "object_count": 2,
        "indicator_count": 2,
        "ranking_file": ranking,
        "score_file": scores,
        "weight_file": weights,
        "stability_file": stability,
        "top_objects": [
            {"object_id": "A", "object_name": "Alpha", "score": 0.812345, "rank": 1},
            {"object_id": "B", "object_name": "Beta", "score": 0.4, "rank": 2},
        ],
        "weights": {"quality": 0.6, "cost": 0.4},
        "baseline_comparison": {
            "method": "equal",
            "spearman": 1.0,
            "top_k_consistency": 1.0,
        },
        "rank_stability": {
            "spearman": 1.0,
            "kendall": 1.0,
            "top_k_consistency": 1.0,
            "first_place_retention": 1.0,
            "perturbation_iterations": 10,
            "bootstrap_iterations": 0,
        },
        "figures": [],
        "tables": [],
        "validation_files": [validation],
        "warning_snapshot_file": warning_snapshot,
        "conclusions": ["Alpha ranks first under the registered synthetic setup."],
        "limitations": ["Ranking depends on the current sample and declared weights."],
        "unresolved_warnings": [],
    }


def _prepare_fixture_workspace(parent: Path, fixture: str) -> tuple[Path, Path, dict]:
    project = parent / f"evaluation-{fixture}"
    create_workspace(
        project,
        f"evaluation-{fixture}",
        "learning",
        "CUMCM synthetic engineering validation",
        2026,
    )
    config_source = FIXTURES / f"fixture-{fixture}-config.json"
    config_path = project / f"fixture-{fixture}-config.json"
    shutil.copy2(config_source, config_path)
    shutil.copy2(
        FIXTURES / f"fixture-{fixture}-data.csv",
        project / "data" / "raw" / f"fixture-{fixture}-data.csv",
    )
    shutil.copy2(
        FIXTURES / f"fixture-{fixture}-indicators.json",
        project / f"fixture-{fixture}-indicators.json",
    )
    matrix = FIXTURES / f"fixture-{fixture}-ahp-matrix.csv"
    if matrix.is_file():
        shutil.copy2(
            matrix,
            project / "data" / "raw" / f"fixture-{fixture}-ahp-matrix.csv",
        )
    membership = FIXTURES / f"fixture-{fixture}-fuzzy-membership.csv"
    if membership.is_file():
        shutil.copy2(
            membership,
            project / "data" / "raw" / f"fixture-{fixture}-fuzzy-membership.csv",
        )
    config, _ = load_evaluation_config(config_path, SCHEMA)
    config["stability"]["perturbation_iterations"] = 8
    config["stability"]["bootstrap_iterations"] = 8
    return project, config_path, config


def _fake_figures(*, output_directory: Path, prefix: str, **_: object) -> list[Path]:
    """Replace expensive plotting while preserving artifact-existence semantics."""
    path = output_directory / f"{prefix}-test-figure.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"deterministic-test-figure")
    return [path]


class EvaluationManifestRendererIntegrationTests(unittest.TestCase):
    def test_evaluation_manifest_preserves_prediction_and_optimization(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "manifest-test", "learning", "", 2026)
            manifest_path = project / "outputs" / "results-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            prediction = {
                "result_type": "prediction",
                "selected_model": "last_value",
                "source_experiment": "EXP-QP-004",
            }
            optimization = {
                "result_type": "optimization",
                "selected_model": "linear_programming",
                "source_experiment": "EXP-QO-006",
            }
            manifest["questions"] = {"QP": prediction, "QO": optimization}
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            updated, backup = update_evaluation_manifest(
                **_manifest_arguments(project)
            )

            self.assertEqual(updated["questions"]["QP"], prediction)
            self.assertEqual(updated["questions"]["QO"], optimization)
            self.assertEqual(updated["questions"]["QE"]["result_type"], "evaluation")
            self.assertTrue(backup and backup.is_file())
            self.assertEqual(
                validate_evaluation_question(
                    "QE",
                    updated["questions"]["QE"],
                    project,
                ),
                [],
            )
            before = manifest_path.read_bytes()
            conflicting = _manifest_arguments(project, question_id="QP")
            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                update_evaluation_manifest(**conflicting)
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_unresolved_high_warning_blocks_manifest_without_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "warning-test", "learning", "", 2026)
            manifest_path = project / "outputs" / "results-manifest.json"
            before = manifest_path.read_bytes()
            arguments = _manifest_arguments(project)
            arguments["unresolved_warnings"] = [
                {
                    "warning_id": "WRN-001",
                    "code": "UNKNOWN_DIRECTION",
                    "severity": "high",
                    "message": "Indicator direction is unresolved.",
                    "resolved": False,
                }
            ]

            with self.assertRaisesRegex(ValueError, "high-severity"):
                update_evaluation_manifest(**arguments)

            self.assertEqual(manifest_path.read_bytes(), before)

    def test_high_warning_in_snapshot_blocks_manifest_without_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "snapshot-warning-test", "learning", "", 2026)
            arguments = _manifest_arguments(project)
            warning_registry = WarningRegistry.for_project(project)
            warning_registry.register(
                experiment_id="EXP-QE",
                question_id="QE",
                stage="validation",
                category="stability",
                code="SNAPSHOT_HIGH",
                message="The selected result has an unresolved high risk.",
                severity="high",
                source_file="tests/test_evaluation_integration.py",
                source_function=(
                    "test_high_warning_in_snapshot_blocks_manifest_without_mutation"
                ),
            )
            snapshot_path = arguments["warning_snapshot_file"]
            self.assertIsInstance(snapshot_path, Path)
            snapshot_path.write_text(
                json.dumps(
                    warning_registry.snapshot_payload(
                        experiment_id="EXP-QE",
                        question_id="QE",
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            arguments["unresolved_warnings"] = None
            manifest_path = project / "outputs" / "results-manifest.json"
            before = manifest_path.read_bytes()

            with self.assertRaisesRegex(ValueError, "high-severity"):
                update_evaluation_manifest(**arguments)

            self.assertEqual(manifest_path.read_bytes(), before)

    def test_renderer_uses_manifest_warning_registry_and_synthetic_label(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "renderer-test", "learning", "", 2026)
            update_evaluation_manifest(**_manifest_arguments(project))
            warnings_path = project / "analysis" / "warnings.json"
            warnings_path.write_text(
                json.dumps(
                    {
                        "warnings": [
                            {
                                "warning_id": "WRN-OPEN",
                                "experiment_id": "EXP-QE",
                                "question_id": "QE",
                                "code": "RANK_SENSITIVE",
                                "severity": "warning",
                                "message": "Top candidates exchange under perturbation.",
                                "resolved": False,
                            },
                            {
                                "warning_id": "WRN-CLOSED",
                                "experiment_id": "EXP-QE",
                                "question_id": "QE",
                                "code": "CLOSED",
                                "severity": "warning",
                                "message": "This resolved warning must not be rendered.",
                                "resolved": True,
                            },
                            {
                                "warning_id": "WRN-OTHER-RUN",
                                "experiment_id": "EXP-QE-OLD",
                                "question_id": "QE",
                                "code": "OLD_RUN",
                                "severity": "high",
                                "message": "A different experiment must not affect this paper.",
                                "resolved": False,
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            paths = render_evaluation_fragments(
                manifest_path=project / "outputs" / "results-manifest.json",
                question_id="QE",
                output_directory=project / "paper" / "generated",
                review_directory=project / "review",
                warnings_path=warnings_path,
                synthetic=True,
            )

            self.assertEqual(len(paths), 7)
            for path in paths:
                self.assertIn(SYNTHETIC_LABEL, path.read_text(encoding="utf-8"))
            results = (
                project / "paper" / "generated" / "QE-evaluation-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("0.812345", results)
            limitations = (
                project / "paper" / "generated" / "QE-evaluation-limitations.md"
            ).read_text(encoding="utf-8")
            review = (
                project / "review" / "QE-evaluation-review.md"
            ).read_text(encoding="utf-8")
            self.assertIn("Top candidates exchange under perturbation.", limitations)
            self.assertIn("RANK_SENSITIVE", review)
            self.assertNotIn("resolved warning must not be rendered", limitations)
            self.assertNotIn("A different experiment", limitations)

    def test_manifest_rejects_zero_stability_iterations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            create_workspace(project, "stability-gate", "learning", "", 2026)
            arguments = _manifest_arguments(project)
            arguments["rank_stability"] = {
                "spearman": 1.0,
                "kendall": 1.0,
                "top_k_consistency": 1.0,
                "first_place_retention": 1.0,
                "perturbation_iterations": 0,
                "bootstrap_iterations": 0,
            }
            manifest_path = project / "outputs" / "results-manifest.json"
            before = manifest_path.read_bytes()
            with self.assertRaisesRegex(ValueError, "iterations"):
                update_evaluation_manifest(**arguments)
            self.assertEqual(manifest_path.read_bytes(), before)


class EvaluationPipelineCliIntegrationTests(unittest.TestCase):
    def test_fuzzy_membership_json_compatible_yaml_has_explicit_axes(self) -> None:
        template_relation = _load_fuzzy_relations(
            ROOT / "templates" / "fuzzy-membership.yaml",
            ["object-1", "object-2"],
            ["benefit", "cost", "target", "acceptable_range"],
            ["excellent", "good", "fair", "poor"],
        )
        self.assertEqual(template_relation.shape, (2, 4, 4))

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "fuzzy-membership.yaml"
            payload = {
                "object_ids": ["A", "B"],
                "indicator_ids": ["quality", "cost"],
                "grades": ["good", "poor"],
                "relation_matrix": [
                    [[0.8, 0.2], [0.6, 0.4]],
                    [[0.3, 0.7], [0.5, 0.5]],
                ],
            }
            path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )

            relation = _load_fuzzy_relations(
                path,
                ["A", "B"],
                ["quality", "cost"],
                ["good", "poor"],
            )

            self.assertEqual(relation.shape, (2, 2, 2))
            self.assertEqual(relation[0, 0].tolist(), [0.8, 0.2])
            with self.assertRaisesRegex(ValueError, "object_ids"):
                _load_fuzzy_relations(
                    path,
                    ["B", "A"],
                    ["quality", "cost"],
                    ["good", "poor"],
                )

    def test_pipeline_success_registers_manifest_paper_and_validated_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = _prepare_fixture_workspace(
                Path(temporary),
                "a",
            )
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_figures,
            ):
                summary = run_evaluation_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )

            self.assertEqual(summary.experiment_id, "EXP-Q1-001")
            self.assertEqual(summary.selected_weight_method, "entropy")
            self.assertEqual(summary.selected_evaluation_method, "topsis")
            self.assertEqual(summary.project_state, "VALIDATED")
            self.assertAlmostEqual(summary.weight_sum, 1.0)
            manifest = json.loads(summary.manifest_path.read_text(encoding="utf-8"))
            question = manifest["questions"]["Q1"]
            self.assertEqual(question["result_type"], "evaluation")
            self.assertEqual(question["source_experiment"], "EXP-Q1-001")
            experiment_path = (
                project
                / "experiments"
                / "runs"
                / summary.experiment_id
                / "experiment.json"
            )
            experiment = json.loads(experiment_path.read_text(encoding="utf-8"))
            experiment_schema = json.loads(
                (ROOT / "schemas" / "experiment.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            jsonschema.Draft202012Validator(experiment_schema).validate(
                experiment
            )
            self.assertEqual(
                experiment["warning_snapshot_file"],
                question["warning_snapshot_file"],
            )
            comparison_path = (
                project
                / "outputs"
                / "tables"
                / "EXP-Q1-001-Q1-method-comparison.csv"
            )
            with comparison_path.open(encoding="utf-8", newline="") as handle:
                comparison_rows = list(csv.DictReader(handle))
            self.assertEqual(
                {row["candidate_method"] for row in comparison_rows},
                {
                    "entropy+topsis",
                    "critic+topsis",
                    "entropy+weighted_score",
                },
            )
            self.assertTrue(
                all(row["candidate_weight_method"] for row in comparison_rows)
            )
            self.assertEqual(len(summary.paper_paths), 7)
            self.assertTrue(all(path.is_file() for path in summary.paper_paths))
            with (project / "experiments" / "experiment-registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                registry_rows = list(csv.DictReader(handle))
            self.assertEqual(registry_rows[-1]["status"], "succeeded")
            self.assertEqual(registry_rows[-1]["selected_for_paper"], "true")
            state_path = project / "state" / "project-state.yaml"
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state_errors, _ = validate_state(state, state_path, check_files=True)
            self.assertEqual(state_errors, [])

            snapshot_path = project / question["warning_snapshot_file"]
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            snapshot["warnings"].append(
                {
                    "warning_id": "WARN-STATE-BLOCK",
                    "experiment_id": summary.experiment_id,
                    "question_id": "Q1",
                    "code": "STATE_BLOCK",
                    "severity": "high",
                    "resolved": False,
                }
            )
            snapshot_path.write_text(
                json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            blocked, _ = validate_state(state, state_path, check_files=True)
            self.assertTrue(
                any("unresolved high warning" in item for item in blocked)
            )

    def test_combination_pca_and_fuzzy_pipeline_variants(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            combination_project, combination_path, combination = (
                _prepare_fixture_workspace(parent, "c")
            )
            combination["weighting"]["methods"] = [
                "equal",
                "ahp",
                "combination",
            ]
            combination["weighting"]["selected_method"] = "combination"
            combination["weighting"]["combination"] = {
                "subjective_method": "ahp",
                "objective_method": "equal",
                "alpha": 0.6,
                "alpha_source": "synthetic scenario supplied by the test",
                "alpha_grid": [0.0, 0.5, 1.0],
            }
            combination_path.write_text(
                json.dumps(combination, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            combination, _ = load_evaluation_config(combination_path, SCHEMA)

            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_figures,
            ):
                combination_summary = run_evaluation_pipeline(
                    project=combination_project,
                    config=combination,
                    config_path=combination_path,
                )

            alpha_relative = combination_summary.rank_stability[
                "combination_alpha_sensitivity_file"
            ]
            self.assertTrue((combination_project / alpha_relative).is_file())
            self.assertEqual(
                combination_summary.selected_weight_method,
                "combination",
            )

            pca_project, pca_path, pca = _prepare_fixture_workspace(parent, "a")
            pca["evaluation"] = {
                "methods": ["weighted_score", "pca"],
                "selected_method": "pca",
                "fuzzy": None,
                "pca": {
                    "matrix": "correlation",
                    "variance_threshold": 0.85,
                    "component_count": None,
                },
            }
            pca_path.write_text(
                json.dumps(pca, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            pca, _ = load_evaluation_config(pca_path, SCHEMA)

            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_figures,
            ):
                pca_summary = run_evaluation_pipeline(
                    project=pca_project,
                    config=pca,
                    config_path=pca_path,
                )

            self.assertEqual(pca_summary.selected_evaluation_method, "pca")
            self.assertTrue(
                (
                    pca_project
                    / "outputs"
                    / "tables"
                    / f"{pca_summary.experiment_id}-Q1-pca-details.csv"
                ).is_file()
            )

            fuzzy_project, fuzzy_path, fuzzy = _prepare_fixture_workspace(
                parent,
                "e",
            )
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_figures,
            ):
                fuzzy_summary = run_evaluation_pipeline(
                    project=fuzzy_project,
                    config=fuzzy,
                    config_path=fuzzy_path,
                )
            fuzzy_manifest = json.loads(
                fuzzy_summary.manifest_path.read_text(encoding="utf-8")
            )
            fuzzy_baseline = fuzzy_manifest["questions"]["Q3"][
                "baseline_comparison"
            ]
            self.assertEqual(
                fuzzy_baseline["reference_method"],
                "equal+fuzzy",
            )
            self.assertEqual(
                fuzzy_baseline["candidate_method"],
                "equal+fuzzy",
            )

    def test_pipeline_failure_is_registered_without_manifest_or_state_change(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = _prepare_fixture_workspace(
                Path(temporary),
                "d",
            )
            manifest_path = project / "outputs" / "results-manifest.json"
            state_path = project / "state" / "project-state.yaml"
            manifest_before = manifest_path.read_bytes()
            state_before = state_path.read_bytes()

            with self.assertRaises(EvaluationPipelineError) as caught:
                run_evaluation_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )

            self.assertEqual(caught.exception.experiment_id, "EXP-Q4-001")
            self.assertEqual(manifest_path.read_bytes(), manifest_before)
            self.assertEqual(state_path.read_bytes(), state_before)
            diagnostic = json.loads(
                (
                    project
                    / "analysis"
                    / "EXP-Q4-001-Q4-diagnostic.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(diagnostic["diagnostic_type"], "ahp_consistency_failure")
            self.assertTrue(diagnostic["requires_expert_rejudgment"])
            self.assertFalse(diagnostic["automatic_expert_matrix_repair"])
            with (project / "experiments" / "experiment-registry.csv").open(
                encoding="utf-8",
                newline="",
            ) as handle:
                registry_rows = list(csv.DictReader(handle))
            self.assertEqual(registry_rows[-1]["status"], "failed")
            self.assertEqual(registry_rows[-1]["selected_for_paper"], "false")

    def test_cli_parser_and_console_entry_include_evaluation(self) -> None:
        parsed = _parser().parse_args(
            [
                "evaluation",
                "run",
                "--project",
                "workspace/demo",
                "--config",
                "workspace/demo/project-evaluation.yaml",
            ]
        )
        self.assertEqual(parsed.domain, "evaluation")
        self.assertEqual(parsed.action, "run")
        self.assertEqual(parsed.project, Path("workspace/demo"))
        metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(
            metadata["project"]["scripts"]["cumcm-lab"],
            "cumcm_lab.cli:main",
        )
        self.assertIn("evaluation", metadata["project"]["optional-dependencies"])


if __name__ == "__main__":
    unittest.main()
