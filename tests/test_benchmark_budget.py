"""Unit tests for the competition-mode budget container."""

from __future__ import annotations

import unittest

from src.cumcm_lab.benchmark import BUDGET_LEVELS, TBD_BY_ARCHITECT, CompetitionBudget


class CompetitionBudgetTest(unittest.TestCase):
    def test_all_levels_accepted(self):
        for level in BUDGET_LEVELS:
            budget = CompetitionBudget(level=level)
            self.assertEqual(budget.level, level)

    def test_unknown_level_rejected(self):
        with self.assertRaises(ValueError):
            CompetitionBudget(level="UNLIMITED")

    def test_defaults_are_tbd(self):
        budget = CompetitionBudget(level="STANDARD")
        self.assertFalse(budget.is_fully_specified)
        payload = budget.to_dict()
        for key, value in payload.items():
            if key == "level":
                continue
            self.assertEqual(value, TBD_BY_ARCHITECT)

    def test_fully_specified(self):
        budget = CompetitionBudget(
            level="FAST",
            max_experiments=10,
            max_solver_retries=1,
            max_route_switches=1,
            max_local_restarts=2,
            max_validation_runs=2,
        )
        self.assertTrue(budget.is_fully_specified)
        self.assertEqual(budget.to_dict()["max_experiments"], 10)

    def test_negative_value_rejected(self):
        with self.assertRaises(ValueError):
            CompetitionBudget(level="FAST", max_experiments=-1)


if __name__ == "__main__":
    unittest.main()
