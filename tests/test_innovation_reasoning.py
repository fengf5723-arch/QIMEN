from __future__ import annotations

import unittest
from dataclasses import replace

from cumcm_lab.innovation_reasoning import (
    Candidate,
    EvidenceStatus,
    FailureType,
    Hypothesis,
    IdeaAttribution,
    SelectionRecord,
    assess_candidate_readiness,
    assess_candidate_selection,
    assess_exploration_stop,
    assess_hypothesis_promotion,
    assess_p0_promotion,
    build_p0_promotion_package,
    capture_human_idea,
    choose_adaptive_rigor,
    distinct_candidates_by_delta,
    formalize_human_idea,
    record_failure_learning,
)


def _hypothesis(**overrides: object) -> Hypothesis:
    values: dict[str, object] = {
        "hypothesis_id": "H1",
        "source_idea_id": "I1",
        "statement": "Directional effective span predicts connectivity contribution.",
        "supporting_intuition": "Longer useful projection may bridge the gap.",
        "rival": "Raw span alone predicts connectivity contribution.",
        "observable_prediction": "Projection-based ordering differs on transverse elements.",
        "cheap_falsifier": "Compare both orderings on boundary counterexamples.",
        "scope": "The stated source-to-target direction and current geometry.",
    }
    values.update(overrides)
    return Hypothesis(**values)  # type: ignore[arg-type]


def _candidate(candidate_id: str = "C1", delta: str = "directional-span") -> Candidate:
    return Candidate(
        candidate_id=candidate_id,
        hypothesis_id="H1",
        problem_connection="Ranks elements by contribution to source-target connection.",
        mathematical_definition="dot(displacement, source_target_unit_vector) / cost",
        mathematical_delta=delta,
        computable=True,
        validation_plan="Compare against raw-span and equal-cost baselines.",
        key_assumptions=("source-target direction is meaningful",),
        known_weakness="May undervalue transverse bridges.",
    )


class InnovationReasoningTests(unittest.TestCase):
    def test_human_idea_is_preserved_exactly_before_formalization(self) -> None:
        raw = "A 虽然贵，但一次能跨得更远；B 很便宜但可能需要很多根。"
        idea = capture_human_idea("I1", "Q1", raw)
        transformed = formalize_human_idea(
            idea,
            formalization_id="F1",
            core_relation="cost versus effective span",
            mathematical_form="effective_span / cost",
            assumptions=("effective span is direction dependent",),
        )
        self.assertEqual(transformed.raw_text, raw)
        self.assertEqual(transformed.attribution, IdeaAttribution.AI_FORMALIZATION)
        self.assertEqual(transformed.source_attribution, IdeaAttribution.USER_ORIGINAL)

    def test_ai_formalization_is_never_relabelled_as_user_original(self) -> None:
        idea = capture_human_idea("I1", "Q1", "是不是和距离有关？")
        transformed = formalize_human_idea(
            idea,
            formalization_id="F1",
            core_relation="metric proximity",
            mathematical_form="d(x, y)",
        )
        self.assertNotEqual(transformed.attribution, IdeaAttribution.USER_ORIGINAL)
        self.assertFalse(transformed.user_confirmed_interpretation)

    def test_user_confirmation_is_separate_from_preservation(self) -> None:
        idea = capture_human_idea("I1", "Q1", "先排掉明显不可能的。")
        transformed = formalize_human_idea(
            idea,
            formalization_id="F1",
            core_relation="necessary-condition screening",
            mathematical_form="candidate survives only if upper_bound >= incumbent",
            user_confirmed_interpretation=True,
        )
        self.assertTrue(transformed.user_confirmed_interpretation)
        self.assertEqual(transformed.raw_text, idea.raw_text)

    def test_hypothesis_needs_prediction_and_falsifier_to_become_candidate(self) -> None:
        assessment = assess_hypothesis_promotion(
            _hypothesis(observable_prediction="", cheap_falsifier="")
        )
        self.assertFalse(assessment.ready)
        self.assertEqual(set(assessment.missing), {"observable_prediction", "cheap_falsifier"})

    def test_complete_hypothesis_is_candidate_ready(self) -> None:
        assessment = assess_hypothesis_promotion(_hypothesis())
        self.assertTrue(assessment.ready)
        self.assertEqual(assessment.missing, ())

    def test_candidate_must_be_computable_and_validation_ready(self) -> None:
        candidate = replace(
            _candidate(),
            computable=False,
            validation_plan="",
            mathematical_definition="",
        )
        assessment = assess_candidate_readiness(candidate)
        self.assertFalse(assessment.ready)
        self.assertEqual(
            set(assessment.missing),
            {"mathematical_definition", "computable", "validation_plan"},
        )

    def test_unready_candidate_cannot_be_selected(self) -> None:
        candidate = replace(_candidate(), computable=False)
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="It runs.",
            known_weakness="No boundary test.",
            alternatives_unnecessary_reason="Direct form.",
        )
        assessment = assess_candidate_selection((candidate,), selection)
        self.assertFalse(assessment.ready)
        self.assertIn("selected_candidate_computable", assessment.missing)

    def test_first_working_candidate_cannot_be_selected_without_comparison(self) -> None:
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="It runs.",
            known_weakness="Local optimum risk.",
        )
        assessment = assess_candidate_selection((_candidate(),), selection)
        self.assertFalse(assessment.ready)
        self.assertIn("alternatives_unnecessary_reason", assessment.missing)

    def test_simple_fast_path_allows_one_candidate_with_reason(self) -> None:
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="The graph is unweighted and the requested output is reachability.",
            known_weakness="No edge uncertainty is represented.",
            alternatives_unnecessary_reason="BFS exactly answers unweighted reachability.",
        )
        self.assertTrue(assess_candidate_selection((_candidate(),), selection).ready)

    def test_multi_candidate_selection_requires_blind_critique(self) -> None:
        candidates = (_candidate("C1", "delta-a"), _candidate("C2", "delta-b"))
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1", "C2"),
            rationale="C1 preserves the task target.",
            known_weakness="C1 costs more compute.",
        )
        assessment = assess_candidate_selection(candidates, selection)
        self.assertFalse(assessment.ready)
        self.assertIn("blind_critique", assessment.missing)

    def test_declared_same_mathematical_delta_is_not_fake_diversity(self) -> None:
        distinct, collapsed = distinct_candidates_by_delta(
            (
                _candidate("GA", "same formulation and search delta"),
                _candidate("PSO", " Same   formulation and search delta "),
                _candidate("GRAPH", "quotient graph representation"),
            )
        )
        self.assertEqual([item.candidate_id for item in distinct], ["GA", "GRAPH"])
        self.assertEqual(collapsed, {"PSO": "GA"})

    def test_implementation_failure_does_not_refute_model(self) -> None:
        learning = record_failure_learning(
            failure_type=FailureType.IMPLEMENTATION_FAILURE,
            what_happened="CSV adapter raised a shape error.",
            why_failed="Registration code expected the wrong output shape.",
        )
        self.assertEqual(learning.model_implication, "DOES_NOT_REFUTE_MODEL")
        self.assertEqual(learning.retention, "RUN_LOG_ONLY")

    def test_computational_failure_can_reveal_next_search_hypothesis(self) -> None:
        learning = record_failure_learning(
            failure_type=FailureType.COMPUTATIONAL_FAILURE,
            what_happened="Wide line search converged to a zero plateau.",
            why_failed="The useful basin is narrow.",
            what_rules_out="Wide line search under the current budget.",
            revealed_structure="A local positive basin around the incumbent.",
            next_hypothesis="Use a small feasible simplex and neighbourhood starts.",
            evidence_refs=("solver-failure-evidence.json",),
        )
        self.assertEqual(learning.model_implication, "LIMITS_METHOD_OR_BUDGET")
        self.assertEqual(learning.retention, "REASONING_ASSET")
        self.assertTrue(learning.next_hypothesis)

    def test_mathematical_failure_can_rule_out_candidate_not_every_rival(self) -> None:
        learning = record_failure_learning(
            failure_type=FailureType.MATHEMATICAL_FAILURE,
            what_happened="A counterexample violates the proposed monotonicity.",
            why_failed="Transverse bridges can dominate projected span.",
            what_rules_out="The global monotonicity claim.",
            revealed_structure="Monotonicity may hold only inside an angular cone.",
        )
        self.assertEqual(learning.model_implication, "MAY_REFUTE_CANDIDATE")
        self.assertNotIn("proves rival", learning.what_rules_out.lower())

    def test_low_risk_reversible_work_stays_permissive(self) -> None:
        self.assertEqual(
            choose_adaptive_rigor(
                epistemic_risk="LOW",
                reversible=True,
                approaching_authority=False,
                validation_cost="HIGH",
            ),
            "PERMISSIVE_EXPLORATION",
        )

    def test_authority_boundary_uses_formal_validation(self) -> None:
        self.assertEqual(
            choose_adaptive_rigor(
                epistemic_risk="MEDIUM",
                reversible=True,
                approaching_authority=True,
                validation_cost="LOW",
            ),
            "FORMAL_VALIDATION",
        )

    def test_irreversible_or_cheap_medium_risk_work_is_structured(self) -> None:
        self.assertEqual(
            choose_adaptive_rigor(
                epistemic_risk="MEDIUM",
                reversible=False,
                approaching_authority=False,
                validation_cost="HIGH",
            ),
            "STRUCTURED_PROMOTION",
        )

    def test_simple_problem_stop_rule_uses_fast_path(self) -> None:
        decision = assess_exploration_stop(
            candidate_ready=True,
            simple_problem=True,
            alternatives_unnecessary_reason="The closed form directly matches the target.",
            material_ambiguity=False,
            cheap_informative_test_available=False,
            expected_information_gain="LOW",
            budget_remaining=True,
            time_mode="NORMAL",
        )
        self.assertEqual(decision, "FAST_PATH_TO_VALIDATION")

    def test_material_ambiguity_with_cheap_test_continues_exploration(self) -> None:
        decision = assess_exploration_stop(
            candidate_ready=True,
            simple_problem=False,
            alternatives_unnecessary_reason=None,
            material_ambiguity=True,
            cheap_informative_test_available=True,
            expected_information_gain="HIGH",
            budget_remaining=True,
            time_mode="NORMAL",
        )
        self.assertEqual(decision, "CONTINUE_EXPLORATION")

    def test_emergency_mode_stops_new_exploration(self) -> None:
        decision = assess_exploration_stop(
            candidate_ready=True,
            simple_problem=False,
            alternatives_unnecessary_reason=None,
            material_ambiguity=True,
            cheap_informative_test_available=True,
            expected_information_gain="HIGH",
            budget_remaining=True,
            time_mode="EMERGENCY",
        )
        self.assertEqual(decision, "STOP_AND_VALIDATE_BEST_SUPPORTED")

    def test_p0_promotion_requires_validation_evidence(self) -> None:
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="Directly matches the target.",
            known_weakness="Limited boundary coverage.",
            alternatives_unnecessary_reason="The problem has a direct closed form.",
        )
        assessment = assess_p0_promotion((_candidate(),), selection, ())
        self.assertFalse(assessment.ready)
        self.assertIn("validation_evidence_refs", assessment.missing)

    def test_p0_package_never_grants_authority_or_enters_claim(self) -> None:
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="Directly matches the target.",
            known_weakness="Limited boundary coverage.",
            alternatives_unnecessary_reason="The problem has a direct closed form.",
        )
        packet = build_p0_promotion_package(
            question_id="Q1",
            candidates=(replace(_candidate(), evidence_status=EvidenceStatus.TESTED),),
            selection=selection,
            validation_evidence_refs=("analysis/cheap-test.json",),
            idea_ids=("I1",),
        )
        self.assertTrue(packet["promotion_ready"])
        self.assertFalse(packet["authority_granted"])
        self.assertFalse(packet["claim_eligible"])
        self.assertEqual(packet["next_authority"], "EXISTING_MODELING_REASONING_P0_39")

    def test_untested_candidate_cannot_be_promoted_by_a_reference_string(self) -> None:
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="Direct form.",
            known_weakness="No executed test.",
            alternatives_unnecessary_reason="Direct form.",
        )
        assessment = assess_p0_promotion((_candidate(),), selection, ("not-yet-executed.json",))
        self.assertFalse(assessment.ready)
        self.assertIn("selected_candidate_tested", assessment.missing)

    def test_rejected_candidate_cannot_be_promoted(self) -> None:
        rejected = replace(_candidate(), evidence_status=EvidenceStatus.REJECTED)
        selection = SelectionRecord(
            selected_candidate_id="C1",
            considered_candidate_ids=("C1",),
            rationale="Rejected control.",
            known_weakness="Counterexample found.",
            alternatives_unnecessary_reason="Control only.",
        )
        assessment = assess_p0_promotion((rejected,), selection, ("counterexample.json",))
        self.assertFalse(assessment.ready)
        self.assertIn("selected_candidate_not_rejected", assessment.missing)


if __name__ == "__main__":
    unittest.main()
