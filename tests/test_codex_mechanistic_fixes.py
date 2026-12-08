"""Regression tests for all 6 Codex red-team mechanistic fixes (#1, #2, #7, #8, #9, #10)."""

from __future__ import annotations

import importlib.util
import json
import unittest
from fractions import Fraction
from pathlib import Path

import numpy as np

from cumcm_lab.mechanistic import (
    run_monte_carlo_experiment,
    select_discrete_optimum,
    solve_1d_advection_diffusion_reaction,
    solve_ode_verified,
)

SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None
REPO_ROOT = Path(__file__).resolve().parents[1]


class CodexMechanisticFixesTests(unittest.TestCase):
    def test_module_line_budgets(self) -> None:
        mech = REPO_ROOT / "src" / "cumcm_lab" / "mechanistic"
        self.assertLess(len((mech / "pde_simulation.py").read_text(encoding="utf-8").splitlines()), 600)
        self.assertLess(len((mech / "ode_calibration.py").read_text(encoding="utf-8").splitlines()), 600)
        self.assertLess(len((mech / "discrete_verification.py").read_text(encoding="utf-8").splitlines()), 320)

    # Bug #2: Discrete optimum exact_score_fn skipped due to IEEE-754 cancellation
    def test_bug2_discrete_exact_score_recovers_float_cancellation_winner(self) -> None:
        def fast(i: int) -> float:
            return (1e16 + float(i)) - 1e16 if i else 0.25

        def precise(i: int) -> Fraction:
            return Fraction(i) if i else Fraction(1, 4)

        self.assertEqual(fast(1), 0.0)  # Float cancellation makes candidate 1 look worse than 0.25
        res = select_discrete_optimum([0, 1], fast, exact_score_fn=precise)
        self.assertEqual(res["best_candidate"], 1)
        self.assertEqual(res["exact_best_score"], "1")
        self.assertEqual(res["exact_evaluation_scope"], "all")
        self.assertEqual(res["warnings"], [])
        json.dumps(res)

        # When len(candidates) > exact_all_threshold, scope falls back to cluster-only with explicit warning
        res_cluster = select_discrete_optimum(
            [0, 1, 2],
            lambda i: 0.25 if i == 0 else 0.0,
            exact_score_fn=lambda i: Fraction(i) if i else Fraction(1, 4),
            exact_all_threshold=2,
        )
        self.assertEqual(res_cluster["exact_evaluation_scope"], "near_tie_cluster_only")
        self.assertTrue(any("near-tie cluster" in w for w in res_cluster["warnings"]))
        json.dumps(res_cluster)

        with self.assertRaises(ValueError):
            select_discrete_optimum([0, 1], fast, exact_score_fn=precise, exact_all_threshold=-1)

    # Bug #1: PDE advection + prescribed derivative BC must include advective boundary flux
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required")
    def test_bug1_pde_advection_derivative_bc_preserves_constant_and_outflow(self) -> None:
        # Codex exact counterexample: u0 === 1, v=1, D=0.1, du/dx=0 at both ends => u(x, t) === 1
        bc = {"type": "neumann", "derivative": 0.0}
        res = solve_1d_advection_diffusion_reaction(
            lambda x: np.ones_like(x),
            n_grid=17,
            velocity=1.0,
            diffusivity=0.1,
            t_span=(0.0, 0.1),
            left_bc=bc,
            right_bc=bc,
        )
        self.assertTrue(res["verified"])
        self.assertFalse(res["conservation_check"]["insulated_zero_source"])
        self.assertLess(float(np.max(np.abs(res["u"] - 1.0))), 1e-12)
        self.assertLess(res["conservation_check"]["max_balance_residual"], 1e-12)

        # Zero-velocity derivative=0 IS an insulated zero-source system
        res_zero_v = solve_1d_advection_diffusion_reaction(
            lambda x: 1.0 + 0.3 * np.cos(np.pi * x),
            n_grid=25,
            velocity=0.0,
            diffusivity=0.1,
            t_span=(0.0, 0.1),
            left_bc=bc,
            right_bc=bc,
        )
        self.assertTrue(res_zero_v["verified"])
        self.assertTrue(res_zero_v["conservation_check"]["insulated_zero_source"])
        self.assertLess(res_zero_v["conservation_check"]["max_mass_drift"], 1e-9)

        # Prescribed total flux=0 with nonzero velocity is a closed impermeable wall (mass conserved)
        res_closed = solve_1d_advection_diffusion_reaction(
            lambda x: np.ones_like(x),
            n_grid=21,
            velocity=0.5,
            diffusivity=0.1,
            t_span=(0.0, 0.1),
            left_bc={"type": "neumann", "flux": 0.0},
            right_bc={"type": "neumann", "flux": 0.0},
        )
        self.assertTrue(res_closed["conservation_check"]["insulated_zero_source"])
        self.assertTrue(res_closed["conservation_check"]["passed"])
        self.assertLess(res_closed["conservation_check"]["max_mass_drift"], 1e-9)

        # Open outflow: left Dirichlet u(0)=1, right derivative du/dx(1)=0, positive advection velocity
        res_outflow = solve_1d_advection_diffusion_reaction(
            lambda x: np.zeros_like(x),
            n_grid=41,
            velocity=1.0,
            diffusivity=0.05,
            t_span=(0.0, 0.5),
            left_bc={"type": "dirichlet", "value": 1.0},
            right_bc={"type": "neumann", "derivative": 0.0},
        )
        self.assertTrue(res_outflow["verified"])
        self.assertLess(res_outflow["conservation_check"]["max_balance_residual"], 1e-8)
        self.assertLessEqual(float(np.max(res_outflow["u"])), 1.01)

    # Bug #7: Conservation check uses true initial mass at t_span[0], not t_eval[0]
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required")
    def test_bug7_pde_conservation_with_delayed_t_eval(self) -> None:
        res_t0 = solve_1d_advection_diffusion_reaction(
            lambda x: np.zeros_like(x),
            reaction=lambda u: np.ones_like(u),
            n_grid=9,
            t_eval=[0.0, 0.5, 1.0],
        )
        res_later = solve_1d_advection_diffusion_reaction(
            lambda x: np.zeros_like(x),
            reaction=lambda u: np.ones_like(u),
            n_grid=9,
            t_eval=[0.5, 1.0],
        )
        for res in (res_t0, res_later):
            self.assertTrue(res["verified"])
            self.assertAlmostEqual(res["conservation_check"]["initial_mass"], 0.0, places=12)
            self.assertAlmostEqual(res["conservation_check"]["final_mass"], 1.0, places=9)
            self.assertLess(res["conservation_check"]["max_balance_residual"], 1e-12)

    # Bug #8: Grid convergence disabled must NOT report passed=True or verified=True; support full_linf / both
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required")
    def test_bug8_pde_grid_check_disabled_and_metric_modes(self) -> None:
        res_off = solve_1d_advection_diffusion_reaction(
            lambda x: np.ones_like(x),
            n_grid=9,
            check_grid_convergence=False,
        )
        self.assertFalse(res_off["grid_convergence"]["checked"])
        self.assertEqual(res_off["grid_convergence"]["status"], "not_checked")
        self.assertIsNone(res_off["grid_convergence"]["passed"])
        self.assertTrue(res_off["solver_succeeded"])
        self.assertTrue(res_off["conservation_passed"])
        self.assertTrue(res_off["conservation_verified"])
        self.assertIsNone(res_off["grid_convergence_passed"])
        self.assertTrue(res_off["partial_verification"])
        self.assertFalse(res_off["verified"])

        # Metric options: full_linf and both
        for metric in ("final_l2", "full_linf", "both"):
            res_m = solve_1d_advection_diffusion_reaction(
                lambda x: np.sin(np.pi * x),
                n_grid=31,
                diffusivity=0.1,
                t_span=(0.0, 0.2),
                left_bc={"type": "dirichlet", "value": 0.0},
                right_bc={"type": "dirichlet", "value": 0.0},
                grid_check_metric=metric,
            )
            self.assertEqual(res_m["grid_convergence"]["metric"], metric)
            self.assertEqual(res_m["grid_convergence"]["status"], "passed")
            self.assertTrue(res_m["grid_convergence"]["passed"])
            self.assertTrue(res_m["verified"])

        with self.assertRaises(ValueError):
            solve_1d_advection_diffusion_reaction(
                lambda x: np.ones_like(x), n_grid=9, grid_check_metric="invalid_metric"
            )

    # Bug #9: ODE terminal event firing before first t_eval must not crash
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required")
    def test_bug9_ode_terminal_event_before_first_t_eval(self) -> None:
        def terminal(t: float, u: np.ndarray) -> float:
            return float(t - 0.2)

        terminal.terminal = True  # type: ignore[attr-defined]

        res = solve_ode_verified(
            lambda t, u: np.ones_like(u),
            (0.0, 1.0),
            [0.0],
            t_eval=[0.5, 1.0],
            events=terminal,
        )
        self.assertTrue(res["success"])
        self.assertTrue(res["verified"])
        self.assertTrue(res["event_terminated_before_t_eval"])
        self.assertIsNotNone(res["no_regular_samples_reason"])
        self.assertIn("0.2", res["no_regular_samples_reason"] or "")
        self.assertEqual(res["t"].size, 0)
        self.assertEqual(res["y"].shape, (1, 0))
        self.assertAlmostEqual(float(res["t_events"][0][0]), 0.2, places=8)
        self.assertAlmostEqual(float(res["y_events"][0][0, 0]), 0.2, places=8)
        self.assertTrue(res["tolerance_refinement"]["passed"])
        self.assertTrue(res["event_check"]["passed"])

        # Also works cleanly when invariant and check_stiffness are enabled
        res_extra = solve_ode_verified(
            lambda t, u: np.ones_like(u),
            (0.0, 1.0),
            [0.0],
            t_eval=[0.5, 1.0],
            events=terminal,
            check_stiffness=True,
            invariant=lambda t, u: u[0] - t,
        )
        self.assertTrue(res_extra["verified"])
        self.assertTrue(res_extra["event_terminated_before_t_eval"])

    # Bug #10: Monte Carlo event_direction must honor all 4 directions and reject unknown strings
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required")
    def test_bug10_monte_carlo_event_direction_strict_validation(self) -> None:
        sim = lambda u: float(u[0])
        res_lt = run_monte_carlo_experiment(
            sim, dim=1, n_replications=1000, event_threshold=0.9, event_direction="less", seed=11
        )
        res_le = run_monte_carlo_experiment(
            sim, dim=1, n_replications=1000, event_threshold=0.9, event_direction="<=", seed=11
        )
        res_gt = run_monte_carlo_experiment(
            sim, dim=1, n_replications=1000, event_threshold=0.9, event_direction="greater", seed=11
        )
        res_ge = run_monte_carlo_experiment(
            sim, dim=1, n_replications=1000, event_threshold=0.9, event_direction=">=", seed=11
        )
        self.assertGreater(res_lt["event_probability"], 0.85)
        self.assertLess(res_ge["event_probability"], 0.15)
        self.assertEqual(res_lt["event_count"] + res_ge["event_count"], 1000)
        self.assertEqual(res_le["event_count"] + res_gt["event_count"], 1000)
        self.assertEqual(res_lt["event_comparison"], "x < 0.9")
        self.assertEqual(res_le["event_comparison"], "x <= 0.9")
        self.assertEqual(res_gt["event_comparison"], "x > 0.9")
        self.assertEqual(res_ge["event_comparison"], "x >= 0.9")

        with self.assertRaises(ValueError):
            run_monte_carlo_experiment(
                sim, dim=1, n_replications=100, event_threshold=0.5, event_direction="les", seed=11
            )


if __name__ == "__main__":
    unittest.main()
