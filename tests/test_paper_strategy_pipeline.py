from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from cumcm_lab.paper_strategy.pipeline import (
    audit_paper,
    enhance_paper,
    prepare_paper,
    repair_legacy_author_transcript,
)
from cumcm_lab.workflows.artifacts import verify_artifact_index
from scripts.validate_artifacts import validate_project
from tests.paper_strategy_helpers import complete_human_inputs, make_project
from tests.test_contribution_synthesis import _confirm, _innovation, _write_json


class PaperStrategyPipelineTests(unittest.TestCase):
    def test_full_internal_path_reaches_reviewed_and_registers_v2_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            enhanced = enhance_paper(project=project, question_id="Q1")
            self.assertEqual(enhanced.status, "enhanced")
            self.assertEqual(enhanced.metrics["ai_use_status"], "HUMAN_CONFIRMATION_REQUIRED")
            self.assertIn("AI_USE_CONFIRMATION_REQUIRED", enhanced.warnings)
            self.assertTrue((project / "paper/delivery/人工智能工具使用详情.md").is_file())
            self.assertTrue((project / "human/ai-use-confirmation.json").is_file())
            synthesis = project / "paper/strategy/contribution-synthesis.json"
            self.assertTrue(synthesis.is_file())
            technical = (project / "paper/drafts/Q1-technical.md").read_text(encoding="utf-8")
            abstract = (project / "paper/generated/abstract-technical.md").read_text(encoding="utf-8")
            self.assertIn("[Q1-C001]", technical)
            self.assertIn("[Q1-C001]", abstract)
            summary = audit_paper(project=project, question_id="Q1")[0]
            self.assertEqual(summary.project_state, "REVIEWED")
            run = project / "experiments/runs" / summary.experiment_id
            index = json.loads((run / "artifact-index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["artifact_index_version"], 2)
            self.assertEqual(verify_artifact_index(project, index), [])
            experiment = json.loads((run / "experiment.json").read_text(encoding="utf-8"))
            schema = json.loads((Path(__file__).resolve().parents[1] / "schemas/experiment.schema.json").read_text(encoding="utf-8"))
            errors = list(Draft202012Validator(schema).iter_errors(experiment))
            self.assertEqual(errors, [], errors[0].message if errors else "")
            self.assertEqual(validate_project(project, summary.experiment_id), 0)
            repeated = audit_paper(project=project, question_id="Q1")[0]
            self.assertEqual(repeated.project_state, "REVIEWED")
            self.assertNotEqual(repeated.experiment_id, summary.experiment_id)


    def test_editorial_author_path_does_not_weaken_supplied_elementary_proof(self):
        from cumcm_lab.paper_strategy.pipeline import _render_author_draft
        with tempfile.TemporaryDirectory() as tmp:
            project=make_project(Path(tmp))
            prepare_paper(project=project,question_id="Q1",mode="learning")
            technical=project/"paper/drafts/Q1-technical.md"
            proof="当 x≥0 时，2x≥x，因为 2x−x=x≥0。"
            technical.write_text(proof,encoding="utf-8")
            rendered=_render_author_draft(project,"Q1",technical,[])
            self.assertEqual(rendered.strip(),proof)
            self.assertNotIn("待核验",rendered)
            self.assertNotIn("可能",rendered)

    def test_confirmed_interpretation_changes_author_and_survives_refined(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            path = project / "human/result-interpretations/Q1.yaml"
            doc = json.loads(path.read_text(encoding="utf-8"))
            response = "当前样本的比较支持保留所选模型，但不能据此保证未来场景最优。"
            doc["entries"][0]["author_response"] = response
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            enhance_paper(project=project, question_id="Q1")
            technical = (project / "paper/drafts/Q1-technical.md").read_text(encoding="utf-8")
            author = (project / "paper/drafts/Q1-author.md").read_text(encoding="utf-8")
            refined = (project / "paper/drafts/Q1-refined.md").read_text(encoding="utf-8")
            self.assertNotIn(response, technical)
            self.assertIn(response, author)
            self.assertEqual(author, refined)
            self.assertIn("不能据此保证", refined)
            self.assertIn("[Q1-C001]", author)

    def test_enhance_can_defer_refined_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            summary = enhance_paper(
                project=project,
                question_id="Q1",
                defer_refined=True,
            )
            self.assertEqual(summary.status, "enhanced")
            self.assertTrue((project / "paper/drafts/Q1-author.md").is_file())
            self.assertFalse((project / "paper/drafts/Q1-refined.md").exists())


    def test_author_references_controlled_evidence_without_inlining_raw_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            h1_path = project / "human/problem-understanding/Q1.yaml"
            h1 = json.loads(h1_path.read_text(encoding="utf-8"))
            h1["entries"][0]["author_response"] = "Raw author evidence contains 42."
            h1_path.write_text(json.dumps(h1, ensure_ascii=False), encoding="utf-8")
            summary = enhance_paper(project=project, question_id="Q1", defer_refined=True)
            self.assertEqual(summary.status, "enhanced")
            author = (project / "paper/drafts/Q1-author.md").read_text(encoding="utf-8")
            index = (project / "analysis/Q1-author-evidence-index.md").read_text(encoding="utf-8")
            self.assertNotIn("42", author)
            self.assertNotIn("H1—H6", author)
            self.assertNotIn("human/problem-understanding/Q1.yaml", author)
            self.assertIn("human/problem-understanding/Q1.yaml", index)

    def test_legacy_author_transcript_repair_is_narrow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            technical = project / "paper/drafts/Q1-technical.md"
            author = project / "paper/drafts/Q1-author.md"
            author.write_text(
                technical.read_text(encoding="utf-8")
                + "\n## 作者判断与解释\n\n- legacy transcript has 42.\n",
                encoding="utf-8",
            )
            repaired, diff = repair_legacy_author_transcript(
                project=project, question_id="Q1"
            )
            content = repaired.read_text(encoding="utf-8")
            index = (project / "analysis/Q1-author-evidence-index.md").read_text(encoding="utf-8")
            self.assertNotIn("42", content)
            self.assertNotIn("H1—H6", content)
            self.assertIn("受控作者证据", index)
            self.assertTrue(diff.is_file())
            with self.assertRaisesRegex(ValueError, "non-legacy"):
                repair_legacy_author_transcript(project=project, question_id="Q1")

    def test_prepare_and_enhance_use_shared_confirmed_contribution_results(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            prepare_paper(project=project, question_id="Q1", mode="learning")
            ledger = json.loads(
                (project / "paper/strategy/Q1-claim-ledger.json").read_text(encoding="utf-8")
            )
            numeric = [c for c in ledger["claims"] if c["claim_type"] == "numerical_result"]
            selected = numeric[2]
            innovation_path = project / "human/innovations/Q1.yaml"
            innovation_document = json.loads(innovation_path.read_text(encoding="utf-8"))
            innovation_document["innovations"] = [
                _innovation("ABSTRACT-FIRST", selected["claim_id"], "accuracy")
            ]
            _write_json(innovation_path, innovation_document)
            synthesis = _confirm(
                project, ledger, primary=["ABSTRACT-FIRST"],
                supporting=[selected["claim_id"]],
            )
            self.assertEqual("CONFIRMED", synthesis["contribution_confirmation"]["status"])
            for action in ("prepare", "enhance"):
                with self.subTest(action=action):
                    if action == "prepare":
                        prepare_paper(project=project, question_id="Q1", mode="learning")
                    else:
                        summary = enhance_paper(project=project, question_id="Q1")
                        self.assertEqual("enhanced", summary.status)
                    abstract = (project / "paper/generated/abstract-technical.md").read_text(
                        encoding="utf-8"
                    )
                    technical = (project / "paper/drafts/Q1-technical.md").read_text(
                        encoding="utf-8"
                    )
                    marker = f"[{selected['claim_id']}]"
                    self.assertEqual(1, abstract.count(marker))
                    self.assertNotIn(numeric[0]["claim_text"], abstract)
                    body = technical.split("## 统一的方法贡献", 1)[1]
                    self.assertIn(marker, body.split("## 结论", 1)[0])
                    self.assertIn(marker, body.split("## 结论", 1)[1])
                    if action == "enhance":
                        for layer in ("author", "refined"):
                            text = (project / f"paper/generated/abstract-{layer}.md").read_text(
                                encoding="utf-8"
                            )
                            self.assertEqual(1, text.count(marker))
                            self.assertNotIn(numeric[0]["claim_text"], text)


if __name__ == "__main__":
    unittest.main()
