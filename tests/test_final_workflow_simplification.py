from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.math_intuition import (
    InsightStatus,
    InsightTrigger,
    InsightWorkflowState,
    MathematicalObject,
    MathematicalRole,
    derive_insight_consequences,
    design_minimal_verification,
    expose_thinking_opportunity,
    formalize_user_insight,
    propose_reconstruction_directions,
    record_counterexample_check,
    record_minimal_verification,
    should_request_user_insight,
    start_competition_insight_exploration,
)
from cumcm_lab.paper_strategy.figure_contract import write_verified_claim_figure_spec
from cumcm_lab.paper_strategy.pipeline import audit_paper, enhance_paper, prepare_paper
from tests.paper_strategy_helpers import complete_human_inputs, make_project
from tests.test_contribution_synthesis import _confirm, _innovation, _write_json


class CompetitionExplorationTests(unittest.TestCase):
    def test_competition_mode_does_not_require_teaching_quiz(self) -> None:
        self.assertFalse(
            should_request_user_insight(
                trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
                high_value=True,
                mode="competition",
                user_insight_present=True,
            )
        )
        opportunity = expose_thinking_opportunity(
            structure_probe_id="SP-1",
            trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
            observed_structure="A threshold splits the feasible region.",
            why_unusual="The standard method ignores the first crossing.",
            standard_method="Fit a global smoother.",
            redundant_constrained_or_unexplained="States after the threshold are not equivalent.",
            question_for_user="是否应把首次越界写成状态切换？",
            withheld_answer_terms=("首次越界",),
            mode="competition",
        )
        self.assertFalse(opportunity.user_insight_required)
        self.assertEqual(
            InsightWorkflowState.THINKING_OPPORTUNITY_EXPOSED, opportunity.workflow_state
        )

        record = start_competition_insight_exploration(
            insight_id="INS-1",
            raw_user_insight="用首次越界把前后两段状态分开。",
            structure_probe_id="SP-1",
            trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        )
        formalized = formalize_user_insight(
            record,
            mathematical_objects=(
                MathematicalObject("T", MathematicalRole.THRESHOLD, "first crossing"),
            ),
            mathematical_translation="Define T as the first time the state exits the safe set.",
            structural_claim="The process is piecewise across T.",
            delta_from_baseline="Baseline uses one smoother on the whole horizon.",
        )
        self.assertEqual("用首次越界把前后两段状态分开。", formalized.raw_user_insight)
        self.assertNotEqual(InsightStatus.PAPER_CANDIDATE, formalized.status)

    def test_failed_trial_returns_reconstruction_directions(self) -> None:
        record = start_competition_insight_exploration(
            insight_id="INS-FAIL",
            raw_user_insight="直接用线性模型外推。",
            structure_probe_id="SP-FAIL",
            trigger=InsightTrigger.MODEL_ROUTE_FORK,
        )
        formalized = formalize_user_insight(
            record,
            mathematical_objects=(
                MathematicalObject("y", MathematicalRole.OUTPUT_METRIC, "forecast"),
            ),
            mathematical_translation="Assume y is linear in t.",
            structural_claim="A linear trend is sufficient.",
            delta_from_baseline="Baseline is last value.",
        )
        derived = derive_insight_consequences(
            formalized,
            mathematical_consequences=("Forecast error grows after the threshold.",),
            proof_obligations=("Check residuals after the first crossing.",),
        )
        checked = record_counterexample_check(
            derived,
            counterexample="A saturating series violates the linear trend.",
            falsifier="If the series saturates, linear extrapolation fails.",
            counterexample_found=False,
        )
        designed = design_minimal_verification(
            checked, minimal_test="Compare linear RMSE after the threshold."
        )
        directions = propose_reconstruction_directions(
            failure_reason="线性外推在阈值后失效。",
            directions=(
                "改成阈值分段模型。",
                "改成带饱和约束的有界增长。",
            ),
        )
        failed = record_minimal_verification(
            designed,
            test_result="线性外推在阈值后失效。",
            supported=False,
            reconstruction_directions=directions,
        )
        self.assertEqual(InsightStatus.UNSUPPORTED, failed.status)
        self.assertEqual(
            ("改成阈值分段模型。", "改成带饱和约束的有界增长。"),
            failed.reconstruction_directions,
        )


class CompetitionPaperTests(unittest.TestCase):
    def test_author_draft_omits_internal_gates_and_abstract_omits_boilerplate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="competition")
            complete_human_inputs(project)
            summary = enhance_paper(project=project, question_id="Q1")
            self.assertEqual("enhanced", summary.status)
            author = (project / "paper/drafts/Q1-author.md").read_text(encoding="utf-8")
            abstract = (project / "paper/generated/abstract-technical.md").read_text(
                encoding="utf-8"
            )
            for forbidden in (
                "H1—H6",
                "Human Gate",
                "PAPER_DRAFTED",
                "Claim Ledger",
                "governance",
                "hash mechanics",
            ):
                self.assertNotIn(forbidden, author)
                self.assertNotIn(forbidden, abstract)
            self.assertNotIn("结论只适用于当前数据、假设、模型和验证范围。", abstract)
            self.assertTrue((project / "analysis/Q1-author-evidence-index.md").is_file())
            technical = (project / "paper/drafts/Q1-technical.md").read_text(encoding="utf-8")
            self.assertIn("结论只适用于当前合成样本。", technical)

    def test_audit_completes_without_scorecard_but_high_warning_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="competition")
            complete_human_inputs(project)
            enhance_paper(project=project, question_id="Q1")
            summary = audit_paper(project=project, question_id="Q1")[0]
            self.assertEqual("REVIEWED", summary.project_state)
            self.assertFalse((project / "review/paper-quality-scorecard.json").exists())
            self.assertFalse((project / "defense/author-understanding-check.md").exists())

        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            manifest_path = project / "outputs/results-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["questions"]["Q1"]["warning_records"] = [
                {"severity": "high", "resolved": False, "code": "LEAKAGE"}
            ]
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            prepare_paper(project=project, question_id="Q1", mode="competition")
            complete_human_inputs(project)
            enhance_paper(project=project, question_id="Q1")
            blocked = audit_paper(project=project, question_id="Q1")[0]
            review = json.loads(
                (project / "review/Q1-national-first-review.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                any(item.get("code") == "UNRESOLVED_HIGH_WARNING" for item in review["issues"]),
                review,
            )
            self.assertGreater(blocked.metrics["blocking_issue_count"], 0)
            self.assertNotEqual("REVIEWED", blocked.project_state)

    def test_key_figure_follows_primary_contribution_not_ledger_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            prepare_paper(project=project, question_id="Q1", mode="competition")
            complete_human_inputs(project)
            ledger_path = project / "paper/strategy/Q1-claim-ledger.json"
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            claims = [item for item in ledger["claims"] if isinstance(item, dict)]
            comparison = next(item for item in claims if item.get("claim_type") == "comparison")
            primary = next(
                item for item in claims if item.get("claim_type") == "numerical_result"
            )
            keep_ids = {comparison["claim_id"], primary["claim_id"]}
            reordered = [comparison, primary] + [
                item for item in claims if item.get("claim_id") not in keep_ids
            ]
            ledger["claims"] = reordered
            ledger_path.write_text(
                json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            innovation_path = project / "human/innovations/Q1.yaml"
            innovation_document = json.loads(innovation_path.read_text(encoding="utf-8"))
            innovation_document["innovations"] = [
                _innovation("PRIMARY-B", primary["claim_id"], "accuracy")
            ]
            _write_json(innovation_path, innovation_document)
            synthesis = _confirm(
                project,
                ledger,
                primary=["PRIMARY-B"],
                supporting=[primary["claim_id"]],
            )
            self.assertEqual("CONFIRMED", synthesis["contribution_confirmation"]["status"])
            for path in (
                project / "paper/figures/specs/FIG-Q1-EVIDENCE-01.json",
                project / "paper/figures/plans/Q1-figure-decision.json",
            ):
                if path.is_file():
                    path.unlink()
            question = json.loads(
                (project / "outputs/results-manifest.json").read_text(encoding="utf-8")
            )["questions"]["Q1"]
            decision, spec, status = write_verified_claim_figure_spec(
                project,
                "Q1",
                question,
                ledger,
                project / "paper/figures/contracts/FIG-Q1-EVIDENCE-01.yaml",
            )
            payload = json.loads(decision.read_text(encoding="utf-8"))
            self.assertIn(status, {"FIGURE_SPEC_PLANNED", "TABLE_FALLBACK"})
            selected = payload.get("selected_claim_ids") or []
            self.assertNotEqual([comparison["claim_id"]], selected[:1])
            if status == "FIGURE_SPEC_PLANNED":
                self.assertEqual([primary["claim_id"]], selected)
                spec_payload = json.loads(spec.read_text(encoding="utf-8"))
                self.assertEqual([primary["claim_id"]], spec_payload["claim_ids"])

    def test_prepare_reuses_unchanged_inputs_and_reruns_after_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            first = prepare_paper(project=project, question_id="Q1", mode="competition")
            technical = project / "paper/drafts/Q1-technical.md"
            before = technical.read_text(encoding="utf-8")
            second = prepare_paper(project=project, question_id="Q1", mode="competition")
            self.assertTrue(second.metrics.get("reused_prepare"))
            self.assertEqual(before, technical.read_text(encoding="utf-8"))
            complete_human_inputs(project)
            third = prepare_paper(project=project, question_id="Q1", mode="competition")
            self.assertFalse(third.metrics.get("reused_prepare"))
            self.assertIn(first.status, {"prepared", "author_input_required"})


if __name__ == "__main__":
    unittest.main()
