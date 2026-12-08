from __future__ import annotations

import math
import unittest

import numpy as np

from src.cumcm_lab.optimization.scipy_families import (
    solve_assignment,
    solve_nonlinear_least_squares,
    solve_ode_initial_value,
    solve_root_system,
)
from src.cumcm_lab.optimization.selection import (
    ProblemCharacteristics,
    SolverFamily,
    select_solver_family,
)
from src.cumcm_lab.optimization.validation import validate_problem_level_residual
from src.cumcm_lab.reasoning.symbolic_verifier import (
    support_monotonicity,
    verify_derivative,
    verify_equation_solution,
    verify_equivalence,
)


def _delayed_symbolic_write(path):
    import time
    from pathlib import Path
    Path(str(path) + ".started").write_text("started", encoding="utf-8")
    time.sleep(3)
    Path(path).write_text("late", encoding="utf-8")


class RealModelingV2Tests(unittest.TestCase):
    def test_mathematical_characteristics_select_solver_families(self) -> None:
        fixtures = [
            (
                ProblemCharacteristics(2, residual_structure=True, objective_count=1),
                SolverFamily.NONLINEAR_LEAST_SQUARES,
            ),
            (
                ProblemCharacteristics(2, equation_structure=True),
                SolverFamily.ROOT_SYSTEM,
            ),
            (
                ProblemCharacteristics(1, dynamics=True, initial_condition=True),
                SolverFamily.ODE_IVP,
            ),
            (
                ProblemCharacteristics(
                    2,
                    objective_structure="linear",
                    discreteness="continuous",
                    objective_count=1,
                ),
                SolverFamily.LINEAR_PROGRAM,
            ),
            (
                ProblemCharacteristics(9, special_structure="assignment"),
                SolverFamily.ASSIGNMENT,
            ),
            (
                ProblemCharacteristics(
                    3,
                    objective_structure="unknown",
                ),
                SolverFamily.UNRESOLVED,
            ),
        ]
        for profile, expected in fixtures:
            with self.subTest(expected=expected.value):
                self.assertIs(select_solver_family(profile).family, expected)

    def test_scipy_least_squares_root_ode_and_assignment_smoke(self) -> None:
        fit = solve_nonlinear_least_squares(
            lambda values: np.asarray([values[0] - 2.0, 2.0 * values[0] - 4.0]),
            [0.0],
            bounds=([-5.0], [5.0]),
        )
        self.assertTrue(fit.success)
        self.assertAlmostEqual(float(fit.x[0]), 2.0, places=7)

        root = solve_root_system(
            lambda values: np.asarray([values[0] ** 2 - 4.0]),
            [1.0],
        )
        self.assertTrue(root.success)
        self.assertLess(float(root.recomputed_residual_norm), 1e-9)

        trajectory = solve_ode_initial_value(
            lambda _time, state: [-state[0]],
            (0.0, 1.0),
            [1.0],
            t_eval=[0.0, 1.0],
        )
        self.assertTrue(trajectory.success)
        self.assertAlmostEqual(float(trajectory.y[0, -1]), math.exp(-1.0), places=7)

        rows, columns = solve_assignment(np.asarray([[3.0, 1.0], [1.0, 3.0]]))
        self.assertEqual(list(rows), [0, 1])
        self.assertEqual(list(columns), [1, 0])

    def test_symbolic_timeout_terminates_worker(self):
        import multiprocessing
        import tempfile
        import time
        from functools import partial
        from pathlib import Path
        from src.cumcm_lab.reasoning.symbolic_verifier import _run_guarded
        before = {p.pid for p in multiprocessing.active_children()}
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for i in range(3):
                path = Path(directory) / str(i)
                paths.append(path)
                result = _run_guarded("TEST", partial(_delayed_symbolic_write, path), 1.5)
                self.assertEqual(result.status, "UNRESOLVED")
                self.assertTrue(result.details["worker_exited"])
                self.assertIsNotNone(result.details["worker_exitcode"])
                self.assertTrue(Path(str(path) + ".started").exists())
                self.assertEqual({p.pid for p in multiprocessing.active_children()}, before)
            time.sleep(3.1)
            self.assertFalse(any(path.exists() for path in paths))
        self.assertEqual(verify_equivalence("x+1", "1+x").status, "VERIFIED")

    def test_symbolic_parser_accepts_only_bounded_math(self):
        from unittest.mock import patch
        from src.cumcm_lab.reasoning.symbolic_verifier import _parse, _locals
        symbols = _locals({"x": "real"})
        self.assertEqual(str(_parse("x**2 + sin(x)", symbols, 100)), "x**2 + sin(x)")
        for source in ("mystery(x)", "x.__class__", "x[0]",
                       "__import__('os').system('echo bad')"):
            with self.subTest(source=source), patch("os.system") as execute:
                with self.assertRaises(ValueError):
                    _parse(source, symbols, 100)
                execute.assert_not_called()
        for source, budget in (("1" * 129, 100), ("x+" * 9000 + "x", 100),
                               ("x+x+x", 1)):
            with self.subTest(source=source[:20]):
                result = verify_equivalence(source, "0", max_operations=budget)
                self.assertEqual(result.status, "UNRESOLVED")
                self.assertIn("SYMBOLIC_RESOURCE_LIMIT", result.message)

    def test_sympy_thin_verifier_smoke(self) -> None:
        equivalent = verify_equivalence("(x + 1)**2", "x**2 + 2*x + 1")
        correct = verify_derivative("sin(x)**2", "x", "2*sin(x)*cos(x)")
        wrong = verify_derivative("x**3", "x", "2*x")
        extraneous = verify_equation_solution(
            ["sqrt(x + 1) - (x - 1)"],
            {"x": 0},
        )
        unsupported = verify_derivative("x**2", "x", "2*x", order=3)
        monotonic = support_monotonicity(
            "x**2",
            "x",
            (0, 3),
            direction="nondecreasing",
        )

        self.assertEqual(equivalent.status, "VERIFIED")
        self.assertEqual(correct.status, "VERIFIED")
        self.assertEqual(wrong.status, "DISPROVED")
        self.assertEqual(extraneous.status, "DISPROVED")
        self.assertEqual(unsupported.status, "UNRESOLVED")
        self.assertEqual(monotonic.status, "SUPPORTED")

    def test_equation_solution_preserves_original_denominator_domain(self) -> None:
        for candidate, expected in (({"x": 0}, "DISPROVED"),
                                    ({"x": 2}, "VERIFIED"),
                                    ({"x": "y"}, "UNRESOLVED")):
            with self.subTest(candidate=candidate):
                check = verify_equation_solution(["x/x - 1"], candidate)
                self.assertEqual(check.status, expected, check)
                if expected != "VERIFIED":
                    self.assertEqual(check.details["equation"], "x/x - 1")
                    self.assertEqual(check.details["domain_condition"], "x != 0")

    def test_independent_problem_residual_rejects_solver_like_candidate(self) -> None:
        rejected = validate_problem_level_residual(
            {"x": 1.5},
            lambda candidate: [candidate["x"] ** 2 - 2.0],
            parameter_bounds={"x": (0.0, 2.0)},
            residual_tolerance=1e-8,
        )
        accepted = validate_problem_level_residual(
            {"x": math.sqrt(2.0)},
            lambda candidate: [candidate["x"] ** 2 - 2.0],
            parameter_bounds={"x": (0.0, 2.0)},
            residual_tolerance=1e-8,
        )

        self.assertFalse(rejected["passed"])
        self.assertGreater(float(rejected["residual_max"]), 0.1)
        self.assertEqual(rejected["residual_vector"], [0.25])
        self.assertTrue(accepted["passed"])
        self.assertEqual(len(accepted["residual_vector"]), 1)


if __name__ == "__main__":
    unittest.main()
