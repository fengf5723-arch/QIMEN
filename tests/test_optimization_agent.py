"""Real optimization agent executions with independent finite-domain oracles."""
from __future__ import annotations

import copy
import importlib.util
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.init_project import create_workspace
from cumcm_lab.optimization import config as optimization_config
from cumcm_lab.optimization import pipeline
from cumcm_lab.optimization.agent import (
    OptimizationRuntime, run_optimization_agent,
    verify_optimization_computation, verify_registered_optimization,
)
from cumcm_lab.optimization.types import OptimizationStatus, SolveResult


SCIPY_AVAILABLE = importlib.util.find_spec("scipy") is not None


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


class OptimizationAgentTests(unittest.TestCase):
    def _project(self, root: Path, *, assignment=False, capacity=5.0):
        project = root / "optimization"
        create_workspace(project, "optimization", "learning", "", None)
        if assignment:
            costs = [[1.0, 2.0], [2.0, 100.0]]
            raw = {"costs": costs}
            names = [f"x_a{agent}_t{task}" for agent in range(2) for task in range(2)]
            baseline = {"x_a0_t0": 1.0, "x_a0_t1": 0.0, "x_a1_t0": 0.0, "x_a1_t1": 1.0}
            coefficients = {f"x_a{agent}_t{task}": costs[agent][task] for agent in range(2) for task in range(2)}
            constraints = [
                {"name": f"task_{task}", "coefficients": {f"x_a{agent}_t{task}": 1.0 for agent in range(2)},
                 "type": "equal", "rhs": 1.0, "hard": True}
                for task in range(2)
            ] + [
                {"name": f"agent_{agent}", "coefficients": {f"x_a{agent}_t{task}": 1.0 for task in range(2)},
                 "type": "less_equal", "rhs": 1.0, "hard": True}
                for agent in range(2)
            ]
            sense, task_type = "minimize", "assignment"
        else:
            raw = {"values": [6.0, 10.0, 12.0], "weights": [1.0, 2.0, 3.0], "capacity": capacity}
            names = [f"x_i{index}" for index in range(3)]
            baseline = {"x_i0": 1.0, "x_i1": 1.0, "x_i2": 0.0}
            coefficients = dict(zip(names, raw["values"]))
            constraints = [{"name": "capacity", "coefficients": dict(zip(names, raw["weights"])),
                            "type": "less_equal", "rhs": capacity, "hard": True}]
            sense, task_type = "maximize", "knapsack"
        _write(project / "data/raw/parameters.json", raw)
        config = {
            "task": {"question_id": "Q1", "type": task_type, "objective_sense": sense, "name": task_type + "_candidate"},
            "data": {"files": ["data/raw/parameters.json"], "parameters": {**raw, "synthetic": True}, "units": {}},
            "variables": [{"name": name, "type": "binary", "lower_bound": 0.0, "upper_bound": 1.0} for name in names],
            "objectives": [{"name": "objective", "coefficients": coefficients, "sense": sense, "unit": "units"}],
            "constraints": {"groups": constraints},
            "solver": {"preferred": "enumeration", "time_limit_seconds": 30.0, "mip_gap": 0.0},
            "baseline": {"enabled": True, "method": "explicit", "values": baseline},
            "analysis": {"sensitivity": True, "scenarios": [{"name": "capacity-change", "constraint_rhs": {"capacity": 6.0}}]},
            "output": {"render_paper": True, "update_state": True},
        }
        path = project / "project-optimization.yaml"
        _write(path, config)
        return project, path

    def _question(self, project):
        return _read(project / "outputs/results-manifest.json")["questions"]["Q1"]

    def _runs(self, project):
        return sorted((project / "experiments/runs").glob("EXP-*"))

    def _candidate_patch(self, replacement):
        original = pipeline.solve
        def execute(problem, solver_config):
            if solver_config["preferred"] == "baseline":
                return original(problem, solver_config)
            if isinstance(replacement, Exception):
                raise replacement
            result = copy.deepcopy(replacement)
            return result, {"selected": result.solver_name}
        return patch.object(pipeline, "solve", execute)

    def _feasible_candidate(self, *, value=22.0, values=None, status=OptimizationStatus.FEASIBLE):
        return SolveResult(status=status, solver_name="test_candidate", solver_version="1",
                           raw_status="injected candidate", values=values or {"x_i0": 0.0, "x_i1": 1.0, "x_i2": 1.0},
                           objective_value=value, has_feasible_solution=True, proven_optimal=False)

    def test_infeasible_configured_baseline_recovers_without_changing_reviewed_model(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=2.0)
            config_bytes = config.read_bytes()
            raw_path = project / "data/raw/parameters.json"
            raw_bytes = raw_path.read_bytes()
            with patch.object(pipeline, "recover_feasible_initialization", wraps=pipeline.recover_feasible_initialization) as recover:
                result = run_optimization_agent(project=project, config_path=config, run_id="recovery")
            self.assertEqual(result["state"], "COMPLETED", result["stop_reason"])
            self.assertEqual(recover.call_count, 1)
            self.assertEqual(result["objective_value"], 10.0)
            self.assertEqual(config.read_bytes(), config_bytes)
            self.assertEqual(raw_path.read_bytes(), raw_bytes)
            runs = self._runs(project)
            self.assertEqual(len(runs), 2)
            source = next(path for path in runs if _read(path / "effective-config.json")["solver"]["preferred"] == "baseline")
            candidate = project / "experiments/runs" / result["experiment_id"]
            old = _read(source / "configured-baseline-result.json")
            source_record = _read(source / "baseline-recovery.json")
            reused = _read(candidate / "baseline-recovery.json")
            self.assertFalse(old["has_feasible_solution"])
            self.assertEqual(old["values"], _read(config)["baseline"]["values"])
            self.assertEqual(source_record["configured_baseline"]["objective_arithmetic_value"], 16.0)
            self.assertFalse(source_record["configured_baseline"]["valid_for_comparison"])
            self.assertEqual(source_record["solver_calls"], 1)
            self.assertEqual(reused["solver_calls"], 0)
            self.assertEqual(reused["reused_from"]["experiment_id"], source.name)
            self.assertEqual(reused["initialization_result"], source_record["initialization_result"])
            initial = _read(source / "solver-result.json")
            self.assertEqual(initial["status"], "feasible")
            self.assertFalse(initial["proven_optimal"])
            self.assertIsNone(initial["best_bound"])
            for path in runs:
                report = verify_registered_optimization(project, path.name)
                self.assertFalse(report["baseline_recovery"]["original_objective_proven_optimal"])
                self.assertEqual(_read(path / "experiment.json")["baseline_method"], "feasibility_initialization")
                indexed = {item["original_path"] for item in _read(path / "artifact-index.json")["artifacts"]}
                for name in ("configured-baseline-result.json", "baseline-recovery.json"):
                    self.assertIn((path / name).relative_to(project).as_posix(), indexed)

    @unittest.skipUnless(SCIPY_AVAILABLE, "certificate candidate requires scipy")
    def test_truly_infeasible_model_returns_verified_verdict_without_adoption(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=-1.0)
            manifest = project / "outputs/results-manifest.json"
            before = manifest.read_bytes()
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["scientific_outcome"], "infeasible")
            self.assertFalse(result["solution_adopted"])
            self.assertFalse(result["baseline_available"])
            self.assertEqual(manifest.read_bytes(), before)
            runs = self._runs(project)
            self.assertEqual(len(runs), 1)
            record = _read(runs[0] / "baseline-recovery.json")
            self.assertFalse(record["success"])
            self.assertEqual(record["solver_result"]["status"], "infeasible")
            self.assertFalse(record["initialization_result"]["has_feasible_solution"])
            self.assertEqual(_read(runs[0] / "experiment.json")["status"], "succeeded")
            self.assertFalse(_read(runs[0] / "experiment.json")["selected_for_paper"])
            self.assertEqual(_read(runs[0] / "experiment.json")["computation_calls"]["objective_solve"], 0)
            verified = verify_registered_optimization(project, runs[0].name)
            self.assertEqual(verified["scientific_outcome"], "infeasible")
            self.assertFalse(verified["solution_adopted"])
            snapshots = {path: path.read_bytes() for path in runs[0].rglob("*") if path.is_file()}
            with patch.object(pipeline, "recover_feasible_initialization", side_effect=AssertionError("completed verdict must resume without solve")):
                resumed = run_optimization_agent(project=project, config_path=config, run_id=result["run_id"], resume=True)
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual({path: path.read_bytes() for path in snapshots}, snapshots)
            self.assertEqual(_read(runs[0] / "experiment.json")["computation_calls"]["feasibility_solve"], 1)
            self.assertTrue((runs[0] / "configured-baseline-result.json").exists())

    def test_uncertified_infeasibility_preserves_real_status_and_stops(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=-1.0)
            before = (project / "outputs/results-manifest.json").read_bytes()
            with patch.object(pipeline, "generate_linear_infeasibility_certificate", return_value={
                    "certified": False, "certificate": None, "failure_reason": "budget_exhausted", "solve_invocations": 0}):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertFalse(result["baseline_available"])
            self.assertEqual((project / "outputs/results-manifest.json").read_bytes(), before)
            run = self._runs(project)[0]
            self.assertEqual(_read(run / "experiment.json")["solver_status_normalized"], "infeasible")
            self.assertEqual(_read(run / "solver-result.json")["status"], "infeasible")
            self.assertFalse((run / "scientific-verdict.json").exists())
            self.assertFalse(result["solution_adopted"])
            self.assertEqual(result["scientific_outcome"], "unresolved")
            self.assertEqual(_read(run / "experiment.json")["status"], "failed")

    def test_recovery_budget_resume_reuses_initialization_without_resolving(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=2.0)
            first = run_optimization_agent(project=project, config_path=config, run_id="recover-budget", max_invocations=1)
            self.assertEqual(first["state"], "BLOCKED")
            self.assertTrue(first["baseline_available"])
            before = self._runs(project)
            with patch.object(pipeline, "recover_feasible_initialization", side_effect=AssertionError("must reuse checked initialization")):
                still_blocked = run_optimization_agent(project=project, config_path=config, run_id="recover-budget", resume=True, max_invocations=1)
                self.assertEqual(still_blocked["state"], "BLOCKED")
                self.assertEqual(still_blocked["observations"], [])
                self.assertEqual(self._runs(project), before)
                completed = run_optimization_agent(project=project, config_path=config, run_id="recover-budget", resume=True, max_invocations=2)
            self.assertEqual(completed["state"], "COMPLETED", completed["stop_reason"])
            self.assertEqual(completed["objective_value"], 10.0)
            self.assertEqual(completed["cost_report"]["totals"]["invocations"], 2)
            self.assertEqual(len(self._runs(project)), 2)

    def test_unavailable_candidate_reuses_initializer_without_retrying_old_invalid_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=2.0)
            supplied = _read(config)
            supplied["baseline"]["values"]["x_i0"] = 3.0
            _write(config, supplied)
            fallback = SimpleNamespace(to_dict=lambda: {"selected": "baseline", "requested": "enumeration", "fallback_used": True})
            with patch.object(pipeline, "run_baseline", wraps=pipeline.run_baseline) as old_runner, \
                    patch.object(pipeline, "recover_feasible_initialization", wraps=pipeline.recover_feasible_initialization) as recover, \
                    patch.object(pipeline, "select_solver", return_value=fallback):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED", result["stop_reason"])
            self.assertEqual(result["replans"], 1)
            self.assertFalse(result["proven_optimal"])
            self.assertEqual(old_runner.call_count, 1)
            self.assertEqual(recover.call_count, 1)
            report = verify_registered_optimization(project, result["experiment_id"])
            old = report["baseline_recovery"]
            self.assertFalse(old["old_baseline_valid_for_comparison"])
            self.assertEqual(old["old_baseline_objective_arithmetic_value"], 28.0)
            self.assertEqual(old["old_baseline_violations"], ["variable:x_i0", "constraint:capacity"])
            details = [_read(path / "experiment.json") for path in self._runs(project)]
            self.assertEqual(sum(item["computation_calls"]["feasibility_solve"] for item in details), 1)
            self.assertEqual(sum(item["computation_calls"]["objective_solve"] for item in details), 0)

    def test_valid_baseline_does_not_invoke_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            with patch.object(pipeline, "recover_feasible_initialization", side_effect=AssertionError("not required")):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertTrue(all(not (path / "baseline-recovery.json").exists() for path in self._runs(project)))

    def test_recovery_raw_verifier_rejects_old_zero_objective_initializer_and_reuse_tampering(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=2.0)
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED", result["stop_reason"])
            folder = project / "experiments/runs" / result["experiment_id"]
            record_path = folder / "baseline-recovery.json"
            old_path = folder / "configured-baseline-result.json"
            initial_path = folder / "baseline-result.json"
            originals = {path: path.read_bytes() for path in (record_path, old_path, initial_path)}
            for mode in ("old", "old_cost", "original_problem", "zero_objective", "initializer", "reuse_hash", "reuse_cycle"):
                with self.subTest(mode=mode):
                    record = _read(record_path)
                    if mode == "old":
                        old = _read(old_path)
                        old["values"]["x_i0"] = 0.0
                        _write(old_path, old)
                    elif mode == "old_cost":
                        record["configured_baseline"]["objective_arithmetic_value"] = 999.0
                    elif mode == "original_problem":
                        record["original_problem"]["constraints"][0]["rhs"] = 3.0
                    elif mode == "zero_objective":
                        record["feasibility_problem"]["objectives"][0]["expression"]["coefficients"] = {"x_i0": 1.0}
                    elif mode == "initializer":
                        record["initialization_result"]["proven_optimal"] = True
                        _write(initial_path, record["initialization_result"])
                    elif mode == "reuse_hash":
                        record["reused_from"]["sha256"] = "0" * 64
                    else:
                        record["reused_from"]["experiment_id"] = result["experiment_id"]
                    _write(record_path, record)
                    with self.assertRaisesRegex(ValueError, "OPTIMIZATION_INDEPENDENT_VALIDATION"):
                        verify_optimization_computation(project, result["experiment_id"])
                    for path, content in originals.items():
                        path.write_bytes(content)
            index_path = folder / "artifact-index.json"
            index = _read(index_path)
            target = record_path.relative_to(project).as_posix()
            index["artifacts"] = [row for row in index["artifacts"] if row.get("original_path") != target]
            _write(index_path, index)
            with self.assertRaisesRegex(ValueError, "RECOVERY_ARTIFACT_NOT_INDEXED"):
                verify_registered_optimization(project, result["experiment_id"])

    def test_real_knapsack_matches_independent_eight_candidate_oracle(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            raw_path = project / "data/raw/parameters.json"
            raw_bytes, source_bytes = raw_path.read_bytes(), config.read_bytes()
            state_bytes = (project / "state/project-state.yaml").read_bytes()
            raw = _read(raw_path)
            oracle = max(sum(v * chosen for v, chosen in zip(raw["values"], bits))
                         for bits in itertools.product((0, 1), repeat=3)
                         if sum(w * chosen for w, chosen in zip(raw["weights"], bits)) <= raw["capacity"])
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], oracle)
            self.assertEqual(oracle, 22.0)
            self.assertTrue(result["proven_optimal"])
            self.assertTrue(result["baseline_available"])
            report = verify_registered_optimization(project, result["experiment_id"])
            self.assertTrue(report["passed"])
            self.assertEqual(report["objective_value"], oracle)
            self.assertEqual(report["baseline_objective"], 16.0)
            self.assertEqual(result["verification_scope"], "explicit_linear_configuration_not_problem_statement")
            self.assertEqual(set(result["analysis_deferred"]), {"sensitivity", "scenarios"})
            self.assertEqual(raw_path.read_bytes(), raw_bytes)
            self.assertEqual(config.read_bytes(), source_bytes)
            self.assertEqual(result["paper_paths"], [])
            self.assertEqual(list((project / "paper/generated").iterdir()), [])
            self.assertEqual((project / "state/project-state.yaml").read_bytes(), state_bytes)
            effective = _read(Path(result["run_dir"]) / "candidate.json")
            self.assertFalse(effective["analysis"]["sensitivity"])
            self.assertEqual(effective["analysis"]["scenarios"], [])
            self.assertEqual(effective["variables"], _read(config)["variables"])
            self.assertEqual(effective["objectives"], _read(config)["objectives"])
            self.assertEqual(effective["constraints"], _read(config)["constraints"])

    def test_real_assignment_matches_independent_permutation_oracle(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), assignment=True)
            costs = _read(project / "data/raw/parameters.json")["costs"]
            oracle = min(sum(costs[agent][task] for task, agent in enumerate(assignment))
                         for assignment in itertools.permutations(range(2)))
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], 4.0)
            self.assertEqual(result["objective_value"], oracle)
            report = verify_registered_optimization(project, result["experiment_id"])
            self.assertEqual(report["baseline_objective"], 101.0)

    def test_capacity_change_changes_actual_answer(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary), capacity=4.0)
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], 18.0)
            report = verify_optimization_computation(project, result["experiment_id"])
            self.assertEqual(report["values"], {"x_i0": 1.0, "x_i1": 0.0, "x_i2": 1.0})

    def test_bounded_general_integer_problem_matches_independent_oracle(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            payload = _read(config)
            payload["task"]["type"] = "integer_programming"
            for variable in payload["variables"]:
                variable.update(type="integer", upper_bound=2.0)
            _write(config, payload)
            raw = _read(project / "data/raw/parameters.json")
            oracle = max(sum(value * chosen for value, chosen in zip(raw["values"], choices))
                         for choices in itertools.product(range(3), repeat=3)
                         if sum(weight * chosen for weight, chosen in zip(raw["weights"], choices)) <= raw["capacity"])
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], oracle)
            self.assertEqual(oracle, 26.0)
            self.assertTrue(verify_registered_optimization(project, result["experiment_id"])["passed"])

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for continuous and mixed-integer execution")
    def test_real_continuous_and_mixed_integer_models_preserve_original_formulas(self):
        cases = (("linear_programming", "continuous", "scipy_highs", 10.0 / 3.0),
                 ("mixed_integer_linear_programming", "integer", "scipy_milp", 3.5))
        for task_type, x_type, solver, optimum in cases:
            with self.subTest(task_type=task_type), tempfile.TemporaryDirectory() as temporary:
                project, config = self._project(Path(temporary))
                payload = _read(config)
                payload["task"].update(type=task_type, objective_sense="minimize", name=task_type)
                payload["variables"] = [
                    {"name": "x", "type": x_type, "lower_bound": 0.0, "upper_bound": 10.0},
                    {"name": "y", "type": "continuous", "lower_bound": 0.0, "upper_bound": 10.0},
                ]
                payload["objectives"] = [{"name": "cost", "sense": "minimize", "coefficients": {"x": 1.0, "y": 1.0}}]
                payload["constraints"]["groups"] = [
                    {"name": "first", "type": "greater_equal", "coefficients": {"x": 1.0, "y": 2.0}, "rhs": 4.0, "hard": True},
                    {"name": "second", "type": "greater_equal", "coefficients": {"x": 4.0, "y": 2.0}, "rhs": 12.0, "hard": True},
                ]
                payload["data"]["parameters"] = {"synthetic": True}
                payload["solver"]["preferred"] = solver
                payload["baseline"]["values"] = {"x": 3.0, "y": 1.0}
                _write(config, payload)
                _write(project / "data/raw/parameters.json", {"constraints": payload["constraints"], "objective": payload["objectives"]})
                result = run_optimization_agent(project=project, config_path=config)
                self.assertEqual(result["state"], "COMPLETED")
                self.assertAlmostEqual(result["objective_value"], optimum, places=6)
                report = verify_registered_optimization(project, result["experiment_id"])
                self.assertEqual(report["baseline_objective"], 4.0)
                x, y = report["values"]["x"], report["values"]["y"]
                self.assertGreaterEqual(x + 2.0 * y, 4.0 - 1e-7)
                self.assertGreaterEqual(4.0 * x + 2.0 * y, 12.0 - 1e-7)
                self.assertAlmostEqual(x + y, optimum, places=6)
                if x_type == "integer":
                    self.assertAlmostEqual(x, round(x), places=6)

    def test_actual_candidate_failure_replans_to_existing_baseline(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            with self._candidate_patch(RuntimeError("candidate computation failed")):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], 16.0)
            self.assertFalse(result["proven_optimal"])
            self.assertEqual(result["plan"]["revision"], 2)
            self.assertEqual(result["plan"]["steps"]["experiment.evidence"]["input_overrides"]["mode"], "reuse_baseline")
            self.assertEqual(result["cost_report"]["totals"]["invocations"], 3)
            self.assertEqual(len(self._runs(project)), 2)
            self.assertEqual(sorted(_read(run / "experiment.json")["status"] for run in self._runs(project)),
                             ["failed", "succeeded"])
            self.assertTrue(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_worse_candidate_keeps_verified_baseline_without_weakening_constraints(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            before = config.read_bytes()
            worse = self._feasible_candidate(value=6.0, values={"x_i0": 1.0, "x_i1": 0.0, "x_i2": 0.0})
            with self._candidate_patch(worse):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], 16.0)
            self.assertFalse(result["proven_optimal"])
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            self.assertEqual(config.read_bytes(), before)

    def test_time_limit_without_gap_keeps_baseline_and_does_not_claim_optimum(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            limited = self._feasible_candidate(status=OptimizationStatus.TIME_LIMIT)
            with self._candidate_patch(limited):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["objective_value"], 16.0)
            self.assertFalse(result["proven_optimal"])
            failed = [_read(run / "experiment.json") for run in self._runs(project)
                      if _read(run / "experiment.json")["status"] == "failed"]
            self.assertEqual(len(failed), 1)
            self.assertEqual(failed[0]["solver_status_normalized"], "time_limit")

    def test_infeasible_or_unbounded_candidate_stops_without_changing_model(self):
        for status in (OptimizationStatus.INFEASIBLE, OptimizationStatus.UNBOUNDED):
            with self.subTest(status=status.value), tempfile.TemporaryDirectory() as temporary:
                project, config = self._project(Path(temporary))
                before = config.read_bytes()
                invalid = SolveResult(status=status, solver_name="test_candidate", solver_version="1", raw_status=status.value)
                with self._candidate_patch(invalid):
                    result = run_optimization_agent(project=project, config_path=config)
                self.assertNotEqual(result["state"], "COMPLETED")
                self.assertEqual(result["status"], "partial")
                self.assertEqual(result["objective_value"], 16.0)
                self.assertEqual(self._question(project)["objective_value"], 16.0)
                self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))
                self.assertEqual(config.read_bytes(), before)

    def test_builder_objective_error_is_caught_before_candidate_adoption(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = optimization_config.build_problem
            def wrong_objective(current):
                problem = original(current)
                if current["solver"]["preferred"] != "baseline":
                    problem.primary_objective.expression.coefficients["x_i2"] = 120.0
                return problem
            with patch.object(optimization_config, "build_problem", wrong_objective):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(result["objective_value"], 16.0)
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))
            self.assertIn("OPTIMIZATION_INDEPENDENT_VALIDATION", result["observations"][-1]["error"])

    def test_input_identity_raw_changes_inside_candidate_solve_block_adoption(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = pipeline.solve
            source_bytes = config.read_bytes()
            changed = []
            def mutate_raw(problem, solver_config):
                if solver_config["preferred"] != "baseline":
                    path = project / "data/raw/parameters.json"
                    payload = _read(path)
                    payload["capacity"] = 6.0
                    _write(path, payload)
                    changed.append(True)
                return original(problem, solver_config)
            with patch.object(pipeline, "solve", mutate_raw):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(changed, [True])
            self.assertEqual(result["status"], "partial")
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(result["objective_value"], 16.0)
            self.assertEqual(config.read_bytes(), source_bytes)
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            runs = [_read(run / "experiment.json") for run in self._runs(project)]
            self.assertEqual(sorted(row["status"] for row in runs), ["failed", "succeeded"])
            baseline_id = next(row["experiment_id"] for row in runs if row["status"] == "succeeded")
            self.assertEqual(self._question(project)["source_experiment"], baseline_id)
            self.assertIn("INPUT_CHANGED_DURING_EXECUTION", result["observations"][-1]["error"])
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_input_identity_self_consistent_config_mutation_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = optimization_config.build_problem
            source_bytes = config.read_bytes()
            changed = []
            def mutate_config_and_model(current):
                if current["solver"]["preferred"] != "baseline":
                    current["objectives"][0]["coefficients"]["x_i2"] = 120.0
                    changed.append(True)
                return original(current)
            with patch.object(optimization_config, "build_problem", mutate_config_and_model):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(changed, [True])
            self.assertEqual(result["status"], "partial")
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(result["objective_value"], 16.0)
            self.assertEqual(config.read_bytes(), source_bytes)
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            runs = [_read(run / "experiment.json") for run in self._runs(project)]
            self.assertEqual(sorted(row["status"] for row in runs), ["failed", "succeeded"])
            baseline_id = next(row["experiment_id"] for row in runs if row["status"] == "succeeded")
            self.assertEqual(self._question(project)["source_experiment"], baseline_id)
            self.assertIn("EFFECTIVE_CONFIG_CHANGED", result["observations"][-1]["error"])
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_solver_objective_mismatch_cannot_be_published_or_repaired_by_reuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            with self._candidate_patch(self._feasible_candidate(value=999.0)):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))

    def test_registered_check_rejects_changed_independent_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            result = run_optimization_agent(project=project, config_path=config)
            path = project / "experiments/runs" / result["experiment_id"] / "agent-independent-validation.json"
            report = _read(path)
            report["objective_value"] += 1.0
            _write(path, report)
            with self.assertRaises(ValueError):
                verify_registered_optimization(project, result["experiment_id"])

    def test_computation_check_rejects_changed_decisions_and_reported_objective(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            result = run_optimization_agent(project=project, config_path=config)
            path = project / "experiments/runs" / result["experiment_id"] / "solver-result.json"
            original = path.read_text(encoding="utf-8")
            for key, value in (
                ("objective_value", 999.0),
                ("values", {"x_i0": 1.0, "x_i1": 1.0, "x_i2": 1.0}),
                ("values", {"x_i0": 0.0, "x_i1": 1.0}),
                ("values", {"x_i0": 0.0, "x_i1": 1.0, "x_i2": 0.5}),
                ("values", {"x_i0": float("nan"), "x_i1": 1.0, "x_i2": 1.0}),
            ):
                with self.subTest(key=key):
                    payload = json.loads(original)
                    payload[key] = value
                    _write(path, payload)
                    with self.assertRaisesRegex(ValueError, "OPTIMIZATION_INDEPENDENT_VALIDATION"):
                        verify_optimization_computation(project, result["experiment_id"])
                    path.write_text(original, encoding="utf-8")

    def test_budget_preserves_baseline_and_resume_retains_consumed_quota(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            first = run_optimization_agent(project=project, config_path=config, run_id="budget", max_invocations=1)
            self.assertEqual(first["state"], "BLOCKED")
            self.assertTrue(first["baseline_available"])
            self.assertEqual(first["objective_value"], 16.0)
            resumed = run_optimization_agent(project=project, config_path=config, run_id="budget", resume=True, max_invocations=2)
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(resumed["objective_value"], 22.0)
            self.assertEqual(resumed["cost_report"]["totals"]["invocations"], 2)
            self.assertEqual(len(self._runs(project)), 2)

    def test_interruption_resumes_after_complete_baseline_without_rerun(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = OptimizationRuntime._checkpoint
            calls = []
            def interrupt(runtime):
                original(runtime)
                calls.append(True)
                if len(calls) == 1:
                    raise KeyboardInterrupt("interruption after completed baseline")
            with patch.object(OptimizationRuntime, "_checkpoint", interrupt), self.assertRaises(KeyboardInterrupt):
                run_optimization_agent(project=project, config_path=config, run_id="interrupted")
            self.assertEqual(len(self._runs(project)), 1)
            resumed = run_optimization_agent(project=project, config_path=config, run_id="interrupted", resume=True)
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(len(self._runs(project)), 2)
            self.assertEqual(resumed["cost_report"]["totals"]["invocations"], 2)

    def test_completed_resume_uses_original_snapshot_after_later_experiment(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            first = run_optimization_agent(project=project, config_path=config, run_id="first")
            later = run_optimization_agent(project=project, config_path=config, run_id="later")
            count = len(self._runs(project))
            resumed = run_optimization_agent(project=project, config_path=config, run_id="first", resume=True)
            self.assertEqual(resumed["experiment_id"], first["experiment_id"])
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(len(self._runs(project)), count)
            self.assertEqual(self._question(project)["source_experiment"], later["experiment_id"])

    def test_changed_raw_file_or_config_blocks_resume(self):
        for target in ("raw", "config"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temporary:
                project, config = self._project(Path(temporary))
                run_optimization_agent(project=project, config_path=config, run_id="bound", max_invocations=1)
                path = project / "data/raw/parameters.json" if target == "raw" else config
                payload = _read(path)
                if target == "raw":
                    payload["capacity"] = 6.0
                else:
                    payload["constraints"]["groups"][0]["rhs"] = 6.0
                _write(path, payload)
                with self.assertRaisesRegex(ValueError, "INPUT_OR_EVIDENCE_CHANGED|CONFIG_CHANGED"):
                    run_optimization_agent(project=project, config_path=config, run_id="bound", resume=True)

    def test_checkpoint_cost_tampering_cannot_restore_fresh_quota(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            result = run_optimization_agent(project=project, config_path=config, run_id="cost", max_invocations=1)
            path = Path(result["run_dir"]) / "cost.json"
            report = _read(path)
            report["totals"]["invocations"] = 0
            _write(path, report)
            with self.assertRaises(ValueError):
                run_optimization_agent(project=project, config_path=config, run_id="cost", resume=True)
            self.assertEqual(len(self._runs(project)), 1)

    def test_changed_candidate_constraint_between_steps_stops_without_second_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = OptimizationRuntime._checkpoint
            changed = []
            def change(runtime):
                original(runtime)
                if not changed:
                    path = runtime.checkpoint_path.parent / "candidate.json"
                    payload = _read(path)
                    payload["constraints"]["groups"][0]["rhs"] = 100.0
                    _write(path, payload)
                    changed.append(True)
            with patch.object(OptimizationRuntime, "_checkpoint", change):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertEqual(len(self._runs(project)), 1)
            self.assertEqual(self._question(project)["objective_value"], 16.0)
            self.assertIn("CONFIG_CHANGED", result["observations"][-1]["error"])

    def test_unresolved_high_warning_blocks_candidate_before_manifest_adoption(self):
        from cumcm_lab.experiments.warnings import WarningRegistry
        from cumcm_lab.optimization import agent
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            original = agent._validate_before_adoption
            candidate_ids = []
            def add_warning(current_project, experiment_id):
                effective = _read(current_project / "experiments/runs" / experiment_id / "effective-config.json")
                if effective["solver"]["preferred"] != "baseline":
                    candidate_ids.append(experiment_id)
                    WarningRegistry.for_project(current_project).register(
                        experiment_id=experiment_id, question_id="Q1", stage="validation",
                        category="scientific", code="TEST_UNRESOLVED_HIGH",
                        message="unresolved data validity warning", severity="high",
                        source_file="data/raw/parameters.json", source_function="test",
                    )
                return original(current_project, experiment_id)
            with patch.object(agent, "_validate_before_adoption", add_warning):
                result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(len(candidate_ids), 1)
            self.assertNotEqual(result["state"], "COMPLETED")
            self.assertTrue(result["baseline_available"])
            self.assertEqual(result["objective_value"], 16.0)
            question = self._question(project)
            self.assertEqual(question["objective_value"], 16.0)
            self.assertNotEqual(question["source_experiment"], candidate_ids[0])
            self.assertFalse(any(row["decision"] == "REPLAN" for row in result["decisions"]))
            self.assertIn("UNRESOLVED_HIGH_WARNING", result["observations"][-1]["error"])
            self.assertEqual(_read(project / "experiments/runs" / candidate_ids[0] / "experiment.json")["status"], "failed")

    def test_new_live_high_warning_blocks_previously_registered_run(self):
        from cumcm_lab.experiments.warnings import WarningRegistry
        with tempfile.TemporaryDirectory() as temporary:
            project, config = self._project(Path(temporary))
            result = run_optimization_agent(project=project, config_path=config)
            self.assertEqual(result["state"], "COMPLETED")
            experiment_id = result["experiment_id"]
            registry = WarningRegistry.for_project(project)
            def register(identifier):
                registry.register(
                    experiment_id=identifier, question_id="Q1", stage="review",
                    category="scientific", code="TEST_POST_RUN_HIGH",
                    message="new unresolved result validity warning", severity="high",
                    source_file="data/raw/parameters.json", source_function="test",
                )
            register(experiment_id + "-UNRELATED")
            self.assertTrue(verify_registered_optimization(project, experiment_id)["passed"])
            register(experiment_id)
            with self.assertRaisesRegex(ValueError, "UNRESOLVED_HIGH_WARNING"):
                verify_registered_optimization(project, experiment_id)
            self.assertEqual(_read(project / "experiments/runs" / experiment_id / "experiment.json")["status"], "succeeded")

    def test_multiobjective_and_unmodelled_soft_constraints_are_rejected(self):
        for change in ("multiple", "soft"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                project, config = self._project(Path(temporary))
                payload = _read(config)
                if change == "multiple":
                    payload["objectives"].append({**payload["objectives"][0], "name": "other"})
                else:
                    payload["constraints"]["groups"][0]["hard"] = False
                _write(config, payload)
                with self.assertRaises(ValueError):
                    run_optimization_agent(project=project, config_path=config)
                self.assertEqual(self._runs(project), [])

    @unittest.skipUnless(SCIPY_AVAILABLE, "SciPy is required for native MILP gap semantics")
    def test_native_success_with_positive_gap_is_not_strict_global_optimum(self):
        from cumcm_lab.optimization.solvers.scipy_adapter import ScipyMilpAdapter
        with tempfile.TemporaryDirectory() as temporary:
            _, config = self._project(Path(temporary))
            supplied, _ = optimization_config.load_optimization_config(config)
            problem = optimization_config.build_problem(supplied)
            raw = SimpleNamespace(status=0, success=True, message="gap tolerance reached",
                                  x=[0.0, 1.0, 1.0], fun=-22.0,
                                  mip_dual_bound=-23.0, mip_gap=1.0 / 22.0, mip_node_count=1)
            with patch("scipy.optimize.milp", return_value=raw):
                result = ScipyMilpAdapter().solve(problem, supplied["solver"])
            self.assertTrue(result.has_feasible_solution)
            self.assertIs(result.status, OptimizationStatus.FEASIBLE)
            self.assertEqual(result.relative_gap, 1.0 / 22.0)
            self.assertEqual(result.best_bound, 23.0)
            self.assertFalse(result.proven_optimal)


if __name__ == "__main__":
    unittest.main()
