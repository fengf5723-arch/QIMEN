from __future__ import annotations

import unittest

from cumcm_lab.benchmark import SampleBank, SampleBankRegistry
from cumcm_lab.statistics import (
    audit_downstream_dependency,
    diagnose_evidence_gap,
    one_sided_wilson_bounds,
    plan_binomial_sample_size,
)


def digest(symbol: str) -> str:
    return symbol * 64


class EvidenceEscalationCases(unittest.TestCase):
    def test_e1_small_positive_margin_is_data_limited(self) -> None:
        bounds = one_sided_wilson_bounds(22, 25, confidence=0.95)
        quality = audit_downstream_dependency(
            learned_quantity="default-classification accuracy",
            model_quality="ADEQUATE",
            calibration_quality="ADEQUATE",
            uncertainty_propagated=True,
            decision_changes_under_plausible_error=False,
        )
        result = diagnose_evidence_gap(
            estimate=0.88,
            confidence_bound=bounds,
            threshold=0.7755102040816326,
            sample_size=25,
            event_count=5,
            metric_kind="BINOMIAL_ACCURACY",
            requirement_kind="POPULATION_PROBABILITY",
            model_quality=quality,
        )
        plan = plan_binomial_sample_size(
            threshold=result.threshold,
            assumed_true_rate=result.estimate,
            current_trials=result.sample_size,
        )

        self.assertEqual(result.gap_type, "DATA_LIMITED")
        self.assertTrue(result.more_data_useful)
        self.assertEqual(plan.status, "PLANNED")
        self.assertGreater(plan.target_sample_size_estimate or 0, 25)
        self.assertEqual(plan.formal_looks, 1)
        self.assertTrue(plan.plan_frozen_before_collection)

    def test_e2_weak_upstream_model_blocks_sample_only_advice(self) -> None:
        quality = audit_downstream_dependency(
            learned_quantity="rating probability used in attrition pricing",
            model_quality="WEAK",
            calibration_quality="NOT_ASSESSED",
            uncertainty_propagated=False,
            decision_changes_under_plausible_error=None,
            evidence_refs=("analysis/rating-validation.json",),
        )
        result = diagnose_evidence_gap(
            estimate=0.90,
            confidence_bound=(0.88, 0.92),
            threshold=0.85,
            sample_size=5_000,
            event_count=500,
            metric_kind="RATING_PERFORMANCE",
            requirement_kind="DOWNSTREAM_DECISION_INPUT",
            model_quality=quality,
        )

        self.assertEqual(result.gap_type, "MODEL_LIMITED")
        self.assertFalse(result.more_data_useful)
        self.assertIn("upstream", result.final_allowed_claim.lower())

    def test_e3_upper_bound_below_threshold_is_clearly_infeasible(self) -> None:
        result = diagnose_evidence_gap(
            estimate=0.60,
            confidence_bound=(0.55, 0.65),
            threshold=0.75,
            sample_size=2_000,
            event_count=800,
            metric_kind="BINOMIAL_ACCURACY",
            requirement_kind="POPULATION_PROBABILITY",
        )

        self.assertEqual(result.gap_type, "CLEARLY_INFEASIBLE")
        self.assertFalse(result.more_data_useful)

    def test_e4_search_bank_cannot_supply_final_evidence(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("search", "development", digest("a"), seed=1))
        with self.assertRaisesRegex(ValueError, "development"):
            registry.record_use(
                bank_id="search",
                candidate_hash=digest("b"),
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )
        result = diagnose_evidence_gap(
            estimate=0.95,
            confidence_bound=(0.92, 0.97),
            threshold=0.90,
            sample_size=1_000,
            event_count=50,
            metric_kind="BINOMIAL_ACCURACY",
            requirement_kind="POPULATION_PROBABILITY",
            holdout_valid=False,
            holdout_issue="search bank was relabelled as final evidence",
        )
        self.assertEqual(result.gap_type, "UNCERTAIN_MIXED")
        self.assertIn("No population certificate", result.final_allowed_claim)

    def test_e5_repeated_final_holdout_peeking_is_rejected(self) -> None:
        registry = SampleBankRegistry()
        candidate = digest("c")
        registry.register(
            SampleBank(
                "final",
                "holdout",
                digest("d"),
                seed=2,
                generator_hash=digest("e"),
                frozen_candidate_hash=candidate,
            )
        )
        registry.record_use(
            bank_id="final",
            candidate_hash=candidate,
            purpose="FINAL_EVALUATE",
            candidate_frozen=True,
        )
        with self.assertRaisesRegex(ValueError, "already been opened"):
            registry.record_use(
                bank_id="final",
                candidate_hash=candidate,
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )

    def test_no_positive_margin_stops_impossible_sample_escalation(self) -> None:
        plan = plan_binomial_sample_size(
            threshold=0.90,
            assumed_true_rate=0.89,
            current_trials=5_000,
        )

        self.assertEqual(plan.status, "NO_POSITIVE_MARGIN")
        self.assertEqual(plan.additional_independent_trials, 0)

    def test_structurally_missing_regime_cannot_be_fixed_by_same_design_samples(self) -> None:
        result = diagnose_evidence_gap(
            estimate=0.80,
            confidence_bound=(0.70, 0.88),
            threshold=0.75,
            sample_size=100,
            event_count=0,
            metric_kind="SHOCK_EFFECT",
            requirement_kind="CAUSAL_EFFECT",
            required_regime_observed=False,
        )

        self.assertEqual(result.gap_type, "STRUCTURALLY_UNIDENTIFIED")
        self.assertFalse(result.more_data_useful)


if __name__ == "__main__":
    unittest.main()
