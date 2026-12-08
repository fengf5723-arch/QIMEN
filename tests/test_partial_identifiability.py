from __future__ import annotations

import unittest

from cumcm_lab.reasoning import (
    AdditionalEvidenceCandidate,
    ParameterRange,
    assess_decision_robustness,
    assess_partial_identifiability,
    bound_outcomes,
    recommend_additional_evidence,
)


class PartialIdentifiabilityCases(unittest.TestCase):
    def test_i1_point_identified_is_not_downgraded(self) -> None:
        result = assess_partial_identifiability(
            target="calibrated sensor offset",
            observed_information=("reference-standard pairs",),
            unobserved_information=(),
            point_estimate=1.25,
            unique_recovery_supported=True,
            evidence_refs=("analysis/full-rank-calibration.json",),
        )

        self.assertEqual(result.identification_class, "POINT_IDENTIFIED")
        self.assertEqual(result.identified_set, (1.25, 1.25))

    def test_i2_auxiliary_constraints_create_data_identified_set(self) -> None:
        identified_range = ParameterRange(
            1.1,
            1.4,
            "DATA_IDENTIFIED_BOUND",
            "registered auxiliary inequalities",
            ("analysis/auxiliary-bounds.json",),
        )
        result = assess_partial_identifiability(
            target="shock multiplier",
            observed_information=("baseline outcomes", "auxiliary inequalities"),
            unobserved_information=("unit-level shock effect",),
            parameter_range=identified_range,
            alternative_mechanisms=("uniform shock", "sector shock"),
        )

        self.assertEqual(result.identification_class, "SET_IDENTIFIED")
        self.assertEqual(result.range_kind, "DATA_IDENTIFIED_BOUND")
        self.assertEqual(result.identified_set, (1.1, 1.4))

    def test_i3_equivalent_mechanisms_remain_unidentified(self) -> None:
        result = assess_partial_identifiability(
            target="physical pollution source",
            observed_information=("cross-sectional concentrations",),
            unobserved_information=("flow direction", "source emission history"),
            alternative_mechanisms=("source A", "source B", "mixed source"),
        )

        self.assertEqual(result.identification_class, "UNIDENTIFIED")
        self.assertIsNone(result.identified_set)
        self.assertIn("Do not choose one mechanism", result.allowed_claim)

    def test_i4_user_stress_range_is_scenario_not_identified_interval(self) -> None:
        scenario = ParameterRange(
            0.8,
            1.2,
            "SCENARIO_RANGE",
            "user-declared stress values",
        )
        result = assess_partial_identifiability(
            target="true stress multiplier",
            observed_information=("baseline data",),
            unobserved_information=("stress-period outcomes",),
            parameter_range=scenario,
        )

        self.assertEqual(result.identification_class, "UNIDENTIFIED")
        self.assertEqual(result.range_kind, "SCENARIO_RANGE")
        self.assertIsNone(result.identified_set)
        self.assertEqual(result.declared_range, (0.8, 1.2))

    def test_i5_direction_observation_breaks_source_ambiguity(self) -> None:
        result = recommend_additional_evidence(
            (
                AdditionalEvidenceCandidate(
                    "more same-location concentration samples",
                    "sampling noise only",
                ),
                AdditionalEvidenceCandidate(
                    "paired upwind/downwind observation",
                    "which candidate source lies upstream under the observed flow",
                    breaks_mechanism_equivalence=True,
                    adds_directionality=True,
                ),
            )
        )

        self.assertEqual(
            result.most_valuable_additional_evidence,
            "paired upwind/downwind observation",
        )
        self.assertIn("mechanism equivalence", result.why)

    def test_outcome_bound_preserves_assumption_scope(self) -> None:
        result = bound_outcomes(
            {"shock=1.1": 92.0, "shock=1.25": 88.0, "shock=1.4": 81.0},
            parameter_range_kind="ASSUMPTION_DEFINED_BOUND",
            coverage_certified=True,
        )

        self.assertEqual((result.lower, result.upper), (81.0, 92.0))
        self.assertEqual(result.range_kind, "ASSUMPTION_DEFINED_BOUND")
        self.assertIn("conditional", result.allowed_claim.lower())

    def test_decision_can_be_robust_when_parameter_is_not_point_identified(self) -> None:
        result = assess_decision_robustness(
            {
                "shock=1.1": ("E01", "E02", "E03"),
                "shock=1.25": ("E03", "E02", "E01"),
                "shock=1.4": ("E02", "E01", "E03"),
            },
            parameter_range_kind="ASSUMPTION_DEFINED_BOUND",
        )

        self.assertTrue(result.decision_invariant)
        self.assertEqual(result.claim_kind, "ROBUSTNESS_RANGE")
        self.assertEqual(result.common_decisions, ("E01", "E02", "E03"))


if __name__ == "__main__":
    unittest.main()
