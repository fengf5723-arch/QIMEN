"""Phase 2 research-agency behavior: rival loop, memory reference, assumption binding.

These tests prove TRIGGER → PRODUCER → CONSUMER → EVIDENCE → ROUTE CHANGE.
They do not write Claim Ledger entries and do not treat LLM prose as proof.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from cumcm_lab.math_intuition.abstraction import MathematicalObject, MathematicalRole
from cumcm_lab.math_intuition.human_insight import (
    InsightTrigger,
    capture_raw_user_insight,
    expose_thinking_opportunity,
    formalize_user_insight,
)
from cumcm_lab.reasoning.gate import evaluate_default_hard_constraint_pipeline
from cumcm_lab.research_agent.agency import advance_rival_research
from cumcm_lab.research_agent.model_closure import ModelClosureEngine
from cumcm_lab.research_agent.orchestrator import ResearchContext, ResearchOrchestrator
from cumcm_lab.research_agent.rival import (
    AGENT_TRANSLATION,
    USER_RAW_INTUITION,
    CandidateExperiment,
    DiscriminationSettings,
    ObservedEvidence,
    RivalDecisionKind,
    RivalHypothesis,
    RivalRole,
    model_may_be_declared_validated,
    rivals_from_user_insight,
    select_discriminating_experiment,
)
from cumcm_lab.research_agent.types import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    CostLevel,
    ModelKind,
    ModelSpec,
    ResearchState,
    StateSnapshot,
)
from cumcm_lab.semantics.requirements import load_bearing_assumptions_missing_from_mathematics


def _snapshot(state: ResearchState = ResearchState.VALIDATION_REQUIRED) -> StateSnapshot:
    return StateSnapshot(
        state=state,
        available_artifacts=frozenset({"claim_records", "validation_plan"}),
        completion_flags=frozenset(),
    )


def _context(
    *,
    simple: RivalHypothesis,
    complex: RivalHypothesis,
    candidates: tuple[CandidateExperiment, ...],
    settings: DiscriminationSettings | None = None,
    validation_plan_ready: bool = False,
    experiment_needed: bool = False,
    assumption_binding_blockers: tuple[str, ...] = (),
) -> ResearchContext:
    return ResearchContext(
        snapshot=_snapshot(),
        rival_hypotheses=(simple, complex),
        candidate_experiments=candidates,
        discrimination_settings=settings,
        validation_plan_ready=validation_plan_ready,
        experiment_needed=experiment_needed,
        assumption_binding_blockers=assumption_binding_blockers,
    )


def _linear_saturation_rivals() -> tuple[RivalHypothesis, RivalHypothesis, tuple[CandidateExperiment, ...]]:
    """Generic transfer case: local linearity vs saturating response.

    Current evidence lives in a near-linear region, so both models still fit.
    """

    def linear(x: float) -> float:
        return float(x)

    def saturating(x: float, k: float = 2.0) -> float:
        return float(x) / (1.0 + float(x) / k)

    simple = RivalHypothesis(
        rival_id="M0_LINEAR",
        statement="Response is locally linear in the current operating region.",
        role=RivalRole.SIMPLE,
        predictions=(("E_LOW", linear(0.2)), ("E_HIGH", linear(8.0))),
        origin=AGENT_TRANSLATION,
    )
    complex = RivalHypothesis(
        rival_id="M1_SATURATION",
        statement="Response saturates at high input.",
        role=RivalRole.COMPLEX,
        predictions=(("E_LOW", saturating(0.2)), ("E_HIGH", saturating(8.0))),
        origin=AGENT_TRANSLATION,
    )
    candidates = (
        CandidateExperiment(
            experiment_id="E_LOW",
            description="Probe another near-linear input.",
            expected_under=(
                ("M0_LINEAR", linear(0.2)),
                ("M1_SATURATION", saturating(0.2)),
            ),
            cost=1.0,
            cost_level=CostLevel.LOW,
        ),
        CandidateExperiment(
            experiment_id="E_HIGH",
            description="Probe a high-input point where the rivals diverge.",
            expected_under=(
                ("M0_LINEAR", linear(8.0)),
                ("M1_SATURATION", saturating(8.0)),
            ),
            cost=1.0,
            cost_level=CostLevel.LOW,
        ),
    )
    return simple, complex, candidates


def _opt_model(*, constraints: tuple[str, ...]) -> ModelSpec:
    return ModelSpec(
        model_id="OPT-1",
        question_id="Q1",
        kind=ModelKind.OPTIMIZATION_MODEL,
        model_version="1",
        created_by="test",
        objects=("supply", "demand", "state"),
        equations=("balance(t)",),
        assumptions=("demand is given",),
        decision_variables=("allocation",),
        domain_constraints=constraints,
        feasible_region=("declared feasible set",),
        boundary_cases=("empty demand",),
    )


def _claim() -> ClaimRecord:
    return ClaimRecord(
        claim_id="C1",
        question_id="Q1",
        text="A feasible allocation exists.",
        claim_type=ClaimType.OPTIMIZATION_MODEL,
        assumptions=("demand is given",),
        proof_obligation="Recompute hard constraints from primitive states.",
        numerical_support=("solver status",),
        counterexample="negative intermediate state",
        status=ClaimStatus.FORMALIZED,
        source_result_ids=("R1",),
        created_by="test",
        model_version="1",
    )


class GenericRivalLoopTests(unittest.TestCase):
    def test_high_input_discriminator_is_preferred_over_near_linear_probe(self) -> None:
        simple, complex, candidates = _linear_saturation_rivals()
        proposal = select_discriminating_experiment((simple, complex), candidates)
        self.assertFalse(proposal.unresolved)
        self.assertEqual("E_HIGH", proposal.experiment_id)
        self.assertGreater(proposal.separation, 1.0)

    def test_saturation_evidence_upgrades_and_changes_route(self) -> None:
        simple, complex, candidates = _linear_saturation_rivals()
        context = _context(simple=simple, complex=complex, candidates=candidates)
        waiting = advance_rival_research(context)
        self.assertTrue(waiting.waiting_for_evidence)
        self.assertEqual("execute_rival_discrimination", waiting.routing.action)
        self.assertEqual("E_HIGH", waiting.context.discrimination_proposal.experiment_id)

        observed = ObservedEvidence("E_HIGH", 1.6, source="numeric_check")
        closed = advance_rival_research(waiting.context, observed=observed)
        self.assertEqual(RivalDecisionKind.MODEL_UPGRADE_REQUIRED, closed.context.rival_decision.kind)
        self.assertEqual("formalize_model", closed.routing.action)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, closed.routing.rollback_state)
        self.assertNotEqual(waiting.routing.action, closed.routing.action)

    def test_linear_evidence_keeps_simple_model_and_changes_route(self) -> None:
        simple, complex, candidates = _linear_saturation_rivals()
        waiting = advance_rival_research(
            _context(simple=simple, complex=complex, candidates=candidates)
        )
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E_HIGH", 8.0, source="numeric_check"),
        )
        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, closed.context.rival_decision.kind)
        self.assertEqual("plan_validation", closed.routing.action)
        self.assertIsNone(closed.routing.rollback_state)
        self.assertNotEqual("execute_rival_discrimination", closed.routing.action)

    def test_both_rivals_fail_requires_model_class_revision(self) -> None:
        simple, complex, candidates = _linear_saturation_rivals()
        waiting = advance_rival_research(
            _context(simple=simple, complex=complex, candidates=candidates)
        )
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E_HIGH", 100.0, source="numeric_check"),
        )
        self.assertEqual(
            RivalDecisionKind.MODEL_CLASS_REVISION_REQUIRED,
            closed.context.rival_decision.kind,
        )
        self.assertEqual("repair_model_formalization", closed.routing.action)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, closed.routing.rollback_state)

    def test_indistinguishable_candidates_are_unresolved(self) -> None:
        simple = RivalHypothesis(
            "M0", "approximately linear", RivalRole.SIMPLE,
            predictions=(("E1", 10.0), ("E2", 10.1)),
        )
        complex = RivalHypothesis(
            "M1", "weakly saturating", RivalRole.COMPLEX,
            predictions=(("E1", 10.02), ("E2", 10.11)),
        )
        candidates = (
            CandidateExperiment("E1", "near current data", (("M0", 10.0), ("M1", 10.02))),
            CandidateExperiment("E2", "also near current data", (("M0", 10.1), ("M1", 10.11))),
        )
        closed = advance_rival_research(_context(simple=simple, complex=complex, candidates=candidates))
        self.assertEqual(RivalDecisionKind.RIVALS_UNRESOLVED, closed.context.rival_decision.kind)
        self.assertTrue(closed.routing.stop)
        self.assertEqual("report_unresolved_rivals", closed.routing.action)

    def test_high_cost_low_information_is_not_auto_recommended(self) -> None:
        simple = RivalHypothesis("M0", "simple", RivalRole.SIMPLE, predictions=(("E_EXPENSIVE", 10.0),))
        complex = RivalHypothesis("M1", "complex", RivalRole.COMPLEX, predictions=(("E_EXPENSIVE", 10.4),))
        candidates = (
            CandidateExperiment(
                "E_EXPENSIVE",
                "huge cost, tiny split",
                (("M0", 10.0), ("M1", 10.4)),
                cost=50.0,
                cost_level=CostLevel.HIGH,
            ),
        )
        proposal = select_discriminating_experiment((simple, complex), candidates)
        self.assertTrue(proposal.unresolved)
        self.assertTrue(any("high cost" in item for item in proposal.rejected))

    def test_complexity_must_earn_itself_when_simple_band_still_fits(self) -> None:
        simple = RivalHypothesis(
            "M0", "simple", RivalRole.SIMPLE,
            predictions=(("E_DISC", 10.0),),
            prediction_tolerance=1.0,
        )
        complex = RivalHypothesis(
            "M1", "slightly closer", RivalRole.COMPLEX,
            predictions=(("E_DISC", 10.8),),
            prediction_tolerance=0.05,
        )
        candidates = (
            CandidateExperiment("E_DISC", "split", (("M0", 10.0), ("M1", 10.8))),
        )
        waiting = advance_rival_research(_context(simple=simple, complex=complex, candidates=candidates))
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E_DISC", 10.7, source="numeric_check"),
        )
        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, closed.context.rival_decision.kind)
        self.assertIn("simple model", closed.context.rival_decision.reason.lower())

    def test_user_insight_that_violates_hard_constraint_is_rejected(self) -> None:
        simple = RivalHypothesis("M0", "respect constraints", RivalRole.SIMPLE)
        complex = RivalHypothesis(
            "M1",
            "ignore capacity",
            RivalRole.COMPLEX,
            violates_hard_constraint=True,
            raw_user_insight="先不管容量上限",
            origin=USER_RAW_INTUITION,
        )
        closed = advance_rival_research(
            _context(simple=simple, complex=complex, candidates=())
        )
        self.assertEqual(RivalDecisionKind.REJECT_INSIGHT, closed.context.rival_decision.kind)
        self.assertEqual("repair_model_formalization", closed.routing.action)
        self.assertEqual("先不管容量上限", dict(closed.context.rival_decision.provenance)["raw_user_insight"])

    def test_core_source_has_no_case_name_hardcode(self) -> None:
        root = Path(__file__).resolve().parents[1] / "src" / "cumcm_lab" / "research_agent"
        text = (root / "rival.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"if\s+\w*(battery|memory|holdout|2018)", text, flags=re.IGNORECASE))
        self.assertIsNone(re.search(r"\b(case_id|fixture_name)\b", text))


class MemoryReferenceCaseTests(unittest.TestCase):
    def test_user_intuition_becomes_state_vs_history_rivals_and_negative_result_keeps_m0(self) -> None:
        opportunity = expose_thinking_opportunity(
            structure_probe_id="SP-PATH",
            trigger=InsightTrigger.MODEL_ROUTE_FORK,
            observed_structure="The same current observation may be reached by different prefixes.",
            why_unusual="If prefixes still matter, the current state is not a sufficient statistic.",
            standard_method="Predict the next outcome from the current observation alone.",
            redundant_constrained_or_unexplained="A history-independent state may be too small.",
            question_for_user="你觉得“已经发生的事情”会不会还在后面的结果里留下差别？",
            withheld_answer_terms=("path dependence", "memory effect"),
        )
        raw = "前面发生过的事情可能影响后面的结果。"
        captured = capture_raw_user_insight(opportunity, insight_id="INS-PATH-1", raw_user_insight=raw)
        formalized = formalize_user_insight(
            captured,
            mathematical_objects=(
                MathematicalObject("s", MathematicalRole.STATE_VARIABLE, "current observation"),
                MathematicalObject("h", MathematicalRole.STATE, "prefix / history"),
                MathematicalObject("y", MathematicalRole.OUTPUT_METRIC, "future outcome"),
            ),
            mathematical_translation=(
                "M0: y depends only on current state s. "
                "M1: two histories that share s may still yield different y."
            ),
            structural_claim="Current state may not be a sufficient statistic.",
            delta_from_baseline="Baseline treats the process as memoryless given s.",
        )
        self.assertEqual(raw, formalized.raw_user_insight)
        self.assertEqual(USER_RAW_INTUITION, formalized.provenance.origin.value)

        simple = RivalHypothesis(
            rival_id="M0_STATE_SUFFICIENT",
            statement="Given the current state, future outcomes do not depend on the prefix.",
            role=RivalRole.SIMPLE,
            predictions=(("E_ORDER_SWAP", 0.0),),
            prediction_tolerance=0.5,
        )
        complex = RivalHypothesis(
            rival_id="M1_HISTORY_DEPENDENT",
            statement="Different prefixes that share the current state still change the future outcome.",
            role=RivalRole.COMPLEX,
            predictions=(("E_ORDER_SWAP", 4.0),),
            prediction_tolerance=0.5,
        )
        simple, complex = rivals_from_user_insight(
            raw_user_insight=formalized.raw_user_insight,
            simple=simple,
            complex=complex,
        )
        self.assertEqual(raw, complex.raw_user_insight)
        self.assertEqual(USER_RAW_INTUITION, complex.origin)
        self.assertEqual(AGENT_TRANSLATION, complex.formalization)

        candidates = (
            CandidateExperiment(
                experiment_id="E_ORDER_SWAP",
                description="Two prefixes, then the same future condition; compare outcome difference.",
                expected_under=(
                    ("M0_STATE_SUFFICIENT", 0.0),
                    ("M1_HISTORY_DEPENDENT", 4.0),
                ),
            ),
        )
        waiting = advance_rival_research(
            _context(simple=simple, complex=complex, candidates=candidates)
        )
        self.assertEqual("E_ORDER_SWAP", waiting.context.discrimination_proposal.experiment_id)

        # Negative result: the history hypothesis is experimentally rejected.
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E_ORDER_SWAP", 0.1, source="paired_order_check"),
        )
        decision = closed.context.rival_decision
        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, decision.kind)
        self.assertEqual("M0_STATE_SUFFICIENT", decision.selected_rival_id)
        self.assertEqual(raw, dict(decision.provenance)["raw_user_insight"])
        self.assertEqual("plan_validation", closed.routing.action)
        self.assertNotEqual(waiting.routing.action, closed.routing.action)


class AssumptionBindingTests(unittest.TestCase):
    def test_path_bearing_prose_bound_only_to_aggregate_math_blocks_validation(self) -> None:
        records = (
            {
                "statement": "库存任何时刻不得为负。",
                "classification": "HARD_CONSTRAINT",
                "constraint_id": "C_PATH",
                "mathematical_expression": "total_supply >= total_demand",
                "coverage_kind": "AGGREGATE",
            },
        )
        issues = load_bearing_assumptions_missing_from_mathematics(records)
        self.assertTrue(issues)
        self.assertEqual(
            "PATH_BEARING_ASSUMPTION_BOUND_TO_NON_PATH_MATH",
            issues[0]["binding_failure"],
        )

        report = ModelClosureEngine().close(
            _opt_model(constraints=("total_supply >= total_demand",)),
            (_claim(),),
            requirement_records=records,
        )
        self.assertFalse(report.complete)
        self.assertIn("LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS", report.blockers)
        self.assertFalse(
            model_may_be_declared_validated(
                closure_complete=report.complete,
                assumption_binding_blockers=report.blockers,
                solver_status="optimal",
            )
        )

        pipeline = evaluate_default_hard_constraint_pipeline(
            project=Path("."),
            requirement_records=records,
            model=_opt_model(constraints=("total_supply >= total_demand",)),
            closure_claims=(_claim(),),
        )
        self.assertFalse(pipeline["passed"])
        self.assertTrue(pipeline["unbound_load_bearing_assumptions"])

        decision = ResearchOrchestrator().route(
            ResearchContext(
                snapshot=_snapshot(ResearchState.VALIDATION_REQUIRED),
                assumption_binding_blockers=report.blockers,
                model_status="ASSUMPTION_UNBOUND",
            )
        )
        self.assertEqual("repair_model_formalization", decision.action)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, decision.rollback_state)
        self.assertIn("MODEL_VALIDATED", decision.reason)

    def test_path_coverage_allows_validation_when_math_is_pointwise(self) -> None:
        records = (
            {
                "statement": "库存任何时刻不得为负。",
                "classification": "HARD_CONSTRAINT",
                "constraint_id": "C_PATH",
                "mathematical_expression": "I_t >= 0 for all t",
                "coverage_kind": "PATH",
            },
        )
        self.assertEqual((), load_bearing_assumptions_missing_from_mathematics(records))
        report = ModelClosureEngine().close(
            _opt_model(constraints=("I_t >= 0 for all t",)),
            (_claim(),),
            requirement_records=records,
        )
        self.assertNotIn("LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS", report.blockers)
        self.assertTrue(
            model_may_be_declared_validated(
                closure_complete=report.complete,
                assumption_binding_blockers=tuple(
                    item for item in report.blockers if item == "LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS"
                ),
                solver_status="optimal",
            )
        )


if __name__ == "__main__":
    unittest.main()
