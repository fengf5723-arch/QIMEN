from __future__ import annotations

import unittest

from cumcm_lab.reviewer_trust import (
    AbstractReview,
    EvidenceLevel,
    LimitationOccurrence,
    Reviewer30SecondRecall,
    ReviewerTrustUnit,
    audit_abstract_review,
    audit_limitation_budget,
    audit_unit,
    preservation_findings,
    reviewer_30s_findings,
)


class ReviewerTrustTests(unittest.TestCase):
    def test_case_1_underclaim(self) -> None:
        unit = ReviewerTrustUnit(
            claim="结果似乎表明 707000 组判定可能具有较好一致性。",
            evidence=("707000/707000 组全对边检验完全一致。",),
            level=EvidenceLevel.B_STRONG_COMPUTATIONAL,
        )
        self.assertIn("UNDERCLAIM", {item.code for item in audit_unit(unit)})

    def test_case_2_monte_carlo_overclaim(self) -> None:
        unit = ReviewerTrustUnit(
            claim="5000 次 Monte Carlo 证明真实导通概率严格为 0.9000。",
            evidence=("4500/5000 个随机世界导通。",),
            level=EvidenceLevel.D_ESTIMATED,
        )
        self.assertIn("OVERCLAIM", {item.code for item in audit_unit(unit)})

    def test_case_3_global_optimum_overclaim(self) -> None:
        unit = ReviewerTrustUnit(
            claim="(610,17) 是全局最优方案。",
            evidence=("已执行搜索范围内成本最低。",),
            level=EvidenceLevel.D_ESTIMATED,
        )
        self.assertIn("OVERCLAIM", {item.code for item in audit_unit(unit)})
        scoped = ReviewerTrustUnit(
            claim="(610,17) 是已执行搜索范围内成本最低的经验可行方案。",
            evidence=("4500/5000 个随机世界导通。",),
            boundary="更低成本区域未完全覆盖，不作严格全局最优声明。",
            level=EvidenceLevel.D_ESTIMATED,
        )
        self.assertNotIn("OVERCLAIM", {item.code for item in audit_unit(scoped)})

    def test_case_4_defensive_stack(self) -> None:
        unit = ReviewerTrustUnit(
            claim="当前固定样本下，该方案仅可被谨慎地视为可能的经验候选。",
            evidence=("4500/5000 个随机世界导通。",),
            level=EvidenceLevel.D_ESTIMATED,
        )
        self.assertIn("HEDGE_STACK", {item.code for item in audit_unit(unit)})

    def test_case_5_necessary_interpretation_hedge_is_kept(self) -> None:
        unit = ReviewerTrustUnit(
            claim="临界区出现概率快速上升。",
            evidence=("四个经验概率为 0.070、0.209、0.481 和 0.995。",),
            interpretation="该现象可能与有限尺寸效应有关。",
            level=EvidenceLevel.E_INTERPRETATION,
        )
        self.assertNotIn("INTERPRETATION_TOO_STRONG", {item.code for item in audit_unit(unit)})

    def test_case_6_repeated_limitation_and_number_preservation(self) -> None:
        occurrences = [
            LimitationOccurrence("L_Q4_GLOBAL", f"位置{i}", "primary" if i < 2 else "brief")
            for i in range(5)
        ]
        codes = {item.code for item in audit_limitation_budget(occurrences)}
        self.assertEqual(codes, {"REPEATED_PRIMARY_BOUNDARY", "REPEATED_LIMITATION"})
        self.assertFalse(
            preservation_findings(
                "610A+17B，4500/5000=0.9000。",
                "4500/5000 个世界导通，方案为 610A+17B，经验率 0.9000。",
                locked_terms=("610A+17B",),
            )
        )
        self.assertIn(
            "NUMBER_CHANGED",
            {
                item.code
                for item in preservation_findings(
                    "610A+17B，4500/5000=0.9000。",
                    "611A+17B，4500/5000=0.9000。",
                )
            },
        )

    def test_case_7_reviewer_first_abstract_failures(self) -> None:
        review = AbstractReview(
            question_count=4,
            model_object_visible=False,
            model_relation_visible=False,
            answer_visible=True,
            insight_visible=False,
            distinctive_structure_available=True,
            innovation_visible=False,
            progression_visible=False,
            algorithm_soup=True,
            number_dump=True,
            defensive_ending=True,
        )
        self.assertEqual(
            {item.code for item in audit_abstract_review(review)},
            {"AF-01", "AF-02", "AF-04", "AF-05", "AF-06", "AF-07"},
        )

    def test_case_8_reviewer_30_second_recall(self) -> None:
        weak = Reviewer30SecondRecall(
            core_problem="三维微构体导通",
            core_result="615A",
            distinctive_method="Monte Carlo、BFS、并查集",
        )
        self.assertEqual(
            {item.field for item in reviewer_30s_findings(weak)},
            {
                "20s.mathematical_model",
                "20s.progression",
                "30s.trust_reason",
                "30s.final_memory",
            },
        )
        strong = Reviewer30SecondRecall(
            core_problem="有限三维实体能否形成跨电极接触路径",
            mathematical_model="真实实体接触图的 SOURCE--SINK 连通",
            progression="确定性判定到概率、阈值和成本优化",
            core_result="最低点估计阈值为 615A",
            distinctive_method="每个嵌套世界只记录首次导通数量",
            trust_reason="614A 与 615A 的相邻计数直接跨越阈值",
            final_memory="同一接触--连通模型贯穿四问",
        )
        self.assertFalse(reviewer_30s_findings(strong))


if __name__ == "__main__":
    unittest.main()
