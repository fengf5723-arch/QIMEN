"""Farkas candidates never become proofs without exact raw-config replay."""
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from dataclasses import asdict
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch

from cumcm_lab.optimization import infeasibility
from cumcm_lab.optimization.config import build_problem


SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None


def _config(*, kind="continuous", lower=None, upper=None, groups=None):
    return {"task": {"name": "certificate_test", "question_id": "Q1",
                     "type": "mixed_integer_linear_programming" if kind != "continuous" else "linear_programming",
                     "objective_sense": "maximize"},
            "data": {"parameters": {}, "units": {}},
            "variables": [{"name": "x", "type": kind, "lower_bound": lower, "upper_bound": upper}],
            "objectives": [{"name": "profit", "sense": "maximize", "coefficients": {"x": 7}, "constant": -19}],
            "constraints": {"groups": groups if groups is not None else [
                {"name": "minimum", "type": "greater_equal", "coefficients": {"x": 1}, "rhs": 2, "hard": True},
                {"name": "maximum", "type": "less_equal", "coefficients": {"x": 1}, "rhs": 1, "hard": True}]}}


def _fake_result(values=(0.5, 0.5), *, status=0, objective=-0.5):
    return SimpleNamespace(x=values, status=status, message="numerical candidate only", fun=objective)


def _generate(config, **kwargs):
    return infeasibility.generate_linear_infeasibility_certificate(build_problem(config), time_limit_seconds=kwargs.get("time_limit_seconds", 10.0))


class ExactInfeasibilityCertificateTests(unittest.TestCase):
    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_real_lp_certificate_raw_replay_and_original_model_unchanged(self):
        config = _config()
        problem = build_problem(config)
        before = copy.deepcopy(asdict(problem))
        record = infeasibility.generate_linear_infeasibility_certificate(problem, time_limit_seconds=10)
        self.assertTrue(record["certified"], record)
        self.assertEqual(record["solve_invocations"], 1)
        self.assertIsNone(record["failure_reason"])
        self.assertEqual(before, asdict(problem))
        with patch.object(infeasibility, "_problem_rows", side_effect=AssertionError("verifier must read raw config")), patch("cumcm_lab.optimization.config.build_problem", side_effect=AssertionError("verifier cannot reuse constructor")):
            report = infeasibility.verify_linear_infeasibility_certificate(config, record["certificate"])
        self.assertTrue(report["infeasible"])
        self.assertLess(Fraction(report["weighted_rhs"]), 0)
        self.assertEqual(report["weighted_coefficients"], {"x": "0/1"})
        self.assertEqual({row["row_id"] for row in report["participating_rows"]}, {"constraint:minimum:lower", "constraint:maximum:upper"})
        json.dumps(record, allow_nan=False)
        json.dumps(report, allow_nan=False)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_equalities_decimal_constants_and_lower_bounds_are_exact(self):
        config = _config(lower=2, groups=[{"name": "decimal_balance", "type": "equal",
            "expression": {"coefficients": {"x": 0.1}, "constant": 0.2}, "rhs": 0.3, "hard": True}])
        record = _generate(config)
        self.assertTrue(record["certified"], record)
        report = infeasibility.verify_linear_infeasibility_certificate(config, record["certificate"])
        self.assertLess(Fraction(report["weighted_rhs"]), 0)
        rows = {item["row_id"]: item for item in report["participating_rows"]}
        self.assertIn("variable:x:lower", rows)
        self.assertEqual(rows["constraint:decimal_balance:upper"]["rhs"], "1/10")

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_binary_implicit_upper_bound_is_included(self):
        config = _config(kind="binary", groups=[{"name": "demand", "type": "greater_equal", "coefficients": {"x": 1}, "rhs": 2}])
        record = _generate(config)
        self.assertTrue(record["certified"], record)
        report = infeasibility.verify_linear_infeasibility_certificate(config, record["certificate"])
        self.assertIn("variable:x:upper", {item["row_id"] for item in report["participating_rows"]})
        changed = copy.deepcopy(config)
        changed["variables"][0]["type"] = "continuous"
        with self.assertRaisesRegex(ValueError, "SYSTEM_MISMATCH"):
            infeasibility.verify_linear_infeasibility_certificate(changed, record["certificate"])

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_feasible_lp_and_integer_only_infeasibility_are_not_certified(self):
        for kind in ("continuous", "integer"):
            with self.subTest(kind=kind):
                config = _config(kind=kind, lower=0, upper=1, groups=[{
                    "name": "half", "type": "equal", "coefficients": {"x": 2}, "rhs": 1}])
                record = _generate(config)
                self.assertFalse(record["certified"], record)
                self.assertIsNone(record["certificate"])
                self.assertEqual(record["scope"], "linear_relaxation")
                self.assertEqual(record["solve_invocations"], 1)

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_soft_constraint_is_not_used_as_a_hard_proof(self):
        config = _config()
        config["constraints"]["groups"][0]["hard"] = False
        record = _generate(config)
        self.assertFalse(record["certified"], record)
        self.assertIsNone(record["certificate"])

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy unavailable")
    def test_multivariable_cut_cancels_every_column(self):
        config = _config(groups=[
            {"name": "joint_capacity", "type": "less_equal", "coefficients": {"x": 1, "y": 1, "z": 1}, "rhs": 1},
            {"name": "left_requirement", "type": "greater_equal", "coefficients": {"x": 2, "y": -1}, "rhs": 4},
            {"name": "right_requirement", "type": "greater_equal", "coefficients": {"x": -1, "y": 2}, "rhs": 4}])
        config["variables"].extend([
            {"name": "y", "type": "continuous", "lower_bound": None, "upper_bound": None},
            {"name": "z", "type": "continuous", "lower_bound": 0, "upper_bound": None}])
        record = _generate(config)
        self.assertTrue(record["certified"], record)
        report = infeasibility.verify_linear_infeasibility_certificate(config, record["certificate"])
        self.assertEqual(report["weighted_coefficients"], {"x": "0/1", "y": "0/1", "z": "0/1"})
        self.assertLess(Fraction(report["weighted_rhs"]), 0)
        self.assertEqual(len(report["participating_rows"]), 4)

    def test_exact_simple_candidate_avoids_unnecessary_elimination(self):
        with patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result()), patch.object(infeasibility, "_rational_reconstruction", side_effect=AssertionError("already exact")):
            record = _generate(_config())
        self.assertTrue(record["certified"], record)

    def _mock_certificate(self):
        config = _config()
        with patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result()):
            record = _generate(config)
        self.assertTrue(record["certified"], record)
        return config, record["certificate"]

    def test_raw_config_tampering_cannot_reuse_bound_certificate(self):
        config, certificate = self._mock_certificate()
        changes = [
            lambda c: c["constraints"]["groups"][0].update(rhs=0),
            lambda c: c["variables"][0].update(upper_bound=9),
            lambda c: c["constraints"]["groups"][1].update(hard=False),
            lambda c: c["constraints"]["groups"][1]["coefficients"].update(x=2),
        ]
        for change in changes:
            modified = copy.deepcopy(config)
            change(modified)
            with self.subTest(modified=modified), self.assertRaisesRegex(ValueError, "SYSTEM_MISMATCH"):
                infeasibility.verify_linear_infeasibility_certificate(modified, certificate)

    def test_objective_sense_and_constant_are_not_part_of_feasibility_proof(self):
        config, certificate = self._mock_certificate()
        config["objectives"] = [{"name": "other", "sense": "minimize", "coefficients": {"x": -50}, "constant": 10**6}]
        config["task"]["objective_sense"] = "minimize"
        self.assertTrue(infeasibility.verify_linear_infeasibility_certificate(config, certificate)["passed"])

    def test_negative_duplicate_unknown_and_noncanonical_multipliers_rejected(self):
        config, certificate = self._mock_certificate()
        for bad in ("-1/2", "0/0", "1.0", "2/4", "NaN", 0.5):
            changed = copy.deepcopy(certificate)
            changed["multipliers"][0]["value"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                infeasibility.verify_linear_infeasibility_certificate(config, changed)
        duplicate = copy.deepcopy(certificate)
        duplicate["multipliers"].append(duplicate["multipliers"][0])
        with self.assertRaisesRegex(ValueError, "DUPLICATE_ROW"):
            infeasibility.verify_linear_infeasibility_certificate(config, duplicate)
        unknown = copy.deepcopy(certificate)
        unknown["multipliers"][0]["row_id"] = "constraint:invented:upper"
        with self.assertRaisesRegex(ValueError, "UNKNOWN_OR_DUPLICATE_ROW"):
            infeasibility.verify_linear_infeasibility_certificate(config, unknown)

    def test_arbitrarily_small_nonzero_coefficient_is_rejected_exactly(self):
        config, certificate = self._mock_certificate()
        changed = copy.deepcopy(certificate)
        value = Fraction(changed["multipliers"][0]["value"]) + Fraction(1, 10**30)
        changed["multipliers"][0]["value"] = f"{value.numerator}/{value.denominator}"
        with self.assertRaisesRegex(ValueError, "NONZERO_EXACT_COEFFICIENT"):
            infeasibility.verify_linear_infeasibility_certificate(config, changed)

    def test_zero_combination_or_falsified_reported_rhs_is_rejected(self):
        config, certificate = self._mock_certificate()
        zero = copy.deepcopy(certificate)
        for item in zero["multipliers"]:
            item["value"] = "0/1"
        zero["weighted_rhs"] = "0/1"
        with self.assertRaisesRegex(ValueError, "NO_STRICT_CONTRADICTION"):
            infeasibility.verify_linear_infeasibility_certificate(config, zero)
        wrong = copy.deepcopy(certificate)
        wrong["weighted_rhs"] = "-99/1"
        with self.assertRaisesRegex(ValueError, "REPORTED_RHS_MISMATCH"):
            infeasibility.verify_linear_infeasibility_certificate(config, wrong)

    def test_rational_reconstruction_does_not_accept_floating_tolerance(self):
        config = _config(groups=[
            {"name": "three", "type": "less_equal", "coefficients": {"x": 3}, "rhs": 0},
            {"name": "two", "type": "greater_equal", "coefficients": {"x": 2}, "rhs": 1}])
        with patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result((0.400001, 0.599999))):
            record = _generate(config)
        self.assertTrue(record["certified"], record)
        values = {item["row_id"]: item["value"] for item in record["certificate"]["multipliers"]}
        self.assertEqual(values, {"constraint:three:upper": "2/5", "constraint:two:lower": "3/5"})
        self.assertTrue(infeasibility.verify_linear_infeasibility_certificate(config, record["certificate"])["passed"])

    def test_numerical_claim_without_valid_exact_combination_is_not_a_proof(self):
        config = _config(groups=[{"name": "nonnegative", "type": "greater_equal", "coefficients": {"x": 1}, "rhs": 0}])
        with patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result((1.0,), objective=-1)):
            record = _generate(config)
        self.assertFalse(record["certified"])
        self.assertEqual(record["failure_reason"], "no_exact_farkas_certificate")

    def test_zero_negative_and_invalid_budgets_never_call_solver(self):
        for limit in (0, -0.5, float("nan"), float("inf"), True, None):
            with self.subTest(limit=limit), patch.object(infeasibility, "_load_linprog", side_effect=AssertionError("no budget")):
                record = _generate(_config(), time_limit_seconds=limit)
            self.assertFalse(record["certified"])
            self.assertEqual(record["solve_invocations"], 0)
            self.assertIn(record["failure_reason"], {"time_budget_exhausted", "invalid_time_budget"})

    def test_missing_scipy_and_solver_exceptions_preserve_uncertified_receipt(self):
        with patch.object(infeasibility, "_load_linprog", side_effect=ImportError("not installed")):
            missing = _generate(_config())
        self.assertEqual(missing["failure_reason"], "scipy_unavailable")
        self.assertEqual(missing["solve_invocations"], 0)
        def failed(*args, **kwargs):
            raise RuntimeError("native solver failed")
        with patch.object(infeasibility, "_load_linprog", return_value=failed):
            error = _generate(_config())
        self.assertFalse(error["certified"])
        self.assertEqual(error["solve_invocations"], 1)
        self.assertEqual(error["exception"]["type"], "RuntimeError")

    def test_remaining_budget_includes_preparation_and_late_solver_result_rejected(self):
        clock = [100.0]
        limits = []
        def load():
            clock[0] += 0.25
            def solve(*args, **kwargs):
                limits.append(kwargs["options"]["time_limit"])
                clock[0] += 1.0
                return _fake_result()
            return solve
        with patch.object(infeasibility.time, "perf_counter", side_effect=lambda: clock[0]), patch.object(infeasibility, "_load_linprog", side_effect=load):
            record = _generate(_config(), time_limit_seconds=1)
        self.assertEqual(limits, [0.75])
        self.assertFalse(record["certified"])
        self.assertEqual(record["failure_reason"], "time_budget_exhausted")
        self.assertEqual(record["solve_invocations"], 1)
        self.assertIsNotNone(record["solver_receipt"])

    def test_limit_without_candidate_is_not_misreported_as_proof(self):
        for candidate in (None, [float("nan"), 0.5], [0.5]):
            with self.subTest(candidate=candidate), patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result(candidate, status=1, objective=None)):
                record = _generate(_config())
            self.assertFalse(record["certified"])
            self.assertEqual(record["failure_reason"], "solver_returned_no_certificate_candidate")

    def test_valid_exact_certificate_does_not_require_success_status(self):
        with patch.object(infeasibility, "_load_linprog", return_value=lambda *args, **kwargs: _fake_result(status=1)):
            record = _generate(_config())
        self.assertTrue(record["certified"], record)
        self.assertEqual(record["solver_receipt"]["status"], 1)
        self.assertTrue(infeasibility.verify_linear_infeasibility_certificate(_config(), record["certificate"])["passed"])

    def test_malformed_raw_numbers_and_duplicate_names_rejected(self):
        config, certificate = self._mock_certificate()
        for bad in (float("nan"), True, "2"):
            changed = copy.deepcopy(config)
            changed["constraints"]["groups"][0]["rhs"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                infeasibility.verify_linear_infeasibility_certificate(changed, certificate)
        duplicate = copy.deepcopy(config)
        duplicate["variables"].append(duplicate["variables"][0])
        with self.assertRaisesRegex(ValueError, "VARIABLE_NAME"):
            infeasibility.verify_linear_infeasibility_certificate(duplicate, certificate)


if __name__ == "__main__":
    unittest.main()
