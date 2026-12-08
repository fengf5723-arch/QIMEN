from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.reviewer import DIMENSIONS, score_quality


class PaperQualityRubricTests(unittest.TestCase):
    def test_weights_sum_to_one_hundred_and_after_exceeds_before(self) -> None:
        self.assertEqual(sum(item[2] for item in DIMENSIONS), 100)
        evidence = {key: True for key in ("H1", "H2", "H3", "H4", "problem_analysis", "model_choice", "innovation_ready", "validation", "interpretation", "limitations", "abstract_numbers", "figure_contract", "ledger_clean", "numbers_clean")}
        self.assertGreater(score_quality(evidence)["score"], score_quality(evidence, before=True)["score"])
        rubric = json.loads((Path(__file__).resolve().parents[1] / "evals/rubrics/paper-quality-rubric.yaml").read_text(encoding="utf-8"))
        self.assertEqual(sum(item["weight"] for item in rubric["dimensions"]), 100)
        self.assertEqual(set(rubric["anchors"]), {"0", "1", "2", "3", "4"})


if __name__ == "__main__":
    unittest.main()
