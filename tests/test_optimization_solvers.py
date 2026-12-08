from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

from src.cumcm_lab.optimization.constraints import LinearConstraint
from src.cumcm_lab.optimization.expressions import LinearExpression
from src.cumcm_lab.optimization.objectives import LinearObjective
from src.cumcm_lab.optimization.problem import OptimizationProblem
from src.cumcm_lab.optimization.selection import select_solver
from src.cumcm_lab.optimization.solvers.base import SolverCapability
from src.cumcm_lab.optimization.solvers.enumeration import EnumerationAdapter
from src.cumcm_lab.optimization.solvers.scipy_adapter import ScipyLinprogAdapter
from src.cumcm_lab.optimization.structures.knapsack import build_knapsack_problem
from src.cumcm_lab.optimization.types import (
    ConstraintSense,
    ObjectiveSense,
    OptimizationStatus,
    SolveResult,
)
from src.cumcm_lab.optimization.validation import (
    diagnose_infeasibility,
    validate_solution,
)
from src.cumcm_lab.optimization.variables import DecisionVariable


SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None
ROOT = Path(__file__).resolve().parents[1]


def _known_lp() -> OptimizationProblem:
    return OptimizationProblem(
        name="known-lp",
        question_id="Q1",
        task_type="linear_programming",
        variables=[
            DecisionVariable("x", lower_bound=0.0, unit="unit"),
            DecisionVariable("y", lower_bound=0.0, unit="unit"),
        ],
        objectives=[
            LinearObjective(
                "cost",
                LinearExpression({"x": 1.0, "y": 1.0}),
                ObjectiveSense.MINIMIZE,
                unit="currency",
            )
        ],
        constraints=[
            LinearConstraint(
                "demand_a",
                LinearExpression({"x": 1.0, "y": 2.0}),
                ConstraintSense.GREATER_EQUAL,
                4.0,
                unit="unit",
            ),
            LinearConstraint(
                "demand_b",
                LinearExpression({"x": 4.0, "y": 2.0}),
                ConstraintSense.GREATER_EQUAL,
                12.0,
                unit="unit",
            ),
        ],
    )


class OptimizationSolverTests(unittest.TestCase):
    def test_solver_selection_import_is_order_independent(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from src.cumcm_lab.optimization.selection "
                    "import select_solver; assert callable(select_solver)"
                ),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for the real LP adapter test")
    def test_scipy_lp_finds_known_optimum(self) -> None:
        problem = _known_lp()
        result = ScipyLinprogAdapter().solve(problem, {})

        self.assertIs(result.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(result.has_feasible_solution)
        self.assertTrue(result.proven_optimal)
        self.assertAlmostEqual(result.values["x"], 8.0 / 3.0, places=6)
        self.assertAlmostEqual(result.values["y"], 2.0 / 3.0, places=6)
        self.assertAlmostEqual(result.objective_value or 0.0, 10.0 / 3.0, places=6)
        self.assertTrue(
            validate_solution(
                problem,
                result.values,
                reported_objective=result.objective_value,
            ).feasible
        )

    def test_small_binary_knapsack_is_proven_optimal_by_enumeration(self) -> None:
        problem = build_knapsack_problem(
            values=[6.0, 10.0, 12.0],
            weights=[1.0, 2.0, 3.0],
            capacity=5.0,
        )
        result = EnumerationAdapter().solve(
            problem,
            {"enumeration_limit": 100},
        )

        self.assertIs(result.status, OptimizationStatus.OPTIMAL)
        self.assertTrue(result.proven_optimal)
        self.assertEqual(result.values, {"x_i0": 0.0, "x_i1": 1.0, "x_i2": 1.0})
        self.assertEqual(result.objective_value, 22.0)
        self.assertEqual(result.best_bound, 22.0)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for status mapping tests")
    def test_infeasible_and_unbounded_lp_return_no_values(self) -> None:
        infeasible = OptimizationProblem(
            name="infeasible",
            question_id="Q1",
            task_type="linear_programming",
            variables=[DecisionVariable("x", lower_bound=None, upper_bound=None)],
            objectives=[
                LinearObjective(
                    "cost",
                    LinearExpression({"x": 1.0}),
                    ObjectiveSense.MINIMIZE,
                )
            ],
            constraints=[
                LinearConstraint(
                    "lower",
                    LinearExpression({"x": 1.0}),
                    ConstraintSense.GREATER_EQUAL,
                    1.0,
                ),
                LinearConstraint(
                    "upper",
                    LinearExpression({"x": 1.0}),
                    ConstraintSense.LESS_EQUAL,
                    0.0,
                ),
            ],
        )
        infeasible_result = ScipyLinprogAdapter().solve(infeasible, {})
        self.assertIs(infeasible_result.status, OptimizationStatus.INFEASIBLE)
        self.assertEqual(infeasible_result.values, {})
        self.assertIsNone(infeasible_result.objective_value)
        self.assertFalse(infeasible_result.has_feasible_solution)
        diagnostic = diagnose_infeasibility(infeasible)
        conflicts = [
            item
            for item in diagnostic["findings"]
            if item["kind"] == "single_variable_constraint_conflict"
        ]
        self.assertEqual(len(conflicts), 1)
        self.assertIn("lower", conflicts[0]["message"])
        self.assertIn("upper", conflicts[0]["message"])

        unbounded = OptimizationProblem(
            name="unbounded",
            question_id="Q1",
            task_type="linear_programming",
            variables=[DecisionVariable("x", lower_bound=0.0, upper_bound=None)],
            objectives=[
                LinearObjective(
                    "profit",
                    LinearExpression({"x": 1.0}),
                    ObjectiveSense.MAXIMIZE,
                )
            ],
            constraints=[],
        )
        unbounded_result = ScipyLinprogAdapter().solve(unbounded, {})
        self.assertIs(unbounded_result.status, OptimizationStatus.UNBOUNDED)
        self.assertEqual(unbounded_result.values, {})
        self.assertIsNone(unbounded_result.objective_value)
        self.assertFalse(unbounded_result.proven_optimal)

    def test_unavailable_requested_solver_has_transparent_fallback(self) -> None:
        unavailable = SolverCapability(
            name="gurobi",
            available=False,
            installed=False,
            version=None,
            supports_lp=True,
            supports_mip=True,
            commercial=True,
            adapter_implemented=False,
            reason="not installed",
        )
        available = SolverCapability(
            name="scipy_highs",
            available=True,
            installed=True,
            version="test",
            supports_lp=True,
            supports_mip=False,
            adapter_implemented=True,
        )
        decision = select_solver(
            _known_lp(),
            {
                "preferred": "gurobi",
                "allow_fallback": True,
                "allow_commercial": False,
            },
            capabilities={"gurobi": unavailable, "scipy_highs": available},
        )

        self.assertEqual(decision.requested, "gurobi")
        self.assertEqual(decision.selected, "scipy_highs")
        self.assertTrue(decision.fallback_used)
        gurobi_evidence = next(
            item for item in decision.considered if item["name"] == "gurobi"
        )
        self.assertFalse(gurobi_evidence["accepted"])
        self.assertIn("commercial", gurobi_evidence["reason"])

    def test_time_limit_status_never_implies_proven_optimal(self) -> None:
        result = SolveResult(
            status=OptimizationStatus.TIME_LIMIT,
            solver_name="test_solver",
            solver_version="1",
            raw_status="time limit with incumbent",
            values={"x": 1.0},
            objective_value=1.0,
            best_bound=0.5,
            relative_gap=0.5,
            has_feasible_solution=True,
            proven_optimal=False,
        )

        payload = result.to_dict()
        self.assertEqual(payload["status"], "time_limit")
        self.assertTrue(payload["has_feasible_solution"])
        self.assertFalse(payload["proven_optimal"])
        self.assertNotEqual(payload["status"], "optimal")


if __name__ == "__main__":
    unittest.main()
