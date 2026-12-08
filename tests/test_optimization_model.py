from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.optimization.config import load_optimization_config
from src.cumcm_lab.optimization.constraints import LinearConstraint
from src.cumcm_lab.optimization.expressions import LinearExpression
from src.cumcm_lab.optimization.multiobjective import (
    non_dominated_indices,
    normalize_weights,
)
from src.cumcm_lab.optimization.objectives import LinearObjective
from src.cumcm_lab.optimization.problem import OptimizationProblem
from src.cumcm_lab.optimization.scaling import audit_optimization_problem
from src.cumcm_lab.optimization.types import (
    ConstraintSense,
    ObjectiveSense,
    VariableType,
)
from src.cumcm_lab.optimization.validation import validate_solution
from src.cumcm_lab.optimization.variables import DecisionVariable


ROOT = Path(__file__).resolve().parents[1]


def _residual_problem() -> OptimizationProblem:
    return OptimizationProblem(
        name="residual-check",
        question_id="Q1",
        task_type="linear_programming",
        variables=[
            DecisionVariable(
                "x",
                lower_bound=0.0,
                upper_bound=10.0,
                unit="unit",
            ),
            DecisionVariable(
                "y",
                lower_bound=0.0,
                upper_bound=10.0,
                unit="unit",
            ),
        ],
        objectives=[
            LinearObjective(
                name="cost",
                expression=LinearExpression({"x": 2.0, "y": 1.0}, constant=5.0),
                sense=ObjectiveSense.MINIMIZE,
                unit="currency",
            )
        ],
        constraints=[
            LinearConstraint(
                name="balance",
                expression=LinearExpression({"x": 1.0, "y": 1.0}),
                sense=ConstraintSense.EQUAL,
                rhs=3.0,
                unit="unit",
            ),
            LinearConstraint(
                name="x_cap",
                expression=LinearExpression({"x": 1.0}),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=2.0,
                unit="unit",
            ),
            LinearConstraint(
                name="y_floor",
                expression=LinearExpression({"y": 1.0}),
                sense=ConstraintSense.GREATER_EQUAL,
                rhs=1.0,
                unit="unit",
            ),
        ],
    )


class OptimizationModelTests(unittest.TestCase):
    def test_variable_bounds_and_discrete_domains_are_enforced(self) -> None:
        with self.assertRaisesRegex(ValueError, "lower_bound > upper_bound"):
            DecisionVariable("bad", lower_bound=2.0, upper_bound=1.0)
        with self.assertRaisesRegex(ValueError, "cannot exceed one"):
            DecisionVariable(
                "bad_binary",
                variable_type=VariableType.BINARY,
                upper_bound=2.0,
            )

        problem = OptimizationProblem(
            name="domains",
            question_id="Q1",
            task_type="mixed_integer_programming",
            variables=[
                DecisionVariable("continuous", lower_bound=0.0, upper_bound=1.0),
                DecisionVariable(
                    "integer",
                    variable_type=VariableType.INTEGER,
                    lower_bound=0.0,
                    upper_bound=3.0,
                ),
                DecisionVariable(
                    "binary",
                    variable_type=VariableType.BINARY,
                    lower_bound=0.0,
                    upper_bound=1.0,
                ),
            ],
            objectives=[
                LinearObjective(
                    "cost",
                    LinearExpression(
                        {"continuous": 1.0, "integer": 1.0, "binary": 1.0}
                    ),
                    ObjectiveSense.MINIMIZE,
                )
            ],
            constraints=[],
        )
        report = validate_solution(
            problem,
            {"continuous": 1.2, "integer": 1.25, "binary": 0.5},
        )

        self.assertFalse(report.feasible)
        self.assertAlmostEqual(report.maximum_bound_violation, 0.2)
        self.assertAlmostEqual(report.maximum_integrality_violation, 0.5)
        checks = {item["name"]: item for item in report.variable_checks}
        self.assertFalse(checks["continuous"]["passed"])
        self.assertFalse(checks["integer"]["passed"])
        self.assertFalse(checks["binary"]["passed"])

    def test_equality_and_inequality_residuals_are_recalculated(self) -> None:
        problem = _residual_problem()
        valid = validate_solution(problem, {"x": 2.0, "y": 1.0})
        self.assertTrue(valid.feasible)
        checks = {item["name"]: item for item in valid.constraint_checks}
        self.assertAlmostEqual(checks["balance"]["violation"], 0.0)
        self.assertAlmostEqual(checks["x_cap"]["slack"], 0.0)
        self.assertAlmostEqual(checks["y_floor"]["slack"], 0.0)

        invalid = validate_solution(problem, {"x": 2.5, "y": 0.5})
        self.assertFalse(invalid.feasible)
        self.assertAlmostEqual(invalid.maximum_constraint_violation, 0.5)
        self.assertIn("constraint:x_cap", invalid.hard_constraint_violations)
        self.assertIn("constraint:y_floor", invalid.hard_constraint_violations)

    def test_objective_is_recalculated_independently(self) -> None:
        problem = _residual_problem()
        report = validate_solution(
            problem,
            {"x": 2.0, "y": 1.0},
            reported_objective=9.0,
        )

        self.assertEqual(report.objective_value_recalculated, 10.0)
        self.assertEqual(report.objective_recalculation_error, 1.0)
        self.assertFalse(report.feasible)
        self.assertIn("objective_recalculation", report.hard_constraint_violations)

    def test_objective_values_must_be_finite(self) -> None:
        problem = _residual_problem()
        for reported in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(reported=reported):
                report = validate_solution(
                    problem, {"x": 2.0, "y": 1.0}, reported_objective=reported,
                )
                self.assertFalse(report.feasible)
                self.assertIn("objective_nonfinite:reported", report.hard_constraint_violations)
        valid = validate_solution(problem, {"x": 2.0, "y": 1.0}, reported_objective=10.0)
        self.assertTrue(valid.feasible)
        self.assertEqual(valid.objective_recalculation_error, 0.0)
        self.assertEqual(valid.hard_constraint_violations, [])

        # Finite coefficients and decisions can still overflow during recomputation.
        for coefficients in ({"x": 1.5e308}, {"x": -1.5e308},
                             {"x": 1.5e308, "y": -1.5e308}):
            with self.subTest(coefficients=coefficients):
                problem.objectives = [LinearObjective(
                    "cost", LinearExpression(coefficients), ObjectiveSense.MINIMIZE,
                )]
                report = validate_solution(
                    problem, {"x": 1.5, "y": 1.5}, reported_objective=0.0,
                )
                self.assertFalse(report.feasible)
                self.assertIn("objective_nonfinite:recalculated", report.hard_constraint_violations)

    def test_big_m_without_basis_and_large_big_m_are_warned(self) -> None:
        problem = OptimizationProblem(
            name="big-m-audit",
            question_id="Q1",
            task_type="mixed_integer_programming",
            variables=[
                DecisionVariable(
                    "x",
                    variable_type=VariableType.BINARY,
                    unit="selection",
                )
            ],
            objectives=[
                LinearObjective(
                    "cost",
                    LinearExpression({"x": 1.0}),
                    ObjectiveSense.MINIMIZE,
                    unit="currency",
                )
            ],
            constraints=[
                LinearConstraint(
                    name="activation",
                    expression=LinearExpression({"x": 1.0}),
                    sense=ConstraintSense.LESS_EQUAL,
                    rhs=1.0,
                    unit="selection",
                    big_m=10_000_000.0,
                )
            ],
        )
        audit = audit_optimization_problem(problem)
        codes = {issue["code"] for issue in audit["issues"]}

        self.assertIn("big_m_without_basis", codes)
        self.assertIn("large_big_m", codes)
        self.assertGreaterEqual(audit["severity_counts"]["warning"], 2)

    def test_weight_normalization_and_pareto_filtering(self) -> None:
        weights = normalize_weights([2.0, 1.0, 1.0])
        self.assertEqual(weights, [0.5, 0.25, 0.25])
        mapped = normalize_weights({"cost": 3.0, "quality": 1.0})
        self.assertEqual(mapped, {"cost": 0.75, "quality": 0.25})
        with self.assertRaisesRegex(ValueError, "positive sum"):
            normalize_weights([0.0, 0.0])

        points = [[1.0, 5.0], [2.0, 6.0], [0.0, 8.0], [3.0, 4.0]]
        self.assertEqual(
            non_dominated_indices(points, ["minimize", "minimize"]),
            [0, 2, 3],
        )
        mixed = [[1.0, 5.0], [2.0, 4.0], [0.0, 3.0]]
        self.assertEqual(
            non_dominated_indices(mixed, ["minimize", "maximize"]),
            [0, 2],
        )

    def test_closed_loop_config_requires_baseline_and_analysis_evidence(self) -> None:
        source = ROOT / "evals/fixtures/optimization/fixture-a-linear-production.json"
        schema = ROOT / "schemas/optimization-config.schema.json"
        for field, message in (
            ("baseline", "baseline.enabled"),
            ("analysis", "sensitivity or scenario"),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary:
                config = json.loads(source.read_text(encoding="utf-8"))
                if field == "baseline":
                    config["baseline"]["enabled"] = False
                else:
                    config["analysis"]["sensitivity"] = False
                    config["analysis"]["scenarios"] = []
                path = Path(temporary) / "optimization-config.json"
                path.write_text(json.dumps(config), encoding="utf-8")

                with self.assertRaisesRegex(ValueError, message):
                    load_optimization_config(path, schema)

    def test_multiobjective_validation_sense_alignment_and_zero_perturbation_signature(self) -> None:
        from src.cumcm_lab.optimization.pipeline import _scenario_signature

        problem = OptimizationProblem(
            name="multi-sense",
            question_id="Q1",
            task_type="linear_programming",
            variables=[
                DecisionVariable("x", VariableType.CONTINUOUS, lower_bound=1.0, upper_bound=5.0),
                DecisionVariable("y", VariableType.CONTINUOUS, lower_bound=1.0, upper_bound=5.0),
            ],
            objectives=[
                LinearObjective("cost", LinearExpression({"x": 2.0}), ObjectiveSense.MINIMIZE, weight=0.6),
                LinearObjective("profit", LinearExpression({"y": 3.0}), ObjectiveSense.MAXIMIZE, weight=0.4),
            ],
            constraints=[],
        )
        candidate = {"x": 1.0, "y": 5.0}
        combined = problem.objective_value(candidate)
        self.assertAlmostEqual(combined, 0.6 * 2.0 - 0.4 * 15.0)
        report = validate_solution(problem, candidate, reported_objective=combined)
        self.assertTrue(report.feasible)
        self.assertAlmostEqual(report.objective_value_recalculated or 0.0, combined)

        perturbed_zero = problem.with_perturbations(objective_coefficients={"cost": {"y": 0.0}})
        self.assertEqual(_scenario_signature(problem), _scenario_signature(perturbed_zero))

        from src.cumcm_lab.optimization.solvers import solve

        int_problem = OptimizationProblem(
            name="multi-sense-int",
            question_id="Q1",
            task_type="multiobjective",
            variables=[
                DecisionVariable("x", VariableType.INTEGER, lower_bound=1.0, upper_bound=5.0),
                DecisionVariable("y", VariableType.INTEGER, lower_bound=1.0, upper_bound=5.0),
            ],
            objectives=[
                LinearObjective("cost", LinearExpression({"x": 2.0}), ObjectiveSense.MINIMIZE, weight=0.5),
                LinearObjective("profit", LinearExpression({"y": 3.0}), ObjectiveSense.MAXIMIZE, weight=0.5),
            ],
            constraints=[
                LinearConstraint("cap", LinearExpression({"x": 1.0, "y": 1.0}), ConstraintSense.LESS_EQUAL, 6.0),
            ],
        )
        custom_weights = [0.2, 0.8]
        for solver_name in ("scipy_milp", "enumeration", "baseline"):
            with self.subTest(solver=solver_name):
                res, _ = solve(
                    int_problem,
                    {"preferred": solver_name, "allow_fallback": False, "baseline_method": "random_search"},
                    weights=custom_weights,
                )
                self.assertEqual(res.metadata.get("objective_weights"), custom_weights)
                rep = validate_solution(
                    int_problem,
                    res.values,
                    reported_objective=res.objective_value,
                    weights=res.metadata.get("objective_weights"),
                )
                self.assertTrue(rep.feasible)
                self.assertAlmostEqual(rep.objective_recalculation_error or 0.0, 0.0)


if __name__ == "__main__":
    unittest.main()
