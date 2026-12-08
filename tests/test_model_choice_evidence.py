from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.model_choice import build_model_matrix


class ModelChoiceTests(unittest.TestCase):
    def test_matrix_contains_baseline_and_selected_method(self) -> None:
        rows = build_model_matrix({"selected_model": "main", "baseline_comparison": {"baseline_model": "simple"}, "validation": ["v"]})
        self.assertEqual([row["候选模型"] for row in rows], ["simple", "main"])
        self.assertTrue(all(row["验证方法"] for row in rows))


if __name__ == "__main__":
    unittest.main()
