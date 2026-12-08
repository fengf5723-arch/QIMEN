from __future__ import annotations

import unittest

from cumcm_lab.figures.planner import PlanningRequest, evidence_keys, plan_figures


class FigurePlannerTests(unittest.TestCase):
    def test_prediction_prefers_registered_trend_evidence(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="prediction",
                claim_type="forecast",
                core_conclusion="The forecast rises after the validated history window.",
                available_evidence=evidence_keys(["series", "interval", "residuals"]),
                max_figures=2,
            )
        )
        self.assertEqual("trend_uncertainty", plan["selected"][0]["modality"])
        self.assertIn("registered evidence", plan["rejected"][-1]["reasons"][0])

    def test_no_evidence_yields_explicit_no_figure_decision(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="optimality",
                core_conclusion="The registered solver returned a candidate.",
                available_evidence=frozenset(),
            )
        )
        self.assertEqual([], plan["selected"])
        self.assertIsNotNone(plan["no_figure_reason"])
        self.assertTrue(plan["unresolved_reviewer_concerns"])

    def test_page_budget_is_an_upper_bound_not_a_target(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="decision",
                core_conclusion="One candidate dominates the evaluated alternatives.",
                available_evidence=evidence_keys(
                    ["feasible_points", "frontier", "scenarios", "perturbations", "structure", "path"]
                ),
                reviewer_risks=("robustness", "structure"),
                max_figures=5,
                page_budget=2,
            )
        )
        self.assertLessEqual(plan["page_cost_used"], 2)
        self.assertEqual(1, len(plan["selected"]))
        self.assertTrue(any(item["rejection_reason"] == "page budget reached" for item in plan["rejected"]))

    def test_partial_evidence_is_visible_in_plan(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="evaluation",
                claim_type="ranking",
                core_conclusion="The top set is stable under registered perturbations.",
                available_evidence=evidence_keys(["rankings"]),
                max_figures=1,
            )
        )
        selected = plan["selected"][0]
        self.assertEqual(["stability_matrix"], selected["missing_evidence"])
        self.assertTrue(any("partial evidence" in item for item in selected["reasons"]))


if __name__ == "__main__":
    unittest.main()
