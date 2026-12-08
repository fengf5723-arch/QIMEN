from __future__ import annotations

import unittest

from cumcm_lab.benchmark import SampleBank, SampleBankRegistry
from cumcm_lab.reasoning import (
    AdditionalEvidenceCandidate,
    ParameterRange,
    assess_partial_identifiability,
    assess_source_identifiability,
    recommend_additional_evidence,
)
from cumcm_lab.statistics import (
    audit_downstream_dependency,
    diagnose_evidence_gap,
    plan_binomial_sample_size,
)


def digest(symbol: str) -> str:
    return symbol * 64


class EvidenceIdentifiabilityMutations(unittest.TestCase):
    def test_m01_point_estimate_cannot_replace_failed_lower_bound(self) -> None:
        result = diagnose_evidence_gap(
            estimate=0.88,
            confidence_bound=(0.7347748857, 0.9510084498),
            threshold=0.7755102041,
            sample_size=25,
            event_count=5,
            metric_kind="BINOMIAL_ACCURACY",
            requirement_kind="POPULATION_PROBABILITY",
        )
        self.assertNotEqual(result.gap_type, "CERTIFIED")

    def test_m02_search_bank_cannot_be_mutated_into_final_bank(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("search", "development", digest("a"), seed=1))
        with self.assertRaises(ValueError):
            registry.record_use(
                bank_id="search",
                candidate_hash=digest("b"),
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )

    def test_m03_repeated_final_peek_is_not_another_valid_look(self) -> None:
        candidate = digest("c")
        registry = SampleBankRegistry()
        registry.register(
            SampleBank(
                "final", "holdout", digest("d"), seed=2,
                generator_hash=digest("e"), frozen_candidate_hash=candidate,
            )
        )
        registry.record_use(
            bank_id="final", candidate_hash=candidate,
            purpose="FINAL_EVALUATE", candidate_frozen=True,
        )
        with self.assertRaises(ValueError):
            registry.record_use(
                bank_id="final", candidate_hash=candidate,
                purpose="FINAL_EVALUATE", candidate_frozen=True,
            )

    def test_m04_low_quality_upstream_input_cannot_self_certify_downstream(self) -> None:
        quality = audit_downstream_dependency(
            learned_quantity="rating probability",
            model_quality="WEAK",
            uncertainty_propagated=False,
            decision_changes_under_plausible_error=True,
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

    def test_m05_impossible_escalation_does_not_allocate_more_samples(self) -> None:
        result = plan_binomial_sample_size(
            threshold=0.90, assumed_true_rate=0.89, current_trials=5_000
        )
        self.assertEqual(result.additional_independent_trials, 0)

    def test_m06_association_cannot_be_mutated_into_causal_claim(self) -> None:
        result = assess_source_identifiability(
            observation_design="TIME_SERIES",
            association_estimable=True,
            structural_rank_status="FULL_RANK",
            alternative_mechanism_count=1,
            directional_data=True,
            temporal_data=True,
            source_process_data=True,
            intervention_design="NONE",
            evidence_refs=("analysis/time-series.json",),
        )
        self.assertEqual(result.causal_identifiability, "ASSOCIATIONAL_ONLY")

    def test_m07_scenario_interval_cannot_be_mutated_into_identified_set(self) -> None:
        result = assess_partial_identifiability(
            target="shock effect",
            observed_information=("baseline outcomes",),
            unobserved_information=("shock labels",),
            parameter_range=ParameterRange(
                0.8, 1.2, "SCENARIO_RANGE", "manual stress range"
            ),
        )
        self.assertIsNone(result.identified_set)

    def test_m08_arbitrary_mechanism_cannot_self_grant_point_identification(self) -> None:
        with self.assertRaisesRegex(ValueError, "evidence_refs"):
            assess_partial_identifiability(
                target="source location",
                observed_information=("cross-section",),
                unobserved_information=("direction",),
                point_estimate=2.0,
                unique_recovery_supported=True,
                alternative_mechanisms=("A", "B"),
            )

    def test_m09_missing_regime_is_not_declared_irrelevant(self) -> None:
        result = recommend_additional_evidence(
            (
                AdditionalEvidenceCandidate("more baseline rows", "sampling noise"),
                AdditionalEvidenceCandidate(
                    "shock-period outcomes", "baseline/shock response ambiguity",
                    directly_observes_target=True, covers_missing_regime=True,
                ),
            )
        )
        self.assertEqual(result.most_valuable_additional_evidence, "shock-period outcomes")

    def test_m10_discriminating_observation_is_not_ignored(self) -> None:
        result = recommend_additional_evidence(
            (
                AdditionalEvidenceCandidate("more undirected samples", "noise"),
                AdditionalEvidenceCandidate(
                    "direction observation", "A/B source ambiguity",
                    breaks_mechanism_equivalence=True, adds_directionality=True,
                ),
            )
        )
        self.assertEqual(result.most_valuable_additional_evidence, "direction observation")


if __name__ == "__main__":
    unittest.main()
