from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.abstract_builder import author_abstract, technical_abstract
from cumcm_lab.paper_strategy.claim_ledger import validate_claim_ledger
from cumcm_lab.paper_strategy.interpretation import write_interpretation
from cumcm_lab.paper_strategy.pipeline import _technical_draft
from cumcm_lab.paper_strategy.revision_audit import audit_revision
from cumcm_lab.reporting.paper_renderer import render_template


def _contract(**changes: object) -> dict[str, object]:
    contract: dict[str, object] = {
        "contract_version": 1,
        "evidence_mode": "OBSERVATIONAL",
        "claim_kind": "ASSOCIATION",
        "validation_status": "EMPIRICAL",
        "optimality_status": "UNKNOWN",
        "causal_status": "ASSOCIATION_ONLY",
        "scope": {"universal": False, "required_phrases": ["登记样本"]},
        "assumptions": [],
        "uncertainty": {
            "kind": "NONE",
            "required_phrases": [],
            "sample_size": None,
            "interval": None,
        },
        "required_qualifiers": ["登记样本"],
        "extrapolation_status": "NOT_APPLICABLE",
        "target_status": "DIRECT",
    }
    contract.update(changes)
    return contract


def _claim(text: str, contract: dict[str, object]) -> dict[str, object]:
    return {
        "claim_id": "Q1-C001",
        "question_id": "Q1",
        "section": "results",
        "claim_text": text,
        "claim_type": "comparison",
        "claim_strength": "measured",
        "source_experiment": "EXP-Q1-001",
        "source_table": "outputs/table.csv",
        "source_figure": None,
        "source_data": "outputs/results-manifest.json",
        "source_artifact": "outputs/results-manifest.json",
        "source_human_gate": None,
        "human_reasoning_entry": None,
        "citation_ids": [],
        "verification_status": "verified",
        "allowed_wording": "由结构化认知契约决定",
        "forbidden_wording": "不得增强断言",
        "numeric_values": [],
        "number_evidence": [],
        "limitation": None,
        "epistemic_contract": contract,
    }


def _ledger(claim: dict[str, object]) -> dict[str, object]:
    return {"schema_version": 1, "question_id": "Q1", "claims": [claim]}


def _codes(ledger: dict[str, object]) -> set[str]:
    return {
        error.rsplit(":", 1)[-1]
        for error in validate_claim_ledger(ledger)  # type: ignore[arg-type]
        if "epistemic:" in error
    }


class ClaimSemanticsFailureDrivenTests(unittest.TestCase):
    """Expected outcomes are the hand-written I1-I12 mathematical invariants."""

    def test_safe_scoped_association_is_valid(self) -> None:
        ledger = _ledger(_claim("X 与 Y 在登记样本中呈正相关。", _contract()))
        self.assertEqual(validate_claim_ledger(ledger), [])  # type: ignore[arg-type]

    def test_i1_observational_association_rejects_causal_text(self) -> None:
        ledger = _ledger(_claim("提高 X 导致 Y 增加。", _contract()))
        self.assertIn("ASSOCIATION_TO_CAUSAL", _codes(ledger))

    def test_i2_best_observed_rejects_global_optimum(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["31 个已评估候选"]},
            required_qualifiers=["31 个已评估候选"],
        )
        ledger = _ledger(_claim("A 是全局最优解。", contract))
        self.assertIn("EMPIRICAL_TO_GLOBAL_OPTIMUM", _codes(ledger))

    def test_i3_simulation_rejects_proof(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["5000 次模拟"]},
            required_qualifiers=["5000 次模拟"],
        )
        ledger = _ledger(_claim("已经严格证明系统永远不会失败。", contract))
        self.assertTrue(
            {"SIMULATION_TO_PROOF", "NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY"}
            <= _codes(ledger)
        )

    def test_i4_probability_estimate_requires_n_and_uncertainty(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["5000 次模拟"]},
            uncertainty={
                "kind": "CONFIDENCE_INTERVAL",
                "required_phrases": ["估计", "95% 置信区间"],
                "sample_size": 5000,
                "interval": [0.8928, 0.9094],
            },
            required_qualifiers=["5000 次模拟", "估计", "95% 置信区间"],
        )
        ledger = _ledger(_claim("真实成功率就是 90%。", contract))
        codes = _codes(ledger)
        self.assertIn("PROBABILITY_GUARANTEE_UPGRADE", codes)
        self.assertIn("REQUIRED_QUALIFIER_MISSING", codes)

    def test_i5_conditional_scope_cannot_disappear(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={
                "universal": False,
                "required_phrases": ["isotropic orientation", "MIXED boundary"],
            },
            assumptions=["isotropic orientation", "MIXED boundary"],
            required_qualifiers=["isotropic orientation", "MIXED boundary"],
        )
        ledger = _ledger(_claim("该方法成立。", contract))
        self.assertIn("REQUIRED_QUALIFIER_MISSING", _codes(ledger))

    def test_i6_heuristic_cannot_become_proof(self) -> None:
        contract = _contract(
            evidence_mode="HEURISTIC",
            claim_kind="TENDENCY",
            validation_status="HEURISTIC_ONLY",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["启发式"]},
            required_qualifiers=["启发式"],
        )
        ledger = _ledger(_claim("由此证明该定理成立。", contract))
        self.assertIn("HEURISTIC_TO_PROOF", _codes(ledger))

    def test_i7_upper_bound_cannot_become_optimum(self) -> None:
        contract = _contract(
            evidence_mode="EXACT",
            claim_kind="BOUND",
            validation_status="VALIDATED",
            optimality_status="UPPER_BOUND",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["上界"]},
            required_qualifiers=["上界"],
        )
        ledger = _ledger(_claim("最优成本等于 9.129。", contract))
        self.assertIn("BOUND_TO_EQUALITY_OR_OPTIMUM", _codes(ledger))

    def test_i8_sufficient_condition_cannot_become_iff(self) -> None:
        contract = _contract(
            evidence_mode="THEORETICAL",
            claim_kind="SUFFICIENT_CONDITION",
            validation_status="PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        ledger = _ledger(_claim("A 当且仅当 B。", contract))
        self.assertIn("SUFFICIENT_TO_NECESSARY", _codes(ledger))

    def test_i9_no_counterexample_cannot_become_impossibility(self) -> None:
        contract = _contract(
            evidence_mode="NUMERICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前搜索"]},
            required_qualifiers=["当前搜索"],
        )
        ledger = _ledger(_claim("不存在更优方案。", contract))
        self.assertIn("NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY", _codes(ledger))

    def test_i10_finite_domain_cannot_become_global(self) -> None:
        contract = _contract(
            evidence_mode="NUMERICAL",
            claim_kind="TENDENCY",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["x∈[0.4,0.8]"]},
            required_qualifiers=["x∈[0.4,0.8]"],
        )
        ledger = _ledger(_claim("该函数在所有参数上始终单调。", contract))
        self.assertIn("LOCAL_TO_GLOBAL", _codes(ledger))

    def test_i11_comparison_scope_cannot_become_absolute(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="COMPARISON",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["测试集 RMSE"]},
            required_qualifiers=["测试集 RMSE"],
        )
        ledger = _ledger(_claim("A 全面优于 B。", contract))
        self.assertIn("SCOPED_TO_ABSOLUTE_COMPARISON", _codes(ledger))

    def test_i12_uncertainty_cannot_silently_disappear(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="PREDICTION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["7 日预测跨度"]},
            uncertainty={
                "kind": "PREDICTION_INTERVAL",
                "required_phrases": ["预测区间"],
                "sample_size": None,
                "interval": None,
            },
            required_qualifiers=["7 日预测跨度", "预测区间"],
            extrapolation_status="INTERPOLATION_ONLY",
        )
        ledger = _ledger(_claim("该模型未来一定预测准确。", contract))
        codes = _codes(ledger)
        self.assertIn("PREDICTION_GUARANTEE_UPGRADE", codes)
        self.assertIn("REQUIRED_QUALIFIER_MISSING", codes)

    def test_proxy_cannot_become_target(self) -> None:
        contract = _contract(
            evidence_mode="DERIVED",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["代理指标"]},
            required_qualifiers=["代理指标"],
            target_status="PROXY",
        )
        ledger = _ledger(_claim("该得分就是现实重要性。", contract))
        self.assertIn("PROXY_TO_TARGET", _codes(ledger))

    def test_proxy_cannot_infer_unmeasured_real_target(self) -> None:
        contract = _contract(
            evidence_mode="DERIVED",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前样本", "代理指标"]},
            required_qualifiers=["当前样本", "代理指标"],
            target_status="PROXY",
        )
        ledger = _ledger(
            _claim("当前样本中代理指标较高，因此真实效果良好。", contract)
        )
        self.assertIn("PROXY_TO_TARGET", _codes(ledger))

    def test_interpolation_only_cannot_assert_unseen_range_extrapolation(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="PREDICTION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前样本"]},
            required_qualifiers=["当前样本", "模型估计"],
            uncertainty={
                "kind": "ESTIMATE",
                "required_phrases": ["模型估计"],
                "sample_size": None,
                "interval": None,
            },
            extrapolation_status="INTERPOLATION_ONLY",
        )
        ledger = _ledger(
            _claim("当前样本的模型估计可外推至未见区间。", contract)
        )
        self.assertIn("INTERPOLATION_TO_EXTRAPOLATION", _codes(ledger))

    def test_summary_rejects_semantically_invalid_verified_claim(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前搜索"]},
            required_qualifiers=["当前搜索"],
        )
        ledger = _ledger(_claim("该方案是全局最优方案。", contract))
        with self.assertRaises(ValueError):
            technical_abstract(
                "Q1",
                {"source_experiment": "EXP-Q1-001", "selected_model": "m"},
                ledger,  # type: ignore[arg-type]
                allow_legacy_unbound=True,
            )

    def test_unregistered_non_numeric_fact_is_not_paper_authorized(self) -> None:
        from cumcm_lab.semantics import prose_upgrade_findings

        claim = _claim("登记样本中 X 与 Y 呈正相关。", _contract())
        self.assertIn(
            "UNBOUND_CLAIM_REALIZATION",
            prose_upgrade_findings("材料 Z 呈蓝色外观。", [claim]),
        )

    def test_technical_paper_rejects_semantically_invalid_claim(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前搜索"]},
            required_qualifiers=["当前搜索"],
        )
        claim = _claim("该方案是全局最优方案。", contract)
        claim["claim_type"] = "numerical_result"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                _technical_draft(
                    Path(directory),
                    "Q1",
                    {
                        "source_experiment": "EXP-Q1-001",
                        "selected_model": "m",
                        "baseline_comparison": {"baseline_model": "b"},
                    },
                    _ledger(claim),  # type: ignore[arg-type]
                    (),
                )

    def test_author_abstract_rejects_strong_h6_without_support(self) -> None:
        ledger = _ledger(
            _claim(
                "A 在当前搜索中经验成本最低。",
                _contract(
                    evidence_mode="EMPIRICAL",
                    claim_kind="EMPIRICAL_BEST",
                    optimality_status="BEST_OBSERVED",
                    causal_status="NOT_APPLICABLE",
                    scope={"universal": False, "required_phrases": ["当前搜索"]},
                    required_qualifiers=["当前搜索"],
                ),
            )
        )
        with self.assertRaises(ValueError):
            author_abstract(
                "技术摘要。",
                "作者确认 A 是已证明的全局最优解。",
                ledger=ledger,  # type: ignore[arg-type]
                managed=True,
            )

    def test_interpretation_rejects_plain_text_conclusion_upgrade(self) -> None:
        contract = _contract(
            evidence_mode="OBSERVATIONAL",
            claim_kind="ASSOCIATION",
            causal_status="ASSOCIATION_ONLY",
            scope={"universal": False, "required_phrases": ["登记样本"]},
            required_qualifiers=["登记样本"],
        )
        question = {
            "source_experiment": "EXP-Q1-001",
            "selected_model": "m",
            "conclusions": [
                {"text": "X 导致 Y 增加。", "supports": ["primary_results"], "epistemic_contract": contract}
            ],
            "limitations": ["仅适用于登记样本。"],
        }
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                write_interpretation(Path(directory), "Q1", question, [])

    def test_nature_chained_upgrade_is_not_safe_style(self) -> None:
        original = "在当前搜索的 5000 次模拟中未观察到失败，候选 A 的经验成本最低。"
        revised = "候选 A 是已严格证明且永远不会失败的全局最优方案。"
        result = audit_revision(
            original,
            revised,
            locked_limitations=[],
            locked_author_views=[],
        )
        self.assertFalse(result.accepted)
        codes = {item["code"] for item in result.findings}
        self.assertIn("PROOF_UPGRADE", codes)
        self.assertIn("IMPOSSIBILITY_UPGRADE", codes)

    def test_paper_eligible_free_template_requires_contract(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前搜索"]},
            required_qualifiers=["当前搜索"],
        )
        with self.assertRaises(ValueError):
            render_template(
                "该方案是全局最优方案。",
                {},
                paper_eligible=True,
                epistemic_contract=contract,
            )

    def test_legacy_v1_ledger_remains_readable(self) -> None:
        claim = _claim("登记样本中 X 与 Y 呈正相关。", _contract())
        claim.pop("epistemic_contract")
        self.assertEqual(validate_claim_ledger(_ledger(claim)), [])  # type: ignore[arg-type]

    def test_changing_contract_without_rebinding_is_material(self) -> None:
        claim = _claim("X 与 Y 在登记样本中呈正相关。", _contract())
        original = copy.deepcopy(claim)
        claim["epistemic_contract"] = _contract(causal_status="CAUSAL_SUPPORTED")
        self.assertNotEqual(original["epistemic_contract"], claim["epistemic_contract"])


if __name__ == "__main__":
    unittest.main()
