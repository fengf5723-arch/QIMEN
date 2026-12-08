from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.experiments.state import advance_state
from cumcm_lab.paper_strategy.abstract_builder import write_abstracts
from cumcm_lab.paper_strategy.config import ensure_project_scaffold, project_state
from cumcm_lab.paper_strategy.human_reasoning import assess_all_gates, prepare_human_prompts
from cumcm_lab.paper_strategy.pipeline import prepare_paper
from tests.paper_strategy_helpers import make_project
from tests.test_contribution_synthesis import _claim


class PaperStateGateTests(unittest.TestCase):
    def test_missing_author_input_keeps_technical_and_blocks_paper_drafted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            summary = prepare_paper(project=project, question_id="Q1", mode="emergency")
            self.assertEqual(summary.status, "author_input_required")
            self.assertTrue((project / "paper/drafts/Q1-technical.md").is_file())
            self.assertFalse((project / "paper/drafts/Q1-author.md").exists())
            self.assertIn("AUTHOR_INPUT_REQUIRED:H1", summary.warnings)


    def test_verified_h6_state_adapts_without_rewriting_real_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "real-problem"
            state_dir = project / "state"
            state_dir.mkdir(parents=True)
            status_path = state_dir / "project-status.json"
            status = {
                "schema_version": 1,
                "project": "CUMCM-Modeling-Lab",
                "workflow_state": "H6_CONFIRMED_AWAITING_AUTHOR",
                "blocking_human_gates_now": [],
                "human_gate_validation": "state/human-gate-validation-H6.json",
            }
            status_path.write_text(json.dumps(status), encoding="utf-8")
            (state_dir / "human-gate-validation-H6.json").write_text(
                json.dumps({"schema_version": 1, "passed": True}), encoding="utf-8"
            )
            status_before = status_path.read_bytes()

            self.assertEqual(project_state(project), "VALIDATED")
            ensure_project_scaffold(project)
            self.assertTrue((project / "human" / "final-conclusions").is_dir())
            self.assertEqual(
                advance_state(
                    project=project,
                    target="PAPER_DRAFTED",
                    evidence={"PAPER_DRAFTED": ["paper/drafts/Q1-author.md"]},
                    actor="test",
                    reason="Verify H6 paper-state adapter.",
                ),
                "PAPER_DRAFTED",
            )
            adapter = json.loads(
                (state_dir / "project-state.yaml").read_text(encoding="utf-8")
            )
            self.assertEqual(adapter["state_version"], 1)
            self.assertEqual(adapter["current_state"], "PAPER_DRAFTED")
            self.assertEqual(adapter["history"][0]["to_state"], "INTAKE")
            self.assertEqual(adapter["history"][1]["from_state"], "INTAKE")
            self.assertTrue(adapter["completion"]["validation_completed"])
            self.assertTrue(adapter["completion"]["paper_traceable"])
            self.assertEqual(project_state(project), "PAPER_DRAFTED")
            self.assertEqual(status_path.read_bytes(), status_before)

    def test_real_problem_adapter_fails_closed_for_unknown_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "real-problem"
            state_dir = project / "state"
            state_dir.mkdir(parents=True)
            (state_dir / "project-status.json").write_text(
                json.dumps({"schema_version": 999}), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "Unsupported real-problem"):
                project_state(project)


    def test_per_question_abstracts_do_not_overwrite_legacy_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            question = {"selected_model": "m", "metrics": {}, "validation": []}

            def ledger_for(question_id: str) -> dict:
                # Synthetic fixture: this test checks output isolation, not absent evidence.
                claim = _claim(
                    f"{question_id}-N", "Synthetic result is 2.",
                    claim_type="numerical_result", number_evidence=[{"source_value": 2}],
                )
                claim["question_id"] = question_id
                claim["source_experiment"] = f"EXP-{question_id}-001"
                return {"claims": [claim]}
            q1, q1_author, _ = write_abstracts(
                project,
                "Q1",
                question,
                ledger_for("Q1"),
                author_conclusion="Q1 boundary.",
                per_question=True,
            )
            q2, q2_author, _ = write_abstracts(
                project,
                "Q2",
                question,
                ledger_for("Q2"),
                author_conclusion="Q2 boundary.",
                per_question=True,
            )
            legacy, _, _ = write_abstracts(project, "Q3", question, ledger_for("Q3"))
            self.assertEqual(q1.name, "Q1-abstract-technical.md")
            self.assertEqual(q2.name, "Q2-abstract-technical.md")
            self.assertNotEqual(q1, q2)
            self.assertIsNotNone(q1_author)
            self.assertIsNotNone(q2_author)
            self.assertIn("Q1", q1.read_text(encoding="utf-8"))
            self.assertIn("Q2", q2.read_text(encoding="utf-8"))
            self.assertEqual(legacy.name, "abstract-technical.md")


    def test_real_h1_adapter_validates_response_and_archive_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_human_prompts(project, "Q1")
            response = "A controlled direct-author H1 response."
            digest = hashlib.sha256(response.encode("utf-8")).hexdigest()
            archive_relative = "provenance/human-confirmations/controlled-H1.txt"
            archive = project / archive_relative
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_text(response, encoding="utf-8")
            payload = {
                "schema_version": 1,
                "gate_id": "H1",
                "question_id": "Q1",
                "status": "confirmed",
                "source": "human",
                "confirmation_method": "direct_author_chat",
                "author_response_status": "confirmed",
                "source_artifact": archive_relative,
                "source_sha256": digest,
                "entries": [
                    {
                        "entry_id": "Q1-H1-01",
                        "question_id": "Q1",
                        "section": "H1",
                        "prompt": "Controlled real-project H1 question.",
                        "author_response": response,
                        "source": "human",
                        "created_at": "2026-08-03T00:00:00+00:00",
                        "modified_at": "2026-08-03T00:00:00+00:00",
                        "confirmed": True,
                        "used_in_paper": False,
                        "source_artifact": archive_relative,
                        "source_sha256": digest,
                        "response_sha256": digest,
                    }
                ],
            }
            path = project / "human/problem-understanding/Q1.yaml"
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertTrue(assess_all_gates(project, "Q1")["H1"].completed)

            payload["entries"][0]["response_sha256"] = "0" * 64
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertFalse(assess_all_gates(project, "Q1")["H1"].completed)


if __name__ == "__main__":
    unittest.main()
