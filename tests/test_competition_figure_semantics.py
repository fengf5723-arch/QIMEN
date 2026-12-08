from __future__ import annotations

import unittest

from cumcm_lab.figures.planner import PlanningRequest, evidence_keys, plan_figures
from cumcm_lab.figures.semantics import (
    DataSemantics,
    FigureMode,
    FigureSelectionRequest,
    FigureValueSignals,
    ResultType,
    ResultTypeEvidence,
    detect_result_type,
    select_figure,
    visualization_candidate_from_structure,
)


class CompetitionFigureSmokeTests(unittest.TestCase):
    def test_deterministic_optimization_has_no_inferential_decoration(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="comparison",
                core_conclusion="方案 B 的登记精确成本最低。",
                reader_takeaway="方案 B 在同口径确定性计算中成本最低。",
                available_evidence=evidence_keys(["model_metrics", "baseline"]),
                result_type=ResultType.OPTIMIZATION,
                data_semantics=DataSemantics.CATEGORY,
                value_signals=FigureValueSignals(evidence=True),
                max_figures=1,
            )
        )
        selected = plan["selected"][0]
        self.assertEqual("model_comparison", selected["modality"])
        self.assertFalse(selected["annotation_policy"]["uncertainty_allowed"])
        self.assertFalse(selected["annotation_policy"]["significance_allowed"])
        self.assertNotIn("interval", selected["chart_selection"]["primary"])

    def test_monte_carlo_allows_registered_uncertainty(self) -> None:
        detected = detect_result_type(
            ResultTypeEvidence(source_kind="monte_carlo", repeated_runs=500)
        )
        plan = plan_figures(
            PlanningRequest(
                task_type="prediction",
                claim_type="forecast",
                core_conclusion="登记模拟给出越界概率估计。",
                available_evidence=evidence_keys(["series", "interval"]),
                result_type=detected,
                registered_repeats=500,
                data_semantics=DataSemantics.TIME,
                value_signals=FigureValueSignals(evidence=True),
                max_figures=1,
            )
        )
        self.assertEqual("SIMULATION", plan["result_type"])
        self.assertTrue(plan["selected"][0]["annotation_policy"]["uncertainty_allowed"])
        self.assertFalse(plan["selected"][0]["annotation_policy"]["significance_allowed"])

    def test_search_space_compression_beats_generic_bar(self) -> None:
        candidate = visualization_candidate_from_structure(
            structure_type="STATE_COMPRESSION",
            structure_status="SUPPORTED",
            message="评委应看到单调性和剪枝如何逐级压缩候选集。",
            source_refs=("PROOF-MONO-01", "EXP-PRUNE-01"),
            user_original_idea="先用单调性排除不可能区域。",
        )
        assert candidate is not None
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="decision",
                core_conclusion="候选数由 1,000,000 降至 50。",
                available_evidence=evidence_keys(["search_space_counts"]),
                result_type=ResultType.OPTIMIZATION,
                data_semantics=DataSemantics.OPTIMIZATION,
                value_signals=FigureValueSignals(
                    information_compression=True,
                    structure_discovery=True,
                    innovation_visibility=True,
                ),
                visualization_candidates=(candidate,),
                max_figures=1,
            )
        )
        selected = plan["selected"][0]
        self.assertEqual("search_space_compression", selected["modality"])
        self.assertEqual("search_space_compression", selected["chart_selection"]["primary"])
        self.assertEqual("S", selected["priority"])
        self.assertEqual("先用单调性排除不可能区域。", selected["user_original_idea"])

    def test_generic_four_step_workflow_can_be_rejected(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="workflow",
                core_conclusion="输入后计算并输出。",
                available_evidence=evidence_keys(["mechanism", "workflow"]),
                result_type=ResultType.DETERMINISTIC,
                data_semantics=DataSemantics.WORKFLOW,
                value_signals=FigureValueSignals(),
            )
        )
        self.assertEqual("NO_FIGURE_NEEDED", plan["decision"])
        self.assertEqual([], plan["selected"])

    def test_monotonicity_candidate_uses_annotated_curve_without_interval(self) -> None:
        candidate = visualization_candidate_from_structure(
            structure_type="MONOTONICITY",
            structure_status="CONDITIONALLY_SUPPORTED",
            message="评委应看到目标值在登记工作区间内单调下降。",
            source_refs=("PROOF-MONO-CONDITIONS", "EXP-MONO-CHECK"),
        )
        assert candidate is not None
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="decision",
                core_conclusion="登记区间内目标值随参数单调下降。",
                available_evidence=evidence_keys(["ordered_values"]),
                result_type=ResultType.DETERMINISTIC,
                value_signals=FigureValueSignals(structure_discovery=True),
                visualization_candidates=(candidate,),
                max_figures=1,
            )
        )
        selected = plan["selected"][0]
        self.assertEqual("threshold_phase", selected["modality"])
        self.assertEqual("annotated_monotonic_curve", selected["chart_selection"]["primary"])
        self.assertFalse(selected["annotation_policy"]["uncertainty_allowed"])

    def test_beautify_preserves_type_while_redesign_uses_semantics(self) -> None:
        beautified = select_figure(
            FigureSelectionRequest(
                mode=FigureMode.BEAUTIFY,
                data_semantics=DataSemantics.CATEGORY,
                result_type=ResultType.DETERMINISTIC,
                current_chart_type="pie",
            )
        )
        redesigned = select_figure(
            FigureSelectionRequest(
                mode=FigureMode.REDESIGN,
                data_semantics=DataSemantics.CATEGORY,
                result_type=ResultType.DETERMINISTIC,
                current_chart_type="pie",
            )
        )
        self.assertEqual("pie", beautified.primary)
        self.assertTrue(beautified.preserves_chart_type)
        self.assertEqual("dot_plot", redesigned.primary)
        self.assertFalse(redesigned.preserves_chart_type)


if __name__ == "__main__":
    unittest.main()
