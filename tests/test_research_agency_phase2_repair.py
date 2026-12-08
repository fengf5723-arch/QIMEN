"""Targeted Phase 2 repair checks for rival-loop execution semantics."""

from __future__ import annotations

import math
import unittest

from cumcm_lab.research_agent.agency import advance_rival_research
from cumcm_lab.research_agent.dispatcher import DispatchStatus, ResearchDispatcher
from cumcm_lab.research_agent.model_closure import MechanismDescription
from cumcm_lab.research_agent.orchestrator import ResearchContext
from cumcm_lab.research_agent.rival import (
    CandidateExperiment,
    ObservedEvidence,
    RivalDecisionKind,
    RivalHypothesis,
    RivalRole,
    model_may_be_declared_validated,
    select_discriminating_experiment,
)
from cumcm_lab.research_agent.types import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    CostLevel,
    ModelKind,
    ModelRevisionRequest,
    ModelSpec,
    ResearchState,
    RoutingDecision,
    StateSnapshot,
)


def _snapshot() -> StateSnapshot:
    return StateSnapshot(
        state=ResearchState.VALIDATION_REQUIRED,
        available_artifacts=frozenset({"claim_records", "validation_plan"}),
        completion_flags=frozenset(),
    )


def _thermal_inputs() -> tuple[
    RivalHypothesis,
    RivalHypothesis,
    tuple[CandidateExperiment, ...],
]:
    simple = RivalHypothesis(
        rival_id="R0_TEMP_ONLY",
        statement="Future failure depends only on the matched current temperature.",
        role=RivalRole.SIMPLE,
        predictions=(("E1_MATCHED_HISTORY", 0.2), ("E2_HISTORY_CONTRAST", 0.2)),
    )
    complex = RivalHypothesis(
        rival_id="R1_EXPOSURE_ACCUMULATION",
        statement="Future failure also depends on accumulated thermal exposure.",
        role=RivalRole.COMPLEX,
        predictions=(("E1_MATCHED_HISTORY", 0.2), ("E2_HISTORY_CONTRAST", 0.8)),
    )
    candidates = (
        CandidateExperiment(
            experiment_id="E1_MATCHED_HISTORY",
            description="Similar histories under the same future forcing.",
            expected_under=(("R0_TEMP_ONLY", 0.2), ("R1_EXPOSURE_ACCUMULATION", 0.2)),
            cost=1.0,
            cost_level=CostLevel.LOW,
        ),
        CandidateExperiment(
            experiment_id="E2_HISTORY_CONTRAST",
            description="Different histories, matched current temperature and future forcing.",
            expected_under=(("R0_TEMP_ONLY", 0.2), ("R1_EXPOSURE_ACCUMULATION", 0.8)),
            cost=1.0,
            cost_level=CostLevel.LOW,
        ),
    )
    return simple, complex, candidates


def _context(
    simple: RivalHypothesis,
    complex: RivalHypothesis,
    candidates: tuple[CandidateExperiment, ...],
    *,
    registered_hard_constraints: tuple[dict[str, object], ...] = (),
) -> ResearchContext:
    return ResearchContext(
        snapshot=_snapshot(),
        rival_hypotheses=(simple, complex),
        candidate_experiments=candidates,
        registered_hard_constraints=registered_hard_constraints,
    )


def _thermal_model() -> ModelSpec:
    return ModelSpec(
        model_id="THERMAL-M0",
        question_id="Q1",
        kind=ModelKind.DYNAMIC_SYSTEM,
        model_version="1",
        created_by="repair-test",
        objects=("thermal state", "failure response"),
        equations=("failure(t + 1) = f(temperature(t))",),
        assumptions=("current temperature is recorded",),
        state_variables=("temperature",),
        domain_constraints=("temperature is finite",),
        feasible_region=("recorded operating range",),
        boundary_cases=("constant temperature",),
    )


def _thermal_claim() -> ClaimRecord:
    return ClaimRecord(
        claim_id="THERMAL-C1",
        question_id="Q1",
        text="The simple temperature-only model remains adequate in the tested regime.",
        claim_type=ClaimType.DYNAMIC_MODEL,
        assumptions=("current temperature is recorded",),
        proof_obligation="Check the response against a history-contrast observation.",
        numerical_support=(),
        counterexample="A matched-temperature history contrast changes the future response.",
        status=ClaimStatus.FORMALIZED,
        source_result_ids=(),
        created_by="repair-test",
        model_version="1",
    )


def _upgrade_mechanism() -> MechanismDescription:
    return MechanismDescription(
        model_id="THERMAL-M1-CANDIDATE",
        question_id="Q1",
        kind=ModelKind.DYNAMIC_SYSTEM,
        objects=("temperature", "accumulated exposure", "failure response"),
        relationships=("failure(t + 1) = g(temperature(t), exposure(t))",),
        assumptions=("exposure is measurable",),
        model_version="1",
        created_by="repair-test",
    )


class RivalLoopRepairTests(unittest.TestCase):
    def test_multi_candidate_thermal_transfer_selects_e2_after_rejecting_e1(self) -> None:
        simple, complex, candidates = _thermal_inputs()
        waiting = advance_rival_research(_context(simple, complex, candidates))

        self.assertTrue(waiting.waiting_for_evidence)
        self.assertEqual("execute_rival_discrimination", waiting.routing.action)
        self.assertIsNotNone(waiting.context.discrimination_proposal)
        self.assertEqual(
            "E2_HISTORY_CONTRAST",
            waiting.context.discrimination_proposal.experiment_id,
        )
        self.assertTrue(
            any(
                rejected.startswith("E1_MATCHED_HISTORY:predictions are too close")
                for rejected in waiting.context.discrimination_proposal.rejected
            )
        )
        self.assertIsNone(waiting.context.rival_decision)

    def test_thermal_e2_observation_upgrades_to_a_candidate_model(self) -> None:
        simple, complex, candidates = _thermal_inputs()
        waiting = advance_rival_research(_context(simple, complex, candidates))
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E2_HISTORY_CONTRAST", 0.8, source="thermal_transfer"),
            post_evidence_payload={"mechanism": _upgrade_mechanism()},
        )

        self.assertEqual(RivalDecisionKind.MODEL_UPGRADE_REQUIRED, closed.context.rival_decision.kind)
        self.assertEqual("formalize_model", closed.routing.action)
        self.assertIsNotNone(closed.dispatch)
        self.assertEqual(DispatchStatus.SUCCESS, closed.dispatch.status)
        self.assertIn("model_spec_candidate", closed.dispatch.artifacts)
        self.assertEqual(
            "E2_HISTORY_CONTRAST",
            closed.context.observed_rival_evidence.experiment_id,
        )
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, closed.context.snapshot.state)
        self.assertNotIn("claims_validated", closed.context.snapshot.completion_flags)

    def test_thermal_e2_observation_keeps_simple_and_creates_validation_plan(self) -> None:
        simple, complex, candidates = _thermal_inputs()
        waiting = advance_rival_research(_context(simple, complex, candidates))
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E2_HISTORY_CONTRAST", 0.2, source="thermal_transfer"),
            post_evidence_payload={
                "model_spec": _thermal_model(),
                "claim_records": (_thermal_claim(),),
            },
        )

        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, closed.context.rival_decision.kind)
        self.assertEqual("plan_validation", closed.routing.action)
        self.assertIsNotNone(closed.dispatch)
        self.assertEqual(DispatchStatus.SUCCESS, closed.dispatch.status)
        self.assertIn("validation_plan", closed.dispatch.artifacts)
        self.assertTrue(closed.dispatch.evidence["validation_plans"])
        self.assertNotIn("claims_validated", closed.context.snapshot.completion_flags)

    def test_both_thermal_rivals_fail_creates_revision_request(self) -> None:
        simple, complex, candidates = _thermal_inputs()
        waiting = advance_rival_research(_context(simple, complex, candidates))
        closed = advance_rival_research(
            waiting.context,
            observed=ObservedEvidence("E2_HISTORY_CONTRAST", 1.4, source="thermal_transfer"),
            post_evidence_payload={
                "failed_assumptions": (
                    "Neither rival response remains compatible with the transfer observation.",
                ),
            },
        )

        self.assertEqual(
            RivalDecisionKind.MODEL_CLASS_REVISION_REQUIRED,
            closed.context.rival_decision.kind,
        )
        self.assertEqual("repair_model_formalization", closed.routing.action)
        self.assertIsNotNone(closed.dispatch)
        self.assertEqual(DispatchStatus.SUCCESS, closed.dispatch.status)
        request = closed.dispatch.evidence["model_revision_request"]
        self.assertIsInstance(request, ModelRevisionRequest)
        self.assertFalse(request.authoritative_model_written)
        self.assertFalse(request.canonical_claim_written)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, closed.context.snapshot.state)

    def test_no_discriminating_experiment_remains_unresolved(self) -> None:
        simple = RivalHypothesis(
            "R0", "Current state is sufficient.", RivalRole.SIMPLE,
            predictions=(("E_NEAR", 10.0),),
        )
        complex = RivalHypothesis(
            "R1", "History has a weak effect.", RivalRole.COMPLEX,
            predictions=(("E_NEAR", 10.004),),
        )
        candidates = (
            CandidateExperiment(
                "E_NEAR",
                "Near-current observation.",
                (("R0", 10.0), ("R1", 10.004)),
                cost=1.0,
            ),
        )
        closed = advance_rival_research(_context(simple, complex, candidates))

        self.assertEqual(RivalDecisionKind.RIVALS_UNRESOLVED, closed.context.rival_decision.kind)
        self.assertTrue(closed.routing.stop)
        self.assertEqual("report_unresolved_rivals", closed.routing.action)

    def test_invalid_costs_fail_closed(self) -> None:
        simple = RivalHypothesis("R0", "simple", RivalRole.SIMPLE, predictions=(("E", 0.0),))
        complex = RivalHypothesis("R1", "complex", RivalRole.COMPLEX, predictions=(("E", 1.0),))
        for label, cost in (
            ("negative", -1.0),
            ("zero", 0.0),
            ("nan", math.nan),
            ("positive_infinity", math.inf),
            ("negative_infinity", -math.inf),
        ):
            with self.subTest(cost=label):
                proposal = select_discriminating_experiment(
                    (simple, complex),
                    (
                        CandidateExperiment(
                            "E",
                            "Valid separator with invalid cost.",
                            (("R0", 0.0), ("R1", 1.0)),
                            cost=cost,
                        ),
                    ),
                )
                self.assertTrue(proposal.unresolved)
                self.assertIn("cost must be finite and strictly positive", proposal.rejected[0])

    def test_positive_finite_cost_scores_normally(self) -> None:
        simple = RivalHypothesis("R0", "simple", RivalRole.SIMPLE, predictions=(("E", 0.0),))
        complex = RivalHypothesis("R1", "complex", RivalRole.COMPLEX, predictions=(("E", 1.0),))
        proposal = select_discriminating_experiment(
            (simple, complex),
            (
                CandidateExperiment(
                    "E", "Clear separator.", (("R0", 0.0), ("R1", 1.0)), cost=2.0
                ),
            ),
        )
        self.assertFalse(proposal.unresolved)
        self.assertEqual("E", proposal.experiment_id)
        self.assertEqual(2.0, proposal.cost)
        self.assertGreater(proposal.discrimination_value, 0.0)

    def test_registered_hard_constraint_conflict_is_derived(self) -> None:
        simple = RivalHypothesis("R0", "capacity respected", RivalRole.SIMPLE)
        complex = RivalHypothesis(
            "R1",
            "candidate state uses the proposed load",
            RivalRole.COMPLEX,
            constraint_primitives=(("proposed_load", 12.0),),
        )
        constraints = (
            {
                "constraint_id": "HC_CAPACITY",
                "primitives": ["proposed_load"],
                "expression": "proposed_load",
                "relation": "le",
                "rhs": 10.0,
                "tolerance": 0.0,
            },
        )
        closed = advance_rival_research(
            _context(simple, complex, (), registered_hard_constraints=constraints)
        )

        self.assertFalse(complex.violates_hard_constraint)
        self.assertEqual(RivalDecisionKind.REJECT_INSIGHT, closed.context.rival_decision.kind)
        self.assertEqual(("HC_CAPACITY",), closed.context.discrimination_proposal.constraint_conflicts)
        self.assertIsNotNone(closed.dispatch)
        self.assertEqual(DispatchStatus.SUCCESS, closed.dispatch.status)

    def test_unknown_registered_constraint_is_not_falsely_rejected(self) -> None:
        simple = RivalHypothesis("R0", "capacity respected", RivalRole.SIMPLE)
        complex = RivalHypothesis(
            "R1",
            "candidate state has no registered primitive value",
            RivalRole.COMPLEX,
        )
        constraints = (
            {
                "constraint_id": "HC_CAPACITY",
                "primitives": ["proposed_load"],
                "expression": "proposed_load",
                "relation": "le",
                "rhs": 10.0,
                "tolerance": 0.0,
            },
        )
        closed = advance_rival_research(
            _context(simple, complex, (), registered_hard_constraints=constraints)
        )

        self.assertEqual(RivalDecisionKind.RIVALS_UNRESOLVED, closed.context.rival_decision.kind)
        self.assertNotEqual(RivalDecisionKind.REJECT_INSIGHT, closed.context.rival_decision.kind)
        self.assertFalse(closed.context.discrimination_proposal.constraint_conflicts)

    def test_infeasible_solver_cannot_pass_validation_helper(self) -> None:
        self.assertFalse(
            model_may_be_declared_validated(
                closure_complete=True,
                assumption_binding_blockers=(),
                solver_status="INFEASIBLE",
            )
        )
        self.assertTrue(
            model_may_be_declared_validated(
                closure_complete=True,
                assumption_binding_blockers=(),
                solver_status="optimal",
            )
        )

    def test_candidate_formalization_is_safe_from_its_target_state(self) -> None:
        snapshot = StateSnapshot(
            state=ResearchState.MODEL_FORMALIZATION,
            available_artifacts=frozenset(),
            completion_flags=frozenset(),
        )
        result = ResearchDispatcher().dispatch(
            RoutingDecision(
                state=ResearchState.MODEL_FORMALIZATION,
                skill="qimen-modeling",
                action="formalize_model",
                reason="Create a candidate from supplied mechanics.",
                stop=False,
            ),
            snapshot,
            payload={"mechanism": _upgrade_mechanism()},
        )

        self.assertEqual(DispatchStatus.SUCCESS, result.status)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, result.next_state)
        self.assertIn("model_spec_candidate", result.artifacts)


if __name__ == "__main__":
    unittest.main()
