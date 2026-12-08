"""P0/P1 production joins: idea → overlay → registered evidence → Claim Ledger."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cumcm_lab.paper_strategy.authority import (
    CANONICAL_PAPER_AUTHORITY,
    assert_realization_backend_config,
    evaluate_claim_candidate,
)
from cumcm_lab.paper_strategy.claim_ledger import (
    build_claim_ledger,
    validate_claim_ledger,
    write_claim_ledger,
)
from cumcm_lab.paper_strategy.figure_contract import write_figure_contract
from cumcm_lab.reasoning.gate import (
    evaluate_modeling_reasoning_gate,
    promote_model_candidate,
)
from cumcm_lab.research_agent import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    DispatchStatus,
    EvidenceOperator,
    ExecutionMode,
    ExperimentDomain,
    ExperimentKind,
    ExperimentProposal,
    ModelKind,
    ModelSpec,
    RegisteredEvidenceCheck,
    RegisteredExperimentRequest,
    RegisteredResultBinding,
    ResearchContext,
    ResearchDispatcher,
    ResearchOrchestrator,
    ResearchState,
    ValidationPlan,
    build_claim_candidate,
    build_insight_handoff,
    build_modeling_proposal,
    build_rigorous_reasoning_view,
    default_action_registry,
    execute_registered_experiment,
    observed_evidence_from_registered_result,
    persist_insight_record,
    reachable_execute_allowed_without_handler,
    should_enter_research_loop,
)
from cumcm_lab.research_agent.model_closure import ModelClosureEngine
from cumcm_lab.research_agent.rival import (
    CandidateExperiment,
    DiscriminationProposal,
    ObservedEvidence,
    RivalDecisionKind,
    RivalHypothesis,
    RivalRole,
    decide_from_evidence,
    select_discriminating_experiment,
)
from cumcm_lab.research_agent.types import CostLevel, RoutingDecision, StateSnapshot
from tests.test_integration_v1 import (
    accepted_diminishing_return_insight,
    create_registered_prediction_project,
    diminishing_return_handoff,
)

ROOT = Path(__file__).resolve().parents[1]
RAW_IDEA = "我觉得成本增加后收益提升会越来越慢。"


def _closed_model() -> tuple[ModelSpec, ClaimRecord]:
    model = ModelSpec(
        model_id="CONCAVE-RETURN",
        question_id="Q1",
        kind=ModelKind.ANALYTICAL_MODEL,
        model_version="1",
        created_by="test",
        objects=("c", "R(c)"),
        equations=("R'(c)>=0", "R''(c)<=0"),
        assumptions=("扫描区间内其他条件固定",),
        definition_domain=("c>=0",),
        boundary_cases=("c=0",),
    )
    claim = ClaimRecord(
        claim_id="C-CONCAVE",
        question_id="Q1",
        text="在已扫描成本区间内，收益增加但边际增量递减。",
        claim_type=ClaimType.MONOTONIC_CLAIM,
        assumptions=("扫描区间内其他条件固定",),
        proof_obligation="检查相邻成本点的一阶差分是否非负且非增",
        numerical_support=("ordered increments",),
        counterexample="高成本区增量反弹",
        status=ClaimStatus.PAPER_CANDIDATE,
        source_result_ids=("RESULT-Q1-EXP-Q1-001",),
        created_by="test",
        model_version="1",
    )
    return model, claim


class P0RoutingAndDispatcherTests(unittest.TestCase):
    def test_research_idea_enters_overlay_and_routine_task_does_not(self) -> None:
        idea = should_enter_research_loop(
            {
                "user_mathematical_idea": True,
                "user_insight_required": True,
            }
        )
        routine = should_enter_research_loop(
            {
                "routine_task": True,
                "user_mathematical_idea": False,
                "model_status": "UNKNOWN",
            }
        )
        snapshot = StateSnapshot(
            state=ResearchState.STRUCTURE_DISCOVERY,
            available_artifacts=frozenset({"mathematical_abstraction"}),
            completion_flags=frozenset(),
        )
        context = ResearchContext(snapshot=snapshot, user_insight_required=True)
        self.assertTrue(idea)
        self.assertFalse(routine)
        self.assertTrue(ResearchOrchestrator().should_enter_research_loop(context))
        decision = ResearchOrchestrator().route(context)
        self.assertEqual("wait_for_user_insight", decision.action)
        self.assertTrue(decision.stop)

    def test_reachable_execute_allowed_actions_have_handlers(self) -> None:
        self.assertEqual((), reachable_execute_allowed_without_handler())
        registry = default_action_registry()
        paper = registry.get("qimen-argument", "prepare_traceable_paper")
        self.assertIsNotNone(paper)
        self.assertEqual(ExecutionMode.ADVISE_ONLY, paper.mode)
        snapshot = StateSnapshot(
            state=ResearchState.PAPER_DRAFT,
            available_artifacts=frozenset(
                {"model_summary", "claim_ledger", "result_registry", "validation_summary"}
            ),
            completion_flags=frozenset(),
        )
        result = ResearchDispatcher(registry).dispatch(
            RoutingDecision(
                state=snapshot.state,
                skill="qimen-argument",
                action="prepare_traceable_paper",
                reason="skill-owned paper route",
                stop=False,
            ),
            snapshot,
        )
        self.assertEqual(DispatchStatus.NO_OP, result.status)
        self.assertEqual(ExecutionMode.ADVISE_ONLY, result.execution_mode)
        unknown = ResearchDispatcher(registry).dispatch(
            RoutingDecision(
                state=ResearchState.MODEL_FORMALIZATION,
                skill="qimen-experiment",
                action="arbitrary_shell",
                reason="attack fixture",
                stop=False,
            ),
            StateSnapshot(
                state=ResearchState.MODEL_FORMALIZATION,
                available_artifacts=frozenset(),
                completion_flags=frozenset(),
            ),
        )
        self.assertEqual(DispatchStatus.UNSUPPORTED, unknown.status)


class P1InsightProvenanceAndPromotionTests(unittest.TestCase):
    def test_raw_idea_and_ai_formalization_stay_distinct(self) -> None:
        record = accepted_diminishing_return_insight()
        self.assertEqual(RAW_IDEA, record.raw_user_insight)
        self.assertEqual("USER_ORIGINATED", record.provenance.origin.value)
        self.assertEqual(
            "AGENT_FORMALIZED_USER_INSIGHT",
            record.provenance.formalization.value,
        )
        view = build_rigorous_reasoning_view(record)
        self.assertEqual(RAW_IDEA, view["RAW_IDEA"])
        self.assertTrue(view["DEFINITIONS"])
        self.assertTrue(view["ASSUMPTIONS"])
        self.assertTrue(view["MATHEMATICAL_CONSEQUENCES"])
        self.assertNotEqual(view["DERIVATION"], view["MATHEMATICAL_CONSEQUENCES"])
        self.assertTrue(view["PROOF_OBLIGATIONS"])
        self.assertTrue(view["FALSIFIER"])
        self.assertTrue(view["VALIDATION_PLAN"])
        self.assertNotEqual("PROVED", view["PROOF_STATUS"])
        self.assertIn(view["PROOF_STATUS"], {"NUMERICALLY_SUPPORTED", "PLAUSIBLE", "EMPIRICALLY_OBSERVED"})

    def test_persist_refuses_to_rewrite_raw_insight(self) -> None:
        record = accepted_diminishing_return_insight()
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            persist_insight_record(project, "Q1", record)
            mutated = replace(record, raw_user_insight="这不是用户原话")
            with self.assertRaisesRegex(ValueError, "RAW_USER_INSIGHT_IMMUTABLE"):
                persist_insight_record(project, "Q1", mutated)

    def test_supported_insight_can_promote_into_modeling_reasoning(self) -> None:
        model, claim = _closed_model()
        closure = ModelClosureEngine().close(model, (claim,))
        self.assertTrue(closure.complete)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            plan = ValidationPlan(
                claim_id=claim.claim_id,
                validation_type="derivative_or_order_sign",
                why_this_validation="check first differences",
                minimal_test="scan c=0..6",
                expected_signal="nonincreasing positive increments",
                failure_meaning="keep the linear baseline",
                cost_level=CostLevel.LOW,
            )
            audit = promote_model_candidate(
                project,
                "Q1",
                model,
                closure,
                validation_plan=plan,
                source_experiment="EXP-Q1-001",
                author_h3_confirmed=True,
                insight_artifact="analysis/math-intuition/Q1/INSIGHT-COST-RETURN-001.json",
            )
            self.assertIn("CANDIDATE_NOT_EXECUTED", audit["blockers"])
            self.assertFalse(audit["authoritative_model_written"], audit)
            self.assertFalse(audit["domain_config_mutated"])
            report = evaluate_modeling_reasoning_gate(project, "Q1")
            self.assertFalse(report["can_publish"], report)
            blocked = promote_model_candidate(
                project,
                "Q1",
                model,
                closure,
                validation_plan=plan,
                source_experiment="EXP-Q1-001",
                author_h3_confirmed=False,
            )
            self.assertIn("AUTHOR_H3_REQUIRED", blocked["blockers"])
            self.assertFalse(blocked["authoritative_model_written"])


class RivalDecisionPathTests(unittest.TestCase):
    def test_keep_simple_upgrade_revision_and_unresolved(self) -> None:
        simple = RivalHypothesis(
            "M0",
            "memoryless",
            RivalRole.SIMPLE,
            predictions=(("E1", 1.0),),
        )
        complex = RivalHypothesis(
            "M1",
            "path dependent",
            RivalRole.COMPLEX,
            predictions=(("E1", 2.0),),
        )
        candidates = (
            CandidateExperiment(
                "E1",
                "swap HL vs LH",
                expected_under=(("M0", 1.0), ("M1", 2.0)),
            ),
        )
        proposal = select_discriminating_experiment((simple, complex), candidates)
        keep = decide_from_evidence(
            (simple, complex),
            proposal,
            ObservedEvidence("E1", 1.0),
        )
        upgrade = decide_from_evidence(
            (simple, complex),
            proposal,
            ObservedEvidence("E1", 2.0),
        )
        revision = decide_from_evidence(
            (simple, complex),
            proposal,
            ObservedEvidence("E1", 9.0),
        )
        unresolved_proposal = DiscriminationProposal(
            experiment_id="E1",
            simple_rival_id="M0",
            complex_rival_id="M1",
            expected_under_simple=1.0,
            expected_under_complex=1.02,
            separation=0.02,
            cost=1.0,
            discrimination_value=0.0,
            reason="too close",
            unresolved=True,
        )
        unresolved = decide_from_evidence((simple, complex), unresolved_proposal, None)
        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, keep.kind)
        self.assertEqual(RivalDecisionKind.MODEL_UPGRADE_REQUIRED, upgrade.kind)
        self.assertEqual(RivalDecisionKind.MODEL_CLASS_REVISION_REQUIRED, revision.kind)
        self.assertEqual(RivalDecisionKind.RIVALS_UNRESOLVED, unresolved.kind)


class PrimaryAcceptanceAndHoldoutTests(unittest.TestCase):
    def test_user_idea_survives_to_claim_ledger_and_figure_contract(self) -> None:
        record = accepted_diminishing_return_insight()
        self.assertEqual(RAW_IDEA, record.raw_user_insight)
        with tempfile.TemporaryDirectory() as directory:
            project, _ = create_registered_prediction_project(Path(directory))
            persist_insight_record(project, "Q1", record)
            proposal = ExperimentProposal(
                "EXP-PROP-REGISTERED-PREDICTION",
                ExperimentKind.PARAMETER_REGIME_SWEEP,
                "在按时间排序的滚动窗口上比较已登记预测候选。",
                ("time", "value"),
                "Results Manifest 登记 validated 状态及本次 source_experiment。",
                "若流水线或证据检查失败，则不得推进 claims_validated。",
            )
            modeling = replace(
                build_modeling_proposal(diminishing_return_handoff()),
                experiment_proposals=(proposal,),
            )
            request = RegisteredExperimentRequest(
                proposal_id=proposal.proposal_id,
                domain=ExperimentDomain.PREDICTION,
                project_path=str(project),
                config_path="project-prediction.yaml",
                question_id="Q1",
                claim_id="CLAIM-Q1-REGISTERED-PREDICTION-VALIDATION",
                modeling_accepted_by="TEST_FIXTURE_MODELING_REVIEW",
                evidence_checks=(
                    RegisteredEvidenceCheck(
                        "/questions/Q1/status",
                        EvidenceOperator.EQUALS,
                        "validated",
                    ),
                    RegisteredEvidenceCheck(
                        "/questions/Q1/source_experiment",
                        EvidenceOperator.MATCHES_EXPERIMENT_ID,
                    ),
                ),
            )
            snapshot = StateSnapshot(
                state=ResearchState.VALIDATION_REQUIRED,
                available_artifacts=frozenset({"claim_records", "validation_plan"}),
                completion_flags=frozenset(),
            )
            decision = ResearchOrchestrator().route(
                ResearchContext(
                    snapshot=snapshot,
                    validation_plan_ready=True,
                    experiment_needed=True,
                )
            )
            self.assertEqual("execute_minimal_validation", decision.action)
            dispatched = ResearchDispatcher().dispatch(
                decision,
                snapshot,
                payload={
                    "experiment_proposal": proposal,
                    "modeling_proposal": modeling,
                    "experiment_request": request,
                },
                human_confirmed=True,
            )
            self.assertEqual(DispatchStatus.SUCCESS, dispatched.status)
            experiment_id = dispatched.evidence["registered_experiment"]["experiment_id"]
            result_id = f"RESULT-Q1-{experiment_id}"
            persist_insight_record(
                project,
                "Q1",
                record,
                source_result_ids=(result_id, experiment_id),
            )
            contract_path = project / "analysis" / "modeling-reasoning" / "Q1-contract.json"
            executed_model = json.loads(contract_path.read_text(encoding="utf-8"))[
                "selection"
            ]["selected_model_id"]
            model, claim = _closed_model()
            claim = replace(claim, source_result_ids=(result_id,))
            closure = ModelClosureEngine().close(model, (claim,))
            promotion = promote_model_candidate(
                project,
                "Q1",
                model,
                closure,
                validation_plan=ValidationPlan(
                    claim_id=claim.claim_id,
                    validation_type="registered_backtest",
                    why_this_validation="use the registered prediction run",
                    minimal_test="manifest validated",
                    expected_signal="validated status",
                    failure_meaning="do not promote",
                    cost_level=CostLevel.LOW,
                ),
                source_experiment=experiment_id,
                author_h3_confirmed=True,
                insight_artifact="analysis/math-intuition/Q1/INSIGHT-COST-RETURN-001.json",
            )
            self.assertIn("EXECUTED_MODEL_IDENTITY_MISMATCH", promotion["blockers"])
            self.assertFalse(promotion["authoritative_model_written"], promotion)
            self.assertEqual(
                executed_model,
                json.loads(contract_path.read_text(encoding="utf-8"))["selection"][
                    "selected_model_id"
                ],
            )
            manifest = json.loads(
                (project / "outputs/results-manifest.json").read_text(encoding="utf-8")
            )
            question = manifest["questions"]["Q1"]
            ledger_question = dict(question)
            ledger_question["registered_result_ids"] = [result_id, experiment_id]
            handoff = diminishing_return_handoff()
            candidate = build_claim_candidate(
                handoff,
                claim_id="CLAIM-COST-RETURN-001",
                question_id="Q1",
                claim_type=ClaimType.MONOTONIC_CLAIM,
                source_result_ids=(result_id,),
                model_version="p0-p1",
            )
            path, ledger = write_claim_ledger(
                project,
                "Q1",
                ledger_question,
                insight_claim_candidates=[
                    (candidate, "analysis/math-intuition/Q1/INSIGHT-COST-RETURN-001.json")
                ],
            )
            self.assertEqual([], validate_claim_ledger(ledger))
            insight_claims = [
                item
                for item in ledger["claims"]
                if item.get("claim_type") == "innovation"
            ]
            self.assertFalse(
                any(item.get("verification_status") == "verified" for item in insight_claims)
            )
            self.assertEqual(RAW_IDEA, json.loads(
                (project / "analysis/math-intuition/Q1/INSIGHT-COST-RETURN-001.json").read_text(
                    encoding="utf-8"
                )
            )["raw_user_insight"])
            self.assertTrue(
                any(item.get("section") == "method" for item in ledger["claims"])
            )
            figure_path = write_figure_contract(project, "Q1", question, ledger)
            self.assertIsNotNone(figure_path)
            rejected = evaluate_claim_candidate(
                SimpleNamespace(
                    claim=SimpleNamespace(
                        status="REJECTED",
                        source_result_ids=(result_id,),
                        text="should not enter",
                    ),
                    raw_user_insight=RAW_IDEA,
                    attribution=("USER_ORIGINATED",),
                    provenance={"origin": "USER_ORIGINATED"},
                    canonical_ledger_written=False,
                    source_insight_id="REJECTED-IDEA",
                ),
                registered_result_ids={result_id},
            )
            self.assertEqual("REJECTED_BEFORE_LEDGER_REVIEW", rejected["status"])
            self.assertTrue(path.is_file())

    def test_holdout_unregistered_constraint_and_backend_cannot_seize_claims(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir(parents=True)
            (project / "analysis" / "problem-map.md").write_text(
                "The trajectory must remain feasible at every intermediate time.\n",
                encoding="utf-8",
            )
            model, claim = _closed_model()
            closure = ModelClosureEngine().close(model, (claim,))
            audit = promote_model_candidate(
                project,
                "Q1",
                model,
                closure,
                validation_plan=ValidationPlan(
                    claim_id=claim.claim_id,
                    validation_type="constraint_check",
                    why_this_validation="holdout",
                    minimal_test="none",
                    expected_signal="none",
                    failure_meaning="block",
                    cost_level=CostLevel.LOW,
                ),
                source_experiment="EXP-Q1-001",
                author_h3_confirmed=True,
            )
            self.assertFalse(audit["authoritative_model_written"])
            from tests.modeling_reasoning_helpers import install_reasoning_contract

            install_reasoning_contract(project, "Q1", "EXP-Q1-001")
            report = evaluate_modeling_reasoning_gate(project, "Q1")
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("MR_LOAD_BEARING_PROSE_UNREGISTERED", codes)
            self.assertFalse(report["can_publish"])
            self.assertFalse(audit["authoritative_model_written"] and report["can_publish"])
            ledger = build_claim_ledger(
                "Q1",
                {
                    "source_experiment": "EXP-Q1-001",
                    "selected_model": "illegal",
                    "status": "validated",
                },
                insight_claim_candidates=[
                    (
                        SimpleNamespace(
                            claim=SimpleNamespace(
                                status="REJECTED",
                                source_result_ids=("RESULT-Q1-EXP-Q1-001",),
                                text="false validated publication",
                            ),
                            raw_user_insight="order does not matter",
                            attribution=("USER_ORIGINATED",),
                            provenance={"origin": "USER_ORIGINATED"},
                            canonical_ledger_written=False,
                            source_insight_id="BAD",
                        ),
                        "analysis/math-intuition/Q1/BAD.json",
                    )
                ],
            )
            self.assertFalse(
                any(item.get("claim_type") == "innovation" for item in ledger["claims"])
            )
        assert_realization_backend_config({"profile": "project_technical"})
        with self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
            assert_realization_backend_config({"can_create_claims": True})
        with self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
            assert_realization_backend_config({"claim_authority": "paper_realization"})
        self.assertEqual("paper_strategy", CANONICAL_PAPER_AUTHORITY)

    def test_evaluation_registered_result_becomes_observed_evidence(self) -> None:
        from tests.test_evaluation_integration import (
            _fake_figures,
            _prepare_fixture_workspace,
        )

        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, config = _prepare_fixture_workspace(Path(temporary), "a")
            proposal = ExperimentProposal(
                "EXP-PROP-EVAL-STABILITY",
                ExperimentKind.PARAMETER_REGIME_SWEEP,
                "比较复杂赋权是否改变登记排名稳定性。",
                ("object_id", "rank"),
                "Spearman 稳定性可从结果清单读取。",
                "若稳定性证据缺失则不得升级模型。",
            )
            modeling = replace(
                build_modeling_proposal(diminishing_return_handoff()),
                experiment_proposals=(proposal,),
            )
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_figures,
            ):
                executed = execute_registered_experiment(
                    proposal=proposal,
                    modeling_proposal=modeling,
                    request=RegisteredExperimentRequest(
                        proposal_id=proposal.proposal_id,
                        domain=ExperimentDomain.EVALUATION,
                        project_path=str(project),
                        config_path=config_path.relative_to(project).as_posix(),
                        question_id="Q1",
                        claim_id="CLAIM-Q1-EVAL",
                        modeling_accepted_by="TEST_FIXTURE_MODELING_REVIEW",
                        evidence_checks=(
                            RegisteredEvidenceCheck(
                                "/questions/Q1/status",
                                EvidenceOperator.EQUALS,
                                "validated",
                            ),
                            RegisteredEvidenceCheck(
                                "/questions/Q1/rank_stability/spearman",
                                EvidenceOperator.GREATER_EQUAL,
                                -1,
                            ),
                        ),
                    ),
                )
            detail = json.loads(
                (
                    project / "experiments" / "runs" / executed.experiment_id / "experiment.json"
                ).read_text(encoding="utf-8")
            )
            config_hash = str(
                detail.get("configuration_hash")
                or detail.get("workflow_context", {}).get("config_hash")
            ).lower()
            manifest = json.loads(
                (project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
            )
            spearman = manifest["questions"]["Q1"]["rank_stability"]["spearman"]
            method = manifest["questions"]["Q1"]["selected_evaluation_method"]
            binding = RegisteredResultBinding(
                candidate=CandidateExperiment(
                    experiment_id=proposal.proposal_id,
                    description="evaluation rank stability",
                    expected_under=(("M0", float(spearman)), ("M1", float(spearman) - 1.0)),
                    observed_quantity=f"{method}:ranking_stability",
                    metric="spearman",
                    unit="rank_correlation",
                    condition_id=f"config-sha256:{config_hash}",
                ),
                experiment_proposal=proposal,
                modeling_proposal=modeling,
                request=RegisteredExperimentRequest(
                    proposal_id=proposal.proposal_id,
                    domain=ExperimentDomain.EVALUATION,
                    project_path=str(project),
                    config_path=config_path.relative_to(project).as_posix(),
                    question_id="Q1",
                    claim_id="CLAIM-Q1-EVAL",
                    modeling_accepted_by="TEST_FIXTURE_MODELING_REVIEW",
                    evidence_checks=(
                        RegisteredEvidenceCheck(
                            "/questions/Q1/status",
                            EvidenceOperator.EQUALS,
                            "validated",
                        ),
                    ),
                ),
                config_sha256=config_hash,
            )
            observed = observed_evidence_from_registered_result(
                binding=binding,
                proposal=DiscriminationProposal(
                    experiment_id=proposal.proposal_id,
                    simple_rival_id="M0",
                    complex_rival_id="M1",
                    expected_under_simple=float(spearman),
                    expected_under_complex=float(spearman) - 1.0,
                    separation=1.0,
                    cost=1.0,
                    discrimination_value=1.0,
                    reason="evaluation stability",
                    observed_quantity=binding.candidate.observed_quantity,
                    metric="spearman",
                    unit="rank_correlation",
                    condition_id=binding.candidate.condition_id,
                ),
                executed=executed,
            )
            self.assertEqual(float(spearman), observed.observed)
            self.assertEqual("NONE", observed.transformation)
            self.assertEqual(executed.experiment_id, observed.source_experiment)


class PaperFacingPolicyTests(unittest.TestCase):
    def test_skills_keep_internal_labels_out_of_the_paper(self) -> None:
        paper = (
            ROOT / ".agents" / "skills" / "qimen-argument" / "references" / "refine-mode.md"
        ).read_text(encoding="utf-8")
        router = (ROOT / ".agents" / "skills" / "qimen-router" / "references" / "refine-mode.md").read_text(
            encoding="utf-8"
        )
        math_skill = (
            ROOT / ".agents" / "skills" / "qimen-insight" / "references" / "refine-mode.md"
        ).read_text(encoding="utf-8")
        self.assertIn("不要写入 Dispatcher", paper)
        self.assertIn("用户提出的原始数学直觉", paper)
        self.assertIn("WHEN_RESEARCH_LOOP_ACTIVATES", router)
        self.assertIn("WHEN_ROUTINE_PIPELINE_IS_ENOUGH", router)
        self.assertIn("RAW IDEA", math_skill)
        self.assertIn("persist_insight_record", math_skill)


if __name__ == "__main__":
    unittest.main()
