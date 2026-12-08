"""Feasible initialization keeps the scientific model and rejected baseline intact."""
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import patch

from cumcm_lab.optimization import recovery
from cumcm_lab.optimization.baselines import run_baseline
from cumcm_lab.optimization.constraints import LinearConstraint
from cumcm_lab.optimization.expressions import LinearExpression
from cumcm_lab.optimization.objectives import LinearObjective
from cumcm_lab.optimization.problem import OptimizationProblem
from cumcm_lab.optimization.types import (
    ConstraintSense, ObjectiveSense, OptimizationStatus, SolveResult, VariableType,
)
from cumcm_lab.optimization.validation import validate_solution
from cumcm_lab.optimization.variables import DecisionVariable

SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None


def _problem(*, integer=False, impossible=False):
    return OptimizationProblem(
        name="unfamiliar_linear_model", question_id="Q1", task_type="linear_program",
        variables=[
            DecisionVariable("x", VariableType.INTEGER if integer else VariableType.CONTINUOUS, 0, 3),
            DecisionVariable("y", VariableType.BINARY if integer else VariableType.CONTINUOUS, 0, 1 if integer else 3),
        ],
        objectives=[LinearObjective("cost", LinearExpression({"x": 2.0, "y": 1.0}, 7.0), ObjectiveSense.MINIMIZE)],
        constraints=[LinearConstraint(
            "demand", LinearExpression({"x": 1.0, "y": 1.0}),
            ConstraintSense.GREATER_EQUAL, 9.0 if impossible else 4.0,
        )],
        metadata={"scientific_definition": {"data": [4.0, 3.0]}},
    )


def _baseline(problem):
    return run_baseline(problem, {"method": "explicit", "values": {"x": 0.0, "y": 0.0}})


def _receipt(*, values=None, status=OptimizationStatus.OPTIMAL, objective=0.0, solver="scipy_highs"):
    return SolveResult(
        status=status, solver_name=solver, solver_version="test", raw_status="original_zero_status",
        values={"x": 3.0, "y": 3.0} if values is None else values,
        objective_value=objective, best_bound=0.0, absolute_gap=0.0, relative_gap=0.0,
        has_feasible_solution=True, proven_optimal=True,
    )


class FeasibilityRecoveryTests(unittest.TestCase):
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_real_lp_recovers_and_keeps_rejected_baseline(self):
        problem = _problem()
        baseline = _baseline(problem)
        original = copy.deepcopy(asdict(problem))
        baseline_original = copy.deepcopy(baseline.to_dict())
        result, record = recovery.recover_feasible_initialization(
            problem, baseline, {"preferred": "scipy_highs", "allow_fallback": False}
        )
        self.assertTrue(record["success"])
        self.assertTrue(validate_solution(problem, result.values, reported_objective=result.objective_value).feasible)
        self.assertEqual(result.status, OptimizationStatus.FEASIBLE)
        self.assertFalse(result.proven_optimal)
        self.assertIsNone(result.best_bound)
        self.assertEqual(record["configured_baseline"]["objective_arithmetic_value"], 7.0)
        self.assertFalse(record["configured_baseline"]["valid_for_comparison"])
        self.assertEqual(record["configured_baseline"]["violations"], ["constraint:demand"])
        self.assertEqual(asdict(problem), original)
        self.assertEqual(baseline.to_dict(), baseline_original)
        self.assertEqual(record["solve_invocations"], 1)
        json.dumps(record, allow_nan=False)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_real_milp_keeps_integer_and_binary_domains(self):
        problem = _problem(integer=True)
        result, record = recovery.recover_feasible_initialization(
            problem, _baseline(problem), {"preferred": "scipy_milp", "allow_fallback": False}
        )
        self.assertTrue(record["success"])
        self.assertEqual(result.values, {"x": 3.0, "y": 1.0})
        self.assertEqual(result.objective_value, 14.0)
        self.assertEqual(record["original_problem"]["variables"], record["feasibility_problem"]["variables"])
        self.assertEqual(record["original_problem"]["constraints"], record["feasibility_problem"]["constraints"])
        self.assertEqual(record["solver_result"]["objective_value"], 0.0)
        self.assertFalse(result.proven_optimal)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_original_infeasibility_returns_failure_evidence(self):
        problem = _problem(impossible=True)
        result, record = recovery.recover_feasible_initialization(
            problem, _baseline(problem), {"preferred": "scipy_highs", "allow_fallback": False}
        )
        self.assertFalse(record["success"])
        self.assertEqual(result.status, OptimizationStatus.INFEASIBLE)
        self.assertFalse(result.has_feasible_solution)
        self.assertEqual(record["solver_result"]["status"], "infeasible")
        self.assertEqual(record["solve_invocations"], 1)
        self.assertIsNone(result.objective_value)

    def test_zero_optimality_is_not_original_objective_optimality(self):
        problem = _problem()
        raw = _receipt()
        with patch.object(recovery, "solve", return_value=(raw, {"selected": "scipy_highs"})) as solver:
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
        solver.assert_called_once()
        copied, _ = solver.call_args.args
        self.assertIsNot(copied, problem)
        self.assertEqual(copied.primary_objective.expression.coefficients, {})
        self.assertEqual(copied.primary_objective.expression.constant, 0.0)
        self.assertEqual(copied.primary_objective.sense, ObjectiveSense.MINIMIZE)
        original = copy.deepcopy(asdict(problem))
        transformed = copy.deepcopy(asdict(copied))
        original.pop("objectives")
        transformed.pop("objectives")
        self.assertEqual(original, transformed)
        self.assertEqual(result.objective_value, 16.0)
        self.assertGreater(result.objective_value, problem.primary_objective.value({"x": 1.0, "y": 3.0}))
        self.assertEqual(result.status, OptimizationStatus.FEASIBLE)
        self.assertFalse(result.proven_optimal)
        self.assertTrue(record["solver_result"]["proven_optimal"])
        for attribute in ("best_bound", "absolute_gap", "relative_gap"):
            self.assertIsNone(getattr(result, attribute))
        self.assertEqual(result.dual_values, {})

    def test_time_limit_with_verified_point_is_usable_and_raw_status_retained(self):
        problem = _problem()
        raw = _receipt(status=OptimizationStatus.TIME_LIMIT, objective=None)
        raw.has_feasible_solution = False
        with patch.object(recovery, "solve", return_value=(raw, {"selected": "scipy_highs"})):
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
        self.assertTrue(record["success"])
        self.assertEqual(result.status, OptimizationStatus.FEASIBLE)
        self.assertEqual(record["solver_result"]["status"], "time_limit")
        self.assertFalse(record["solver_result"]["has_feasible_solution"])
        self.assertFalse(result.proven_optimal)

    def test_timeout_without_point_and_unavailable_preserve_failure_status(self):
        problem = _problem()
        for status in (OptimizationStatus.TIME_LIMIT, OptimizationStatus.SOLVER_UNAVAILABLE):
            with self.subTest(status=status):
                raw = _receipt(values={}, status=status)
                with patch.object(recovery, "solve", return_value=(raw, {"selected": "scipy_highs"})):
                    result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
                self.assertEqual(result.status, status)
                self.assertFalse(record["success"])
                self.assertEqual(record["solver_result"]["values"], {})
                self.assertFalse(result.has_feasible_solution)

    def test_invalid_points_objectives_and_statuses_do_not_pass(self):
        problem = _problem()
        invalid = [
            _receipt(values={"x": 0.0, "y": 0.0}),
            _receipt(values={"x": 3.0}),
            _receipt(values={"x": float("nan"), "y": 3.0}),
            _receipt(values={"x": "3", "y": 3.0}),
            _receipt(objective=12.0),
            _receipt(status=OptimizationStatus.INFEASIBLE),
        ]
        for raw in invalid:
            with self.subTest(raw=raw.to_dict()):
                with patch.object(recovery, "solve", return_value=(raw, {"selected": "scipy_highs"})):
                    result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
                self.assertFalse(record["success"])
                self.assertFalse(result.has_feasible_solution)
                self.assertIsNone(result.objective_value)
                json.dumps(record, allow_nan=False)

    def test_baseline_fallback_is_never_executed(self):
        problem = _problem()
        preflight = SimpleNamespace(to_dict=lambda: {"selected": "baseline", "requested": "auto"})
        with patch.object(recovery, "select_solver", return_value=preflight), patch.object(recovery, "solve") as solver:
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "baseline"})
        solver.assert_not_called()
        self.assertEqual(result.status, OptimizationStatus.SOLVER_UNAVAILABLE)
        self.assertEqual(record["solve_invocations"], 0)
        self.assertEqual(record["failure_reason"], "baseline_fallback_forbidden")
        self.assertEqual(record["solver_config"]["preferred"], "auto")

    def test_baseline_receipt_is_rejected_even_with_a_feasible_point(self):
        problem = _problem()
        with patch.object(recovery, "solve", return_value=(_receipt(solver="baseline:greedy"), {"selected": "baseline"})):
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
        self.assertFalse(record["success"])
        self.assertEqual(result.status, OptimizationStatus.SOLVER_UNAVAILABLE)
        self.assertEqual(record["failure_reason"], "baseline_fallback_forbidden")

    def test_effective_solver_limits_are_bounded_and_other_options_preserved(self):
        problem = _problem()
        config = {"preferred": "baseline", "allow_fallback": True, "allow_commercial": False,
                  "time_limit_seconds": 30.0, "threads": 2, "enumeration_limit": 101,
                  "node_limit": 200, "mip_gap": 0.05, "scope": {"case": "source"}}
        before = copy.deepcopy(config)
        with patch.object(recovery, "solve", return_value=(_receipt(), {"selected": "scipy_highs"})) as solver:
            _, record = recovery.recover_feasible_initialization(problem, _baseline(problem), config, time_limit_seconds=2.5)
        effective = solver.call_args.args[1]
        self.assertEqual(config, before)
        self.assertEqual(effective["time_limit_seconds"], 2.5)
        self.assertFalse(effective["allow_fallback"])
        self.assertNotEqual(effective["preferred"], "baseline")
        for key in ("allow_commercial", "threads", "enumeration_limit", "node_limit", "mip_gap", "scope"):
            self.assertEqual(effective[key], config[key])
        self.assertEqual(record["requested_solver_config"], before)

    def test_exhausted_budget_does_not_launch_solver(self):
        problem = _problem()
        with patch.object(recovery, "solve") as solver:
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"}, time_limit_seconds=0)
        solver.assert_not_called()
        self.assertEqual(result.status, OptimizationStatus.TIME_LIMIT)
        self.assertEqual(record["solve_invocations"], 0)
        self.assertEqual(record["failure_reason"], "initialization_time_budget_exhausted")

    def test_malformed_baseline_is_rejected_before_any_solver(self):
        problem = _problem()
        baseline = _baseline(problem)
        variants = []
        for values in ({"x": 0.0}, {"x": 0.0, "y": float("inf")}, {"x": "0", "y": 0.0}, {"x": False, "y": 0.0}, {"x": 0.0, "y": 0.0, "z": 0.0}):
            changed = copy.deepcopy(baseline)
            changed.values = values
            variants.append(changed)
        changed = copy.deepcopy(baseline)
        changed.metadata = {}
        variants.append(changed)
        changed = copy.deepcopy(baseline)
        changed.values = {"x": 3.0, "y": 3.0}
        variants.append(changed)
        for invalid in variants:
            with self.subTest(values=invalid.values):
                with patch.object(recovery, "solve") as solver, self.assertRaises(ValueError):
                    recovery.recover_feasible_initialization(problem, invalid, {"preferred": "scipy_highs"})
                solver.assert_not_called()

    def test_exception_and_invalid_result_type_keep_failure_record(self):
        problem = _problem()
        with patch.object(recovery, "solve", side_effect=RuntimeError("backend failed")):
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
        self.assertEqual(result.status, OptimizationStatus.FAILED)
        self.assertEqual(record["exception"], {"type": "RuntimeError", "message": "backend failed"})
        self.assertEqual(record["solve_invocations"], 1)
        with patch.object(recovery, "solve", return_value=({}, {"selected": "scipy_highs"})):
            result, record = recovery.recover_feasible_initialization(problem, _baseline(problem), {"preferred": "scipy_highs"})
        self.assertEqual(record["failure_reason"], "invalid_solver_result_type")
        self.assertEqual(record["solver_result"], {"invalid_type": "dict"})


if __name__ == "__main__":
    unittest.main()
