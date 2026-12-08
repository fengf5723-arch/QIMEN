from __future__ import annotations

import unittest

from cumcm_lab.reasoning import (
    ParameterRange,
    assess_decision_robustness,
    assess_partial_identifiability,
)
from cumcm_lab.statistics import audit_downstream_dependency, diagnose_evidence_gap


class TransformedRealisticEvidenceCases(unittest.TestCase):
    def test_h2_credit_ranking_exposes_upstream_model_limit(self) -> None:
        dependency = audit_downstream_dependency(
            learned_quantity="borrower risk probability used in loan ranking",
            model_quality="WEAK",
            calibration_quality="WEAK",
            uncertainty_propagated=True,
            decision_changes_under_plausible_error=True,
            evidence_refs=("fixtures/transformed-credit-ranking.json",),
        )
        diagnosis = diagnose_evidence_gap(
            estimate=0.91,
            confidence_bound=(0.89, 0.93),
            threshold=0.85,
            sample_size=4_000,
            event_count=400,
            metric_kind="RISK_MODEL_PERFORMANCE",
            requirement_kind="DOWNSTREAM_LOAN_RANKING",
            model_quality=dependency,
        )

        self.assertEqual(diagnosis.gap_type, "MODEL_LIMITED")
        self.assertIn("conditional", dependency.allowed_claim.lower())

    def test_h2_assumption_set_can_support_conditional_robust_selection(self) -> None:
        assessment = assess_partial_identifiability(
            target="loss multiplier",
            observed_information=("baseline loan outcomes", "audited loss bounds"),
            unobserved_information=("future regime outcome",),
            parameter_range=ParameterRange(
                0.6,
                0.9,
                "ASSUMPTION_DEFINED_BOUND",
                "registered recovery-rate stress assumption",
            ),
            alternative_mechanisms=("uniform loss", "sector-dependent loss"),
        )
        robustness = assess_decision_robustness(
            {
                "loss=0.6": ("A", "B", "C"),
                "loss=0.75": ("C", "B", "A"),
                "loss=0.9": ("B", "A", "C"),
            },
            parameter_range_kind="ASSUMPTION_DEFINED_BOUND",
        )

        self.assertEqual(assessment.identification_class, "SET_IDENTIFIED")
        self.assertEqual(assessment.range_kind, "ASSUMPTION_DEFINED_BOUND")
        self.assertTrue(robustness.decision_invariant)


if __name__ == "__main__":
    unittest.main()
