from __future__ import annotations

import unittest

from cumcm_lab.reasoning import assess_source_identifiability


class SourceIdentifiabilityTests(unittest.TestCase):
    def test_2011a_cross_sectional_screening_stays_associational(self) -> None:
        result = assess_source_identifiability(
            observation_design="SPATIAL_CROSS_SECTION",
            association_estimable=True,
            structural_rank_status="NOT_TESTED",
            alternative_mechanism_count=3,
            directional_data=False,
            temporal_data=False,
            source_process_data=False,
            evidence_refs=("first-pass/q3-candidate-source-regions.json",),
        )

        self.assertEqual(result.observational_association, "ESTIMABLE")
        self.assertEqual(result.source_uniqueness, "NOT_IDENTIFIED")
        self.assertEqual(result.causal_identifiability, "ASSOCIATIONAL_ONLY")
        self.assertEqual(
            result.alternative_mechanism_equivalence,
            "EQUIVALENT_MECHANISMS_REMAIN",
        )
        self.assertIn("directional transport measurements", result.additional_data_required)
        self.assertIn("time-resolved observations", result.additional_data_required)
        self.assertIn(
            "source-process or emission-signature data",
            result.additional_data_required,
        )

    def test_rich_data_cannot_repair_rank_deficient_structure(self) -> None:
        result = assess_source_identifiability(
            observation_design="PANEL",
            association_estimable=True,
            structural_rank_status="RANK_DEFICIENT",
            alternative_mechanism_count=1,
            directional_data=True,
            temporal_data=True,
            source_process_data=True,
            evidence_refs=("analysis/rank-test.json",),
        )

        self.assertEqual(result.structural_identifiability, "NON_IDENTIFIABLE")
        self.assertEqual(result.source_uniqueness, "NOT_IDENTIFIED")

    def test_full_modalities_and_rival_exclusion_support_unique_source(self) -> None:
        result = assess_source_identifiability(
            observation_design="INTERVENTIONAL",
            association_estimable=True,
            structural_rank_status="FULL_RANK",
            alternative_mechanism_count=2,
            directional_data=True,
            temporal_data=True,
            source_process_data=True,
            intervention_design="CONTROLLED_SOURCE_PERTURBATION",
            evidence_refs=("analysis/structural-rank.json", "analysis/perturbation.json"),
            mechanism_distinguishing_evidence_refs=("analysis/rival-test.json",),
        )

        self.assertEqual(result.source_uniqueness, "UNIQUE_SUPPORTED")
        self.assertEqual(result.causal_identifiability, "CAUSAL_SUPPORTED")
        self.assertEqual(result.claim_ceiling, "CAUSAL_UNIQUE_SOURCE_SUPPORTED")

    def test_time_series_alone_does_not_self_grant_causality(self) -> None:
        result = assess_source_identifiability(
            observation_design="TIME_SERIES",
            association_estimable=True,
            structural_rank_status="FULL_RANK",
            alternative_mechanism_count=1,
            directional_data=True,
            temporal_data=True,
            source_process_data=True,
            evidence_refs=("analysis/time-series.json",),
        )

        self.assertEqual(result.source_uniqueness, "UNIQUE_SUPPORTED")
        self.assertEqual(result.causal_identifiability, "ASSOCIATIONAL_ONLY")


if __name__ == "__main__":
    unittest.main()
