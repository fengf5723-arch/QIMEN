from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.claim_ledger import (
    make_epistemic_contract,
    result_epistemic_contract,
)
from cumcm_lab.research_agent import (
    ClaimRecord,
    ClaimStatus,
    ClaimType,
    ModelKind,
    ModelSpec,
    ReliabilitySignals,
    ResearchContext,
    ResearchDispatcher,
    ResearchOrchestrator,
    ResearchState,
    ValidationPlanner,
    assess_model_reliability,
)
from cumcm_lab.research_agent.types import StateSnapshot
from cumcm_lab.semantics import epistemic_realization_findings
from cumcm_lab.statistics import (
    FreshHoldoutCheck,
    certify_probabilistic_feasibility,
    classify_probability_requirement,
)


def _model() -> ModelSpec:
    return ModelSpec(
        model_id="M-delta",
        question_id="Q1",
        kind=ModelKind.OPTIMIZATION_MODEL,
        model_version="1",
        created_by="test",
        objects=("candidate plan",),
        equations=("cost=f(δ, x)",),
        assumptions=("δ is externally specified",),
        parameters=("δ",),
        decision_variables=("x",),
    )


def _claim() -> ClaimRecord:
    return ClaimRecord(
        claim_id="C1",
        question_id="Q1",
        text="The candidate is feasible under the registered model.",
        claim_type=ClaimType.OPTIMIZATION_MODEL,
        assumptions=("δ is externally specified",),
        proof_obligation="Recompute every hard constraint.",
        numerical_support=(),
        counterexample="A hard-constraint violation.",
        status=ClaimStatus.FORMALIZED,
        source_result_ids=(),
        created_by="test",
        model_version="1",
    )


def _snapshot() -> StateSnapshot:
    return StateSnapshot(
        state=ResearchState.VALIDATION_REQUIRED,
        available_artifacts=frozenset({"claim_records"}),
        completion_flags=frozenset(),
    )


class ModelReliabilityTriggerTests(unittest.TestCase):
    def test_case_a_key_delta_routes_sensitivity_without_choosing_method(self) -> None:
        signals = ReliabilitySignals(
            model_parameters=("δ",),
            parameter_impacts={"δ": ("FEASIBILITY", "PAPER_CONCLUSION")},
        )
        summary = assess_model_reliability(signals)

        self.assertTrue(summary.key_parameter_present)
        self.assertEqual(summary.sensitivity_status, "REQUIRED")
        decision = ResearchOrchestrator().route(
            ResearchContext(snapshot=_snapshot(), reliability_summary=summary)
        )
        dispatched = ResearchDispatcher().dispatch(
            decision,
            _snapshot(),
            payload={
                "model_spec": _model(),
                "claim_records": (_claim(),),
                "reliability_signals": ReliabilitySignals(
                    parameter_impacts={
                        "δ": ("FEASIBILITY", "PAPER_CONCLUSION")
                    },
                ),
            },
        )
        plan_types = {
            plan.validation_type for plan in dispatched.evidence["validation_plans"]
        }
        self.assertIn("decision_relevant_sensitivity", plan_types)
        self.assertIn("MODEL_RELIABILITY_SUMMARY", dispatched.evidence)
        sensitivity_plan = next(
            plan
            for plan in dispatched.evidence["validation_plans"]
            if plan.validation_type == "decision_relevant_sensitivity"
        )
        self.assertNotIn("Sobol", sensitivity_plan.minimal_test)

    def test_case_b_monte_carlo_threshold_requires_convergence_and_blocks_proof(self) -> None:
        requirement = classify_probability_requirement(
            target_kind="population_probability"
        )
        certification = certify_probabilistic_feasibility(
            requirement,
            successes=4_500,
            trials=5_000,
            threshold=0.90,
            holdout=FreshHoldoutCheck(True, "CURRENT", "fresh frozen-candidate holdout"),
        )
        signals = ReliabilitySignals(
            stochastic_sources=("MONTE_CARLO",),
            probability_threshold=0.90,
            probability_interval=(
                certification.one_sided_lower,
                certification.one_sided_upper,
            ),
        )
        summary = assess_model_reliability(signals)

        self.assertEqual(certification.estimate, 0.90)
        self.assertEqual(certification.state, "UNCERTAIN_BOUNDARY")
        self.assertEqual(summary.convergence_status, "REQUIRED")
        self.assertEqual(
            summary.empirical_threshold_certification,
            "NOT_ESTABLISHED",
        )
        contract = make_epistemic_contract(
            evidence_mode="SIMULATION",
            claim_kind="FEASIBILITY",
            validation_status="EMPIRICAL",
            required_qualifiers=["5000 次模拟", "95% 置信区间"],
            uncertainty_kind="CONFIDENCE_INTERVAL",
            uncertainty_phrases=["95% 置信区间"],
            sample_size=5_000,
            interval=[
                certification.one_sided_lower,
                certification.one_sided_upper,
            ],
        )
        findings = epistemic_realization_findings(
            contract,
            "5000 次模拟证明真实概率至少 0.90。",
        )
        self.assertIn("SIMULATION_TO_PROOF", findings)

    def test_case_c_partial_search_downgrades_global_optimum_claim(self) -> None:
        summary = assess_model_reliability(
            ReliabilitySignals(
                strong_optimality_claim=True,
                proposed_claim_texts=("该方案是全局最优方案。",),
                optimality_evidence=(
                    "MULTISTART_AGREEMENT",
                    "REPEATED_RANDOM_SEEDS",
                ),
                search_scope="PARTIAL",
            )
        )

        self.assertTrue(summary.optimality_evidence_required)
        self.assertEqual(summary.optimality_claim_status, "UNSUPPORTED")
        self.assertEqual(summary.optimality_evidence_level, "HEURISTIC_ONLY")
        self.assertEqual(summary.recommended_claim, "BEST_WITHIN_SEARCHED_REGION")
        decision = ResearchOrchestrator().route(
            ResearchContext(snapshot=_snapshot(), reliability_summary=summary)
        )
        self.assertIn("OPTIMALITY_EVIDENCE_REQUIRED", decision.reason)
        contract, prefix = result_epistemic_contract(
            {
                "result_type": "optimization",
                "solution_status": "optimal",
                "proven_optimal": True,
                "validation": ["registered-search-check.json"],
                **summary.to_dict(),
            }
        )
        self.assertEqual(prefix, "在已搜索区域内")
        self.assertEqual(contract["claim_kind"], "EMPIRICAL_BEST")
        self.assertEqual(contract["optimality_status"], "BEST_OBSERVED")

    def test_case_d_low_cost_analytic_baseline_is_advisory_only(self) -> None:
        summary = assess_model_reliability(
            ReliabilitySignals(
                stochastic_sources=("MONTE_CARLO",),
                convergence_checks=(
                    "POINT_ESTIMATE_STABILITY",
                    "STANDARD_ERROR",
                    "CONFIDENCE_INTERVAL",
                    "CONFIDENCE_INTERVAL_WIDTH",
                ),
                primary_methods=("MONTE_CARLO",),
                low_cost_alternative="analytic approximation",
                alternative_explanatory_value=True,
            )
        )
        plans = ValidationPlanner().plan_reliability(summary)

        self.assertEqual(summary.method_comparison_status, "CONSIDER")
        self.assertEqual(summary.convergence_status, "CHECKED")
        self.assertEqual(
            [plan.validation_type for plan in plans],
            ["low_cost_method_comparison"],
        )
        self.assertIn("advisory, not a Gate", plans[0].why_this_validation)


if __name__ == "__main__":
    unittest.main()
