from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import RISK_DEDUCTIONS, RUBRIC_WEIGHTS, rubric_contract


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionRubricTests(unittest.TestCase):
    def test_weights_total_100_and_required_deductions_exist(self) -> None:
        self.assertEqual(sum(RUBRIC_WEIGHTS.values()), 100)
        self.assertEqual(set(RISK_DEDUCTIONS), {
            "missing_required_attachment", "ambiguous_task", "unsupported_core", "no_baseline",
            "no_validation", "complex_pde_or_professional_software", "too_large_data",
            "subjective_core", "broken_paper_chain", "many_new_plugins",
            "unverified_score_saturation",
        })
        self.assertEqual(rubric_contract()["score_total"], 100)
        self.assertEqual(
            rubric_contract()["selection_modes"]["ranking_rule"],
            "selection_score descending; no problem-code preference",
        )

    def test_persisted_rubric_matches_runtime_and_forbids_award_probability(self) -> None:
        stored = json.loads((ROOT / "evals/rubrics/topic-selection-rubric.yaml").read_text(encoding="utf-8"))
        self.assertEqual(sum(item["weight"] for item in stored["dimensions"]), 100)
        self.assertIn("award_probability", stored["prohibited_claims"])


if __name__ == "__main__":
    unittest.main()
