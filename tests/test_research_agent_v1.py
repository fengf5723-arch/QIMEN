from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from cumcm_lab.figures.spec import sha256_file, validate_figure_spec
from cumcm_lab.research_agent.dry_run import run_toy_dry_run
from cumcm_lab.research_agent.evidence import FigureEvidenceEngine
from cumcm_lab.research_agent.model_closure import ModelClosureEngine
from cumcm_lab.research_agent.dispatcher import reachable_execute_allowed_without_handler
from cumcm_lab.research_agent.orchestrator import (
    ResearchContext,
    ResearchOrchestrator,
    should_enter_research_loop,
)
from cumcm_lab.research_agent.state_machine import ResearchStateMachine
from cumcm_lab.research_agent.types import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    ModelKind,
    ModelSpec,
    ResearchState,
    ResultRecord,
    StateSnapshot,
)
from cumcm_lab.research_agent.validation import ValidationPlanner


def _model() -> ModelSpec:
    return ModelSpec(
        model_id="M1",
        question_id="Q1",
        kind=ModelKind.ANALYTICAL_MODEL,
        model_version="1",
        created_by="test",
        objects=("x", "y"),
        equations=("y=x^2", "dy/dx=2x"),
        assumptions=("x is real",),
        definition_domain=("x>=0",),
        boundary_cases=("x=0",),
    )


def _claim() -> ClaimRecord:
    return ClaimRecord(
        claim_id="C1",
        question_id="Q1",
        text="y=x^2 is non-decreasing for x>=0.",
        claim_type=ClaimType.MONOTONIC_CLAIM,
        assumptions=("x is real",),
        proof_obligation="Show 2x>=0 for x>=0.",
        numerical_support=("ordered toy points",),
        counterexample="x>=0 with 2x<0",
        status=ClaimStatus.PROVED,
        source_result_ids=("R1",),
        created_by="test",
        model_version="1",
    )


class ResearchAgentV1Tests(unittest.TestCase):
    def test_model_closure_smoke(self) -> None:
        report = ModelClosureEngine().close(_model(), (_claim(),))
        self.assertTrue(report.complete, report.to_dict())
        self.assertTrue(report.structure_probes)
        self.assertTrue(all(item.status == "PROPOSED_NOT_ESTABLISHED" for item in report.structure_probes))
        self.assertEqual("NUMERICAL_TEST_IS_SUPPORT_NOT_PROOF", report.proof_obligations[0]["numerical_boundary"])

    def test_validation_planner_smoke(self) -> None:
        plans = ValidationPlanner().plan(_claim(), _model())
        self.assertEqual("derivative_or_order_sign", plans[0].validation_type)
        self.assertEqual("LOW", plans[0].cost_level.value)
        self.assertTrue(any("cannot prove" in plan.why_this_validation for plan in plans))

    def test_figure_spec_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            source = project / "results" / "panel.json"
            source.parent.mkdir(parents=True)
            source.write_text(json.dumps({"x": [0, 1], "y": [0, 1]}), encoding="utf-8")
            result = ResultRecord(
                result_id="R1", question_id="Q1", source="fixture",
                artifact_path="results/panel.json", sha256=sha256_file(source),
                status="validated", created_by="test", model_version="1",
            )
            engine = FigureEvidenceEngine()
            plan = engine.plan(claim=_claim(), result=result, purpose="Show the registered curve.", x_variable="x", y_variable="y")
            spec = engine.build_figure_spec(project=project, plan=plan, claim=_claim(), result=result)
            self.assertEqual([], validate_figure_spec(spec, project=project, verify_hashes=True))
            self.assertEqual("trend_uncertainty", spec["modality"])

    def test_state_machine_smoke_and_human_insight_protection(self) -> None:
        machine = ResearchStateMachine()
        snapshot = StateSnapshot(
            state=ResearchState.USER_INSIGHT_REQUIRED,
            available_artifacts=frozenset({"thinking_opportunity"}),
            completion_flags=frozenset({"user_insight_resolved"}),
            insight_origin="AGENT_ORIGINATED",
            stop_user_reasoning_path=True,
        )
        with self.assertRaisesRegex(ValueError, "Agent-originated"):
            machine.transition(snapshot, ResearchState.MODEL_FORMALIZATION, reason="invalid")
        fixed = machine.with_evidence(snapshot, insight_origin="TEST_FIXTURE")
        advanced = machine.transition(fixed, ResearchState.MODEL_FORMALIZATION, reason="smoke fixture")
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, advanced.state)

    def test_research_loop_predicate_is_deterministic(self) -> None:
        self.assertTrue(should_enter_research_loop({"user_mathematical_idea": True}))
        self.assertFalse(should_enter_research_loop({"routine_task": True}))
        self.assertEqual((), reachable_execute_allowed_without_handler())

    def test_router_smoke_selects_one_action_and_stops_for_user(self) -> None:
        snapshot = StateSnapshot(
            state=ResearchState.STRUCTURE_DISCOVERY,
            available_artifacts=frozenset({"mathematical_abstraction"}),
            completion_flags=frozenset(),
        )
        decision = ResearchOrchestrator().route(
            ResearchContext(snapshot=snapshot, user_insight_required=True)
        )
        self.assertTrue(decision.stop)
        self.assertIsNone(decision.skill)
        self.assertEqual(ResearchState.USER_INSIGHT_REQUIRED, decision.state)

    def test_tiny_end_to_end_dry_run(self) -> None:
        import shutil
        if shutil.which("pdfinfo") is None:
            self.skipTest("Optional PDF page inspection requires pdfinfo; no dependency installed by this test")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "toy"
            summary = run_toy_dry_run(output)
            self.assertEqual("PASS", summary["status"])
            self.assertEqual("COMPLETE", summary["final_state"])
            self.assertEqual("TEST_FIXTURE", summary["insight_origin"])
            self.assertTrue((output / summary["paper_docx"]).is_file())
            self.assertTrue((output / summary["paper_pdf"]).is_file())
            self.assertTrue((output / "FINAL_HANDOFF.json").is_file())


if __name__ == "__main__":
    unittest.main()
