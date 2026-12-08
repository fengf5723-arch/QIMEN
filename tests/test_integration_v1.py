from __future__ import annotations

import json
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")

from cumcm_lab.figures.runner import render_from_spec
from cumcm_lab.figures.spec import MODALITIES, MODALITY_TEMPLATE, sha256_file, write_figure_spec
from cumcm_lab.figures.templates import TEMPLATE_RENDERERS
from cumcm_lab.math_intuition import (
    InsightStatus,
    InsightTrigger,
    InsightWorkflowState,
    MathematicalObject,
    MathematicalRole,
    capture_raw_user_insight,
    derive_insight_consequences,
    design_minimal_verification,
    expose_thinking_opportunity,
    formalize_user_insight,
    record_counterexample_check,
    record_minimal_verification,
    record_user_judgment,
)
from cumcm_lab.paper_strategy import (
    CANONICAL_PAPER_AUTHORITY,
    PAPER_AUTHORITY_MATRIX,
    assert_realization_backend_config,
    evaluate_claim_candidate,
    validate_approved_artifact_hashes,
    validate_paper_strategy_approval,
)
from cumcm_lab.paper_strategy.figure_contract import visual_finding_candidates
from tests.test_claim_semantics_failure_driven import _claim, _contract, _ledger
from cumcm_lab.research_agent import (
    ClaimType,
    DispatchStatus,
    EvidenceOperator,
    ExperimentDomain,
    ExperimentKind,
    ExperimentProposal,
    RegisteredEvidenceCheck,
    RegisteredExperimentRequest,
    ResearchDispatcher,
    ResearchOrchestrator,
    ResearchState,
    ResearchStateMachine,
    build_claim_candidate,
    build_insight_handoff,
    build_modeling_proposal,
)
from cumcm_lab.research_agent.orchestrator import ResearchContext
from cumcm_lab.research_agent.types import RoutingDecision, StateSnapshot
from cumcm_lab.visual_evidence import (
    FigurePlanRequestItem,
    FigureSpecBinding,
    build_figure_plan,
    figure_plan_item_to_spec,
)
from scripts.check_structure import discover_skills
from scripts.init_project import create_workspace


ROOT = Path(__file__).resolve().parents[1]


def accepted_diminishing_return_insight():
    opportunity = expose_thinking_opportunity(
        structure_probe_id="STRUCTURE-COST-RETURN",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure="收益仍上升，但相邻成本水平的增量变小。",
        why_unusual="线性收益假设可能高估高成本区间。",
        standard_method="先用线性收益基线。",
        redundant_constrained_or_unexplained="高成本区边际变化未解释。",
        question_for_user="你认为高成本区的收益变化有什么结构？",
    )
    record = capture_raw_user_insight(
        opportunity,
        insight_id="INSIGHT-COST-RETURN-001",
        raw_user_insight="我觉得成本增加后收益提升会越来越慢。",
    )
    record = formalize_user_insight(
        record,
        mathematical_objects=(
            MathematicalObject("c", MathematicalRole.PARAMETER, "投入成本", domain="c>=0"),
            MathematicalObject("R(c)", MathematicalRole.OUTPUT_METRIC, "成本对应收益"),
        ),
        mathematical_translation="R'(c)>=0 且 R''(c)<=0 是待核验的边际收益递减候选。",
        structural_claim="在已扫描成本区间内，收益增加但边际增量递减。",
        delta_from_baseline="以凹响应候选替代无边界的线性收益假设。",
        assumptions=("扫描区间内其他条件固定",),
    )
    record = derive_insight_consequences(
        record,
        mathematical_consequences=(
            "高成本区继续投入的收益增量应小于低成本区。",
            "可能存在需要单独检查的饱和区间。",
        ),
        proof_obligations=("检查相邻成本点的一阶差分是否非负且非增",),
    )
    record = record_counterexample_check(
        record,
        counterexample="若相邻收益增量在高成本区再次持续增大，则该候选被否定。",
        falsifier="存在 i<j 使后段增量系统性大于前段增量。",
        counterexample_found=False,
    )
    record = design_minimal_verification(
        record,
        minimal_test="在 c=0..6 上计算 log(1+c)，检查一阶差分。",
    )
    values = [math.log1p(cost) for cost in range(7)]
    increments = [right - left for left, right in zip(values, values[1:])]
    supported = all(value > 0 for value in increments) and all(
        right < left for left, right in zip(increments, increments[1:])
    )
    record = record_minimal_verification(
        record,
        test_result=(
            "TEST_FIXTURE parameter sweep: all six increments are positive and strictly decreasing."
        ),
        supported=supported,
    )
    return record_user_judgment(
        record,
        user_judgment="接受为候选，但只限当前扫描区间，不能宣称普遍规律。",
        accept_as_candidate=True,
    )


def diminishing_return_handoff():
    record = accepted_diminishing_return_insight()
    return build_insight_handoff(
        record,
        constraints=("资源约束候选: 0 <= c <= B",),
        parameter_implications=("对成本 c 做分段/阈值扫描",),
        model_implications=("比较线性基线与凹响应候选",),
        experiment_implications=(
            ExperimentProposal(
                "EXP-PROP-CONSTRAINT",
                ExperimentKind.CONSTRAINT_CHECK,
                "检查资源守恒/预算边界是否被候选模型满足。",
                ("c", "B"),
                "所有扫描点满足 0<=c<=B。",
                "违反边界时拒绝该模型建议。",
            ),
            ExperimentProposal(
                "EXP-PROP-SWEEP",
                ExperimentKind.PARAMETER_REGIME_SWEEP,
                "寻找边际收益变化区间。",
                ("c", "R(c)"),
                "相邻增量非负且随 c 下降。",
                "回到线性基线或重新划分区间。",
            ),
            ExperimentProposal(
                "EXP-PROP-BOUNDARY",
                ExperimentKind.BOUNDARY_FALSIFICATION,
                "主动检查极端成本下是否失效。",
                ("c", "R(c)"),
                "边界点不出现增量反弹或定义域错误。",
                "记录反例并拒绝普遍化 Claim。",
            ),
        ),
        limitations=("仅为合成 log(1+c) 扫描；不能外推到真实赛题。",),
    )


def create_registered_prediction_project(root: Path) -> tuple[Path, Path]:
    project = root / "registered-prediction-project"
    create_workspace(project, project.name, "learning", "", None)
    dates = pd.date_range("2020-01-01", periods=48, freq="MS")
    values = 20 + 0.7 * np.arange(48) + np.sin(np.arange(48) / 3)
    data_path = project / "data/raw/series.csv"
    pd.DataFrame({"date": dates, "value": values}).to_csv(data_path, index=False)
    config = {
        "task": {
            "question_id": "Q1",
            "type": "time_series",
            "forecast_horizon": 3,
            "unit": "synthetic_units",
        },
        "data": {
            "file": "data/raw/series.csv",
            "time_column": "date",
            "target_column": "value",
            "feature_columns": [],
            "future_feature_file": None,
            "frequency": "MS",
            "seasonal_period": None,
        },
        "split": {
            "method": "rolling_origin",
            "initial_train_size": None,
            "test_size": 3,
            "folds": 3,
            "step": 1,
            "window_size": None,
        },
        "preprocessing": {
            "missing_strategy": "report",
            "outlier_strategy": "report",
            "scaling": "none",
            "transform": "none",
        },
        "models": {
            "enabled": [
                "last_value",
                "historical_mean",
                "drift",
                "moving_average",
                "linear_trend",
            ],
            "optional": [],
            "parameters": {"moving_average": {"window": 3}},
        },
        "selection": {
            "primary_metric": "rmse",
            "secondary_metrics": ["mae", "smape"],
            "complexity_penalty": False,
            "minimum_improvement": 0.01,
        },
        "output": {
            "save_predictions": True,
            "save_figures": True,
            "save_tables": True,
            "update_manifest": True,
            "render_paper": True,
            "update_state": True,
        },
    }
    config_path = project / "project-prediction.yaml"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return project, config_path


class InsightAndDispatchIntegrationTests(unittest.TestCase):
    def test_synthetic_integration_v1_insight_to_claim_candidate(self) -> None:
        handoff = diminishing_return_handoff()
        proposal = build_modeling_proposal(handoff)
        self.assertFalse(proposal.mutates_model)
        self.assertTrue(proposal.requires_modeling_acceptance)
        self.assertEqual(3, len(proposal.experiment_proposals))
        candidate = build_claim_candidate(
            handoff,
            claim_id="CLAIM-COST-RETURN-001",
            question_id="Q1",
            claim_type=ClaimType.MONOTONIC_CLAIM,
            source_result_ids=("RESULT-COST-SWEEP-001",),
            model_version="synthetic-integration-v1",
        )
        decision = evaluate_claim_candidate(
            candidate,
            registered_result_ids=frozenset({"RESULT-COST-SWEEP-001"}),
        )
        self.assertEqual("ELIGIBLE_FOR_LEDGER_REVIEW", decision["status"])
        self.assertFalse(candidate.canonical_ledger_written)

    def test_rejected_insight_cannot_enter_downstream(self) -> None:
        rejected = replace(
            accepted_diminishing_return_insight(),
            status=InsightStatus.REJECTED,
            workflow_state=InsightWorkflowState.INSIGHT_REJECTED,
        )
        with self.assertRaisesRegex(ValueError, "INSIGHT_NOT_DOWNSTREAM_ELIGIBLE"):
            build_insight_handoff(rejected)

    def test_orchestrator_decision_dispatches_registered_handler_and_updates_state(self) -> None:
        snapshot = StateSnapshot(
            state=ResearchState.USER_INSIGHT_REQUIRED,
            available_artifacts=frozenset({"thinking_opportunity"}),
            completion_flags=frozenset(),
            insight_origin="USER_ORIGINATED",
        )
        decision = ResearchOrchestrator().route(
            ResearchContext(snapshot=snapshot, user_insight_resolved=True)
        )
        dispatcher = ResearchDispatcher()
        waiting = dispatcher.dispatch(
            decision,
            snapshot,
            payload={"insight_handoff": diminishing_return_handoff()},
        )
        self.assertEqual(DispatchStatus.NEEDS_HUMAN, waiting.status)
        result = dispatcher.dispatch(
            decision,
            snapshot,
            payload={"insight_handoff": diminishing_return_handoff()},
            human_confirmed=True,
        )
        self.assertEqual(DispatchStatus.SUCCESS, result.status)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, result.next_state)
        self.assertIn("modeling_proposal", result.evidence)

    def test_unknown_action_is_unsupported(self) -> None:
        snapshot = StateSnapshot(
            state=ResearchState.MODEL_FORMALIZATION,
            available_artifacts=frozenset(),
            completion_flags=frozenset(),
        )
        decision = RoutingDecision(
            state=snapshot.state,
            skill="qimen-experiment",
            action="arbitrary_shell",
            reason="attack fixture",
            stop=False,
        )
        result = ResearchDispatcher().dispatch(decision, snapshot, human_confirmed=True)
        self.assertEqual(DispatchStatus.UNSUPPORTED, result.status)
        self.assertEqual(snapshot, result.snapshot)

    def test_registered_prediction_pipeline_closes_validation_route(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project, _ = create_registered_prediction_project(Path(directory))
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
            payload = {
                "experiment_proposal": proposal,
                "modeling_proposal": modeling,
                "experiment_request": request,
            }
            dispatcher = ResearchDispatcher()
            waiting = dispatcher.dispatch(decision, snapshot, payload=payload)
            self.assertEqual(DispatchStatus.NEEDS_HUMAN, waiting.status)
            result = dispatcher.dispatch(
                decision,
                snapshot,
                payload=payload,
                human_confirmed=True,
            )
            self.assertEqual(DispatchStatus.SUCCESS, result.status)
            self.assertEqual(ResearchState.FIGURE_PLANNING, result.next_state)
            self.assertIn("claims_validated", result.snapshot.completion_flags)
            registered = result.evidence["registered_experiment"]
            self.assertEqual("EXP-Q1-001", registered["experiment_id"])
            self.assertEqual("PASSED", registered["validation"]["status"])
            experiment = json.loads(
                (project / "experiments/runs/EXP-Q1-001/experiment.json").read_text(
                    encoding="utf-8"
                )
            )
            manifest = json.loads(
                (project / "outputs/results-manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual("succeeded", experiment["status"])
            self.assertEqual(
                "EXP-Q1-001", manifest["questions"]["Q1"]["source_experiment"]
            )
            self.assertTrue(
                (project / "experiments/runs/EXP-Q1-001/artifact-index.json").is_file()
            )

    def test_registered_experiment_rejects_config_path_escape(self) -> None:
        with self.assertRaisesRegex(ValueError, "safe project-relative POSIX path"):
            RegisteredExperimentRequest(
                proposal_id="EXP-PROP-ESCAPE",
                domain=ExperimentDomain.PREDICTION,
                project_path="ignored",
                config_path="../outside.yaml",
                question_id="Q1",
                claim_id="CLAIM-Q1",
                modeling_accepted_by="TEST_FIXTURE",
                evidence_checks=(
                    RegisteredEvidenceCheck(
                        "/questions/Q1/status",
                        EvidenceOperator.EQUALS,
                        "validated",
                    ),
                ),
            )


class VisualIntegrationTests(unittest.TestCase):
    def test_figure_plan_to_old_and_new_runner_and_paper_advisory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            old_data = project / "data" / "comparison.json"
            new_data = project / "data" / "distribution.json"
            old_data.parent.mkdir(parents=True)
            old_data.write_text(
                json.dumps({"labels": ["A", "B"], "values": [10.0, 8.0], "selected_index": 1}),
                encoding="utf-8",
            )
            new_data.write_text(
                json.dumps({"values": [0.12, 0.18, 0.21, 0.25, 0.27, 0.31, 0.34, 0.4]}),
                encoding="utf-8",
            )
            claim_ledger = _ledger(
                _claim("方案 B 在登记样本中低于方案 A。", _contract())
            )
            ledger_path = project / "paper" / "strategy" / "Q1-claim-ledger.json"
            ledger_path.parent.mkdir(parents=True)
            ledger_path.write_text(json.dumps(claim_ledger), encoding="utf-8")
            plan = build_figure_plan(
                problem_type="optimization",
                core_innovations=("边际收益递减的区间识别",),
                drafts=(
                    FigurePlanRequestItem(
                        section="结果",
                        purpose="比较两个已登记方案。",
                        figure_type="comparison",
                        claim="方案B比方案A低2个单位。",
                        mathematical_object="comparison",
                        required_data=("data/comparison.json",),
                        evidence_source=("data/comparison.json",),
                        importance="high",
                    ),
                    FigurePlanRequestItem(
                        section="验证",
                        purpose="显示边际增量的登记分布。",
                        figure_type="distribution",
                        claim="8个登记增量集中在0到1的范围内。",
                        mathematical_object="distribution",
                        required_data=("data/distribution.json",),
                        evidence_source=("data/distribution.json",),
                        importance="high",
                    ),
                ),
            )
            rendered_modalities = []
            for item, data_path in zip(plan.items, (old_data, new_data)):
                source = {
                    "source_id": f"source-{item.figure_id}",
                    "path": data_path.relative_to(project).as_posix(),
                    "sha256": sha256_file(data_path),
                    "evidence_type": "synthetic_registered_result",
                }
                binding = FigureSpecBinding(
                    question_id="Q1",
                    source_evidence=(source,),
                    claim_ids=("Q1-C001",),
                    claim_ledger=claim_ledger,
                    allowed_claims=(item.claim.statement,),
                    required_qualifiers=("仅限合成登记样本。",),
                    forbidden_claims=("不得外推为普遍规律。",),
                    x_axis="registered input",
                    y_axis="registered output",
                    uncertainty="未登记区间，不绘制误差带。",
                    annotations=("TEST_FIXTURE",),
                    caption_methods="数据来自哈希锁定的合成结果。",
                    caption_limitations="仅验证 Integration V1 接线。",
                )
                spec = figure_plan_item_to_spec(item, binding, project=project)
                spec_path = project / "specs" / f"{item.figure_id}.json"
                write_figure_spec(spec_path, spec)
                rendered = render_from_spec(
                    project=project,
                    spec_path=spec_path,
                    panel_data_path=data_path,
                    output_directory=project / "figures" / item.figure_id,
                )
                self.assertTrue(rendered["automated_qa_passed"])
                rendered_modalities.append(spec["modality"])
            self.assertEqual(["model_comparison", "distribution"], rendered_modalities)
            self.assertTrue(plan.items[0].exemplar_hints)
            candidates = visual_finding_candidates(
                plan,
                validated_figure_ids=frozenset({item.figure_id for item in plan.items}),
            )
            self.assertTrue(candidates)
            self.assertTrue(all(item["paper_strategy_status"] == "ADVISORY_CANDIDATE" for item in candidates))


class PaperAuthorityAndRegistryTests(unittest.TestCase):
    def test_paper_realization_cannot_override_canonical_authority(self) -> None:
        assert_realization_backend_config({"profile": "project_technical"})
        with self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
            assert_realization_backend_config({"submission_ready": True})
        with self.assertRaisesRegex(ValueError, "PAPER_AUTHORITY_VIOLATION"):
            assert_realization_backend_config({"claim_authority": "paper_realization"})
        self.assertEqual("paper_strategy", CANONICAL_PAPER_AUTHORITY)

    def test_backend_format_rule_is_not_a_global_delivery_rule(self) -> None:
        required = ResearchStateMachine.policy(ResearchState.DELIVERY_READY).required_inputs
        self.assertEqual(frozenset({"paper_artifacts", "final_handoff"}), required)
        self.assertIn("paper_realization_or_optional_math_paper_cn", PAPER_AUTHORITY_MATRIX["REALIZATION_BACKEND"])

    def test_delivery_requires_paper_strategy_frozen_approval(self) -> None:
        valid = {
            "canonical_paper_authority": "paper_strategy",
            "paper_strategy_audit_passed": True,
            "final_candidate_frozen": True,
            "results_manifest_frozen": True,
            "claim_ledger_frozen": True,
            "candidate_id": "SYNTHETIC-INTEGRATION-V1",
            "approved_by": "TEST_FIXTURE",
            "approved_artifacts": {
                "outputs/results-manifest.json": "0" * 64,
                "paper/claim-ledger.json": "1" * 64,
            },
        }
        summary = validate_paper_strategy_approval(valid)
        self.assertEqual("POST_FREEZE_STAGING_ONLY", summary["delivery_permission"])
        validate_approved_artifact_hashes(
            valid,
            actual_sha256={"outputs/results-manifest.json": "0" * 64},
        )
        with self.assertRaisesRegex(ValueError, "artifact hash mismatch"):
            validate_approved_artifact_hashes(
                valid,
                actual_sha256={"outputs/results-manifest.json": "2" * 64},
            )
        with self.assertRaisesRegex(ValueError, "PAPER_DELIVERY_NOT_APPROVED"):
            validate_paper_strategy_approval({**valid, "final_candidate_frozen": False})

    def test_skill_and_renderer_discovery_have_no_stale_counts(self) -> None:
        skills = discover_skills(ROOT)
        self.assertEqual(13, len(skills))
        self.assertEqual(set(MODALITY_TEMPLATE.values()), set(TEMPLATE_RENDERERS))
        self.assertEqual(set(MODALITY_TEMPLATE), set(MODALITIES))


if __name__ == "__main__":
    unittest.main()
