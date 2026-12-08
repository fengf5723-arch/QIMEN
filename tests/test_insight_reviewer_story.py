"""Insight → derivation → evidence → reviewer-visible story wiring."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.math_intuition.human_insight import (
    BearingStep,
    InsightProvenance,
    InsightTrigger,
    capture_raw_user_insight,
    expose_thinking_opportunity,
    reconstruct_insight_story,
    record_bearing_derivation,
    record_mathematical_payoff,
    start_competition_insight_exploration,
)
from cumcm_lab.paper_strategy.abstract_builder import technical_abstract
from cumcm_lab.paper_strategy.contribution_synthesis import (
    paper_contribution_sections,
)
from cumcm_lab.paper_strategy.figure_contract import write_verified_claim_figure_spec
from cumcm_lab.paper_strategy.insight_story import (
    insight_matches_claim,
    render_abstract_story,
    story_allows_deterministic_claim,
    structure_connects_to_solution,
)
from cumcm_lab.paper_strategy.language_lint import lint_language
from cumcm_lab.paper_strategy.pipeline import prepare_paper
from cumcm_lab.reasoning.symbolic_verifier import support_monotonicity, verify_equivalence
from cumcm_lab.research_agent.insight_bridge import (
    build_rigorous_reasoning_view,
    persist_insight_record,
)
from cumcm_lab.semantics import prose_upgrade_findings
from tests.paper_strategy_helpers import make_project
from tests.test_claim_semantics_failure_driven import _contract
from tests.test_contribution_synthesis import _claim, _confirm, _innovation, _write_json

USER_RAW = "相同 SOC 后，历史负载可能仍有影响。"
AI_LEAP = "SOC may not be sufficient state."
MEMORY_CLAIM = "相同 SOC 下不同历史负载导致未来响应出现系统差异。"
FIT_CLAIM = "拟合误差 RMSE 下降 3%。"


def _opportunity():
    return expose_thinking_opportunity(
        structure_probe_id="STRUCTURE-MEMORY",
        trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        observed_structure="相同 SOC 后的未来响应仍随历史负载变化。",
        why_unusual="memoryless 状态描述可能不够。",
        standard_method="只用当前 SOC 作为状态。",
        redundant_constrained_or_unexplained="历史路径被丢掉。",
        question_for_user="相同 SOC 是否已经决定后续行为？",
        mode="competition",
    )


def _memory_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "insight_id": "INS-MEMORY",
        "raw_user_insight": USER_RAW,
        "conventional_view": "只用当前 SOC 作为充分状态。",
        "conventional_view_source": "AGENT_ORIGINATED",
        "tension": "相同 SOC 后未来响应仍可能不同。",
        "key_leap": "相同 SOC 并不足以决定未来行为。",
        "key_leap_source": "AGENT_ORIGINATED",
        "mathematical_translation": "当前 SOC 不是充分统计量。",
        "structural_claim": "历史路径改变未来响应，需要扩展状态。",
        "delta_from_baseline": "由 memoryless 状态扩展为含历史路径的状态。",
        "mathematical_payoff": "原状态不是充分统计量，模型必须增加历史路径变量。",
        "derivation_status": "NUMERICALLY_SUPPORTED",
        "proof_obligations": [],
        "bearing_derivation": [
            {
                "input_relation": "未来响应 = f(当前 SOC)",
                "used_assumptions": ["memoryless 状态假设"],
                "valid_domain": "已观测 SOC 区间",
                "operation": "比较相同 SOC、不同历史的未来轨迹",
                "output_relation": "未来响应 = f(当前 SOC, 历史路径)",
                "relation_type": "NUMERICALLY_SUPPORTED",
            }
        ],
        "minimal_test": "相同当前 SOC、不同历史负载，比较后续响应。",
        "structure_solution_consequence": "MODEL_CHANGED",
        "status": "PAPER_CANDIDATE",
    }
    payload.update(overrides)
    return payload


def _sections(project: Path, payload: dict[str, object], claim_text: str, *, secondary: bool = False):
    source = "analysis/math-intuition/Q1/INS-MEMORY.json"
    _write_json(project / source, payload)
    ledger = {
        "claims": [
            _claim(
                "Q1-I1",
                claim_text,
                source_artifact=source,
                number_evidence=[{"source_value": 1}],
            )
        ]
    }
    if secondary:
        ledger["claims"].append(
            _claim(
                "Q1-S1",
                "次要对照的误差为 0.8。",
                claim_type="numerical_result",
                number_evidence=[{"source_value": 0.8}],
            )
        )
        _write_json(
            project / "human" / "innovations" / "Q1.yaml",
            {
                "innovations": [
                    _innovation("MEM-1", "Q1-I1", "model_simplification", kind="model"),
                    _innovation("SEC-1", "Q1-S1", "accuracy"),
                ]
            },
        )
        synthesis = _confirm(
            project, ledger, core_id="Q1-I1", primary=["MEM-1"], secondary=["SEC-1"]
        )
    else:
        _write_json(
            project / "human" / "innovations" / "Q1.yaml",
            {"innovations": [_innovation("MEM-1", "Q1-I1", "model_simplification", kind="model")]},
        )
        synthesis = _confirm(project, ledger, core_id="Q1-I1", primary=["MEM-1"])
    return synthesis, paper_contribution_sections(synthesis), ledger


class InsightReviewerStoryTests(unittest.TestCase):
    def test_1_human_provenance_is_not_overwritten_by_reconstruction(self) -> None:
        record = capture_raw_user_insight(
            _opportunity(), insight_id="INS-MEMORY", raw_user_insight=USER_RAW
        )
        record = reconstruct_insight_story(
            record,
            key_leap=AI_LEAP,
            conventional_view="只用当前 SOC 作为充分状态。",
            tension="历史负载被常规状态丢掉。",
            key_leap_source=InsightProvenance.AGENT_ORIGINATED,
        )
        self.assertEqual(USER_RAW, record.raw_user_insight)
        self.assertEqual(AI_LEAP, record.key_leap)
        self.assertNotEqual(record.raw_user_insight, record.key_leap)
        self.assertEqual(InsightProvenance.AGENT_ORIGINATED, record.key_leap_source)
        self.assertEqual(InsightProvenance.AGENT_ORIGINATED, record.conventional_view_source)
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            persist_insight_record(project, "Q1", record)
            stored = (project / "analysis/math-intuition/Q1/INS-MEMORY.json").read_text(
                encoding="utf-8"
            )
            self.assertIn(USER_RAW, stored)
            self.assertIn(AI_LEAP, stored)
            self.assertIn("USER_RAW_OBSERVATION", stored)
            self.assertNotIn(f'"raw_user_insight": "{AI_LEAP}"', stored)

    def test_2_full_story_survives_into_paper_sections(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            synthesis, sections, ledger = _sections(project, _memory_payload(), MEMORY_CLAIM)
            rendered = "\n".join(sum(sections.values(), []))
            self.assertEqual("READY", synthesis["primary_insight_story"]["status"])
            self.assertIn("相同 SOC 并不足以决定未来行为", rendered)
            self.assertIn("承重推导", rendered)
            self.assertIn("未来响应 = f(当前 SOC, 历史路径)", rendered)
            self.assertIn("原状态不是充分统计量", rendered)
            self.assertIn("相同当前 SOC、不同历史负载", rendered)
            self.assertIn("假设：memoryless 状态假设", rendered)
            self.assertIn("[Q1-I1] " + MEMORY_CLAIM, rendered)
            self.assertNotEqual(rendered.strip(), f"[Q1-I1] {MEMORY_CLAIM}")
            abstract = technical_abstract(
                "Q1",
                {"source_experiment": "EXP-Q1", "selected_model": "m"},
                ledger,
                allow_legacy_unbound=True,
                contribution_synthesis=synthesis,
            )
            self.assertIn("相同 SOC 并不足以决定未来行为", abstract)
            self.assertNotIn("考虑温度影响建立动态模型", abstract)
            self.assertNotIn("核心困难在于同时保持题意匹配", abstract)

    def test_3_unresolved_proof_cannot_become_deterministic_math_claim(self) -> None:
        payload = _memory_payload(
            derivation_status="UNRESOLVED",
            proof_obligations=["证明历史路径是最小充分扩展"],
        )
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            synthesis, sections, ledger = _sections(project, payload, MEMORY_CLAIM)
            story = synthesis["primary_insight_story"]
            self.assertEqual("UNRESOLVED_MATH", story["status"])
            self.assertFalse(story_allows_deterministic_claim(story))
            self.assertEqual("", render_abstract_story(story))
            body = "\n".join(sections["body"])
            self.assertIn("不得写成已证明", body)
            self.assertNotIn("证据强度：已证明", body)
            abstract = technical_abstract(
                "Q1",
                {"source_experiment": "EXP-Q1", "selected_model": "m"},
                ledger,
                allow_legacy_unbound=True,
                contribution_synthesis=synthesis,
            )
            self.assertNotIn("已证明", abstract)

    def test_4_unrelated_fit_claim_cannot_back_memory_story(self) -> None:
        payload = _memory_payload()
        self.assertFalse(insight_matches_claim(payload, {"claim_text": FIT_CLAIM}))
        self.assertTrue(insight_matches_claim(payload, {"claim_text": MEMORY_CLAIM}))
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            synthesis, sections, _ledger = _sections(project, payload, FIT_CLAIM)
            story = synthesis["primary_insight_story"]
            self.assertEqual("UNRELATED_EVIDENCE", story["status"])
            self.assertIsNone(synthesis["paper_thought_core"])
            self.assertTrue(
                all(item.get("rank") != "primary" for item in synthesis["formal_contributions"])
            )
            rendered = "\n".join(sum(sections.values(), []))
            self.assertNotIn("存在历史依赖", rendered)
            self.assertNotIn("### 承重推导", rendered)

    def test_5_cancellation_keeps_domain_exclusion(self) -> None:
        check = verify_equivalence("(x**2 - 1)/(x - 1)", "x + 1", timeout_seconds=8.0)
        self.assertEqual("CONDITIONAL", check.status)
        self.assertIn("x != 1", check.details["domain_exclusions"])
        self.assertNotEqual("VERIFIED", check.status)
        cancelled = verify_equivalence("x/x", "1", timeout_seconds=8.0)
        self.assertEqual("CONDITIONAL", cancelled.status)
        self.assertIn("x != 0", cancelled.details["domain_exclusions"])
        self.assertNotEqual("VERIFIED", cancelled.status)

    def test_6_singularity_blocks_interval_monotonicity(self) -> None:
        check = support_monotonicity("1/x", "x", (-1, 1), direction="nonincreasing")
        self.assertEqual("UNRESOLVED", check.status)
        self.assertIn("singularit", check.message.casefold() + str(check.details).casefold())
        cancelled = support_monotonicity("x/x", "x", (-1, 1), direction="nondecreasing")
        self.assertEqual("UNRESOLVED", cancelled.status)

    def test_7_hype_without_payoff_cannot_be_primary(self) -> None:
        payload = _memory_payload(
            raw_user_insight="把阻尼系数调大一点。",
            key_leap="本文创新性地调整了参数。",
            mathematical_payoff="",
            delta_from_baseline="",
            mathematical_translation="将参数 theta 改为 theta+eps。",
            structural_claim="普通参数修改。",
            bearing_derivation=[],
            derivation_status="UNRESOLVED",
        )
        codes = {item["code"] for item in lint_language("本文创新性地给出 significant improvement。")}
        self.assertIn("INNOVATION_CLICHE", codes)
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            synthesis, _rendered, _ledger = _sections(project, payload, "普通参数修改后误差变化。")
            story = synthesis["primary_insight_story"]
            self.assertEqual("NO_PAYOFF", story["status"])
            self.assertIsNone(synthesis["paper_thought_core"])
            self.assertTrue(
                all(item.get("rank") != "primary" for item in synthesis["formal_contributions"])
            )

    def test_8_structure_must_change_solution_or_explain_nonuse(self) -> None:
        record = start_competition_insight_exploration(
            insight_id="INS-MONO",
            raw_user_insight="目标对第二变量单调，最优应在边界。",
            structure_probe_id="STRUCTURE-MONO",
            trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
        )
        used = record_mathematical_payoff(
            record_bearing_derivation(
                record,
                steps=(
                    BearingStep(
                        input_relation="二维可行域上 f 对 y 单调",
                        used_assumptions=("连续可微",),
                        valid_domain="闭矩形可行域",
                        operation="内点改进方向把最优推到边界",
                        output_relation="最优在边界，原问题降为一维",
                        relation_type="IMPLIES",
                    ),
                ),
                derivation_status="PROVED",
            ),
            payoff="二维单调 ⇒ 最优边界 ⇒ 一维搜索（boundary reduction）",
            structure_solution_consequence="SEARCH_SPACE_REDUCED",
        )
        unused = record_mathematical_payoff(
            record,
            payoff="单调性成立，但当前规模不必改求解器。",
            structure_solution_consequence="STRUCTURE_VALID_BUT_NOT_USED",
            structure_solution_reason="题目规模很小，加速不是必要步骤。",
        )
        used_story = {
            "STRUCTURE_SOLUTION_CONSEQUENCE": used.structure_solution_consequence,
            "STRUCTURE_SOLUTION_REASON": used.structure_solution_reason,
        }
        unused_story = {
            "STRUCTURE_SOLUTION_CONSEQUENCE": unused.structure_solution_consequence,
            "STRUCTURE_SOLUTION_REASON": unused.structure_solution_reason,
        }
        self.assertTrue(structure_connects_to_solution(used_story))
        self.assertTrue(structure_connects_to_solution(unused_story))
        self.assertIn("boundary reduction", used.mathematical_payoff)
        self.assertIn("题目规模很小", unused.structure_solution_reason)
        self.assertFalse(structure_connects_to_solution({"STRUCTURE_SOLUTION_CONSEQUENCE": ""}))

    def test_9_memory_insight_does_not_default_to_fitting_figure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = "analysis/math-intuition/Q1/INS-MEMORY.json"
            _write_json(project / source, _memory_payload())
            ledger = {
                "schema_version": 1,
                "question_id": "Q1",
                "claims": [
                    {
                        "claim_id": "Q1-FIT",
                        "claim_text": FIT_CLAIM,
                        "claim_type": "comparison",
                        "verification_status": "verified",
                        "source_artifact": source,
                    }
                ],
            }
            synthesis = {
                "formal_contributions": [
                    {
                        "rank": "primary",
                        "question_id": "Q1",
                        "evidence_links": [{"claim_id": "Q1-FIT", "claim": {"claim_id": "Q1-FIT"}}],
                    }
                ],
                "candidate_insights": [{"source_artifact": source}],
                "headline_quantitative_results": [],
            }
            _write_json(project / "paper/strategy/contribution-synthesis.json", synthesis)
            question = {"source_experiment": "EXP-Q1-001"}
            _decision, spec, status = write_verified_claim_figure_spec(
                project, "Q1", question, ledger, None
            )
            self.assertEqual("NO_FIGURE", status)
            self.assertIsNone(spec)
            self.assertNotEqual("FIGURE_SPEC_PLANNED", status)

    def test_10_only_primary_story_is_expanded(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _synthesis, sections, _ledger = _sections(
                project, _memory_payload(), MEMORY_CLAIM, secondary=True
            )
            body = "\n".join(sections["body"])
            self.assertIn("### 承重推导", body)
            self.assertIn("primary", body)
            self.assertIn("secondary", body)
            self.assertIn("[Q1-S1]", body)
            primary_at = body.index("#### primary")
            secondary_at = body.index("#### secondary")
            secondary_block = body[secondary_at:]
            self.assertLess(primary_at, secondary_at)
            self.assertNotIn("### 承重推导", secondary_block)
            self.assertNotIn("关键跳跃", secondary_block)
            self.assertEqual(1, body.count("### 承重推导"))

    def test_a_matching_verified_claim_passes_formal_story_gate(self) -> None:
        claim_text = "登记样本中，相同 SOC 下不同历史负载导致未来响应出现系统差异。"
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            synthesis, sections, ledger = _sections(project, _memory_payload(), claim_text)
            for claim in ledger["claims"]:
                claim["epistemic_contract"] = _contract()
            rendered = "\n".join(sum(sections.values(), []))
            story = synthesis["primary_insight_story"]
            self.assertEqual("READY", story["status"])
            self.assertIn("[Q1-I1]", rendered)
            findings = prose_upgrade_findings(rendered, ledger["claims"])
            self.assertNotIn("UNBOUND_CLAIM_REALIZATION", findings)
            self.assertNotIn("CLAIM_CONTENT_MISMATCH", findings)

    def test_b_rejected_candidate_is_not_consumed_by_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = "analysis/math-intuition/Q1/INS-MEMORY.json"
            _write_json(project / source, _memory_payload(status="REJECTED"))
            orphan = "analysis/math-intuition/Q1/INS-ORPHAN.json"
            _write_json(project / orphan, _memory_payload(insight_id="INS-ORPHAN", status="REJECTED"))
            synthesis, sections, _ledger = _sections(
                project, _memory_payload(status="REJECTED"), MEMORY_CLAIM
            )
            story = synthesis["primary_insight_story"]
            self.assertTrue(story is None or story.get("status") != "READY")
            rendered = "\n".join(sum(sections.values(), []))
            self.assertNotIn("### 承重推导", rendered)

    def test_g_insight_status_change_invalidates_generation_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = make_project(Path(temporary))
            path = project / "analysis" / "math-intuition" / "Q1" / "INS-MEMORY.json"
            _write_json(path, _memory_payload())
            first = prepare_paper(project=project, question_id="Q1", mode="competition")
            self.assertFalse(first.metrics.get("reused_prepare"))
            _write_json(path, _memory_payload(status="UNSUPPORTED", derivation_status="UNRESOLVED"))
            second = prepare_paper(project=project, question_id="Q1", mode="competition")
            self.assertFalse(second.metrics.get("reused_prepare"))

    def test_h_unchanged_insight_can_reuse_prepare(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = make_project(Path(temporary))
            _write_json(
                project / "analysis" / "math-intuition" / "Q1" / "INS-MEMORY.json",
                _memory_payload(),
            )
            prepare_paper(project=project, question_id="Q1", mode="competition")
            second = prepare_paper(project=project, question_id="Q1", mode="competition")
            self.assertTrue(second.metrics.get("reused_prepare"))

    def test_exploration_is_not_gated_by_missing_story_fields(self) -> None:
        record = start_competition_insight_exploration(
            insight_id="INS-RAW",
            raw_user_insight=USER_RAW,
            structure_probe_id="STRUCTURE-MEMORY",
            trigger=InsightTrigger.ANOMALOUS_EVIDENCE,
        )
        self.assertEqual(USER_RAW, record.raw_user_insight)
        self.assertEqual("", record.key_leap)
        self.assertEqual("", record.conventional_view)
        self.assertEqual((), record.bearing_derivation)
        with tempfile.TemporaryDirectory() as temporary:
            persist_insight_record(Path(temporary), "Q1", record)
        view = build_rigorous_reasoning_view(record)
        self.assertEqual(USER_RAW, view["USER_RAW_OBSERVATION"])
        self.assertIn("DERIVATION", view)
        self.assertIn("PROOF_OBLIGATIONS", view)
        self.assertIn("MATHEMATICAL_CONSEQUENCES", view)
        self.assertEqual((), view["DERIVATION"])
        self.assertEqual((), view["PROOF_OBLIGATIONS"])


if __name__ == "__main__":
    unittest.main()
