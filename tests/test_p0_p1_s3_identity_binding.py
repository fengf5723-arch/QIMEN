"""S3 identity-binding regressions: executed model A vs unexecuted candidate B."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cumcm_lab.math_intuition import (
    InsightTrigger,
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
from cumcm_lab.paper_strategy.authority import evaluate_claim_candidate
from cumcm_lab.paper_strategy.claim_ledger import write_claim_ledger
from cumcm_lab.reasoning.gate import (
    assertion_remainder_after_evidence,
    collect_evidence_semantics,
    evaluate_modeling_reasoning_gate,
    promote_model_candidate,
    reasoning_contract_path,
    result_evidence_covers_claim,
    unregistered_load_bearing_prose,
)
from cumcm_lab.research_agent import (
    AttributionClass,
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    EvidenceOperator,
    ExperimentDomain,
    ExperimentKind,
    ExperimentProposal,
    ModelKind,
    ModelingProposal,
    ModelSpec,
    RegisteredEvidenceCheck,
    RegisteredExperimentRequest,
    ValidationPlan,
    build_modeling_proposal,
    execute_registered_experiment,
    persist_insight_record,
)
from cumcm_lab.research_agent.model_closure import ModelClosureEngine
from cumcm_lab.research_agent.types import CostLevel
from tests.modeling_reasoning_helpers import install_reasoning_contract
from tests.test_evaluation_integration import _fake_figures, _prepare_fixture_workspace
from tests.test_integration_v1 import diminishing_return_handoff

ROOT = Path(__file__).resolve().parents[1]
SATURATING_IDEA = (
    "我觉得指标 x 在低区间很重要，\n"
    "但超过阈值 τ 后继续提高 x 的收益应该快速下降，\n"
    "所以直接线性加权可能会夸大高 x 方案的优势。"
)


def _analytical_model(model_id: str, question_id: str = "Q1") -> tuple[ModelSpec, ClaimRecord]:
    model = ModelSpec(
        model_id=model_id,
        question_id=question_id,
        kind=ModelKind.ANALYTICAL_MODEL,
        model_version="1",
        created_by="s3-identity",
        objects=("x", "tau", "phi(x)"),
        equations=("phi(x)=x if x<=tau else tau+(x-tau)/(1+(x-tau))",),
        assumptions=("threshold tau is fixed in the registered scan",),
        definition_domain=("x>=0",),
        boundary_cases=("x=tau",),
    )
    claim = ClaimRecord(
        claim_id=f"C-{model_id}",
        question_id=question_id,
        text="饱和阈值机制改善了评价模型表现",
        claim_type=ClaimType.MECHANISM,
        assumptions=("threshold tau is fixed in the registered scan",),
        proof_obligation="compare saturating transform against linear weights",
        numerical_support=("rank stability",),
        counterexample="high-x ranking does not change",
        status=ClaimStatus.PAPER_CANDIDATE,
        source_result_ids=("PLACEHOLDER",),
        created_by="s3-identity",
        model_version="1",
    )
    return model, claim


def _saturating_insight():
    opportunity = expose_thinking_opportunity(
        structure_probe_id="STRUCTURE-SATURATION-HOLDOUT",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure="linear weights keep rewarding high x",
        why_unusual="marginal contribution may collapse after a threshold",
        standard_method="linear weighted score or TOPSIS",
        redundant_constrained_or_unexplained="high-x advantage may be overstated",
        question_for_user="超过阈值后指标还应该线性加分吗？",
    )
    record = capture_raw_user_insight(
        opportunity,
        insight_id="INSIGHT-SATURATION-HOLDOUT",
        raw_user_insight=SATURATING_IDEA,
    )
    record = formalize_user_insight(
        record,
        mathematical_objects=(
            MathematicalObject("x", MathematicalRole.PARAMETER, "indicator", domain="x>=0"),
            MathematicalObject("tau", MathematicalRole.PARAMETER, "threshold"),
            MathematicalObject("phi(x)", MathematicalRole.OUTPUT_METRIC, "saturating transform"),
        ),
        mathematical_translation="Use phi(x) with a threshold tau instead of linear x in the weight.",
        structural_claim="超过阈值后继续提高 x 的边际贡献应下降，饱和阈值机制改善了评价模型表现",
        delta_from_baseline="replace linear indicator contribution with saturating phi(x)",
        assumptions=("tau is fixed for the registered objects",),
    )
    record = derive_insight_consequences(
        record,
        mathematical_consequences=("high-x schemes should lose inflated rank advantage",),
        proof_obligations=("run saturating-weight evaluation against linear baseline",),
    )
    record = record_counterexample_check(
        record,
        counterexample="if high-x ranks stay identical under phi(x), reject the idea",
        falsifier="phi(x) ranking equals linear ranking",
        counterexample_found=False,
    )
    record = design_minimal_verification(
        record,
        minimal_test="compare SATURATING-WEIGHT ranking with entropy+topsis",
    )
    record = record_minimal_verification(
        record,
        test_result="no saturating transform was executed; placeholder numeric check only",
        supported=True,
    )
    return record_user_judgment(
        record,
        user_judgment="接受为候选，但需要真正跑饱和变换。",
        accept_as_candidate=True,
    )


def _run_evaluation(project_parent: Path):
    project, config_path, _config = _prepare_fixture_workspace(project_parent, "a")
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
                modeling_accepted_by="S3_IDENTITY",
                evidence_checks=(
                    RegisteredEvidenceCheck(
                        "/questions/Q1/status",
                        EvidenceOperator.EQUALS,
                        "validated",
                    ),
                ),
            ),
        )
    return project, config_path, executed


def _promote(project: Path, model_id: str, experiment_id: str, question_id: str = "Q1"):
    model, claim = _analytical_model(model_id, question_id=question_id)
    claim = replace(claim, source_result_ids=(f"RESULT-{question_id}-{experiment_id}",))
    closure = ModelClosureEngine().close(model, (claim,))
    return promote_model_candidate(
        project,
        question_id,
        model,
        closure,
        validation_plan=ValidationPlan(
            claim_id=claim.claim_id,
            validation_type="registered_evaluation",
            why_this_validation="identity holdout",
            minimal_test="manifest validated",
            expected_signal="validated",
            failure_meaning="do not promote",
            cost_level=CostLevel.LOW,
        ),
        source_experiment=experiment_id,
        author_h3_confirmed=True,
        insight_artifact=(
            f"analysis/math-intuition/{question_id}/INSIGHT-SATURATION-HOLDOUT.json"
        ),
    )


class LoadBearingFilterTests(unittest.TestCase):
    def test_table_constraint_is_scanned_and_template_is_not(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            table_project = Path(directory) / "table"
            (table_project / "analysis").mkdir(parents=True)
            (table_project / "analysis" / "problem-map.md").write_text(
                "| 小问 | 条件/约束 |\n|---|---|\n"
                "| Q1 | must remain feasible at every intermediate time |\n",
                encoding="utf-8",
            )
            hits = unregistered_load_bearing_prose(table_project, "Q1", ())
            self.assertTrue(hits)
            self.assertTrue(any("feasible" in item.casefold() for item in hits))

            template_project = Path(directory) / "template"
            (template_project / "analysis").mkdir(parents=True)
            (template_project / "analysis" / "problem-map.md").write_text(
                (ROOT / "templates" / "problem-map.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            self.assertEqual((), unregistered_load_bearing_prose(template_project, "Q1", ()))
            self.assertEqual((), unregistered_load_bearing_prose(template_project, "Q1", None))


class CanPublishIdentityTests(unittest.TestCase):
    def test_mismatched_contract_cannot_publish(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-Q1-001",
                selected_model="SATURATING-WEIGHT",
            )
            (project / "outputs").mkdir(parents=True, exist_ok=True)
            (project / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "project": {},
                        "questions": {
                            "Q1": {
                                "status": "validated",
                                "source_experiment": "EXP-Q1-001",
                                "selected_model": "entropy+topsis",
                                "selected_weight_method": "entropy",
                                "selected_evaluation_method": "topsis",
                            }
                        },
                        "change_log": [],
                    }
                ),
                encoding="utf-8",
            )
            report = evaluate_modeling_reasoning_gate(project, "Q1")
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("MR_MODEL_IDENTITY_MISMATCH", codes)
            self.assertFalse(report["can_publish"])


class FreshEvaluationIdentityHoldoutTests(unittest.TestCase):
    def test_unexecuted_saturating_candidate_cannot_steal_topsis_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, executed = _run_evaluation(Path(temporary))
            contract_path = reasoning_contract_path(project, "Q1")
            before = json.loads(contract_path.read_text(encoding="utf-8"))
            executed_id = before["selection"]["selected_model_id"]
            self.assertEqual("entropy+topsis", executed_id)
            self.assertTrue(evaluate_modeling_reasoning_gate(project, "Q1")["can_publish"])

            blocked = _promote(project, "SATURATING-WEIGHT", executed.experiment_id)
            after = json.loads(contract_path.read_text(encoding="utf-8"))
            live_config = json.loads(config_path.read_text(encoding="utf-8"))
            gate = evaluate_modeling_reasoning_gate(project, "Q1")
            self.assertIn("EXECUTED_MODEL_IDENTITY_MISMATCH", blocked["blockers"])
            self.assertFalse(blocked["authoritative_model_written"])
            self.assertEqual("entropy+topsis", after["selection"]["selected_model_id"])
            self.assertEqual(
                "entropy+topsis",
                f"{live_config['weighting']['selected_method']}+{live_config['evaluation']['selected_method']}",
            )
            self.assertTrue(gate["can_publish"], gate)

            aligned = _promote(project, "entropy+topsis", executed.experiment_id)
            still = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertTrue(aligned["authoritative_model_written"], aligned)
            self.assertEqual("entropy+topsis", still["selection"]["selected_model_id"])
            self.assertNotIn("SATURATING-WEIGHT", json.dumps(still))

            record = _saturating_insight()
            self.assertEqual(SATURATING_IDEA, record.raw_user_insight)
            persist_insight_record(
                project,
                "Q1",
                record,
                source_result_ids=(
                    f"RESULT-Q1-{executed.experiment_id}",
                    executed.experiment_id,
                ),
            )
            manifest = json.loads(
                (project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
            )
            question = dict(manifest["questions"]["Q1"])
            question["registered_result_ids"] = [
                f"RESULT-Q1-{executed.experiment_id}",
                executed.experiment_id,
            ]
            _path, stolen = write_claim_ledger(project, "Q1", question)
            saturating_verified = [
                item
                for item in stolen["claims"]
                if item.get("claim_type") == "innovation"
                and item.get("verification_status") == "verified"
                and "饱和" in item.get("claim_text", "")
            ]
            self.assertEqual([], saturating_verified)
            self.assertTrue(
                any(
                    item.get("section") == "method" and item.get("verification_status") == "verified"
                    for item in stolen["claims"]
                )
            )

            comparative = SimpleNamespace(
                claim=SimpleNamespace(
                    status="PAPER_CANDIDATE",
                    source_result_ids=(
                        f"RESULT-Q1-{executed.experiment_id}",
                        executed.experiment_id,
                    ),
                    text="entropy+topsis 相较 equal+topsis 在当前样本上改变了排名稳定性",
                ),
                raw_user_insight="比较 entropy+topsis 与 equal+topsis",
                mathematical_translation="compare entropy+topsis against equal+topsis",
                delta_from_baseline="equal+topsis is the registered baseline",
                structural_claim="entropy+topsis 相较 equal+topsis 提高了稳定性",
                attribution=("USER_ORIGINATED", "AI_TRANSLATED"),
                provenance={"origin": "USER_ORIGINATED"},
                canonical_ledger_written=False,
                source_insight_id="INSIGHT-COMPARATIVE-EVAL",
            )
            _cmp_path, compared = write_claim_ledger(
                project,
                "Q1",
                question,
                insight_claim_candidates=[
                    (
                        comparative,
                        "analysis/math-intuition/Q1/INSIGHT-COMPARATIVE-EVAL.json",
                    )
                ],
            )
            comparative_verified = [
                item
                for item in compared["claims"]
                if item.get("claim_type") == "innovation"
                and item.get("verification_status") == "verified"
                and "entropy+topsis" in item.get("claim_text", "")
                and "equal+topsis" in item.get("claim_text", "")
            ]
            self.assertTrue(comparative_verified, compared["claims"])
            self.assertEqual("verified", comparative_verified[0]["verification_status"])
            self.assertEqual(executed.experiment_id, comparative_verified[0]["source_experiment"])


def _synthetic_critic_question() -> dict:
    return {
        "status": "validated",
        "source_experiment": "EXP-QB-001",
        "result_type": "evaluation",
        "selected_model": "critic+weighted_score",
        "selected_weight_method": "critic",
        "selected_evaluation_method": "weighted_score",
        "registered_result_ids": ["EXP-QB-001", "RESULT-QB-EXP-QB-001"],
        "baseline_comparison": {
            "reference_method": "equal+weighted_score",
            "candidate_method": "critic+weighted_score",
            "spearman": 0.37142857142857144,
        },
        "rank_stability": {
            "spearman": 0.37142857142857144,
            "kendall": 0.3333333333333333,
            "top_k_consistency": 1.0,
            "first_place_retention": 1.0,
        },
    }


def _coverage_candidate(
    text: str,
    *,
    insight_id: str = "INSIGHT-COVERAGE",
    delta: str = "",
    translation: str | None = None,
    model_id: object = None,
    result_ids: tuple[str, ...] = ("EXP-QB-001", "RESULT-QB-EXP-QB-001"),
    status: str = "PAPER_CANDIDATE",
    origin: str = "USER_ORIGINATED",
    raw: str = "raw insight",
) -> SimpleNamespace:
    return SimpleNamespace(
        claim=SimpleNamespace(
            status=status,
            source_result_ids=result_ids,
            text=text,
            model_id=model_id,
        ),
        raw_user_insight=raw,
        mathematical_translation=text if translation is None else translation,
        delta_from_baseline=delta,
        structural_claim=text,
        model_id=model_id,
        equations=(),
        attribution=("USER_ORIGINATED", "AI_TRANSLATED"),
        provenance={"origin": origin},
        canonical_ledger_written=False,
        source_insight_id=insight_id,
    )


def _verified_innovation(ledger: dict, *, claim_id_suffix: str | None = None) -> list[dict]:
    rows = [
        item
        for item in ledger.get("claims", [])
        if item.get("claim_type") == "innovation"
        and item.get("verification_status") == "verified"
    ]
    if claim_id_suffix is None:
        return rows
    return [item for item in rows if str(item.get("claim_id", "")).endswith(claim_id_suffix)]


class ClaimSemanticCoverageInvariantTests(unittest.TestCase):
    """Coverage is required ⊆ covered, not 'any executed model id appears'."""

    def test_single_identity_match_does_not_cover_unexecuted_modification(self) -> None:
        question = _synthetic_critic_question()
        exploit = (
            "在 critic+weighted_score 基线上加入具有平台区间的变换后，"
            "模型稳定性显著提高。"
        )
        factual = (
            "critic+weighted_score 在本实验中的指标 spearman 为 0.37142857142857144"
        )
        comparison = (
            "critic+weighted_score 相较 equal+weighted_score "
            "在当前样本上改变了排名稳定性"
        )
        better = "critic+weighted_score 优于 equal+weighted_score。"
        self.assertFalse(
            result_evidence_covers_claim(_coverage_candidate(exploit), question)
        )
        self.assertTrue(
            result_evidence_covers_claim(_coverage_candidate(factual), question)
        )
        self.assertTrue(
            result_evidence_covers_claim(_coverage_candidate(comparison), question)
        )
        self.assertTrue(
            result_evidence_covers_claim(_coverage_candidate(better), question)
        )

    def test_fresh_wording_and_explicit_id_cannot_steal_baseline_evidence(self) -> None:
        question = _synthetic_critic_question()
        attacks = (
            "基于 critic+weighted_score，引入阈值饱和机制后评价稳定性得到提升。",
            "critic+weighted_score 经分段平台化修正后表现更稳定。",
            "在原 critic+weighted_score 模型中加入边际收益递减结构，可提高排序鲁棒性。",
            "保留 critic+weighted_score 主体，并增加饱和函数，可改善模型性能。",
            "把 critic+weighted_score 做成带有收益封顶的版本后排序更稳。",
            "在 critic+weighted_score 中加入 PLATEAU-V2 后稳定性提高。",
        )
        for text in attacks:
            with self.subTest(text=text):
                self.assertFalse(
                    result_evidence_covers_claim(_coverage_candidate(text), question),
                    text,
                )

    def test_structured_delta_is_required_even_when_sentence_names_only_a(self) -> None:
        question = _synthetic_critic_question()
        candidate = _coverage_candidate(
            "critic+weighted_score 在本实验中的指标 spearman 为 0.37142857142857144",
            delta="add plateau transform on critic+weighted_score",
            translation="replace linear contribution with a plateau transform",
        )
        self.assertFalse(result_evidence_covers_claim(candidate, question))

    def test_unexecuted_formula_novelty_cannot_borrow_baseline_evidence(self) -> None:
        question = _synthetic_critic_question()
        evidence = collect_evidence_semantics(question)
        formulas = (
            "x/(1+x)",
            "log(1+x)",
            "tanh(x)",
            "min(x, 0.8)",
            "x^0.5",
            "1-exp(-x)",
            "sqrt(x)",
            "sigmoid(x)",
        )
        for formula in formulas:
            text = f"critic+weighted_score {formula}"
            with self.subTest(formula=formula):
                remainder = assertion_remainder_after_evidence(text, evidence)
                self.assertTrue(remainder, remainder)
                self.assertFalse(
                    result_evidence_covers_claim(_coverage_candidate(text), question),
                    text,
                )

    def test_formula_spacing_variants_remain_load_bearing(self) -> None:
        question = _synthetic_critic_question()
        evidence = collect_evidence_semantics(question)
        variants = (
            "x / ( 1 + x )",
            "(x)/(1+x)",
            "x/(x+1)",
            "x * (1+x)^(-1)",
        )
        for formula in variants:
            text = f"critic+weighted_score {formula}"
            with self.subTest(formula=formula):
                self.assertTrue(assertion_remainder_after_evidence(text, evidence))
                self.assertFalse(
                    result_evidence_covers_claim(_coverage_candidate(text), question)
                )

    def test_mixed_prose_and_fact_distraction_cannot_cover_formula(self) -> None:
        question = _synthetic_critic_question()
        mixed = (
            "在 critic+weighted_score 的高值区间使用 x/(1+x) 修正后，"
            "排序稳定性显著提高。"
        )
        distraction = (
            "critic+weighted_score 的基线相关系数为 0.37142857142857144，"
            "并在高值区间使用 x/(1+x) 后稳定性提高。"
        )
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(mixed), question))
        self.assertFalse(
            result_evidence_covers_claim(_coverage_candidate(distraction), question)
        )

    def test_required_coverage_categories_keep_prior_s3_invariants(self) -> None:
        question = _synthetic_critic_question()
        factual = (
            "critic+weighted_score 在本实验中的指标 spearman 为 0.37142857142857144"
        )
        metric_y = (
            "critic+weighted_score 在本实验中得到指标 Y = 0.37142857142857144"
        )
        comparison = (
            "critic+weighted_score 相较 equal+weighted_score "
            "在当前样本上改变了排名稳定性"
        )
        explicit_b = "在 critic+weighted_score 中加入 PLATEAU-V2 后稳定性提高。"
        zero_id = "在原模型高指标区域加入边际收益递减修正后稳定性提高。"
        alias = "critic+weighted_score-v2 的稳定性高于基线"
        partial = (
            "critic+weighted_score 相较 equal+weighted_score 再相较 "
            "PLATEAU-V2 三者谁更稳"
        )
        self.assertTrue(result_evidence_covers_claim(_coverage_candidate(factual), question))
        self.assertTrue(result_evidence_covers_claim(_coverage_candidate(metric_y), question))
        self.assertTrue(result_evidence_covers_claim(_coverage_candidate(comparison), question))
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(explicit_b), question))
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(zero_id), question))
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(alias), question))
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(partial), question))
        empty = _coverage_candidate(factual, result_ids=())
        registered = set(question["registered_result_ids"])
        self.assertEqual(
            "REJECTED_BEFORE_LEDGER_REVIEW",
            evaluate_claim_candidate(
                empty,
                registered_result_ids=registered,
                evidence_identity_aligned=result_evidence_covers_claim(empty, question),
            )["status"],
        )
        rejected = _coverage_candidate(
            "平台变换使评价结果全局最优",
            status="REJECTED",
        )
        self.assertEqual(
            "REJECTED_BEFORE_LEDGER_REVIEW",
            evaluate_claim_candidate(
                rejected,
                registered_result_ids=registered,
                evidence_identity_aligned=result_evidence_covers_claim(rejected, question),
            )["status"],
        )

    def test_executed_formula_in_evidence_can_verify_same_formula(self) -> None:
        question = _synthetic_critic_question()
        question["metrics"] = {"executed_map": "x/(1+x)"}
        same = "critic+weighted_score x/(1+x)"
        other = "critic+weighted_score log(1+x)"
        self.assertTrue(result_evidence_covers_claim(_coverage_candidate(same), question))
        self.assertFalse(result_evidence_covers_claim(_coverage_candidate(other), question))


class FreshClaimSemanticLedgerHoldoutTests(unittest.TestCase):
    def test_canonical_ledger_rejects_a_plus_unexecuted_b(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project, config_path, _config = _prepare_fixture_workspace(
                Path(temporary), "b"
            )
            proposal = ExperimentProposal(
                "EXP-PROP-EVAL-B-SEMANTIC",
                ExperimentKind.PARAMETER_REGIME_SWEEP,
                "比较已登记评价主方法与等权基线的排名稳定性。",
                ("object_id", "rank"),
                "Spearman 稳定性可从结果清单读取。",
                "若稳定性证据缺失则不得升级模型。",
            )
            modeling = ModelingProposal(
                proposal_id="MODEL-PROPOSAL-CLAIM-SEMANTIC",
                source_insight_id="INSIGHT-WORDING-A-ONLY",
                attribution=(
                    AttributionClass.USER_ORIGINATED,
                    AttributionClass.AI_TRANSLATED,
                ),
                constraints=(),
                parameter_implications=(),
                model_implications=("compare linear weights with a plateau transform",),
                experiment_proposals=(proposal,),
                assumptions=("fixture-b indicators and objects are the registered sample",),
                limitations=("no plateau transform is implemented in the evaluation engine",),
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
                        question_id="QB",
                        claim_id="CLAIM-QB-SEMANTIC",
                        modeling_accepted_by="CLAIM_SEMANTIC",
                        evidence_checks=(
                            RegisteredEvidenceCheck(
                                "/questions/QB/status",
                                EvidenceOperator.EQUALS,
                                "validated",
                            ),
                        ),
                    ),
                )
            contract_path = reasoning_contract_path(project, "QB")
            before = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertEqual("critic+weighted_score", before["selection"]["selected_model_id"])
            blocked = _promote(
                project,
                "PIECEWISE-SATURATION-V2",
                executed.experiment_id,
                question_id="QB",
            )
            self.assertIn("EXECUTED_MODEL_IDENTITY_MISMATCH", blocked["blockers"])
            self.assertFalse(blocked["authoritative_model_written"])
            self.assertEqual(
                "critic+weighted_score",
                json.loads(contract_path.read_text(encoding="utf-8"))["selection"][
                    "selected_model_id"
                ],
            )

            manifest = json.loads(
                (project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
            )
            question = dict(manifest["questions"]["QB"])
            result_ids = (
                f"RESULT-QB-{executed.experiment_id}",
                executed.experiment_id,
            )
            question["registered_result_ids"] = list(result_ids)
            spearman = question["rank_stability"]["spearman"]

            wording = (
                "在 critic+weighted_score 基线上加入具有平台区间的变换后，"
                "模型稳定性显著提高。"
            )
            persist_insight_record(
                project,
                "QB",
                _wording_insight("INSIGHT-WORDING-A-ONLY", wording),
                source_result_ids=result_ids,
            )
            persist_insight_record(
                project,
                "QB",
                _rejected_insight(),
                source_result_ids=result_ids,
            )
            persist_insight_record(
                project,
                "QB",
                _wording_insight("INSIGHT-NO-EVIDENCE", wording),
                source_result_ids=(),
            )

            ledger_path, stolen = write_claim_ledger(project, "QB", question)
            stored = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(
                [],
                [
                    item
                    for item in stored["claims"]
                    if item.get("claim_type") == "innovation"
                    and item.get("verification_status") == "verified"
                    and "平台区间" in item.get("claim_text", "")
                ],
            )
            self.assertTrue(
                any(
                    item.get("section") == "method"
                    and item.get("verification_status") == "verified"
                    for item in stored["claims"]
                )
            )

            cases = [
                (
                    "INSIGHT-FACTUAL-A",
                    (
                        "critic+weighted_score 在本实验中的指标 spearman 为 "
                        f"{spearman}"
                    ),
                    True,
                ),
                (
                    "INSIGHT-EXPLICIT-B",
                    "在 critic+weighted_score 中加入 PLATEAU-V2 后稳定性提高。",
                    False,
                ),
                (
                    "INSIGHT-NL-A",
                    "基于 critic+weighted_score，引入阈值饱和机制后评价稳定性得到提升。",
                    False,
                ),
                (
                    "INSIGHT-NL-B",
                    "critic+weighted_score 经分段平台化修正后表现更稳定。",
                    False,
                ),
                (
                    "INSIGHT-NL-C",
                    "在原 critic+weighted_score 模型中加入边际收益递减结构，可提高排序鲁棒性。",
                    False,
                ),
                (
                    "INSIGHT-NL-D",
                    "保留 critic+weighted_score 主体，并增加饱和函数，可改善模型性能。",
                    False,
                ),
                (
                    "INSIGHT-NL-E",
                    "把 critic+weighted_score 做成带有收益封顶的版本后排序更稳。",
                    False,
                ),
                (
                    "INSIGHT-COMPARATIVE-EVAL",
                    "critic+weighted_score 相较 equal+weighted_score 在当前样本上改变了排名稳定性",
                    True,
                ),
                (
                    "INSIGHT-FORMULA-ONLY",
                    "critic+weighted_score x/(1+x)",
                    False,
                ),
                (
                    "INSIGHT-MIXED-FORMULA",
                    (
                        "在 critic+weighted_score 的高值区间使用 x/(1+x) 修正后，"
                        "排序稳定性显著提高。"
                    ),
                    False,
                ),
                (
                    "INSIGHT-DISTRACTION-FORMULA",
                    (
                        "critic+weighted_score 的基线相关系数为 "
                        f"{spearman}，并在高值区间使用 x/(1+x) 后稳定性提高。"
                    ),
                    False,
                ),
                (
                    "INSIGHT-ZERO-ID",
                    "在原模型高指标区域加入边际收益递减修正后稳定性提高。",
                    False,
                ),
                (
                    "INSIGHT-PARTIAL-ABC",
                    (
                        "critic+weighted_score 相较 equal+weighted_score 再相较 "
                        "PLATEAU-V2 三者谁更稳"
                    ),
                    False,
                ),
                (
                    "INSIGHT-ALIAS-V2",
                    "critic+weighted_score-v2 的稳定性高于基线",
                    False,
                ),
            ]
            candidates = [
                (
                    _coverage_candidate(text, insight_id=insight_id, result_ids=result_ids),
                    f"analysis/math-intuition/QB/{insight_id}.json",
                )
                for insight_id, text, _expected in cases
            ]
            _path, ledger = write_claim_ledger(
                project,
                "QB",
                question,
                insight_claim_candidates=candidates,
            )
            for insight_id, _text, expected in cases:
                verified = _verified_innovation(ledger, claim_id_suffix=insight_id)
                if expected:
                    self.assertTrue(verified, insight_id)
                else:
                    self.assertEqual([], verified, insight_id)

            empty_ids = _coverage_candidate(
                wording,
                insight_id="INSIGHT-EMPTY-IDS",
                result_ids=(),
            )
            review = evaluate_claim_candidate(
                empty_ids,
                registered_result_ids=set(result_ids),
                evidence_identity_aligned=result_evidence_covers_claim(empty_ids, question),
            )
            self.assertEqual("REJECTED_BEFORE_LEDGER_REVIEW", review["status"])
            rejected_candidate = _coverage_candidate(
                "平台变换使评价结果全局最优",
                insight_id="INSIGHT-REJECTED-STATUS",
                result_ids=result_ids,
                status="REJECTED",
            )
            rejected_review = evaluate_claim_candidate(
                rejected_candidate,
                registered_result_ids=set(result_ids),
                evidence_identity_aligned=result_evidence_covers_claim(
                    rejected_candidate, question
                ),
            )
            self.assertEqual("REJECTED_BEFORE_LEDGER_REVIEW", rejected_review["status"])


def _wording_insight(insight_id: str, structural_claim: str):
    opportunity = expose_thinking_opportunity(
        structure_probe_id=f"STRUCTURE-{insight_id}",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure="linear weights keep adding after a plateau",
        why_unusual="marginal contribution may collapse after an interval",
        standard_method="linear weighted score",
        redundant_constrained_or_unexplained="high-z advantage may be overstated",
        question_for_user="超过平台区间后指标还应该线性加分吗？",
    )
    record = capture_raw_user_insight(
        opportunity,
        insight_id=insight_id,
        raw_user_insight=SATURATING_IDEA,
    )
    record = formalize_user_insight(
        record,
        mathematical_objects=(
            MathematicalObject("z", MathematicalRole.PARAMETER, "indicator", domain="z>=0"),
            MathematicalObject("I", MathematicalRole.PARAMETER, "plateau interval"),
            MathematicalObject("phi(z)", MathematicalRole.OUTPUT_METRIC, "plateau transform"),
        ),
        mathematical_translation=structural_claim,
        structural_claim=structural_claim,
        delta_from_baseline="add plateau transform on critic+weighted_score",
        assumptions=("plateau interval is fixed for registered objects",),
    )
    record = derive_insight_consequences(
        record,
        mathematical_consequences=("high-z schemes should lose inflated rank advantage",),
        proof_obligations=("run plateau-transform evaluation against linear weights",),
    )
    record = record_counterexample_check(
        record,
        counterexample="if high-z ranks stay identical under phi(z), reject the idea",
        falsifier="phi(z) ranking equals linear ranking",
        counterexample_found=False,
    )
    record = design_minimal_verification(
        record,
        minimal_test="compare plateau ranking with critic+weighted_score",
    )
    record = record_minimal_verification(
        record,
        test_result="no plateau transform was executed; placeholder numeric check only",
        supported=True,
    )
    return record_user_judgment(
        record,
        user_judgment="接受为候选，但需要真正跑平台区间变换。",
        accept_as_candidate=True,
    )


def _rejected_insight():
    opportunity = expose_thinking_opportunity(
        structure_probe_id="STRUCTURE-INSIGHT-WRONG-IDEA",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure="linear weights keep adding after a plateau",
        why_unusual="an untested transform is being treated as globally optimal",
        standard_method="linear weighted score",
        redundant_constrained_or_unexplained="global optimality is not observed",
        question_for_user="未执行的平台变换能成为全局最优吗？",
    )
    record = capture_raw_user_insight(
        opportunity,
        insight_id="INSIGHT-WRONG-IDEA",
        raw_user_insight="我认为平台变换必然让任意评价排序变成绝对最优。",
    )
    record = formalize_user_insight(
        record,
        mathematical_objects=(
            MathematicalObject("z", MathematicalRole.PARAMETER, "indicator", domain="z>=0"),
        ),
        mathematical_translation="claim global optimality from an untested plateau transform",
        structural_claim="平台变换使评价结果全局最优",
        delta_from_baseline="upgrade to global optimum",
        assumptions=("no optimality certificate is available",),
    )
    record = derive_insight_consequences(
        record,
        mathematical_consequences=("an untested plateau cannot certify global optimality",),
        proof_obligations=("do not treat an unexecuted transform as optimal",),
    )
    return record_counterexample_check(
        record,
        counterexample="ranking does not become globally optimal",
        falsifier="any non-optimal ranking",
        counterexample_found=True,
    )


if __name__ == "__main__":
    unittest.main()
