"""Unit tests for the benchmark data model (case / run / failure records)."""

from __future__ import annotations

import json
import unittest

from src.cumcm_lab.benchmark.model import (
    CASE_CATEGORIES,
    FAILURE_TYPES,
    FINAL_STATUSES,
    STAGE_NAMES,
    BenchmarkCase,
    BenchmarkRun,
    BenchmarkValidationError,
    FailureRecord,
    dumps_deterministic,
)


def make_case_payload(**overrides):
    payload = {
        "schema_version": 1,
        "case_id": "CASE-2025-B",
        "problem_name": "示例赛题",
        "problem_source": "CUMCM",
        "problem_year": 2025,
        "problem_category": "OPTIMIZATION",
        "is_unseen": True,
        "input_artifacts": ["problem.pdf"],
        "expected_outputs": ["outputs/results-manifest.json"],
        "human_intervention_allowed": True,
        "time_budget": 259200,
        "compute_budget": None,
        "model_budget": None,
        "status": "READY",
    }
    payload.update(overrides)
    return payload


def make_case(**overrides) -> BenchmarkCase:
    return BenchmarkCase.from_dict(make_case_payload(**overrides))


class BenchmarkCaseTest(unittest.TestCase):
    def test_valid_case_round_trip(self):
        case = make_case()
        restored = BenchmarkCase.from_dict(json.loads(json.dumps(case.to_dict())))
        self.assertEqual(restored.case_id, "CASE-2025-B")
        self.assertEqual(restored.problem_category, "OPTIMIZATION")
        self.assertTrue(restored.is_unseen)

    def test_all_categories_accepted(self):
        for category in CASE_CATEGORIES:
            self.assertEqual(make_case(problem_category=category).problem_category, category)

    def test_invalid_category_rejected(self):
        with self.assertRaises(BenchmarkValidationError):
            make_case(problem_category="DEEP_LEARNING")

    def test_invalid_case_id_rejected(self):
        with self.assertRaises(BenchmarkValidationError):
            make_case(case_id="2025-B")

    def test_missing_field_rejected(self):
        payload = make_case_payload()
        del payload["problem_name"]
        with self.assertRaises(BenchmarkValidationError):
            BenchmarkCase.from_dict(payload)

    def test_wrong_schema_version_rejected(self):
        with self.assertRaises(BenchmarkValidationError):
            BenchmarkCase.from_dict(make_case_payload(schema_version=2))

    def test_negative_budget_rejected(self):
        with self.assertRaises(BenchmarkValidationError):
            make_case(time_budget=-1)


class FailureRecordTest(unittest.TestCase):
    def test_all_failure_types_valid(self):
        for failure_type in FAILURE_TYPES:
            record = FailureRecord(
                failure_type=failure_type, stage="SOLVER", message="m", recoverable=True
            )
            record.validate()

    def test_unknown_type_rejected(self):
        record = FailureRecord(
            failure_type="MAGIC_FAILURE", stage="SOLVER", message="m", recoverable=True
        )
        with self.assertRaises(BenchmarkValidationError):
            record.validate()

    def test_empty_message_rejected(self):
        record = FailureRecord(
            failure_type="SOLVER_FAILURE", stage="SOLVER", message="", recoverable=True
        )
        with self.assertRaises(BenchmarkValidationError):
            record.validate()


class BenchmarkRunTest(unittest.TestCase):
    def test_default_run_covers_all_stages(self):
        run = BenchmarkRun(run_id="RUN-2025-B-001", case_id="CASE-2025-B")
        run.validate()
        self.assertEqual(set(run.stages), set(STAGE_NAMES))
        self.assertTrue(all(v == "PENDING" for v in run.stages.values()))

    def test_run_round_trip(self):
        run = BenchmarkRun(run_id="RUN-2025-B-001", case_id="CASE-2025-B")
        restored = BenchmarkRun.from_dict(json.loads(json.dumps(run.to_dict())))
        self.assertEqual(restored.run_id, run.run_id)
        self.assertEqual(restored.final_status, "NOT_STARTED")

    def test_invalid_final_status_rejected(self):
        run = BenchmarkRun(run_id="RUN-2025-B-001", case_id="CASE-2025-B")
        run.final_status = "NATIONAL_FIRST_PRIZE"
        with self.assertRaises(BenchmarkValidationError):
            run.validate()

    def test_all_final_statuses_valid(self):
        for status in FINAL_STATUSES:
            run = BenchmarkRun(run_id="RUN-2025-B-001", case_id="CASE-2025-B")
            run.final_status = status
            run.validate()


class DeterministicSerializationTest(unittest.TestCase):
    def test_dumps_is_deterministic(self):
        payload = {"b": 1, "a": [3, 2], "中文": "值"}
        self.assertEqual(dumps_deterministic(payload), dumps_deterministic(payload))
        self.assertTrue(dumps_deterministic(payload).endswith("\n"))
        self.assertIn('"中文": "值"', dumps_deterministic(payload))
        # sorted keys
        self.assertLess(
            dumps_deterministic(payload).index('"a"'),
            dumps_deterministic(payload).index('"b"'),
        )


if __name__ == "__main__":
    unittest.main()
