"""Unit tests for the lightweight benchmark runner."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.benchmark import (
    BenchmarkCase,
    BenchmarkRunner,
    BenchmarkRunnerError,
    FailureRecord,
)


def make_case() -> BenchmarkCase:
    return BenchmarkCase.from_dict(
        {
            "schema_version": 1,
            "case_id": "CASE-2025-B",
            "problem_name": "示例赛题",
            "problem_source": "CUMCM",
            "problem_year": 2025,
            "problem_category": "MIXED",
            "is_unseen": True,
            "input_artifacts": ["problem.pdf"],
            "expected_outputs": ["outputs/results-manifest.json"],
            "human_intervention_allowed": True,
            "time_budget": None,
            "compute_budget": None,
            "model_budget": None,
            "status": "READY",
        }
    )


class FakeClock:
    def __init__(self):
        self.ticks = [
            "2026-08-08T00:00:00+00:00",
            "2026-08-08T00:00:01+00:00",
            "2026-08-08T00:00:02+00:00",
        ]
        self.index = 0

    def __call__(self) -> str:
        tick = self.ticks[min(self.index, len(self.ticks) - 1)]
        self.index += 1
        return tick


class RunnerTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runner = BenchmarkRunner(self.root, clock=FakeClock())
        self.case = make_case()

    def init(self) -> str:
        self.runner.init_run(self.case, "RUN-2025-B-001")
        return "RUN-2025-B-001"


class InitRunTest(RunnerTestBase):
    def test_init_creates_directory_and_files(self):
        run_id = self.init()
        run_dir = self.root / "runs" / run_id
        self.assertTrue((run_dir / "run.json").exists())
        self.assertTrue((run_dir / "failures.jsonl").exists())
        self.assertTrue((run_dir / "interventions.jsonl").exists())
        run = self.runner.load_run(run_id)
        self.assertEqual(run.final_status, "NOT_STARTED")
        self.assertEqual(run.start_time, "2026-08-08T00:00:00+00:00")

    def test_init_refuses_overwrite(self):
        self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.init_run(self.case, "RUN-2025-B-001")

    def test_init_rejects_invalid_run_id(self):
        with self.assertRaises(Exception):
            self.runner.init_run(make_case(), "RUN-bad-lowercase")


class StageTransitionTest(RunnerTestBase):
    def test_set_stage(self):
        run_id = self.init()
        run = self.runner.set_stage(run_id, "solver_status", "IN_PROGRESS")
        self.assertEqual(run.stages["solver_status"], "IN_PROGRESS")
        reloaded = self.runner.load_run(run_id)
        self.assertEqual(reloaded.stages["solver_status"], "IN_PROGRESS")

    def test_unknown_stage_rejected(self):
        run_id = self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.set_stage(run_id, "magic_status", "PASSED")

    def test_unknown_stage_status_rejected(self):
        run_id = self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.set_stage(run_id, "solver_status", "GREAT")


class FailureAndInterventionTest(RunnerTestBase):
    def test_failure_record_increments_counters(self):
        run_id = self.init()
        record = FailureRecord(
            failure_type="SOLVER_FAILURE",
            stage="SOLVER",
            message="infeasible LP",
            recoverable=True,
            fallback_used="enumeration",
        )
        run = self.runner.record_failure(run_id, record)
        self.assertEqual(run.solver_failures, 1)
        self.assertEqual(run.fallback_count, 1)
        lines = (self.root / "runs" / run_id / "failures.jsonl").read_text(
            encoding="utf-8"
        ).strip().splitlines()
        self.assertEqual(len(lines), 1)
        payload = json.loads(lines[0])
        self.assertEqual(payload["failure_type"], "SOLVER_FAILURE")

    def test_validation_failure_counter(self):
        run_id = self.init()
        self.runner.record_failure(
            run_id,
            FailureRecord(
                failure_type="VALIDATION_FAILURE",
                stage="VALIDATION",
                message="independent check mismatch",
                recoverable=False,
                human_required=True,
            ),
        )
        run = self.runner.load_run(run_id)
        self.assertEqual(run.validation_failures, 1)
        self.assertEqual(run.solver_failures, 0)

    def test_human_intervention_recorded(self):
        run_id = self.init()
        run = self.runner.record_human_intervention(run_id, "H3 模型选择需作者确认")
        self.assertEqual(run.human_intervention_count, 1)
        self.assertEqual(run.human_intervention_reasons, ["H3 模型选择需作者确认"])
        lines = (self.root / "runs" / run_id / "interventions.jsonl").read_text(
            encoding="utf-8"
        ).strip().splitlines()
        self.assertEqual(len(lines), 1)

    def test_empty_intervention_reason_rejected(self):
        run_id = self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.record_human_intervention(run_id, "")


class ModelRouteTest(RunnerTestBase):
    def test_route_switch_counted(self):
        run_id = self.init()
        self.runner.select_model(run_id, ["lp", "milp"], "lp")
        run = self.runner.select_model(run_id, ["lp", "milp"], "milp")
        self.assertEqual(run.route_switch_count, 1)
        self.assertEqual(run.selected_model, "milp")

    def test_same_model_no_switch(self):
        run_id = self.init()
        self.runner.select_model(run_id, ["lp"], "lp")
        run = self.runner.select_model(run_id, ["lp"], "lp")
        self.assertEqual(run.route_switch_count, 0)

    def test_selected_must_be_candidate(self):
        run_id = self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.select_model(run_id, ["lp"], "not-a-candidate")


class FinalizeTest(RunnerTestBase):
    def test_finalize_writes_summary_and_elapsed(self):
        run_id = self.init()
        run = self.runner.finalize(run_id, "PARTIAL_SUCCESS")
        self.assertEqual(run.final_status, "PARTIAL_SUCCESS")
        self.assertIsNotNone(run.end_time)
        self.assertEqual(run.elapsed_time, 1.0)
        summary = json.loads(
            (self.root / "runs" / run_id / "summary.json").read_text(encoding="utf-8")
        )
        self.assertEqual(summary["final_status"], "PARTIAL_SUCCESS")
        self.assertEqual(summary["run_id"], run_id)

    def test_cannot_finalize_not_started(self):
        run_id = self.init()
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.finalize(run_id, "NOT_STARTED")

    def test_full_success_blocked_by_failed_stage(self):
        run_id = self.init()
        self.runner.set_stage(run_id, "solver_status", "FAILED")
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.finalize(run_id, "FULL_PIPELINE_SUCCESS")

    def test_full_success_allowed_with_passed_stages(self):
        run_id = self.init()
        for stage in run_stages():
            self.runner.set_stage(run_id, stage, "PASSED")
        run = self.runner.finalize(run_id, "FULL_PIPELINE_SUCCESS")
        self.assertEqual(run.final_status, "FULL_PIPELINE_SUCCESS")

    def test_run_immutable_after_finalize(self):
        run_id = self.init()
        self.runner.finalize(run_id, "PARTIAL_SUCCESS")
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.set_stage(run_id, "solver_status", "PASSED")
        with self.assertRaises(BenchmarkRunnerError):
            self.runner.finalize(run_id, "PARTIAL_SUCCESS")


def run_stages():
    from src.cumcm_lab.benchmark import STAGE_NAMES

    return STAGE_NAMES


if __name__ == "__main__":
    unittest.main()
