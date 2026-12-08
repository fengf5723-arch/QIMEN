from __future__ import annotations

import unittest

from cumcm_lab.optimization import (
    DecisionDomainCoverage,
    ObjectiveCoverage,
    StrictlyBetterRegionCoverage,
    audit_finite_domain_coverage,
    certify_optimization_claim,
)


class OptimizationCertificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.objective = ObjectiveCoverage(
            ("purchase_cost", "transport_cost"),
            ("purchase_cost", "transport_cost"),
            ("analysis/objective-audit.json",),
        )

    def test_hidden_cheaper_candidate_is_exposed_by_domain_reconciliation(self) -> None:
        domain = audit_finite_domain_coverage(
            admissible_candidate_keys=("A", "B", "HIDDEN_CHEAPER"),
            evaluated_candidate_keys=("A", "B"),
            evidence_refs=("analysis/domain-ledger.json",),
        )
        result = certify_optimization_claim(
            candidate_objective=10,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=self.objective,
            domain=domain,
            strictly_better=StrictlyBetterRegionCoverage(
                "EXHAUSTED", evidence_refs=("analysis/enumeration.json",)
            ),
        )

        self.assertEqual(domain.omitted_candidate_keys, ("HIDDEN_CHEAPER",))
        self.assertEqual(result.claim_state, "BEST_OBSERVED")
        self.assertEqual(result.domain_coverage, "FAIL")

    def test_full_enumeration_and_exhaustion_certify_global_optimum(self) -> None:
        domain = audit_finite_domain_coverage(
            admissible_candidate_keys=("A", "B", "C"),
            evaluated_candidate_keys=("C", "B", "A"),
            evidence_refs=("analysis/domain-ledger.json",),
        )
        result = certify_optimization_claim(
            candidate_objective=10,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=self.objective,
            domain=domain,
            strictly_better=StrictlyBetterRegionCoverage(
                "EXHAUSTED", evidence_refs=("analysis/enumeration.json",)
            ),
        )

        self.assertEqual(result.claim_state, "PROVEN_GLOBAL_OPTIMUM")
        self.assertEqual(result.to_contract_fragment()["domain_coverage"], "PASS")

    def test_zero_gap_inside_truncated_domain_is_only_best_observed(self) -> None:
        result = certify_optimization_claim(
            candidate_objective=8,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=self.objective,
            domain=DecisionDomainCoverage(
                "TRUNCATED",
                admissible_count=100,
                evaluated_count=20,
                evidence_refs=("analysis/search-log.json",),
            ),
            strictly_better=StrictlyBetterRegionCoverage(
                "EMPTY_BY_BOUND",
                bound=8,
                evidence_refs=("analysis/solver-gap.json",),
            ),
        )

        self.assertEqual(result.solver_certificate, "PROVEN")
        self.assertEqual(result.claim_state, "BEST_OBSERVED")

    def test_omitted_objective_term_downgrades_to_feasible(self) -> None:
        incomplete = ObjectiveCoverage(
            ("purchase_cost", "transport_cost"),
            ("purchase_cost",),
            ("analysis/objective-audit.json",),
        )
        result = certify_optimization_claim(
            candidate_objective=5,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=incomplete,
            domain=DecisionDomainCoverage(
                "CERTIFIED_ANALYTIC_DOMAIN",
                evidence_refs=("analysis/domain-proof.md",),
            ),
            strictly_better=StrictlyBetterRegionCoverage(
                "EMPTY_BY_MONOTONICITY",
                evidence_refs=("analysis/monotonicity-proof.md",),
            ),
        )

        self.assertEqual(result.claim_state, "FEASIBLE")
        self.assertEqual(result.objective_coverage, "FAIL")

    def test_monotonic_exclusion_can_certify_continuous_domain(self) -> None:
        result = certify_optimization_claim(
            candidate_objective=5,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=self.objective,
            domain=DecisionDomainCoverage(
                "CERTIFIED_ANALYTIC_DOMAIN",
                evidence_refs=("analysis/domain-proof.md",),
            ),
            strictly_better=StrictlyBetterRegionCoverage(
                "EMPTY_BY_MONOTONICITY",
                evidence_refs=("analysis/monotonicity-proof.md",),
            ),
        )

        self.assertEqual(result.claim_state, "PROVEN_GLOBAL_OPTIMUM")

    def test_non_excluding_bound_is_rejected(self) -> None:
        result = certify_optimization_claim(
            candidate_objective=5,
            objective_sense="MINIMIZE",
            independent_feasibility_verified=True,
            solver_proven_optimal=True,
            objective=self.objective,
            domain=DecisionDomainCoverage(
                "CERTIFIED_ANALYTIC_DOMAIN",
                evidence_refs=("analysis/domain-proof.md",),
            ),
            strictly_better=StrictlyBetterRegionCoverage(
                "EMPTY_BY_BOUND",
                bound=4.9,
                evidence_refs=("analysis/lower-bound.json",),
            ),
        )

        self.assertEqual(result.claim_state, "BEST_OBSERVED")
        self.assertEqual(result.strictly_better_region, "FAIL")


if __name__ == "__main__":
    unittest.main()
