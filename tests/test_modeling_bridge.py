"""Source/semantic receipt validation and real domain execution across checkpoints."""
from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.init_project import create_workspace
from cumcm_lab.agent.memory import RunMemory
from cumcm_lab.agent.modeling import _answer, _validate_model, run_modeling_agent


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


class ModelingBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "project"
        create_workspace(self.project, "modeling", "learning", "", None)
        self.problem = self.project / "problem.md"
        self.problem.write_text("Select binary items to maximize value with capacity 5. Weights and values are in data.json.", encoding="utf-8")
        self.data = self.project / "data/raw/data.json"
        write(self.data, {"values": [6, 10, 12], "weights": [1, 2, 3], "capacity": 5})
        self.folder = self.project / "experiments/modeling-runs/bridge"
        self.config = {
            "task": {"question_id": "Q1", "type": "knapsack", "objective_sense": "maximize", "name": "items"},
            "data": {"files": ["data/raw/data.json"], "parameters": {"synthetic": True}, "units": {}},
            "variables": [{"name": f"x{i}", "type": "binary", "lower_bound": 0, "upper_bound": 1} for i in range(3)],
            "objectives": [{"name": "value", "sense": "maximize", "coefficients": {"x0": 6, "x1": 10, "x2": 12}}],
            "constraints": {"groups": [{"name": "capacity", "type": "less_equal", "rhs": 5,
                                        "coefficients": {"x0": 1, "x1": 2, "x2": 3}, "hard": True}]},
            "solver": {"preferred": "enumeration", "time_limit_seconds": 30, "mip_gap": 0},
            "baseline": {"enabled": True, "method": "explicit", "values": {"x0": 1, "x1": 1, "x2": 0}},
            "analysis": {"sensitivity": False, "scenarios": [], "multiobjective": False},
            "output": {"render_paper": False, "update_state": False},
        }

    def start(self):
        return run_modeling_agent(project=self.project, problem_path=self.problem, data_paths=[self.data], run_id="bridge")

    def resume(self, **kwargs):
        return run_modeling_agent(project=self.project, run_id="bridge", resume=True, **kwargs)

    def model(self):
        request = read(self.folder / "model-request.json")
        return {"schema_version": 1, "request_id": request["request_id"], "source_digest": request["source_digest"],
                "author": "test-independent-author", "domain": "optimization", "config": copy.deepcopy(self.config),
                "source_bindings": [
                    {"source_id": "problem", "quote": "Select binary items to maximize value with capacity 5.",
                     "model_paths": ["/task", "/variables", "/objectives", "/constraints", "/baseline"]},
                    {"source_id": "data:0", "quote": '"capacity": 5', "model_paths": ["/data"]}],
                "business_outputs": [{"name": "item selection", "variables": ["x0", "x1", "x2"]}],
                "assumptions": [], "unresolved_questions": []}

    def submit_model(self, payload=None):
        return self.resume(model_response=write(self.project / "host-model.json", payload or self.model()))

    def review(self):
        request = read(self.folder / "review-request.json")
        return {**{key: request[key] for key in ("schema_version", "request_id", "source_digest", "candidate_digest")},
                "reviewer": "test-independent-reviewer", "decision": "ACCEPT",
                "source_coverage": [{"source_id": "problem", "rationale": "objective, binary domain and capacity match"},
                                    {"source_id": "data:0", "rationale": "checked all weights and objective coefficients"}],
                "rationale": "all relations checked directly against raw statement and parameters", "issues": []}

    def submit_review(self, payload=None):
        return self.resume(review_response=write(self.project / "host-review.json", payload or self.review()))

    def test_waiting_does_not_poll_or_fail(self):
        result = self.start()
        self.assertEqual(result["state"], "WAITING_INPUT")
        self.assertEqual(result["waiting_steps"], ["semantic.model"])
        before = read(self.folder / "cost.json")["totals"]
        result = self.resume()
        self.assertEqual(result["observations"], [])
        self.assertEqual(before, read(self.folder / "cost.json")["totals"])
        self.assertEqual(RunMemory.resume(self.folder / "checkpoint.json").failed_attempts, [])

    def test_source_to_model_review_and_real_solution_resume(self):
        self.start()
        result = self.submit_model()
        self.assertEqual(result["state"], "WAITING_INPUT")
        self.assertEqual(result["completed_steps"], ["semantic.model"])
        result = self.submit_review()
        self.assertEqual(result["state"], "COMPLETED", result["stop_reason"])
        self.assertEqual(result["domain_result"]["objective_value"], 22)
        self.assertEqual(result["invocation_totals"], {"bridge": 5, "domain": 2, "combined": 7})
        self.assertIn("22.0", Path(result["answer_path"]).read_text(encoding="utf-8"))
        before = sorted((self.project / "experiments/runs").glob("EXP-*"))
        repeated = self.resume()
        self.assertEqual(repeated["state"], "COMPLETED")
        self.assertEqual(repeated["observations"], [])
        self.assertEqual(before, sorted((self.project / "experiments/runs").glob("EXP-*")))
        self.assertEqual(repeated["invocation_totals"], result["invocation_totals"])

    @unittest.skipUnless(importlib.util.find_spec("scipy") is not None, "certificate candidate requires scipy")
    def test_certified_infeasibility_completes_answer_without_adopting_solution(self):
        self.config["constraints"]["groups"][0]["rhs"] = -1
        self.problem.write_text("Select binary items to maximize value with capacity -1. Weights and values are in data.json.", encoding="utf-8")
        write(self.data, {"values": [6, 10, 12], "weights": [1, 2, 3], "capacity": -1})
        before = (self.project / "outputs/results-manifest.json").read_bytes()
        self.start()
        candidate = self.model()
        for binding in candidate["source_bindings"]:
            binding["quote"] = binding["quote"].replace("capacity 5.", "capacity -1.").replace('"capacity": 5', '"capacity": -1')
        self.submit_model(candidate)
        result = self.submit_review()
        self.assertEqual(result["state"], "COMPLETED", result["stop_reason"])
        self.assertEqual(result["scientific_outcome"], "infeasible")
        self.assertTrue(result["scientific_outcome_verified"])
        self.assertFalse(result["solution_adopted"])
        self.assertFalse(result["domain_result_adopted"])
        self.assertFalse(result["domain_result"]["baseline_available"])
        self.assertEqual((self.project / "outputs/results-manifest.json").read_bytes(), before)
        manifest = read(result["manifest"])
        self.assertFalse(manifest["solution_adopted"])
        self.assertIn("scientific_verdict", manifest)
        answer = Path(result["answer_path"]).read_text(encoding="utf-8")
        self.assertIn("没有可采用", answer)
        self.assertIn("linear_farkas", answer)
        self.assertFalse((self.folder / "business-output-values.json").exists())
        experiments = list((self.project / "experiments/runs").glob("EXP-*"))
        self.assertEqual(len(experiments), 1)
        repeated = self.resume()
        self.assertEqual(repeated["invocation_totals"], result["invocation_totals"])
        self.assertFalse(repeated["domain_result_adopted"])
        self.assertEqual(experiments, list((self.project / "experiments/runs").glob("EXP-*")))

    def test_linear_business_expression_accepts_signed_coefficients_and_constants(self):
        self.start()
        candidate = self.model()
        candidate["business_outputs"].extend([
            {"name": "net value", "variables": ["x0", "x1", "x2"],
             "linear_expression": {"coefficients": {"x0": -0.5, "x1": 2, "x2": 3}, "constant": -7}},
            {"name": "fixed charge", "variables": ["x0"],
             "linear_expression": {"coefficients": {}, "constant": -12}},
            {"name": "weighted count", "variables": ["x1"],
             "linear_expression": {"coefficients": {"x1": 2}}},
        ])
        _validate_model(candidate, read(self.folder / "model-request.json"), self.project)

    def test_linear_business_expression_rejects_invalid_shape_numbers_and_variables(self):
        self.start()
        expressions = [
            None, [], "x0 + 1", {}, {"coefficients": []},
            {"coefficients": {}, "code": "x0 + 1"},
            {"coefficients": {"missing": 1}}, {"coefficients": {"x1": 1}},
            {"coefficients": {"x0": True}}, {"coefficients": {"x0": "2"}},
            {"coefficients": {"x0": None}}, {"coefficients": {"x0": float("nan")}},
            {"coefficients": {"x0": float("inf")}}, {"coefficients": {"x0": float("-inf")}},
            {"coefficients": {}, "constant": True}, {"coefficients": {}, "constant": "1"},
            {"coefficients": {}, "constant": float("nan")},
            {"coefficients": {}, "constant": float("inf")},
            {"coefficients": {}, "constant": 10 ** 1000},
        ]
        for expression in expressions:
            candidate = self.model()
            candidate["business_outputs"] = [{"name": "derived", "variables": ["x0"],
                                               "linear_expression": expression}]
            with self.subTest(expression=expression), self.assertRaisesRegex(ValueError, "BUSINESS_EXPRESSION"):
                _validate_model(candidate, read(self.folder / "model-request.json"), self.project)
        self.assertFalse((self.folder / "model-response.json").exists())

    def test_business_expression_answer_calculates_values_and_preserves_evidence(self):
        self.start()
        candidate = self.model()
        candidate["business_outputs"].extend([
            {"name": "net value", "variables": ["x0", "x1", "x2"],
             "linear_expression": {"coefficients": {"x0": -0.5, "x1": 2, "x2": 3}, "constant": -7}},
            {"name": "fixed charge", "variables": ["x0"],
             "linear_expression": {"coefficients": {}, "constant": -12}},
        ])
        # A saved solution fixture exercises reporting arithmetic only, not the solver.
        experiment = self.project / "experiments/runs/EXP-OUTPUT-FIXTURE"
        experiment.mkdir()
        write(experiment / "solver-result.json", {
            "values": {"x0": 0.0, "x1": 1.0, "x2": 1.0},
            "objective_value": 22.0, "status": "optimal", "proven_optimal": True,
        })
        child = {"experiment_id": experiment.name, "baseline_available": True}
        answer, _ = _answer(self.project, self.folder, candidate, child)
        text = answer.read_text(encoding="utf-8")
        self.assertIn("net value：-2.0", text)
        self.assertIn("fixed charge：-12.0", text)
        self.assertIn("x1=1.0", text)
        outputs_path = self.folder / "business-output-values.json"
        outputs = read(outputs_path)
        self.assertEqual(outputs["outputs"][0]["variables"], {"x0": 0.0, "x1": 1.0, "x2": 1.0})
        self.assertEqual(outputs["outputs"][1]["value"], -2.0)
        self.assertEqual(outputs["outputs"][2]["value"], -12.0)
        self.assertEqual(outputs["experiment_id"], experiment.name)
        self.assertTrue(outputs["solver_result"]["sha256"])
        before = outputs_path.read_bytes()
        _answer(self.project, self.folder, candidate, child)
        self.assertEqual(outputs_path.read_bytes(), before)
        outputs["outputs"][1]["value"] = 999
        write(outputs_path, outputs)
        with self.assertRaisesRegex(ValueError, "HISTORICAL_RESPONSE_CANNOT_BE_REPLACED"):
            _answer(self.project, self.folder, candidate, child)

    def test_business_expression_answer_rejects_arithmetic_overflow(self):
        self.start()
        candidate = self.model()
        candidate["business_outputs"] = [{"name": "overflow", "variables": ["x1"],
                                           "linear_expression": {"coefficients": {"x1": 1e308}}}]
        experiment = self.project / "experiments/runs/EXP-OUTPUT-FIXTURE"
        experiment.mkdir()
        # Deliberately extreme fixture tests arithmetic rejection without solving.
        write(experiment / "solver-result.json", {
            "values": {"x1": 1e308}, "objective_value": 0, "status": "optimal",
        })
        with self.assertRaisesRegex(ValueError, "NONFINITE_BUSINESS_OUTPUT_VALUE"):
            _answer(self.project, self.folder, candidate,
                    {"experiment_id": experiment.name, "baseline_available": True})
        self.assertFalse((self.folder / "business-output-values.json").exists())
        self.assertFalse((self.folder / "answer.md").exists())

    def test_changed_source_refused_without_checkpoint_mutation(self):
        self.start()
        checkpoint = (self.folder / "checkpoint.json").read_bytes()
        self.data.write_text('{"capacity": 6}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "RESUME_INPUT_OR_EVIDENCE_CHANGED"):
            self.resume()
        self.assertEqual(checkpoint, (self.folder / "checkpoint.json").read_bytes())

    def test_quote_pointer_or_data_path_cannot_bypass_binding(self):
        self.start()
        for mode in ("quote", "pointer", "path", "digest"):
            candidate = self.model()
            if mode == "quote":
                candidate["source_bindings"][0]["quote"] = "nonexistent claim"
            elif mode == "pointer":
                candidate["source_bindings"][0]["model_paths"][0] = "/does_not_exist"
            elif mode == "path":
                candidate["config"]["data"]["files"] = ["../outside.json"]
            else:
                candidate["source_digest"] = "wrong"
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.submit_model(candidate)
            self.assertFalse((self.folder / "model-response.json").exists())

    def test_missing_business_information_needs_human_not_solver(self):
        self.start()
        candidate = self.model()
        candidate.update(domain=None, config=None, unresolved_questions=["Is lead time one or two periods?"])
        with patch("cumcm_lab.agent.modeling.run_optimization_agent") as solve:
            result = self.submit_model(candidate)
            self.assertEqual(result["state"], "NEEDS_HUMAN")
            self.assertEqual(result["human_required"], ["semantic.model"])
            self.assertEqual(self.resume()["state"], "NEEDS_HUMAN")
            solve.assert_not_called()

    def test_review_must_be_independent_and_bound_to_candidate(self):
        self.start()
        self.submit_model()
        before = (self.folder / "checkpoint.json").read_bytes()
        for mode in ("author", "digest", "coverage", "issue"):
            review = self.review()
            if mode == "author":
                review["reviewer"] = self.model()["author"]
            elif mode == "digest":
                review["candidate_digest"] = "wrong"
            elif mode == "coverage":
                review["source_coverage"] = []
            else:
                review["issues"] = ["one unresolved correctness issue"]
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.submit_review(review)
            self.assertEqual(before, (self.folder / "checkpoint.json").read_bytes())
            self.assertFalse((self.folder / "review-response.json").exists())

    def test_rejected_review_is_preserved_and_cannot_solve(self):
        self.start()
        self.submit_model()
        review = self.review()
        review.update(decision="REVISE", issues=["capacity units mismatch"])
        with patch("cumcm_lab.agent.modeling.run_optimization_agent") as solve:
            result = self.submit_review(review)
            self.assertEqual(result["state"], "NEEDS_HUMAN")
            solve.assert_not_called()
        corrected = self.review()
        with self.assertRaisesRegex(ValueError, "HISTORICAL_RESPONSE_CANNOT_BE_REPLACED"):
            self.submit_review(corrected)
        self.assertEqual(read(self.folder / "review-response.json")["decision"], "REVISE")

    def test_completed_domain_tampering_refused(self):
        self.start()
        self.submit_model()
        result = self.submit_review()
        experiment = self.project / "experiments/runs" / result["domain_result"]["experiment_id"]
        solution = read(experiment / "solver-result.json")
        solution["objective_value"] = 999
        write(experiment / "solver-result.json", solution)
        with self.assertRaises(ValueError):
            self.resume()

    def test_completed_child_survives_outer_answer_interruption(self):
        self.start()
        self.submit_model()
        with patch("cumcm_lab.agent.modeling._answer", side_effect=OSError("injected interruption after solve")):
            interrupted = self.submit_review()
        self.assertNotEqual(interrupted["state"], "COMPLETED")
        before = sorted((self.project / "experiments/runs").glob("EXP-*"))
        completed = self.resume()
        self.assertEqual(completed["state"], "COMPLETED", completed["stop_reason"])
        self.assertEqual(before, sorted((self.project / "experiments/runs").glob("EXP-*")))

    def test_budget_counts_child_invocations(self):
        self.start()
        self.submit_model()
        result = self.resume(review_response=write(self.project / "host-review.json", self.review()), max_invocations=6)
        self.assertNotEqual(result["state"], "COMPLETED")
        self.assertEqual(result["invocation_totals"], {"bridge": 5, "domain": 1, "combined": 6})
        self.assertFalse((self.folder / "answer.md").exists())
        self.assertEqual(result["domain_result"]["state"], "BLOCKED")
        self.assertTrue(result["domain_result"]["baseline_available"])
        repeated = self.resume(max_invocations=6)
        self.assertEqual(repeated["state"], "BLOCKED")
        self.assertEqual(repeated["observations"], [])
        self.assertEqual(repeated["invocation_totals"], result["invocation_totals"])
        self.assertIn("combined_runtime_invocations", repeated["stop_reason"])

    def test_problem_changed_during_child_execution_is_not_adopted(self):
        from cumcm_lab.optimization.agent import run_optimization_agent
        self.start()
        self.submit_model()
        def solve_then_change_problem(**kwargs):
            child = run_optimization_agent(**kwargs)
            self.problem.write_text("changed business objective", encoding="utf-8")
            return child
        with patch("cumcm_lab.agent.modeling.run_optimization_agent", side_effect=solve_then_change_problem):
            result = self.submit_review()
        self.assertNotEqual(result["state"], "COMPLETED")
        self.assertFalse(result["domain_result_adopted"])
        self.assertFalse((self.folder / "answer.md").exists())

    def test_foreign_completed_child_cannot_satisfy_reviewed_candidate(self):
        from cumcm_lab.optimization.agent import run_optimization_agent
        foreign = copy.deepcopy(self.config)
        foreign["constraints"]["groups"][0]["rhs"] = 6
        foreign_path = write(self.project / "foreign-config.json", foreign)
        unrelated = run_optimization_agent(project=self.project, config_path=foreign_path, run_id="bridge-domain")
        self.assertEqual(unrelated["objective_value"], 28)
        self.start()
        self.submit_model()
        result = self.submit_review()
        self.assertNotEqual(result["state"], "COMPLETED")
        self.assertIn("DOMAIN_SOURCE_CONFIG_MISMATCH", result["observations"][-1]["error"])
        self.assertFalse((self.folder / "answer.md").exists())

    def test_initial_invalid_response_does_not_leave_unresumable_run(self):
        response = write(self.project / "invalid.json", {"schema_version": 1})
        with self.assertRaises(ValueError):
            run_modeling_agent(project=self.project, problem_path=self.problem, run_id="bridge", model_response=response)
        self.assertFalse(self.folder.exists())

    def test_schema_error_is_configuration_value_error(self):
        self.start()
        candidate = self.model()
        candidate["config"]["variables"][0]["extra_unrecognized_field"] = "not supported"
        with self.assertRaisesRegex(ValueError, "INVALID_CONFIG_SCHEMA"):
            self.submit_model(candidate)
        self.assertFalse((self.folder / "model-response.json").exists())

    def test_empty_problem_rejected_without_creating_run(self):
        self.problem.write_text(" \n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "EMPTY_PROBLEM"):
            self.start()
        self.assertFalse(self.folder.exists())

    def test_changed_receipt_is_not_replaced(self):
        self.start()
        self.submit_model()
        candidate = self.model()
        candidate["config"]["constraints"]["groups"][0]["rhs"] = 6
        with self.assertRaisesRegex(ValueError, "HISTORICAL_RESPONSE_CANNOT_BE_REPLACED"):
            self.submit_model(candidate)
        self.assertEqual(read(self.folder / "model-response.json")["config"]["constraints"]["groups"][0]["rhs"], 5)


if __name__ == "__main__":
    unittest.main()
