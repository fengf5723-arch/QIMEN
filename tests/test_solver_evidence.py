from __future__ import annotations

import unittest
import importlib.util
from types import SimpleNamespace

from cumcm_lab.optimization.solver_evidence import extract_scipy_milp_evidence
from cumcm_lab.optimization.solvers.scipy_adapter import ScipyMilpAdapter
from cumcm_lab.optimization.structures.knapsack import build_knapsack_problem
from cumcm_lab.optimization.types import ObjectiveSense


class ScipyMilpEvidenceTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("scipy"), "SciPy is required")
    def test_real_scipy_milp_exposes_native_bound_gap_and_source(self) -> None:
        result = ScipyMilpAdapter().solve(
            build_knapsack_problem(
                values=[6.0, 10.0, 12.0],
                weights=[1.0, 2.0, 3.0],
                capacity=5.0,
            ),
            {},
        )

        self.assertEqual(result.objective_value, 22.0)
        self.assertEqual(result.best_bound, 22.0)
        self.assertEqual(result.relative_gap, 0.0)
        self.assertEqual(result.metadata["best_bound_source"], "scipy.mip_dual_bound")

    def test_minimize_bound_restores_internal_constant(self) -> None:
        raw = SimpleNamespace(mip_dual_bound=7.0, mip_gap=0.125, success=True)
        evidence = extract_scipy_milp_evidence(
            raw,
            objective_sense=ObjectiveSense.MINIMIZE,
            internal_constant=3.0,
            single_objective=True,
            normalized=False,
        )

        self.assertEqual(evidence.best_bound, 10.0)
        self.assertEqual(evidence.relative_gap, 0.125)
        self.assertEqual(evidence.bound_source, "scipy.mip_dual_bound")

    def test_maximize_bound_reverses_transformed_minimization_sign(self) -> None:
        raw = SimpleNamespace(mip_dual_bound=-7.0, mip_gap=0.125, success=True)
        evidence = extract_scipy_milp_evidence(
            raw,
            objective_sense=ObjectiveSense.MAXIMIZE,
            internal_constant=-3.0,
            single_objective=True,
            normalized=False,
        )

        self.assertEqual(evidence.best_bound, 10.0)
        self.assertEqual(evidence.relative_gap, 0.125)

    def test_success_without_solver_bound_is_unknown_not_incumbent(self) -> None:
        raw = SimpleNamespace(success=True, fun=-10.0)
        evidence = extract_scipy_milp_evidence(
            raw,
            objective_sense=ObjectiveSense.MAXIMIZE,
            internal_constant=0.0,
            single_objective=True,
            normalized=False,
        )

        self.assertIsNone(evidence.best_bound)
        self.assertIsNone(evidence.relative_gap)
        self.assertEqual(evidence.bound_source, "UNKNOWN")

    def test_ambiguous_weighted_or_normalized_bound_is_not_relabelled(self) -> None:
        raw = SimpleNamespace(mip_dual_bound=-7.0, mip_gap=0.2, success=True)
        evidence = extract_scipy_milp_evidence(
            raw,
            objective_sense=ObjectiveSense.MAXIMIZE,
            internal_constant=0.0,
            single_objective=False,
            normalized=True,
        )

        self.assertIsNone(evidence.best_bound)
        self.assertEqual(evidence.relative_gap, 0.2)
        self.assertEqual(evidence.bound_source, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
