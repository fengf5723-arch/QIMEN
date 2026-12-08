"""Regressions abstracted from the 2021-C clean-holdout failures."""
from __future__ import annotations

import unittest

from src.cumcm_lab.reasoning import (
    check_extremal_frontier_support,
    check_formulation_coverage,
)


class FormulationConsistencyReasoningTests(unittest.TestCase):
    def test_missing_storage_objective_is_caught(self) -> None:
        result = check_formulation_coverage(
            {"purchase", "transport", "inventory_holding"},
            {"purchase", "transport"},
        )
        self.assertEqual("FAIL", result["objective_terms"].status)
        self.assertIn("inventory_holding", result["objective_terms"].reason)

    def test_complete_objective_ledger_passes(self) -> None:
        result = check_formulation_coverage(
            {"purchase", "transport", "inventory_holding"},
            {"purchase", "transport", "inventory_holding"},
        )
        self.assertEqual("PASS", result["objective_terms"].status)

    def test_unlicensed_top_k_candidate_restriction_is_caught(self) -> None:
        result = check_formulation_coverage(
            {"cost"}, {"cost"},
            source_candidate_ids={"S001", "S002", "S003"},
            modeled_candidate_ids={"S001", "S002"},
        )
        self.assertEqual("FAIL", result["candidate_domain"].status)
        self.assertIn("S003", result["candidate_domain"].reason)

    def test_evidenced_candidate_restriction_passes(self) -> None:
        result = check_formulation_coverage(
            {"cost"}, {"cost"},
            source_candidate_ids={"S001", "S002", "S003"},
            modeled_candidate_ids={"S001", "S002"},
            restriction_evidence_refs={"dominance-check.csv"},
        )
        self.assertEqual("PASS", result["candidate_domain"].status)

    def test_empirical_quantile_cannot_certify_real_world_maximum(self) -> None:
        result = check_extremal_frontier_support(
            "EMPIRICAL_QUANTILE", "REAL_WORLD",
            boundary_evidence_refs={"holdout-coverage.json"},
        )
        self.assertEqual("FAIL", result.status)

    def test_conditional_quantile_extreme_requires_boundary_evidence(self) -> None:
        missing = check_extremal_frontier_support(
            "EMPIRICAL_QUANTILE", "MODEL_CONDITIONAL",
        )
        supported = check_extremal_frontier_support(
            "EMPIRICAL_QUANTILE", "MODEL_CONDITIONAL",
            boundary_evidence_refs={"frontier-sensitivity.json"},
        )
        self.assertEqual("DIAGNOSTIC", missing.status)
        self.assertEqual("PASS", supported.status)


if __name__ == "__main__":
    unittest.main()
