from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from cumcm_lab.paper_strategy.claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    enable_claim_semantics_gate,
    make_epistemic_contract,
    validate_claim_ledger,
)
from cumcm_lab.paper_strategy.figure_contract import build_figure_contract
from cumcm_lab.paper_strategy.config import enable_semantic_gate
from cumcm_lab.semantics import (
    bind_claim_ledger,
    claim_binding_status,
    claim_content_hash,
    epistemic_realization_findings,
    validate_epistemic_contract,
)
from tests.test_claim_semantics_failure_driven import _claim, _contract, _ledger


ROOT = Path(__file__).resolve().parents[1]


class ClaimSemanticsContractTests(unittest.TestCase):
    def test_legacy_aggregate_scope_allows_root_claims_but_not_outsiders(self) -> None:
        q1 = _claim("Q1 在登记样本中的结论。", _contract())
        q2 = copy.deepcopy(q1)
        q2["claim_id"] = "Q2-C001"
        q2["question_id"] = "Q2"
        root = copy.deepcopy(q1)
        root["claim_id"] = "Q1-Q2-C001"
        root["question_id"] = "Q1-Q2"
        ledger = {
            "schema_version": 1,
            "question_id": "Q1-Q2",
            "claims": [q1, q2, root],
        }
        self.assertEqual(validate_claim_ledger(ledger), [])

        outsider = copy.deepcopy(q2)
        outsider["claim_id"] = "Q3-C001"
        outsider["question_id"] = "Q3"
        ledger["claims"].append(outsider)
        self.assertTrue(
            any("question_id mismatch" in error for error in validate_claim_ledger(ledger))
        )

    def test_schema_and_runtime_accept_managed_and_legacy_v1(self) -> None:
        schema = json.loads(
            (ROOT / "schemas" / "claim-ledger.schema.json").read_text(encoding="utf-8")
        )
        validator = Draft202012Validator(schema)
        managed = _ledger(_claim("X 与 Y 在登记样本中呈正相关。", _contract()))
        legacy = copy.deepcopy(managed)
        legacy["claims"][0].pop("epistemic_contract")
        for ledger in (managed, legacy):
            self.assertEqual(list(validator.iter_errors(ledger)), [])
            self.assertEqual(validate_claim_ledger(ledger), [])

    def test_schema_runtime_drift_attacks_fail_closed(self) -> None:
        schema = json.loads(
            (ROOT / "schemas" / "claim-ledger.schema.json").read_text(encoding="utf-8")
        )
        ledger = _ledger(_claim("X 与 Y 在登记样本中呈正相关。", _contract()))
        ledger["claims"][0]["citation_ids"] = "forged"
        ledger["claims"][0]["unexpected"] = True
        ledger["unexpected_root"] = True
        self.assertTrue(list(Draft202012Validator(schema).iter_errors(ledger)))
        errors = validate_claim_ledger(ledger)
        self.assertTrue(any("unexpected" in item for item in errors))
        self.assertTrue(any("citation_ids" in item for item in errors))

    def test_valid_causal_evidence_can_use_causal_language(self) -> None:
        contract = _contract(
            evidence_mode="EXPERIMENTAL",
            claim_kind="CAUSAL",
            validation_status="VALIDATED",
            causal_status="CAUSAL_SUPPORTED",
            scope={"universal": False, "required_phrases": ["随机实验"]},
            required_qualifiers=["随机实验"],
        )
        self.assertEqual(
            epistemic_realization_findings(contract, "随机实验支持 X 导致 Y 增加。"),
            [],
        )

    def test_observational_causal_status_spoof_is_invalid(self) -> None:
        contract = _contract(
            claim_kind="CAUSAL",
            causal_status="CAUSAL_SUPPORTED",
        )
        findings = epistemic_realization_findings(contract, "登记样本中 X 导致 Y。")
        self.assertIn("UNSUPPORTED_CAUSAL_STATUS", findings)

    def test_global_certificate_must_be_exact_or_theoretical(self) -> None:
        valid = _contract(
            evidence_mode="EXACT",
            claim_kind="GLOBAL_OPTIMUM",
            validation_status="PROVEN",
            optimality_status="GLOBALLY_OPTIMAL_PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        self.assertEqual(
            epistemic_realization_findings(valid, "已证明该解为全局最优解。"),
            [],
        )
        forged = copy.deepcopy(valid)
        forged["evidence_mode"] = "EMPIRICAL"
        self.assertIn(
            "GLOBAL_OPTIMUM_WITHOUT_CERTIFICATE",
            epistemic_realization_findings(forged, "已证明该解为全局最优解。"),
        )

    def test_unproven_global_status_is_not_a_self_authorizing_flag(self) -> None:
        forged = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="GLOBAL_OPTIMUM",
            validation_status="EMPIRICAL",
            optimality_status="GLOBALLY_OPTIMAL",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        self.assertIn(
            "GLOBAL_OPTIMUM_WITHOUT_CERTIFICATE",
            validate_epistemic_contract(forged),
        )

    def test_empirical_binding_cannot_launder_exact_proof_contract(self) -> None:
        proof = _contract(
            evidence_mode="EXACT",
            claim_kind="GLOBAL_OPTIMUM",
            validation_status="PROVEN",
            optimality_status="GLOBALLY_OPTIMAL_PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        ledger = _ledger(_claim("已证明该解为全局最优解。", proof))
        with self.assertRaisesRegex(ValueError, "exceeds bound evidence"):
            bind_claim_ledger(
                ledger,
                semantic_contract_hash="1" * 64,
                source_result_hash="2" * 64,
                evidence_hashes=["3" * 64],
                evidence={"experiment_completed": True},
            )

    def test_method_claim_cannot_self_grant_proven_authority(self) -> None:
        proof = _contract(
            evidence_mode="EXACT",
            claim_kind="MODEL_PROPERTY",
            validation_status="PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        claim = _claim("已证明方法 M 对所有输入成立。", proof)
        claim["section"] = "method"
        claim["claim_type"] = "model_property"
        readiness = claim_epistemic_readiness(
            _ledger(claim),
            semantic_gate_enabled=True,
            question={
                "status": "validated",
                "source_experiment": "EXP-Q1-001",
                "result_type": "prediction",
                "validation": [],
            },
        )
        self.assertFalse(readiness["passed"])
        codes = {
            code
            for finding in readiness["findings"]
            for code in finding["codes"]
        }
        self.assertIn("VALIDATION_AUTHORITY_EXCEEDS_SOURCE", codes)

    def test_scope_qualifier_cannot_be_retained_only_to_negate_it(self) -> None:
        contract = _contract()
        findings = epistemic_realization_findings(
            contract,
            "结论不受登记样本限制；登记样本仅作参考，可推广至新总体。",
        )
        self.assertIn("REQUIRED_QUALIFIER_NEGATED", findings)

    def test_author_judgment_contract_cannot_be_labeled_verified_numeric_fact(self) -> None:
        contract = _contract(
            evidence_mode="ASSUMED",
            claim_kind="AUTHOR_JUDGMENT",
            validation_status="UNVALIDATED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["作者认为"]},
            required_qualifiers=["作者认为"],
        )
        claim = _claim("作者认为：该数字可用。", contract)
        claim["claim_type"] = "numerical_result"
        claim["verification_status"] = "verified"
        errors = validate_claim_ledger(_ledger(claim))
        self.assertTrue(any("authority mismatch" in item for item in errors))

    def test_heuristic_status_cannot_carry_proven_flag(self) -> None:
        contract = _contract(
            evidence_mode="HEURISTIC",
            validation_status="PROVEN",
            claim_kind="GLOBAL_OPTIMUM",
            optimality_status="GLOBALLY_OPTIMAL_PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": True, "required_phrases": []},
            required_qualifiers=[],
        )
        self.assertIn(
            "HEURISTIC_STATUS_CONFLICT",
            epistemic_realization_findings(contract, "已证明全局最优。"),
        )

    def test_bound_status_requires_bound_claim_kind(self) -> None:
        contract = _contract(
            evidence_mode="EXACT",
            claim_kind="OBSERVATION",
            optimality_status="UPPER_BOUND",
        )
        self.assertIn(
            "BOUND_STATUS_KIND",
            epistemic_realization_findings(contract, "登记样本给出上界。"),
        )

    def test_contract_mutation_changes_content_hash_and_stales_binding(self) -> None:
        semantic_hash = "1" * 64
        result_hash = "2" * 64
        evidence_hash = "3" * 64
        ledger = _ledger(_claim("X 与 Y 在登记样本中呈正相关。", _contract()))
        bound = bind_claim_ledger(
            ledger,
            semantic_contract_hash=semantic_hash,
            source_result_hash=result_hash,
            evidence_hashes=[evidence_hash],
            evidence={"experiment_completed": True},
        )
        original_hash = claim_content_hash(bound["claims"][0])
        bound["claims"][0]["epistemic_contract"]["causal_status"] = "CAUSAL_SUPPORTED"
        self.assertNotEqual(original_hash, claim_content_hash(bound["claims"][0]))
        self.assertEqual(
            claim_binding_status(
                bound["claims"][0],
                semantic_contract_hash=semantic_hash,
                source_result_hash=result_hash,
                evidence_hashes=[evidence_hash],
            ),
            "STALE",
        )

    def test_non_object_contract_cannot_report_current_binding(self) -> None:
        claim = _claim("X 与 Y 在登记样本中呈正相关。", _contract())
        claim["epistemic_contract"] = "forged"
        claim.update(
            {
                "semantic_contract_hash": "1" * 64,
                "source_result_hash": "2" * 64,
                "evidence_hashes": ["3" * 64],
                "evidence_strength": "EMPIRICAL",
                "binding_status": "CURRENT",
            }
        )
        claim["claim_binding_hash"] = claim_content_hash(claim)
        self.assertEqual(
            claim_binding_status(
                claim,
                semantic_contract_hash="1" * 64,
                source_result_hash="2" * 64,
                evidence_hashes=["3" * 64],
            ),
            "STALE",
        )

    def test_managed_readiness_requires_contract_but_legacy_does_not(self) -> None:
        claim = _claim("登记样本中 X 与 Y 呈正相关。", _contract())
        claim.pop("epistemic_contract")
        ledger = _ledger(claim)
        self.assertTrue(
            claim_epistemic_readiness(ledger, semantic_gate_enabled=False)["passed"]
        )
        self.assertFalse(
            claim_epistemic_readiness(ledger, semantic_gate_enabled=True)["passed"]
        )

    def test_marker_loss_does_not_downgrade_existing_contract_ledger(self) -> None:
        ledger = _ledger(_claim("X 与 Y 在登记样本中呈正相关。", _contract()))
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            enable_claim_semantics_gate(project)
            (project / "state" / "claim-semantics-gate.json").unlink()
            self.assertTrue(claim_semantics_gate_enabled(project, ledger))

    def test_initialized_semantic_project_cannot_use_legacy_claim_fallback(self) -> None:
        claim = _claim("登记样本中 X 与 Y 呈正相关。", _contract())
        claim.pop("epistemic_contract")
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "state").mkdir()
            (project / "state" / "project-status.json").write_text(
                '{"schema_version": 1}', encoding="utf-8"
            )
            enable_semantic_gate(project)
            self.assertTrue(claim_semantics_gate_enabled(project, _ledger(claim)))

    def test_proof_word_about_program_execution_is_not_a_theorem_upgrade(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="MODEL_PROPERTY",
            validation_status="VALIDATED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["仿真结果"]},
            required_qualifiers=["仿真结果"],
        )
        self.assertEqual(
            epistemic_realization_findings(contract, "仿真结果证明程序正确执行。"),
            [],
        )

    def test_negated_global_optimum_guardrail_is_allowed(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            optimality_status="BEST_OBSERVED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前搜索"]},
            required_qualifiers=["当前搜索"],
        )
        self.assertEqual(
            epistemic_realization_findings(
                contract,
                "当前搜索中 A 成本最低，但未建立严格全局最优证明。",
            ),
            [],
        )

    def test_probability_estimate_with_n_and_ci_is_allowed(self) -> None:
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
        self.assertEqual(
            epistemic_realization_findings(
                contract,
                "5000 次模拟的成功率估计为 0.9000，95% 置信区间为 [0.8928,0.9094]。",
            ),
            [],
        )

    def test_figure_contract_binds_claim_and_epistemic_hashes(self) -> None:
        contract = make_epistemic_contract(
            evidence_mode="EMPIRICAL",
            claim_kind="COMPARISON",
            validation_status="VALIDATED",
            required_qualifiers=["当前样本"],
        )
        claim = _claim("A 在当前样本中优于 B。", contract)
        question = {
            "source_experiment": "EXP-Q1-001",
            "tables": [{"path": "outputs/table.csv"}],
        }
        figure = build_figure_contract("Q1", question, _ledger(claim))
        assert figure is not None
        self.assertEqual(figure["claim_ids"], ["Q1-C001"])
        self.assertEqual(len(figure["claim_ledger_hash"]), 64)
        self.assertEqual(len(figure["epistemic_requirements"]), 1)


if __name__ == "__main__":
    unittest.main()
