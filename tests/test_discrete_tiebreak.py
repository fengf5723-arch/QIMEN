"""Tests for float-safe discrete optimum selection and exact Fraction neighborhood verification."""

from __future__ import annotations

import json
import math
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import numpy as np

from cumcm_lab.mechanistic import (
    select_discrete_optimum,
    verify_discrete_optimum_neighborhood,
)
from cumcm_lab.optimization import scipy_families

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_overbooking_problem(
    *,
    capacity: int = 64,
    tie_limit: int = 70,
    show_prob: Fraction = Fraction(3, 4),
    fare_thousands: Fraction = Fraction(1, 2),
    fixed_cost_thousands: Fraction = Fraction(26, 1),
    exact_delta_dollars: Fraction = Fraction(0, 1),
):
    """Build an airline overbooking binomial model (2002 MCM-B style).

    With ``exact_delta_dollars == 0``, booking limits ``tie_limit`` (70) and
    ``tie_limit + 1`` (71) have mathematically identical exact rational expected
    net profit because ``E[Net(71)] - E[Net(70)] = p * (fare - B * P(S_70 >= C))``.
    """
    p = show_prob
    q = Fraction(1, 1) - p
    tail_prob = sum(
        math.comb(tie_limit, k) * (p**k) * (q ** (tie_limit - k))
        for k in range(capacity, tie_limit + 1)
    )
    delta_thousands = exact_delta_dollars / Fraction(1000, 1)
    bump_thousands = (fare_thousands - delta_thousands / p) / tail_prob

    pf = float(p)
    qf = float(q)
    ff = float(fare_thousands)
    bf = float(bump_thousands)
    cf = float(fixed_cost_thousands)

    def exact_net_dollars(limit: int) -> Fraction:
        lim = int(limit)
        total_k = Fraction(0, 1)
        for k in range(lim + 1):
            pmf = math.comb(lim, k) * (p**k) * (q ** (lim - k))
            payoff_k = fare_thousands * k - bump_thousands * max(0, k - capacity)
            total_k += pmf * payoff_k
        return Fraction(1000, 1) * (total_k - fixed_cost_thousands)

    def float_net_forward(limit: int) -> float:
        lim = int(limit)
        acc = 0.0
        for k in range(lim + 1):
            acc += math.comb(lim, k) * (pf**k) * (qf ** (lim - k)) * (ff * k - bf * max(0, k - capacity))
        return 1000.0 * (acc - cf)

    def float_net_reversed(limit: int) -> float:
        lim = int(limit)
        acc = 0.0
        for k in range(lim, -1, -1):
            acc += math.comb(lim, k) * (pf**k) * (qf ** (lim - k)) * (ff * k - bf * max(0, k - capacity))
        return 1000.0 * (acc - cf)

    return exact_net_dollars, float_net_forward, float_net_reversed


class DiscreteTieBreakTests(unittest.TestCase):
    def test_module_budgets_and_dual_package_exports(self) -> None:
        dv_path = REPO_ROOT / "src" / "cumcm_lab" / "mechanistic" / "discrete_verification.py"
        sf_path = REPO_ROOT / "src" / "cumcm_lab" / "optimization" / "scipy_families.py"
        self.assertLess(len(dv_path.read_text(encoding="utf-8").splitlines()), 320)
        self.assertLess(len(sf_path.read_text(encoding="utf-8").splitlines()), 550)

        self.assertIs(scipy_families.select_discrete_optimum, select_discrete_optimum)
        self.assertIs(
            scipy_families.verify_discrete_optimum_neighborhood,
            verify_discrete_optimum_neighborhood,
        )

    def test_overbooking_exact_tie_with_reversed_float_summation_drift(self) -> None:
        exact_fn, fwd_fn, rev_fn = _make_overbooking_problem()
        limits = list(range(60, 81))

        # 1. Exact rational truth: limit=70 and limit=71 are identically optimal.
        exact_70 = exact_fn(70)
        exact_71 = exact_fn(71)
        self.assertEqual(exact_70, exact_71)
        for other in limits:
            if other not in (70, 71):
                self.assertLess(exact_fn(other), exact_70)

        # 2. Reversed float summation drifts by +3.55e-12, flipping bare '>' from 70 to 71!
        fwd_diff = fwd_fn(71) - fwd_fn(70)
        rev_diff = rev_fn(71) - rev_fn(70)
        self.assertEqual(fwd_diff, 0.0)
        self.assertEqual(f"{rev_diff:+.2e}", "+3.55e-12")

        bare_best_fwd = limits[0]
        bare_best_rev = limits[0]
        for lim in limits[1:]:
            if fwd_fn(lim) > fwd_fn(bare_best_fwd):
                bare_best_fwd = lim
            if rev_fn(lim) > rev_fn(bare_best_rev):
                bare_best_rev = lim
        self.assertEqual(bare_best_fwd, 70)
        self.assertEqual(bare_best_rev, 71)  # The exact 2002 MCM-B float tie-breaking bug!

        # 3(a). Both float-tolerance and exact_score_fn select 70 and flag near_tie_detected=True.
        sel_tol = select_discrete_optimum(np.arange(60, 81), rev_fn, tie_break="smallest")
        self.assertEqual(sel_tol["best_candidate"], 70)
        self.assertIsInstance(sel_tol["best_candidate"], int)
        self.assertTrue(sel_tol["near_tie_detected"])
        self.assertEqual(sel_tol["near_tie_candidates"], [70, 71])
        self.assertIsNone(sel_tol["exact_best_score"])
        self.assertEqual(sel_tol["evaluated_count"], 21)
        json.dumps(sel_tol)

        sel_exact = select_discrete_optimum(
            limits,
            rev_fn,
            tie_break="smallest",
            exact_score_fn=exact_fn,
        )
        self.assertEqual(sel_exact["best_candidate"], 70)
        self.assertTrue(sel_exact["near_tie_detected"])
        self.assertEqual(sel_exact["near_tie_candidates"], [70, 71])
        self.assertEqual(sel_exact["exact_best_score"], str(exact_70))
        json.dumps(sel_exact)

        # Tie-break direction rules ('largest' and 'first') are respected deterministically.
        sel_largest = select_discrete_optimum(limits, rev_fn, tie_break="largest", exact_score_fn=exact_fn)
        self.assertEqual(sel_largest["best_candidate"], 71)
        sel_first_desc = select_discrete_optimum(
            list(reversed(limits)), rev_fn, tie_break="first", exact_score_fn=exact_fn
        )
        self.assertEqual(sel_first_desc["best_candidate"], 71)

        # 3(c). Neighborhood verification catches wrong tie-break 71 -> verified=False, recommended=70.
        audit_wrong = verify_discrete_optimum_neighborhood(
            71,
            rev_fn,
            candidates=limits,
            tie_break="smallest",
            exact_score_fn=exact_fn,
        )
        self.assertFalse(audit_wrong["verified"])
        self.assertEqual(audit_wrong["recommended_candidate"], 70)
        self.assertIn("Tie-break violation", audit_wrong["discrepancy_reason"] or "")
        self.assertEqual(audit_wrong["max_neighbor_advantage"], 0.0)
        self.assertTrue(audit_wrong["near_tie_warning"])
        json.dumps(audit_wrong)

        # Even without exact_score_fn, relative float tolerance catches 71 -> 70.
        audit_wrong_float = verify_discrete_optimum_neighborhood(
            71,
            rev_fn,
            candidates=limits,
            tie_break="smallest",
        )
        self.assertFalse(audit_wrong_float["verified"])
        self.assertEqual(audit_wrong_float["recommended_candidate"], 70)

        # Auditing the valid choice 70 passes cleanly while surfacing near_tie_warning.
        audit_ok = verify_discrete_optimum_neighborhood(
            70,
            rev_fn,
            candidates=limits,
            tie_break="smallest",
            exact_score_fn=exact_fn,
        )
        self.assertTrue(audit_ok["verified"])
        self.assertEqual(audit_ok["recommended_candidate"], 70)
        self.assertIsNone(audit_ok["discrepancy_reason"])
        self.assertTrue(audit_ok["near_tie_warning"])

    def test_exact_score_distinguishes_subtle_1e_minus_10_improvement_from_float_noise(self) -> None:
        # 3(b). 71 is genuinely strictly better than 70 by +1e-10 in exact Fraction,
        # which sits below both a sloppy 1e-9 tolerance and rel_tol*26086 (~2.6e-8)!
        subtle_delta = Fraction(1, 10**10)
        exact_fn, _, rev_fn = _make_overbooking_problem(exact_delta_dollars=subtle_delta)
        limits = list(range(65, 76))

        self.assertEqual(exact_fn(71) - exact_fn(70), subtle_delta)

        # Sloppy 1e-9 float tolerance (without exact_score_fn) cannot resolve 1e-10 and picks 70.
        sloppy_float = select_discrete_optimum(
            limits,
            rev_fn,
            tie_break="smallest",
            rel_tol=1e-9,
            abs_tol=1e-9,
        )
        self.assertTrue(sloppy_float["near_tie_detected"])
        self.assertEqual(sloppy_float["best_candidate"], 70)

        # Passing exact_score_fn resolves the near-tie cluster BEFORE tie_break='smallest' and picks 71!
        resolved = select_discrete_optimum(
            limits,
            rev_fn,
            tie_break="smallest",
            rel_tol=1e-9,
            abs_tol=1e-9,
            exact_score_fn=exact_fn,
        )
        self.assertTrue(resolved["near_tie_detected"])
        self.assertEqual(resolved["best_candidate"], 71)
        self.assertEqual(resolved["exact_best_score"], str(exact_fn(71)))

        # Neighborhood verification also flags 70 as strictly suboptimal against 71.
        audit_70 = verify_discrete_optimum_neighborhood(
            70,
            rev_fn,
            candidates=limits,
            tie_break="smallest",
            rel_tol=1e-9,
            exact_score_fn=exact_fn,
        )
        self.assertFalse(audit_70["verified"])
        self.assertEqual(audit_70["recommended_candidate"], 71)
        self.assertIn("Strict sub-optimality", audit_70["discrepancy_reason"] or "")
        self.assertAlmostEqual(audit_70["max_neighbor_advantage"], 1e-10, places=18)

    def test_minimization_decimal_boundary_clamping_and_validation_guards(self) -> None:
        # Minimization with Decimal exact scores and boundary intersection at candidate=0.
        exact_costs = {
            0: Decimal("100.000000000000"),
            1: Decimal("100.000000000000"),
            2: Decimal("101.5"),
            3: Decimal("104.0"),
        }
        noisy_costs = {0: 100.0 + 2e-13, 1: 100.0, 2: 101.5, 3: 104.0}

        sel_min = select_discrete_optimum(
            [0, 1, 2, 3],
            lambda k: noisy_costs[k],
            sense="minimize",
            tie_break="smallest",
            exact_score_fn=lambda k: exact_costs[k],
        )
        self.assertEqual(sel_min["best_candidate"], 0)
        self.assertTrue(sel_min["near_tie_detected"])

        # Boundary clamping: proposed=0 with candidates=[0,1,2,3] never probes negative -1, -2.
        probed: list[int] = []

        def tracked_cost(k: int) -> float:
            if k < 0:
                raise AssertionError("Neighborhood audit probed out-of-domain negative candidate!")
            probed.append(k)
            return noisy_costs[k]

        audit_min = verify_discrete_optimum_neighborhood(
            0,
            tracked_cost,
            candidates=[0, 1, 2, 3],
            radius=2,
            sense="minimize",
            tie_break="smallest",
            exact_score_fn=lambda k: exact_costs[k],
        )
        self.assertTrue(audit_min["verified"])
        self.assertEqual(probed, [0, 1, 2])

        # Out-of-domain candidate is rejected cleanly.
        out_audit = verify_discrete_optimum_neighborhood(
            5,
            lambda k: float((k - 2) ** 2),
            candidates=[0, 1, 2, 3],
            sense="minimize",
        )
        self.assertFalse(out_audit["verified"])
        self.assertEqual(out_audit["recommended_candidate"], 2)
        self.assertIn("outside", out_audit["discrepancy_reason"] or "")

        # Type and value guards.
        with self.assertRaises(TypeError):
            select_discrete_optimum([1, 2], lambda _: 1.0, exact_score_fn=lambda _: 1.0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            select_discrete_optimum([], lambda _: 1.0)
        with self.assertRaises(ValueError):
            select_discrete_optimum([1], lambda _: float("nan"))
        with self.assertRaises(ValueError):
            verify_discrete_optimum_neighborhood(1, lambda _: 1.0, radius=0)


if __name__ == "__main__":
    unittest.main()
