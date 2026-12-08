from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.reasoning import (
    AdditionalEvidenceCandidate,
    ParameterRange,
    assess_partial_identifiability,
    bound_outcomes,
    recommend_additional_evidence,
)
from cumcm_lab.statistics import (
    audit_downstream_dependency,
    diagnose_evidence_gap,
    plan_binomial_sample_size,
)


ROOT = Path(__file__).resolve().parents[1]
PRIVATE_C2020 = ROOT / "work/clean-holdout-3-2020c-20260824/experiments/runs/EXP-CH3-001/results.json"
PRIVATE_A2011 = ROOT / "work/clean-holdout-2-2011a-20260824/first-pass/results.json"
PRIVATE_FIXTURE_REASON = "PRIVATE_FIXTURE_NOT_INSTALLED: burned-case holdout results are not in the public bundle"


@unittest.skipUnless(PRIVATE_C2020.is_file() and PRIVATE_A2011.is_file(), PRIVATE_FIXTURE_REASON)
class BurnedCasePosthocReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.c2020 = json.loads(
            (
                ROOT
                / "work/clean-holdout-3-2020c-20260824/experiments/runs/EXP-CH3-001/results.json"
            ).read_text(encoding="utf-8")
        )
        cls.a2011 = json.loads(
            (
                ROOT
                / "work/clean-holdout-2-2011a-20260824/first-pass/results.json"
            ).read_text(encoding="utf-8")
        )

    def test_2020c_small_holdout_gets_fixed_look_evidence_plan(self) -> None:
        certificate = self.c2020["probability_certificate"]
        diagnosis = diagnose_evidence_gap(
            estimate=certificate["estimate"],
            confidence_bound=(
                certificate["one_sided_lower"], certificate["one_sided_upper"]
            ),
            threshold=certificate["threshold"],
            sample_size=certificate["trials"],
            event_count=self.c2020["final_holdout_metrics"]["events"],
            metric_kind="BINOMIAL_ACCURACY",
            requirement_kind=certificate["requirement_kind"],
        )
        plan = plan_binomial_sample_size(
            threshold=certificate["threshold"],
            assumed_true_rate=certificate["estimate"],
            current_trials=certificate["trials"],
        )

        self.assertEqual(diagnosis.gap_type, "DATA_LIMITED")
        self.assertEqual(plan.status, "PLANNED")
        self.assertEqual(plan.formal_looks, 1)

    def test_2020c_rating_bridge_limits_attrition_pricing(self) -> None:
        metrics = self.c2020["final_holdout_metrics"]
        self.assertAlmostEqual(metrics["rating_accuracy"], 0.52)
        self.assertAlmostEqual(metrics["rating_macro_f1"], 0.5269230769230769)
        quality = audit_downstream_dependency(
            learned_quantity="rating probabilities used in attrition pricing",
            model_quality="WEAK",
            calibration_quality="NOT_ASSESSED",
            uncertainty_propagated=False,
            decision_changes_under_plausible_error=None,
            evidence_refs=(
                "work/clean-holdout-3-2020c-20260824/experiments/runs/EXP-CH3-001/results.json",
            ),
        )

        self.assertEqual(quality.state, "MODEL_LIMITED")

    def test_2020c_shock_sweep_remains_scenario_not_identification(self) -> None:
        scenarios = self.c2020["q3"]["shock_scenarios"]
        parameter_range = ParameterRange(
            min(item["severity"] for item in scenarios),
            max(item["severity"] for item in scenarios),
            "SCENARIO_RANGE",
            "frozen Q3 stress severities; attachments contain no shock-effect labels",
        )
        assessment = assess_partial_identifiability(
            target="true shock effect",
            observed_information=("pre-shock enterprise records",),
            unobserved_information=("shock-period outcomes", "unit shock exposure"),
            parameter_range=parameter_range,
            alternative_mechanisms=("uniform", "sector", "fragility-mediated"),
        )
        outcome = bound_outcomes(
            {str(item["severity"]): item["objective"] for item in scenarios},
            parameter_range_kind="SCENARIO_RANGE",
            coverage_certified=False,
        )

        self.assertEqual(assessment.identification_class, "UNIDENTIFIED")
        self.assertEqual(outcome.range_kind, "SCENARIO_RANGE")
        self.assertEqual(round(outcome.lower, 3), 167.613)
        self.assertEqual(round(outcome.upper, 3), 216.792)

    def test_2011a_source_replay_returns_set_boundary_and_data_design(self) -> None:
        self.assertEqual(self.a2011["q3"]["claim_scope"], "MODEL_CONDITIONAL")
        assessment = assess_partial_identifiability(
            target="real physical pollution source",
            observed_information=("319 cross-sectional concentration samples",),
            unobserved_information=("transport direction", "source activity history"),
            alternative_mechanisms=("single source", "multiple sources", "transport mixture"),
            most_valuable_additional_data="paired directional and time-resolved source observations",
            evidence_refs=(
                "work/clean-holdout-2-2011a-20260824/first-pass/results.json",
            ),
        )
        design = recommend_additional_evidence(
            (
                AdditionalEvidenceCandidate(
                    "denser cross-sectional concentration samples",
                    "sampling resolution",
                ),
                AdditionalEvidenceCandidate(
                    "paired upwind/downwind time-resolved observations",
                    "direction and temporal-order ambiguity among candidate sources",
                    breaks_mechanism_equivalence=True,
                    adds_directionality=True,
                    adds_temporal_order=True,
                ),
            )
        )

        self.assertEqual(assessment.identification_class, "UNIDENTIFIED")
        self.assertEqual(
            design.most_valuable_additional_evidence,
            "paired upwind/downwind time-resolved observations",
        )


if __name__ == "__main__":
    unittest.main()
