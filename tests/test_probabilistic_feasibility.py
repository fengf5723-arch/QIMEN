from __future__ import annotations

import unittest

from cumcm_lab.benchmark import SampleBank, SampleBankRegistry
from cumcm_lab.statistics import (
    certify_probabilistic_feasibility,
    classify_probability_requirement,
    recommend_adaptive_sampling,
    require_fresh_holdout,
)


def digest(symbol: str) -> str:
    return symbol * 64


def current_holdout(candidate_hash: str) -> tuple[SampleBankRegistry, object]:
    registry = SampleBankRegistry()
    registry.register(
        SampleBank(
            "final-independent",
            "holdout",
            digest("a"),
            seed=907,
            generator_hash=digest("b"),
            frozen_candidate_hash=candidate_hash,
        )
    )
    registry.record_use(
        bank_id="final-independent",
        candidate_hash=candidate_hash,
        purpose="FINAL_EVALUATE",
        candidate_frozen=True,
    )
    return registry, require_fresh_holdout(
        registry, current_candidate_hash=candidate_hash
    )


class ProbabilityRequirementTests(unittest.TestCase):
    def test_classifier_keeps_empirical_and_population_claims_distinct(self) -> None:
        empirical = classify_probability_requirement(target_kind="sample_frequency")
        chance = classify_probability_requirement(target_kind="chance_constraint")

        self.assertFalse(empirical.requires_population_certificate)
        self.assertTrue(chance.requires_population_certificate)
        self.assertNotEqual(empirical.estimand, chance.estimand)

    def test_unknown_wording_is_not_guessed(self) -> None:
        with self.assertRaisesRegex(ValueError, "explicitly identify"):
            classify_probability_requirement(target_kind="usually works")


class ProbabilityCertificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.candidate_hash = digest("c")
        self.registry, self.current = current_holdout(self.candidate_hash)
        self.population = classify_probability_requirement(
            target_kind="population_probability"
        )

    def test_point_estimate_at_threshold_is_not_population_certification(self) -> None:
        result = certify_probabilistic_feasibility(
            self.population,
            successes=90,
            trials=100,
            threshold=0.90,
            holdout=self.current,
        )

        self.assertEqual(result.estimate, 0.90)
        self.assertLess(result.one_sided_lower, 0.90)
        self.assertEqual(result.state, "UNCERTAIN_BOUNDARY")

    def test_large_sample_with_lower_bound_above_threshold_is_certified(self) -> None:
        result = certify_probabilistic_feasibility(
            self.population,
            successes=9_200,
            trials=10_000,
            threshold=0.90,
            holdout=self.current,
        )

        self.assertGreater(result.one_sided_lower, 0.90)
        self.assertEqual(result.state, "CERTIFIED_FEASIBLE")

    def test_candidate_change_makes_holdout_stale_and_invalidates_certificate(self) -> None:
        stale = require_fresh_holdout(
            self.registry, current_candidate_hash=digest("d")
        )
        result = certify_probabilistic_feasibility(
            self.population,
            successes=9_200,
            trials=10_000,
            threshold=0.90,
            holdout=stale,
        )

        self.assertEqual(stale.status, "STALE")
        self.assertEqual(result.state, "UNCERTAIN_BOUNDARY")
        self.assertEqual(
            result.evidence_escalation,
            "FREEZE_CANDIDATE_AND_COLLECT_NEW_HOLDOUT",
        )

    def test_unopened_holdout_cannot_certify_population_claim(self) -> None:
        unopened = SampleBankRegistry()
        check = require_fresh_holdout(
            unopened, current_candidate_hash=self.candidate_hash
        )
        result = certify_probabilistic_feasibility(
            self.population,
            successes=9_200,
            trials=10_000,
            threshold=0.90,
            holdout=check,
        )

        self.assertEqual(check.status, "UNOPENED")
        self.assertEqual(result.state, "UNCERTAIN_BOUNDARY")

    def test_search_bank_cannot_be_relabelled_as_final_evaluation(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("search", "development", digest("e"), seed=1))
        with self.assertRaisesRegex(ValueError, "development"):
            registry.record_use(
                bank_id="search",
                candidate_hash=self.candidate_hash,
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )

    def test_empirical_threshold_does_not_force_population_lower_bound(self) -> None:
        empirical = classify_probability_requirement(target_kind="empirical")
        result = certify_probabilistic_feasibility(
            empirical,
            successes=90,
            trials=100,
            threshold=0.90,
        )

        self.assertLess(result.one_sided_lower, 0.90)
        self.assertEqual(result.state, "EMPIRICALLY_FEASIBLE")
        self.assertEqual(result.holdout_status, "NOT_REQUIRED")

    def test_sampling_stops_when_point_estimate_has_no_positive_margin(self) -> None:
        uncertain = certify_probabilistic_feasibility(
            self.population,
            successes=90,
            trials=100,
            threshold=0.90,
            holdout=self.current,
        )
        decision = recommend_adaptive_sampling(
            uncertain, max_total_trials=850, minimum_batch=75
        )

        self.assertEqual(decision.action, "STOP_REVISE_CANDIDATE")
        self.assertEqual(decision.additional_trials, 0)
        self.assertEqual(decision.projected_total_trials, 100)


if __name__ == "__main__":
    unittest.main()
