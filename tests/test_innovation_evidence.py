from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.innovation import validate_innovation


class InnovationTests(unittest.TestCase):
    def test_selected_innovation_without_comparison_is_rejected(self) -> None:
        valid, errors = validate_innovation({"status": "selected_for_paper", "author_confirmed": True})
        self.assertFalse(valid)
        self.assertTrue(errors)

    def test_complete_confirmed_innovation_is_allowed(self) -> None:
        value = {key: "evidence" for key in (
            "innovation_id", "question_id", "baseline_problem", "proposed_change", "reasoning_source",
            "baseline_experiment", "comparison_experiment", "metric_before", "metric_after",
            "measured_gain", "tradeoff", "applicability"
        )}
        value.update({"author_confirmed": True, "status": "selected_for_paper"})
        self.assertEqual(validate_innovation(value), (True, []))


if __name__ == "__main__":
    unittest.main()
