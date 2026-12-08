from __future__ import annotations

import unittest

from src.cumcm_lab.statistics.config import TASK_TYPES
from src.cumcm_lab.statistics.workflows import (
    EXECUTORS,
    INTERNAL_ROUTE_HANDLERS,
    ROUTE_CAPABILITIES,
    executor_for,
)


class StatisticsDispatcherTests(unittest.TestCase):
    def test_nine_public_and_two_internal_routes_are_explicit(self) -> None:
        public = {
            task_type
            for executor in EXECUTORS
            for task_type in executor.task_types
        }
        self.assertEqual(public, set(TASK_TYPES))
        self.assertEqual(
            set(INTERNAL_ROUTE_HANDLERS),
            {"two_group_comparison", "multi_group_comparison"},
        )
        self.assertEqual(len(ROUTE_CAPABILITIES), 11)
        for task_type in TASK_TYPES:
            self.assertIn(task_type, executor_for(task_type).task_types)

    def test_unknown_task_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            executor_for("invented_task")


if __name__ == "__main__":
    unittest.main()
