from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import jsonschema

from src.cumcm_lab.workflows.artifacts import (
    build_artifact_index,
    verify_artifact_index,
)
from scripts.validate_artifacts import (
    _is_legacy_real_problem_manifest,
    _question_map,
    _source_experiment_matches,
)


ROOT = Path(__file__).resolve().parents[1]


class ArtifactIndexV2Tests(unittest.TestCase):
    def test_legacy_real_problem_manifest_is_read_without_rewriting(self) -> None:
        manifest = {
            "schema_version": 1,
            "problem_id": "2025-A",
            "questions": [
                {
                    "question_id": "Q1",
                    "source_experiment": "EXP-Q1-004",
                }
            ],
        }
        self.assertTrue(_is_legacy_real_problem_manifest(manifest))
        self.assertEqual(
            _question_map(manifest)["Q1"]["source_experiment"],
            "EXP-Q1-004",
        )

    def test_unselected_legacy_baseline_may_reference_prior_snapshot(self) -> None:
        question = {
            "question_id": "Q5",
            "source_experiment": "EXP-Q5-001",
            "selected_as_final_model": False,
        }
        detail = {"selected_for_paper": False}
        self.assertTrue(
            _source_experiment_matches(question, detail, "EXP-Q5-002")
        )
        question["selected_as_final_model"] = True
        self.assertFalse(
            _source_experiment_matches(question, detail, "EXP-Q5-002")
        )

    def test_v2_schema_roles_and_required_terminal_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            experiment_id = "EXP-Q1-001"
            run = project / "experiments" / "runs" / experiment_id
            run.mkdir(parents=True)
            (run / "experiment.json").write_text("{}", encoding="utf-8")
            immutable = run / "run-summary.json"
            immutable.write_text('{"status":"succeeded"}', encoding="utf-8")
            manifest = project / "outputs" / "results-manifest.json"
            state = project / "state" / "project-state.yaml"
            manifest.parent.mkdir(parents=True)
            state.parent.mkdir(parents=True)
            manifest.write_text(
                '{"manifest_version":1,"questions":{}}',
                encoding="utf-8",
            )
            state.write_text('{"state_version":1}', encoding="utf-8")
            index = build_artifact_index(
                project=project,
                experiment_id=experiment_id,
                question_id="Q1",
                outputs=[
                    {
                        "path": (
                            f"experiments/runs/{experiment_id}/run-summary.json"
                        ),
                        "kind": "log",
                    }
                ],
                destination=run / "artifact-index.json",
            )
            self.assertEqual(index["artifact_index_version"], 2)
            roles = {item["role"] for item in index["artifacts"]}
            self.assertTrue(
                {
                    "experiment_detail",
                    "run_summary",
                    "results_manifest",
                    "project_state",
                }.issubset(roles)
            )
            self.assertFalse(verify_artifact_index(project, index))
            schema = json.loads(
                (ROOT / "schemas" / "artifact-index.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            jsonschema.Draft202012Validator(schema).validate(index)


if __name__ == "__main__":
    unittest.main()
