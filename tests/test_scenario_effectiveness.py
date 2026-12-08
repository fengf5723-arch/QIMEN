"""Phase 2 — a scenario must prove it changed the effective inputs.

Reported defect: ±20 % demand scenarios returned an identical objective *and* an
identical variable vector while the run was still reported as a completed
scenario analysis, because demand lived in variable bounds and the scenario
machinery can only apply `constraint_rhs` / `objective_coefficients`.

These tests make "the scenario changed something" a recorded fact:
`effective_input_changed`, `applied_changes` and `unsupported_scenario_keys`.
"""

from __future__ import annotations

import unittest

from cumcm_lab.optimization.constraints import LinearConstraint
from cumcm_lab.optimization.expressions import LinearExpression
from cumcm_lab.optimization.objectives import LinearObjective
from cumcm_lab.optimization.pipeline import _scenario_rows, _sensitivity_markdown
from cumcm_lab.optimization.problem import OptimizationProblem
from cumcm_lab.optimization.types import ConstraintSense, ObjectiveSense
from cumcm_lab.optimization.variables import DecisionVariable

SOLVER_CONFIG = {"solver": "scipy", "time_limit_seconds": 10}


def demand_problem() -> OptimizationProblem:
    """A problem whose 'demand' lives in the variables' upper bounds."""

    return OptimizationProblem(
        name="demand-plan",
        question_id="Q1",
        task_type="linear_programming",
        variables=[
            DecisionVariable("x1", lower_bound=0.0, upper_bound=10.0, unit="bike"),
            DecisionVariable("x2", lower_bound=0.0, upper_bound=12.0, unit="bike"),
        ],
        objectives=[
            LinearObjective(
                name="served",
                expression=LinearExpression({"x1": 1.0, "x2": 1.0}),
                sense=ObjectiveSense.MAXIMIZE,
                unit="bike",
            )
        ],
        constraints=[
            LinearConstraint(
                name="budget",
                expression=LinearExpression({"x1": 1.0, "x2": 1.0}),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=15.0,
                unit="bike",
            )
        ],
    )


class ScenarioEffectivenessTests(unittest.TestCase):
    def test_bound_based_scenario_is_reported_as_having_no_effect(self):
        problem = demand_problem()
        scenarios = [{"name": "demand_plus_20pct", "variable_bounds": {"x1": 12.0}}]
        rows = _scenario_rows(problem, SOLVER_CONFIG, scenarios)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertFalse(row["effective_input_changed"])
        self.assertEqual(row["applied_changes"], [])
        self.assertIn("variable_bounds", row["unsupported_scenario_keys"])
        # the report must not be able to claim the scenario was analysed
        markdown = _sensitivity_markdown([], rows, [], synthetic=False)
        self.assertIn("有效输入未变的情景", markdown)
        self.assertIn("demand_plus_20pct", markdown)
        self.assertIn("unsupported_scenario_keys", markdown)

    def test_constraint_rhs_scenario_is_reported_as_effective(self):
        problem = demand_problem()
        rows = _scenario_rows(problem, SOLVER_CONFIG, [{"name": "budget_up", "constraint_rhs": {"budget": 18.0}}])
        row = rows[0]
        self.assertTrue(row["effective_input_changed"])
        self.assertEqual(row["applied_changes"], ["constraint_rhs:budget"])
        self.assertEqual(row["unsupported_scenario_keys"], [])

    def test_scenario_that_repeats_the_base_value_is_detected_as_a_no_op(self):
        problem = demand_problem()
        rows = _scenario_rows(problem, SOLVER_CONFIG, [{"name": "same_budget", "constraint_rhs": {"budget": 15.0}}])
        row = rows[0]
        self.assertEqual(row["declared_changes"], ["constraint_rhs:budget"])
        self.assertFalse(row["effective_input_changed"])

    def test_objective_coefficient_scenario_is_effective_and_recorded(self):
        problem = demand_problem()
        rows = _scenario_rows(problem, SOLVER_CONFIG, [
            {"name": "value_up", "objective_coefficients": {"x2": 3.0}},
        ])
        row = rows[0]
        self.assertTrue(row["effective_input_changed"])
        self.assertEqual(row["applied_changes"], ["objective_coefficient:x2"])

    def test_mixed_scenario_counts_only_the_applied_part(self):
        problem = demand_problem()
        rows = _scenario_rows(problem, SOLVER_CONFIG, [{
            "name": "mixed",
            "constraint_rhs": {"budget": 16.0},
            "variable_bounds": {"x1": 11.0},
        }])
        row = rows[0]
        self.assertTrue(row["effective_input_changed"])
        self.assertEqual(row["unsupported_scenario_keys"], ["variable_bounds"])
        markdown = _sensitivity_markdown([], rows, [], synthetic=False)
        self.assertIn("无法应用的情景键", markdown)


if __name__ == "__main__":
    unittest.main()
