from __future__ import annotations

import csv
import json
import hashlib
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import jsonschema
import pandas as pd

from scripts.init_project import create_workspace
from src.cumcm_lab.reporting.paper_renderer import render_statistics_fragments
from src.cumcm_lab.statistics._workflow_context import StatisticsPipelineError
from src.cumcm_lab.statistics.audit import audit_statistics_frame
from src.cumcm_lab.statistics.config import (
    load_hypothesis_specs,
    load_statistics_config,
)
from src.cumcm_lab.statistics.pipeline import run_statistics_pipeline
from src.cumcm_lab.statistics.types import VariableType
from src.cumcm_lab.statistics.variables import load_variable_specs


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures" / "statistics"


class StatisticsWorkflowTests(unittest.TestCase):
    def _project(
        self,
        temporary: str,
        letter: str,
        *,
        bootstrap_iterations: int = 30,
    ) -> tuple[Path, Path, dict]:
        project = Path(temporary) / "project"
        create_workspace(project, "statistics-test", "learning", "", None)
        target = project / "data" / "processed"
        for suffix in ("data.csv", "variables.json", "hypotheses.json"):
            shutil.copy2(
                FIXTURES / f"fixture-{letter}-{suffix}",
                target / f"fixture-{letter}-{suffix}",
            )
        config_payload = json.loads(
            (FIXTURES / f"fixture-{letter}-config.json").read_text(
                encoding="utf-8"
            )
        )
        config_payload["validation"]["bootstrap_iterations"] = bootstrap_iterations
        config_path = target / f"fixture-{letter}-config.json"
        config_path.write_text(
            json.dumps(config_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        config, _ = load_statistics_config(
            config_path,
            ROOT / "schemas" / "statistics-config.schema.json",
        )
        return project, config_path, config

    def test_repository_templates_are_directly_loadable(self) -> None:
        config, validator = load_statistics_config(
            ROOT / "templates" / "statistics-config.yaml",
            ROOT / "schemas" / "statistics-config.schema.json",
        )
        variables = load_variable_specs(
            ROOT / "templates" / "statistics-variables.yaml"
        )
        hypotheses = load_hypothesis_specs(ROOT / "templates" / "hypotheses.yaml")
        self.assertEqual(validator, "jsonschema Draft 2020-12")
        self.assertEqual(config["task"]["type"], "linear_relationship")
        self.assertEqual(len(variables), 4)
        self.assertEqual(len(hypotheses), 1)

    def test_audit_blocks_duplicates_and_outcome_type_mismatch(self) -> None:
        config, _ = load_statistics_config(
            FIXTURES / "fixture-c-config.json",
            ROOT / "schemas" / "statistics-config.schema.json",
        )
        specs = load_variable_specs(FIXTURES / "fixture-c-variables.json")
        frame = pd.read_csv(FIXTURES / "fixture-c-data.csv")
        duplicated = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
        bad_specs = [
            replace(spec, variable_type=VariableType.NOMINAL)
            if spec.name == "outcome"
            else spec
            for spec in specs
        ]
        report = audit_statistics_frame(
            duplicated,
            specs=bad_specs,
            config=config,
        )
        codes = {item["code"] for item in report.blockers}
        warning_codes = {item["code"] for item in report.warnings}
        self.assertIn("UNEXPLAINED_DUPLICATE_ROWS", codes)
        self.assertIn("DUPLICATE_SAMPLE_ID", codes)
        self.assertIn("OUTCOME_TYPE_MISMATCH", codes)
        self.assertNotIn("SPARSE_CATEGORY", warning_codes)
        self.assertNotIn("NEAR_CONSTANT_VARIABLE", warning_codes)

    def test_linear_pipeline_registers_grounded_validated_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(temporary, "a")
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            self.assertEqual(summary.selected_model, "linear_regression")
            self.assertEqual(summary.sample_size, 220)
            self.assertEqual(summary.project_state, "VALIDATED")
            manifest = json.loads(summary.manifest_path.read_text(encoding="utf-8"))
            question = manifest["questions"]["QA"]
            self.assertEqual(question["result_type"], "statistics")
            self.assertEqual(question["source_experiment"], summary.experiment_id)
            self.assertEqual(question["status"], "validated")
            self.assertTrue(question["validation"]["gates"]["sample_out_validation"])
            for entry in [*question["figures"], *question["tables"]]:
                self.assertTrue((project / entry["path"]).is_file(), entry)
            self.assertEqual(len(summary.paper_paths), 8)
            results_fragment = (
                project / "paper" / "generated" / "QA-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("## 参数估计与置信区间", results_fragment)
            self.assertIn("## 假设检验、原始 p 值与校正 p 值", results_fragment)
            self.assertIn("## 效应量", results_fragment)
            self.assertIn("adjusted_p_value", results_fragment)
            self.assertIn("以上表格保留全部登记结果行", results_fragment)

            run = project / "experiments" / "runs" / summary.experiment_id
            detail = json.loads((run / "experiment.json").read_text(encoding="utf-8"))
            schema = json.loads(
                (ROOT / "schemas" / "experiment.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            jsonschema.validate(detail, schema)
            artifact_index = json.loads(
                (run / "artifact-index.json").read_text(encoding="utf-8")
            )
            self.assertGreater(len(artifact_index["artifacts"]), 20)
            self.assertTrue(
                any(
                    item["original_path"].endswith("/experiment.json")
                    for item in artifact_index["artifacts"]
                )
            )
            mutable_paths = {
                "analysis/warnings.json",
                "analysis/statistics-audit.json",
                "analysis/statistics-audit.md",
                "analysis/statistics-task.json",
                "analysis/statistics-task.md",
                "outputs/tables/descriptive-statistics.csv",
                "outputs/tables/missingness-summary.csv",
                "provenance/data-manifest.json",
            }
            indexed_paths = {
                item["original_path"] for item in artifact_index["artifacts"]
            }
            self.assertTrue(mutable_paths.issubset(indexed_paths))
            for item in artifact_index["artifacts"]:
                path = project / (
                    item["snapshot_path"]
                    if item["verification_policy"] == "snapshot_strict"
                    else item["original_path"]
                )
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    (
                        item["snapshot_sha256"]
                        if item["verification_policy"] == "snapshot_strict"
                        else item["sha256"]
                    ),
                )
            table_paths = {item["path"] for item in question["tables"]}
            self.assertIn(
                f"experiments/runs/{summary.experiment_id}/"
                "evidence/descriptive-statistics.csv",
                table_paths,
            )
            multicollinearity_path = (
                f"analysis/{summary.experiment_id}-QA-multicollinearity.md"
            )
            self.assertIn(multicollinearity_path, table_paths)
            multicollinearity = (
                project / multicollinearity_path
            ).read_text(encoding="utf-8")
            self.assertIn("VIF", multicollinearity)
            self.assertIn("Ridge", multicollinearity)
            run_summary = json.loads(
                (run / "run-summary.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                all(
                    path.startswith(
                        f"experiments/runs/{summary.experiment_id}/paper-snapshot/"
                    )
                    for path in run_summary["paper_paths"]
                )
            )
            with self.assertRaisesRegex(ValueError, "does not match"):
                render_statistics_fragments(
                    manifest_path=summary.manifest_path,
                    question_id="QA",
                    output_directory=project / "paper" / "invalid",
                    review_directory=project / "review" / "invalid",
                    warnings_path=project / "analysis" / "warnings.json",
                    synthetic=True,
                )

    def test_complete_separation_fails_without_manifest_or_state_claim(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(temporary, "h")
            manifest_before = (project / "outputs/results-manifest.json").read_bytes()
            state_before = (project / "state/project-state.yaml").read_bytes()
            with self.assertRaisesRegex(
                StatisticsPipelineError,
                "Complete separation",
            ):
                run_statistics_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            self.assertEqual(
                (project / "outputs/results-manifest.json").read_bytes(),
                manifest_before,
            )
            self.assertEqual(
                (project / "state/project-state.yaml").read_bytes(),
                state_before,
            )
            run = project / "experiments" / "runs" / "EXP-QH-001"
            detail = json.loads((run / "experiment.json").read_text(encoding="utf-8"))
            snapshot = json.loads(
                (run / "warnings-snapshot.json").read_text(encoding="utf-8")
            )
            self.assertEqual(detail["status"], "failed")
            self.assertFalse(detail["selected_for_paper"])
            self.assertTrue(
                any(
                    item["severity"] == "high"
                    and item["resolved"] is False
                    for item in snapshot["warnings"]
                )
            )
            self.assertFalse(
                any(
                    path.name.endswith("coefficients.csv")
                    for path in (project / "outputs" / "tables").glob("*")
                )
            )

    def test_logistic_uses_fold_local_probability_baseline_and_explicit_term(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "c",
                bootstrap_iterations=12,
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            prefix = f"{summary.experiment_id}-QC"
            comparison = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-model-comparison.csv"
            ).set_index("model")
            self.assertIn("majority_baseline", comparison.index)
            self.assertIn("event_rate_baseline", comparison.index)
            self.assertTrue(
                pd.notna(
                    comparison.loc["event_rate_baseline", "cv_brier_score"]
                )
            )
            hypotheses = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-hypothesis-results.csv"
            )
            registered = hypotheses.loc[hypotheses["prespecified"] == True]  # noqa: E712
            self.assertEqual(registered["hypothesis_id"].tolist(), ["H-C1"])
            self.assertEqual(registered["term"].tolist(), ["x1"])
            results_fragment = (
                project / "paper" / "generated" / "QC-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("odds_ratio", results_fragment)
            self.assertIn("p_value", results_fragment)
            self.assertIn("x1", results_fragment)

    def test_controlled_polynomial_term_runs_and_binds_explicit_hypothesis(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, _ = self._project(
                temporary,
                "a",
                bootstrap_iterations=12,
            )
            config_payload = json.loads(config_path.read_text(encoding="utf-8"))
            config_payload["analysis"]["polynomial_terms"] = [
                {"variable": "x1", "degree": 2}
            ]
            config_path.write_text(
                json.dumps(config_payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            hypotheses_path = (
                project / config_payload["hypotheses"]["file"]
            )
            hypotheses_payload = json.loads(
                hypotheses_path.read_text(encoding="utf-8")
            )
            hypotheses_payload["hypotheses"][0]["term"] = "x1^2"
            hypotheses_path.write_text(
                json.dumps(
                    hypotheses_payload,
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            config, _ = load_statistics_config(
                config_path,
                ROOT / "schemas" / "statistics-config.schema.json",
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            prefix = f"{summary.experiment_id}-QA"
            coefficients = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-coefficients.csv"
            )
            hypotheses = pd.read_csv(
                project
                / "outputs"
                / "tables"
                / f"{prefix}-hypothesis-results.csv"
            )
            self.assertIn("x1^2", set(coefficients["term"]))
            registered = hypotheses.loc[
                hypotheses["prespecified"] == True  # noqa: E712
            ]
            self.assertEqual(registered["term"].tolist(), ["x1^2"])

    def test_group_posthoc_is_exploratory_with_simultaneous_intervals(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "d",
                bootstrap_iterations=12,
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            prefix = f"{summary.experiment_id}-QD"
            hypotheses = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-hypothesis-results.csv"
            )
            posthoc = hypotheses.loc[hypotheses["method_role"] == "posthoc"]
            self.assertEqual(len(posthoc), 3)
            self.assertFalse(posthoc["prespecified"].astype(bool).any())
            self.assertEqual(
                set(posthoc["ci_adjustment"]),
                {"bonferroni_familywise_simultaneous"},
            )
            self.assertTrue(posthoc["adjusted_p_value"].notna().all())
            results_fragment = (
                project / "paper" / "generated" / "QD-statistics-results.md"
            ).read_text(encoding="utf-8")
            self.assertIn("B-A", results_fragment)
            self.assertIn("adjusted_p_value", results_fragment)
            self.assertIn("bonferroni_familywise_simultaneous", results_fragment)

    def test_paired_fixture_preserves_alignment_and_fallback_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "e",
                bootstrap_iterations=24,
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            prefix = f"{summary.experiment_id}-QE"
            hypotheses = pd.read_csv(
                project
                / "outputs"
                / "tables"
                / f"{prefix}-hypothesis-results.csv"
            )
            self.assertEqual(
                set(hypotheses["test"]),
                {"paired_t", "wilcoxon"},
            )
            self.assertEqual(
                hypotheses.set_index("test").loc["paired_t", "method_role"],
                "primary",
            )
            self.assertEqual(
                hypotheses.set_index("test").loc[
                    "wilcoxon",
                    "method_role",
                ],
                "fallback",
            )
            diagnostics = json.loads(
                (
                    project
                    / "analysis"
                    / f"{prefix}-diagnostics.json"
                ).read_text(encoding="utf-8")
            )
            self.assertTrue(
                diagnostics["pairs_aligned_by_row_and_validated_identifier"]
            )
            bootstrap = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-bootstrap.csv"
            )
            self.assertEqual(
                set(bootstrap["resampling_unit"]),
                {"paired_row"},
            )
            self.assertEqual(summary.project_state, "VALIDATED")

    def test_multiple_testing_fixture_binds_only_declared_pairs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "f",
                bootstrap_iterations=24,
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            prefix = f"{summary.experiment_id}-QF"
            hypotheses = pd.read_csv(
                project / "outputs" / "tables" / f"{prefix}-hypothesis-results.csv"
            )
            self.assertEqual(len(hypotheses), 14)
            selected = hypotheses.loc[hypotheses["test"] == "pearson"]
            registered = selected.loc[selected["prespecified"] == True]  # noqa: E712
            exploratory = selected.loc[selected["prespecified"] == False]  # noqa: E712
            fallback = hypotheses.loc[hypotheses["test"] == "spearman"]
            self.assertEqual(len(selected), 10)
            self.assertEqual(len(registered), 4)
            self.assertEqual(len(exploratory), 6)
            self.assertEqual(len(fallback), 4)
            self.assertEqual(
                set(registered["term"]),
                {
                    "treated~effect_strong",
                    "treated~effect_moderate",
                    "treated~null_one",
                    "treated~null_two",
                },
            )
            self.assertEqual(
                set(hypotheses["multiple_testing_method"]),
                {"benjamini_hochberg"},
            )
            self.assertTrue(hypotheses["adjusted_p_value"].notna().all())
            self.assertEqual(len(set(registered["family_id"])), 1)
            self.assertEqual(len(set(exploratory["family_id"])), 1)
            self.assertNotEqual(
                registered.iloc[0]["family_id"],
                exploratory.iloc[0]["family_id"],
            )
            self.assertEqual(set(fallback["method_role"]), {"fallback"})
            self.assertEqual(
                set(fallback["multiplicity_role"]),
                {"robustness"},
            )
            self.assertEqual(
                set(fallback["evidence_id"]),
                {
                    "H-F1:spearman",
                    "H-F2:spearman",
                    "H-F3:spearman",
                    "H-F4:spearman",
                },
            )
            self.assertTrue(
                set(fallback["family_id"]).isdisjoint(
                    set(registered["family_id"])
                )
            )
            results_fragment = (
                project / "paper" / "generated" / "QF-statistics-results.md"
            ).read_text(encoding="utf-8")
            with (
                project
                / "outputs"
                / "tables"
                / f"{prefix}-hypothesis-results.csv"
            ).open("r", encoding="utf-8-sig", newline="") as handle:
                raw_hypotheses = list(csv.DictReader(handle))
            expected_hf3_adjusted = next(
                row["adjusted_p_value"]
                for row in raw_hypotheses
                if row["hypothesis_id"] == "H-F3"
                and row["test"] == "pearson"
            )
            self.assertIn("H-F3", results_fragment)
            self.assertIn(expected_hf3_adjusted, results_fragment)
            self.assertIn("benjamini_hochberg", results_fragment)
            review_fragment = (
                project / "review" / "QF-statistics-review.md"
            ).read_text(encoding="utf-8")
            self.assertIn("完整性门禁：通过", review_fragment)

    def test_failure_after_snapshot_writes_augmented_failure_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(temporary, "a", bootstrap_iterations=12)
            with patch(
                "src.cumcm_lab.statistics._workflow_finalize."
                "render_statistics_fragments",
                side_effect=RuntimeError("forced post-snapshot failure"),
            ):
                with self.assertRaisesRegex(
                    StatisticsPipelineError,
                    "forced post-snapshot failure",
                ):
                    run_statistics_pipeline(
                        project=project,
                        config=config,
                        config_path=config_path,
                    )
            run = project / "experiments" / "runs" / "EXP-QA-001"
            failure_snapshot = json.loads(
                (run / "failure-warnings-snapshot.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(
                any(
                    item["code"] == "STATISTICS_PIPELINE_FAILED"
                    and item["severity"] == "high"
                    for item in failure_snapshot["warnings"]
                )
            )
            manifest = json.loads(
                (project / "outputs/results-manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertNotIn("QA", manifest["questions"])

    def test_failure_after_paper_publication_restores_previous_shared_files(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "a",
                bootstrap_iterations=12,
            )
            first = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            manifest_path = project / "outputs" / "results-manifest.json"
            state_path = project / "state" / "project-state.yaml"
            manifest_before = manifest_path.read_bytes()
            state_before = state_path.read_bytes()
            publications = [
                *sorted((project / "paper" / "generated").glob("QA-statistics-*.md")),
                project / "review" / "QA-statistics-review.md",
            ]
            publication_bytes = {
                path: path.read_bytes() for path in publications
            }

            with patch(
                "src.cumcm_lab.statistics._workflow_finalize.advance_state",
                side_effect=RuntimeError("forced failure after paper publication"),
            ):
                with self.assertRaisesRegex(
                    StatisticsPipelineError,
                    "forced failure after paper publication",
                ):
                    run_statistics_pipeline(
                        project=project,
                        config=config,
                        config_path=config_path,
                    )

            self.assertEqual(manifest_path.read_bytes(), manifest_before)
            self.assertEqual(state_path.read_bytes(), state_before)
            for path, expected in publication_bytes.items():
                self.assertEqual(path.read_bytes(), expected, path)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["questions"]["QA"]["source_experiment"],
                first.experiment_id,
            )
            failed_run = project / "experiments" / "runs" / "EXP-QA-002"
            self.assertTrue((failed_run / "paper-snapshot").is_dir())
            failed_detail = json.loads(
                (failed_run / "experiment.json").read_text(encoding="utf-8")
            )
            shared_paths = {
                path.relative_to(project).as_posix() for path in publications
            }
            self.assertTrue(
                shared_paths.isdisjoint(
                    {item["path"] for item in failed_detail["output_files"]}
                )
            )

    def test_statistics_paper_completeness_gate_rejects_missing_effect_values(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = self._project(
                temporary,
                "a",
                bootstrap_iterations=12,
            )
            summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            manifest = json.loads(summary.manifest_path.read_text(encoding="utf-8"))
            question = manifest["questions"]["QA"]
            effect_path = project / question["effect_sizes_file"]
            header = effect_path.read_text(encoding="utf-8").splitlines()[0]
            effect_path.write_text(header + "\n", encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError,
                "contains no evidence rows",
            ):
                render_statistics_fragments(
                    manifest_path=summary.manifest_path,
                    question_id="QA",
                    output_directory=project / "paper" / "invalid",
                    review_directory=project / "review" / "invalid",
                    warnings_path=(
                        project / question["warning_snapshot_file"]
                    ),
                    synthetic=True,
                )


if __name__ == "__main__":
    unittest.main()
