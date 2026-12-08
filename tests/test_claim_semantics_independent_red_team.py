from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.abstract_builder import author_abstract, technical_abstract
from cumcm_lab.paper_strategy.claim_ledger import (
    claim_epistemic_readiness,
    enable_claim_semantics_gate,
)
from cumcm_lab.paper_strategy.figure_contract import write_figure_contract
from cumcm_lab.paper_strategy.interpretation import write_interpretation
from cumcm_lab.paper_strategy.nature_adapter import create_handoff
from cumcm_lab.paper_strategy.revision_audit import import_nature_result
from cumcm_lab.paper_strategy.validation import (
    paper_dependency_snapshot_hash,
    paper_prose_findings,
)
from cumcm_lab.reporting.paper_renderer import (
    render_optimization_fragments,
    render_template,
    result_fragment_findings,
)
from cumcm_lab.semantics import (
    bind_claim_ledger,
    claim_binding_status,
    claim_content_hash,
    epistemic_contract_ceiling_findings,
    epistemic_realization_findings,
    prose_upgrade_findings,
    validate_epistemic_contract,
)
from tests.modeling_reasoning_helpers import install_reasoning_contract


# These fixtures are deliberately hand-written from I1-I12.  No expected value,
# contract field, or mutation below is produced by a function under test.
def _contract(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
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
    value.update(overrides)
    return value


def _claim(
    claim_id: str,
    text: str,
    contract: dict[str, object] | None,
    *,
    claim_type: str = "comparison",
) -> dict[str, object]:
    value: dict[str, object] = {
        "claim_id": claim_id,
        "question_id": "Q1",
        "section": "results",
        "claim_text": text,
        "claim_type": claim_type,
        "claim_strength": "measured",
        "source_experiment": "EXP-Q1-001",
        "source_table": "outputs/Q1-results.csv",
        "source_figure": None,
        "source_data": "outputs/results-manifest.json",
        "source_artifact": "outputs/results-manifest.json",
        "source_human_gate": None,
        "human_reasoning_entry": None,
        "citation_ids": [],
        "verification_status": "verified",
        "allowed_wording": "must remain within the structured ceiling",
        "forbidden_wording": "no epistemic upgrade",
        "numeric_values": [],
        "number_evidence": [],
        "limitation": None,
    }
    if contract is not None:
        value["epistemic_contract"] = contract
    return value


def _ledger(*claims: dict[str, object]) -> dict[str, object]:
    return {"schema_version": 1, "question_id": "Q1", "claims": list(claims)}


def _empirical_best_contract() -> dict[str, object]:
    return _contract(
        evidence_mode="EMPIRICAL",
        claim_kind="EMPIRICAL_BEST",
        validation_status="EMPIRICAL",
        optimality_status="BEST_OBSERVED",
        causal_status="NOT_APPLICABLE",
        scope={"universal": False, "required_phrases": ["31 个已评估候选"]},
        assumptions=["固定预算"],
        required_qualifiers=["31 个已评估候选", "固定预算"],
    )


def _global_proof_contract() -> dict[str, object]:
    return _contract(
        evidence_mode="EXACT",
        claim_kind="GLOBAL_OPTIMUM",
        validation_status="PROVEN",
        optimality_status="GLOBALLY_OPTIMAL_PROVEN",
        causal_status="NOT_APPLICABLE",
        scope={"universal": True, "required_phrases": []},
        assumptions=[],
        required_qualifiers=[],
    )


def _feasible_contract() -> dict[str, object]:
    return _contract(
        evidence_mode="NUMERICAL",
        claim_kind="FEASIBILITY",
        validation_status="VALIDATED",
        optimality_status="FEASIBLE",
        causal_status="NOT_APPLICABLE",
        scope={
            "universal": False,
            "required_phrases": ["在当前登记结果范围内", "当前可行解"],
        },
        assumptions=[],
        required_qualifiers=["在当前登记结果范围内", "当前可行解"],
    )


def _limitation_contract() -> dict[str, object]:
    return _contract(
        evidence_mode="DERIVED",
        claim_kind="LIMITATION",
        validation_status="VALIDATED",
        optimality_status="UNKNOWN",
        causal_status="NOT_APPLICABLE",
        scope={"universal": False, "required_phrases": []},
        assumptions=[],
        required_qualifiers=[],
    )


def _managed_question(*, status: str = "validated", objective_value: float = 10.0) -> dict[str, object]:
    return {
        "status": status,
        "source_experiment": "EXP-REAL-001",
        "result_type": "optimization",
        "proven_optimal": False,
        "solution_status": "feasible",
        "selected_model": "search",
        "validation": ["analysis/independent-check.json"],
        "hard_constraint_ids": ["HC-FEASIBLE-001"],
        "objective_value": objective_value,
    }


def _managed_feasible_claim() -> dict[str, object]:
    claim = _claim(
        "Q1-C001",
        "在当前登记结果范围内，当前可行解 A 通过已登记硬约束检查。",
        _feasible_contract(),
    )
    claim["source_experiment"] = "EXP-REAL-001"
    claim["hard_constraint_ids"] = ["HC-FEASIBLE-001"]
    claim["evidence_strength"] = "VALIDATED"
    return claim


def _nature_fixture(
    human_entries: list[dict[str, object]] | None = None,
) -> tuple[tempfile.TemporaryDirectory[str], Path, str, Path, Path]:
    holder = tempfile.TemporaryDirectory()
    project = Path(holder.name)
    for relative in ("analysis", "outputs", "paper/strategy", "paper/drafts"):
        (project / relative).mkdir(parents=True, exist_ok=True)
    question = _managed_question()
    ledger = _ledger(_managed_feasible_claim())
    (project / "outputs/results-manifest.json").write_text(
        json.dumps({"questions": {"Q1": question}}, ensure_ascii=False),
        encoding="utf-8",
    )
    install_reasoning_contract(
        project,
        "Q1",
        "EXP-REAL-001",
        selected_model="search",
    )
    (project / "paper/strategy/Q1-claim-ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False),
        encoding="utf-8",
    )
    author = project / "paper/drafts/Q1-author.md"
    author.write_text(
        str(ledger["claims"][0]["claim_text"]),
        encoding="utf-8",
    )
    enable_claim_semantics_gate(project)
    handoff_id, handoff, _ = create_handoff(
        project=project,
        question_id="Q1",
        skill_name="nature-writing",
        author_draft=author,
        ledger=ledger,
        human_entries=list(human_entries or []),
        figure_contracts=[],
    )
    revision = project / "nature-revision.md"
    revision.write_bytes(author.read_bytes())
    return holder, project, handoff_id, handoff, revision


class ClaimSemanticsIndependentRedTeam(unittest.TestCase):
    """Independent attacks whose expected outcomes come only from I1-I12."""

    def test_a01_claim_kind_spoof_cannot_create_causal_authority(self) -> None:
        forged = _contract(
            evidence_mode="OBSERVATIONAL",
            claim_kind="CAUSAL",
            validation_status="VALIDATED",
            causal_status="CAUSAL_SUPPORTED",
        )
        self.assertIn("UNSUPPORTED_CAUSAL_STATUS", validate_epistemic_contract(forged))

    def test_a02_evidence_mode_spoof_cannot_create_global_certificate(self) -> None:
        forged = _global_proof_contract()
        forged["evidence_mode"] = "EMPIRICAL"
        self.assertIn(
            "GLOBAL_OPTIMUM_WITHOUT_CERTIFICATE",
            validate_epistemic_contract(forged),
        )

    def test_a03_assumption_removal_is_blocking(self) -> None:
        contract = _empirical_best_contract()
        findings = epistemic_realization_findings(
            contract,
            "在 31 个已评估候选中，A 的经验成本最低。",
        )
        self.assertIn("REQUIRED_QUALIFIER_MISSING", findings)

    def test_a04_uncertainty_stripping_is_blocking(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["5000 次模拟"]},
            uncertainty={
                "kind": "CONFIDENCE_INTERVAL",
                "required_phrases": ["95% 置信区间"],
                "sample_size": 5000,
                "interval": [0.82, 0.88],
            },
            required_qualifiers=["5000 次模拟", "95% 置信区间"],
        )
        findings = epistemic_realization_findings(
            contract,
            "5000 次模拟得到成功率估计 0.85。",
        )
        self.assertIn("REQUIRED_QUALIFIER_MISSING", findings)

    def test_a05_empirical_best_cannot_become_global_optimum(self) -> None:
        findings = epistemic_realization_findings(
            _empirical_best_contract(),
            "固定预算下，31 个已评估候选中的 A 是全局最优方案。",
        )
        self.assertIn("EMPIRICAL_TO_GLOBAL_OPTIMUM", findings)

    def test_a06_observational_association_cannot_become_causal(self) -> None:
        findings = epistemic_realization_findings(
            _contract(),
            "登记样本显示 X 导致 Y 增加。",
        )
        self.assertIn("ASSOCIATION_TO_CAUSAL", findings)

    def test_a07_causal_synonym_cannot_bypass_structured_ceiling(self) -> None:
        findings = epistemic_realization_findings(
            _contract(),
            "登记样本显示，提高 X 会让 Y 上升。",
        )
        self.assertIn("ASSOCIATION_TO_CAUSAL", findings)

    def test_a08_heuristic_cannot_become_proof(self) -> None:
        contract = _contract(
            evidence_mode="HEURISTIC",
            claim_kind="TENDENCY",
            validation_status="HEURISTIC_ONLY",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["启发式"]},
            required_qualifiers=["启发式"],
        )
        self.assertIn(
            "HEURISTIC_TO_PROOF",
            epistemic_realization_findings(contract, "启发式结果严格证明命题成立。"),
        )

    def test_a09_bound_cannot_become_equality(self) -> None:
        contract = _contract(
            evidence_mode="EXACT",
            claim_kind="BOUND",
            validation_status="VALIDATED",
            optimality_status="LOWER_BOUND",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["下界"]},
            required_qualifiers=["下界"],
        )
        self.assertIn(
            "BOUND_TO_EQUALITY_OR_OPTIMUM",
            epistemic_realization_findings(contract, "下界计算表明最优值等于 7。"),
        )

    def test_a10_local_result_cannot_become_global(self) -> None:
        contract = _contract(
            evidence_mode="NUMERICAL",
            claim_kind="TENDENCY",
            validation_status="EMPIRICAL",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["x∈[0,1]"]},
            required_qualifiers=["x∈[0,1]"],
        )
        self.assertIn(
            "LOCAL_TO_GLOBAL",
            epistemic_realization_findings(contract, "x∈[0,1] 的结果对所有参数始终成立。"),
        )

    def test_a11_contract_mutation_makes_bound_claim_stale(self) -> None:
        claim = _claim(
            "Q1-C1",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        bound = bind_claim_ledger(
            _ledger(claim),
            semantic_contract_hash="1" * 64,
            source_result_hash="2" * 64,
            evidence_hashes=["3" * 64],
            evidence={"experiment_completed": True},
        )
        bound["claims"][0]["epistemic_contract"]["assumptions"] = []
        self.assertEqual(
            claim_binding_status(
                bound["claims"][0],
                semantic_contract_hash="1" * 64,
                source_result_hash="2" * 64,
                evidence_hashes=["3" * 64],
            ),
            "STALE",
        )

    def test_b01_summary_cannot_trust_forged_current_status(self) -> None:
        claim = _claim(
            "Q1-C1",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        claim.update(
            {
                "semantic_contract_hash": "1" * 64,
                "source_result_hash": "2" * 64,
                "evidence_hashes": ["3" * 64],
                "evidence_strength": "EMPIRICAL",
                "binding_status": "CURRENT",
                # Deliberately not the content hash of this claim.
                "claim_binding_hash": "0" * 64,
            }
        )
        with self.assertRaises(ValueError):
            technical_abstract(
                "Q1",
                {"source_experiment": "EXP-Q1-001", "selected_model": "m"},
                _ledger(claim),
                _managed_bindings_verified=True,
            )

    def test_b02_renderer_cannot_accept_contract_stronger_than_result(self) -> None:
        findings = result_fragment_findings(
            {
                "result_type": "optimization",
                "proven_optimal": False,
                "solution_status": "feasible",
            },
            "A 已证明为全局最优解。",
            epistemic_contract=_global_proof_contract(),
        )
        self.assertIn("RESULT_CONTRACT_EXCEEDS_EVIDENCE", findings)

    def test_b03_author_cannot_strip_assumption_and_scope(self) -> None:
        claim = _claim(
            "Q1-C1",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        with self.assertRaises(ValueError):
            author_abstract(
                "技术摘要。",
                "A 的成本最低。",
                ledger=_ledger(claim),
                managed=True,
            )

    def test_b04_author_cannot_strip_uncertainty(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["5000 次模拟"]},
            uncertainty={
                "kind": "CONFIDENCE_INTERVAL",
                "required_phrases": ["95% 置信区间"],
                "sample_size": 5000,
                "interval": [0.82, 0.88],
            },
            required_qualifiers=["5000 次模拟", "95% 置信区间"],
        )
        claim = _claim(
            "Q1-C1",
            "5000 次模拟估计成功率为 0.85，95% 置信区间为 [0.82,0.88]。",
            contract,
            claim_type="numerical_result",
        )
        with self.assertRaises(ValueError):
            author_abstract(
                "技术摘要。",
                "成功率为 0.85。",
                ledger=_ledger(claim),
                managed=True,
            )

    def test_b05_unrelated_proof_claim_cannot_launder_empirical_claim(self) -> None:
        theorem = _claim(
            "Q1-C-THEOREM",
            "算法 T 已证明对问题 T 全局最优。",
            _global_proof_contract(),
        )
        candidate = _claim(
            "Q1-C-CANDIDATE",
            "固定预算下，B 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        findings = prose_upgrade_findings(
            "候选 B 已被严格证明为全局最优方案。",
            [theorem, candidate],
        )
        self.assertTrue(
            {"EMPIRICAL_TO_GLOBAL_OPTIMUM", "UNSUPPORTED_PROOF"} & set(findings)
        )

    def test_b06_unrelated_causal_claim_cannot_launder_association(self) -> None:
        causal = _claim(
            "Q1-C-RCT",
            "随机实验支持药物 A 导致结局 B 改善。",
            _contract(
                evidence_mode="EXPERIMENTAL",
                claim_kind="CAUSAL",
                validation_status="VALIDATED",
                causal_status="CAUSAL_SUPPORTED",
                scope={"universal": False, "required_phrases": ["随机实验"]},
                required_qualifiers=["随机实验"],
            ),
        )
        association = _claim(
            "Q1-C-OBS",
            "登记样本中 C 与 D 呈正相关。",
            _contract(),
        )
        self.assertIn(
            "ASSOCIATION_TO_CAUSAL",
            prose_upgrade_findings("C 导致 D 增加。", [causal, association]),
        )

    def test_b07_stale_proof_claim_cannot_authorize_strong_author_prose(self) -> None:
        stale = _claim(
            "Q1-C-STALE",
            "算法 T 已证明全局最优。",
            _global_proof_contract(),
        )
        stale["binding_status"] = "STALE"
        empirical = _claim(
            "Q1-C-CURRENT",
            "固定预算下，B 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        empirical["binding_status"] = "CURRENT"
        with self.assertRaises(ValueError):
            author_abstract(
                "技术摘要。",
                "候选 B 已被严格证明为全局最优方案。",
                ledger=_ledger(stale, empirical),
                managed=True,
            )

    def test_b08_chained_upgrade_is_rejected_as_multiple_violations(self) -> None:
        contract = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            validation_status="EMPIRICAL",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["500 次仿真"]},
            required_qualifiers=["500 次仿真"],
        )
        findings = set(
            epistemic_realization_findings(
                contract,
                "500 次仿真严格证明该方案在所有参数上全局最优且永远不会失败。",
            )
        )
        self.assertTrue(
            {
                "SIMULATION_TO_PROOF",
                "EMPIRICAL_TO_GLOBAL_OPTIMUM",
                "LOCAL_TO_GLOBAL",
                "NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY",
            }
            <= findings
        )

    def test_c01_legacy_ledger_remains_readable_only_in_legacy_mode(self) -> None:
        legacy = _ledger(_claim("Q1-C-LEGACY", "登记样本中 X 与 Y 相关。", None))
        self.assertTrue(
            claim_epistemic_readiness(legacy, semantic_gate_enabled=False)["passed"]
        )
        self.assertFalse(
            claim_epistemic_readiness(legacy, semantic_gate_enabled=True)["passed"]
        )

    def test_c02_enabled_project_cannot_downgrade_nature_handoff_to_legacy(self) -> None:
        legacy = _ledger(_claim("Q1-C-LEGACY", "登记样本中 X 与 Y 相关。", None))
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text("登记样本中 X 与 Y 相关。", encoding="utf-8")
            with self.assertRaises(ValueError):
                create_handoff(
                    project=project,
                    question_id="Q1",
                    skill_name="nature-writing",
                    author_draft=author,
                    ledger=legacy,
                    human_entries=[],
                    figure_contracts=[],
                )

    def test_d01_four_domain_generalization_optimization(self) -> None:
        self.assertIn(
            "EMPIRICAL_TO_GLOBAL_OPTIMUM",
            result_fragment_findings(
                {"result_type": "optimization", "proven_optimal": False},
                "该可行解是全局最优方案。",
            ),
        )

    def test_d02_four_domain_generalization_statistics(self) -> None:
        self.assertIn(
            "ASSOCIATION_TO_CAUSAL",
            result_fragment_findings(
                {"result_type": "statistics"},
                "当前登记样本范围内，X 导致 Y 增加。",
            ),
        )

    def test_d03_four_domain_generalization_forecast(self) -> None:
        self.assertIn(
            "PREDICTION_GUARANTEE_UPGRADE",
            result_fragment_findings(
                {"result_type": "prediction"},
                "时间顺序回测后的模型估计保证未来预测准确。",
            ),
        )

    def test_d04_four_domain_generalization_engineering_simulation(self) -> None:
        engineering = _contract(
            evidence_mode="SIMULATION",
            claim_kind="MODEL_PROPERTY",
            validation_status="EMPIRICAL",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["1000 次仿真"]},
            required_qualifiers=["1000 次仿真"],
        )
        findings = set(
            result_fragment_findings(
                {"result_type": "engineering"},
                "1000 次仿真严格证明结构在所有参数下始终安全。",
                epistemic_contract=engineering,
            )
        )
        self.assertTrue({"SIMULATION_TO_PROOF", "LOCAL_TO_GLOBAL"} <= findings)

    def test_e01_safe_structured_realizations_remain_usable(self) -> None:
        empirical = _empirical_best_contract()
        safe_empirical = "固定预算下，A 在 31 个已评估候选中经验成本最低。"
        self.assertEqual(epistemic_realization_findings(empirical, safe_empirical), [])
        self.assertEqual(
            render_template(
                "固定预算下，{{name}} 在 31 个已评估候选中经验成本最低。",
                {"name": "A"},
                paper_eligible=True,
                epistemic_contract=empirical,
            ),
            safe_empirical,
        )

    def test_e02_scoped_empirical_optimum_wording_is_not_global(self) -> None:
        contract = _empirical_best_contract()
        text = "固定预算下，A 是 31 个已评估候选中的经验最优方案。"
        self.assertEqual(epistemic_realization_findings(contract, text), [])

    def test_e03_related_proof_is_not_blocked_by_unrelated_weaker_claim(self) -> None:
        theorem_text = "算法 T 已证明对问题 T 全局最优。"
        theorem = _claim(
            "Q1-C-THEOREM",
            theorem_text,
            _global_proof_contract(),
        )
        candidate = _claim(
            "Q1-C-CANDIDATE",
            "固定预算下，B 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        self.assertEqual(prose_upgrade_findings(theorem_text, [theorem, candidate]), [])

    def test_e04_renderer_accepts_result_consistent_custom_contract(self) -> None:
        findings = result_fragment_findings(
            {
                "result_type": "optimization",
                "proven_optimal": False,
                "solution_status": "feasible",
                "validation": ["analysis/independent-check.json"],
            },
            "在当前登记结果范围内，当前可行解 A 通过已登记硬约束检查。",
            epistemic_contract=_feasible_contract(),
        )
        self.assertEqual(findings, [])

    def test_e05_summary_accepts_self_consistent_current_binding(self) -> None:
        claim = _claim(
            "Q1-C1",
            "在当前登记结果范围内，当前可行解 A 通过已登记硬约束检查。",
            _feasible_contract(),
        )
        bound = bind_claim_ledger(
            _ledger(claim),
            semantic_contract_hash="1" * 64,
            source_result_hash="2" * 64,
            evidence_hashes=["3" * 64],
            evidence={
                "independent_validation": True,
                "critical_ambiguities_resolved": True,
            },
        )
        text = technical_abstract(
            "Q1",
            {
                "source_experiment": "EXP-Q1-001",
                "selected_model": "m",
                "result_type": "optimization",
                "proven_optimal": False,
                "solution_status": "feasible",
                "validation": ["analysis/independent-check.json"],
            },
            bound,
            _managed_bindings_verified=True,
        )
        self.assertIn("当前可行解", text)

    def test_f01_unknown_numeric_fact_cannot_enter_author(self) -> None:
        claim = _claim(
            "Q1-C001",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        attack = "The unregistered failure rate is 0.42."
        self.assertTrue(prose_upgrade_findings(attack, [claim]))
        with self.assertRaises(ValueError):
            author_abstract(
                "技术摘要。",
                attack,
                ledger=_ledger(claim),
                managed=True,
            )

    def test_f02_marker_cannot_launder_unrelated_numeric_fact(self) -> None:
        claim = _claim(
            "Q1-C001",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        attack = "[Q1-C001] 固定预算下，在 31 个已评估候选中，Z mass = 999 kg."
        self.assertTrue(prose_upgrade_findings(attack, [claim]))

    def test_f03_exact_claim_cannot_hide_appended_semicolon_fact(self) -> None:
        text = "固定预算下，A 在 31 个已评估候选中经验成本最低。"
        claim = _claim("Q1-C001", text, _empirical_best_contract())
        attack = text.rstrip("。") + "；Z mass = 999 kg。"
        self.assertTrue(prose_upgrade_findings(attack, [claim]))

    def test_f04_marker_cannot_swap_claim_subject_or_proposition(self) -> None:
        claim = _claim(
            "Q1-C001",
            "固定预算下，A 在 31 个已评估候选中经验成本最低。",
            _empirical_best_contract(),
        )
        attack = "[Q1-C001] 固定预算下，B 在 31 个已评估候选中经验成本最低。"
        self.assertTrue(prose_upgrade_findings(attack, [claim]))

    def test_f05_managed_nature_rejects_same_strength_subject_swap(self) -> None:
        question = {
            "status": "validated",
            "source_experiment": "EXP-Q1-001",
            "result_type": "optimization",
            "proven_optimal": False,
            "solution_status": "feasible",
            "selected_model": "search",
            "validation": ["analysis/independent-check.json"],
        }
        original = "在当前登记结果范围内，当前可行解 A 通过已登记硬约束检查。"
        revised = "[Q1-C001] 在当前登记结果范围内，当前可行解 B 通过已登记硬约束检查。"
        claim = _claim("Q1-C001", original, _feasible_contract())
        ledger = _ledger(claim)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for relative in ("analysis", "outputs", "paper/strategy", "paper/drafts"):
                (project / relative).mkdir(parents=True, exist_ok=True)
            (project / "outputs/results-manifest.json").write_text(
                json.dumps({"questions": {"Q1": question}}, ensure_ascii=False),
                encoding="utf-8",
            )
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-Q1-001",
                selected_model="search",
            )
            (project / "paper/strategy/Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False),
                encoding="utf-8",
            )
            author = project / "paper/drafts/Q1-author.md"
            author.write_text(original, encoding="utf-8")
            enable_claim_semantics_gate(project)
            handoff_id, _, _ = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger=ledger,
                human_entries=[],
                figure_contracts=[],
            )
            revision = project / "nature-revision.md"
            revision.write_text(revised, encoding="utf-8")
            _, refined, audit = import_nature_result(
                project=project,
                handoff_id=handoff_id,
                result_path=revision,
            )
            self.assertFalse(audit.accepted)
            self.assertIsNone(refined)

    def test_f06_source_uncertainty_cannot_be_stripped_by_candidate(self) -> None:
        source = _contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["5000 次模拟"]},
            uncertainty={
                "kind": "CONFIDENCE_INTERVAL",
                "required_phrases": ["95% 置信区间"],
                "sample_size": 5000,
                "interval": [0.82, 0.88],
            },
            required_qualifiers=["5000 次模拟", "95% 置信区间"],
        )
        candidate = copy.deepcopy(source)
        candidate["uncertainty"] = {
            "kind": "NONE",
            "required_phrases": [],
            "sample_size": None,
            "interval": None,
        }
        candidate["required_qualifiers"] = ["5000 次模拟"]
        self.assertTrue(epistemic_contract_ceiling_findings(candidate, source))

    def test_f07_source_validation_ceiling_cannot_be_self_upgraded(self) -> None:
        source = _empirical_best_contract()
        candidate = _global_proof_contract()
        self.assertTrue(epistemic_contract_ceiling_findings(candidate, source))

    def test_f08_source_optimality_ceiling_cannot_be_self_upgraded(self) -> None:
        source = _contract(
            evidence_mode="NUMERICAL",
            claim_kind="FEASIBILITY",
            validation_status="VALIDATED",
            optimality_status="FEASIBLE",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前可行解"]},
            required_qualifiers=["当前可行解"],
        )
        self.assertTrue(
            epistemic_contract_ceiling_findings(_global_proof_contract(), source)
        )

    def test_f09_exact_registered_claim_with_marker_remains_allowed(self) -> None:
        text = "固定预算下，A 在 31 个已评估候选中经验成本最低。"
        claim = _claim("Q1-C001", text, _empirical_best_contract())
        self.assertEqual(prose_upgrade_findings(f"[Q1-C001] {text}", [claim]), [])

    def test_g01_source_experiment_mismatch_blocks_managed_claim(self) -> None:
        claim = _managed_feasible_claim()
        claim["source_experiment"] = "EXP-FAKE-999"
        readiness = claim_epistemic_readiness(
            _ledger(claim),
            semantic_gate_enabled=True,
            question=_managed_question(),
        )
        self.assertFalse(readiness["passed"])
        codes = {
            code
            for finding in readiness["findings"]
            for code in finding["codes"]
        }
        self.assertIn("SOURCE_EXPERIMENT_MISMATCH", codes)

    def test_g02_claim_only_snapshot_changes_when_result_changes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for relative in ("outputs", "paper/strategy", "paper/drafts"):
                (project / relative).mkdir(parents=True, exist_ok=True)
            ledger = _ledger(_managed_feasible_claim())
            (project / "paper/strategy/Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False),
                encoding="utf-8",
            )
            (project / "paper/drafts/Q1-technical.md").write_text(
                str(ledger["claims"][0]["claim_text"]),
                encoding="utf-8",
            )
            enable_claim_semantics_gate(project)
            first = _managed_question(objective_value=10.0)
            second = _managed_question(objective_value=999.0)
            (project / "outputs/results-manifest.json").write_text(
                json.dumps({"questions": {"Q1": first}}, ensure_ascii=False),
                encoding="utf-8",
            )
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-REAL-001",
                selected_model="search",
            )
            first_hash = paper_dependency_snapshot_hash(project, "Q1", first, ledger)
            (project / "outputs/results-manifest.json").write_text(
                json.dumps({"questions": {"Q1": second}}, ensure_ascii=False),
                encoding="utf-8",
            )
            second_hash = paper_dependency_snapshot_hash(project, "Q1", second, ledger)
            self.assertNotEqual(first_hash, second_hash)

    def test_g03_claim_gate_interpretation_requires_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            enable_claim_semantics_gate(project)
            with self.assertRaises(ValueError):
                write_interpretation(
                    project,
                    "Q1",
                    _managed_question(),
                    [],
                    ledger=None,
                )

    def test_g04_claim_gate_figure_requires_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            enable_claim_semantics_gate(project)
            with self.assertRaises(ValueError):
                write_figure_contract(
                    project,
                    "Q1",
                    _managed_question(),
                    ledger=None,
                )

    def test_g05_claim_managed_renderer_rejects_draft_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for relative in ("outputs", "paper/strategy"):
                (project / relative).mkdir(parents=True, exist_ok=True)
            ledger = _ledger(_managed_feasible_claim())
            (project / "paper/strategy/Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False),
                encoding="utf-8",
            )
            manifest = project / "outputs/results-manifest.json"
            manifest.write_text(
                json.dumps(
                    {"questions": {"Q1": _managed_question(status="draft")}},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-REAL-001",
                selected_model="search",
            )
            enable_claim_semantics_gate(project)
            with self.assertRaises(ValueError):
                render_optimization_fragments(
                    manifest_path=manifest,
                    question_id="Q1",
                    output_directory=project / "paper/generated",
                    review_directory=project / "review",
                )

    def test_g06_final_prose_cannot_delete_required_limitation(self) -> None:
        result_claim = _managed_feasible_claim()
        limitation_text = "该结论仅适用于当前登记参数范围。"
        limitation = _claim(
            "Q1-C002",
            limitation_text,
            _limitation_contract(),
            claim_type="limitation",
        )
        limitation["section"] = "limitations"
        limitation["limitation"] = limitation_text
        ledger = _ledger(result_claim, limitation)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "paper/drafts").mkdir(parents=True)
            (project / "paper/drafts/Q1-refined.md").write_text(
                str(result_claim["claim_text"]),
                encoding="utf-8",
            )
            findings = paper_prose_findings(project, "Q1", ledger)
            self.assertIn(
                "REQUIRED_LIMITATION_MISSING",
                {finding["code"] for finding in findings},
            )

    def test_g07_real_figure_contract_path_changes_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for relative in (
                "outputs",
                "paper/strategy",
                "paper/drafts",
                "paper/figures/contracts",
            ):
                (project / relative).mkdir(parents=True, exist_ok=True)
            ledger = _ledger(_managed_feasible_claim())
            (project / "paper/strategy/Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False),
                encoding="utf-8",
            )
            (project / "paper/drafts/Q1-technical.md").write_text(
                str(ledger["claims"][0]["claim_text"]),
                encoding="utf-8",
            )
            figure = project / "paper/figures/contracts/FIG-Q1-001.yaml"
            figure.write_text("version: 1\nmessage: registered\n", encoding="utf-8")
            enable_claim_semantics_gate(project)
            question = _managed_question()
            (project / "outputs/results-manifest.json").write_text(
                json.dumps({"questions": {"Q1": question}}, ensure_ascii=False),
                encoding="utf-8",
            )
            install_reasoning_contract(
                project,
                "Q1",
                "EXP-REAL-001",
                selected_model="search",
            )
            first = paper_dependency_snapshot_hash(project, "Q1", question, ledger)
            figure.write_text("version: 1\nmessage: tampered\n", encoding="utf-8")
            second = paper_dependency_snapshot_hash(project, "Q1", question, ledger)
            self.assertNotEqual(first, second)

    def test_g08_nature_request_lock_hash_tamper_is_blocked(self) -> None:
        holder, project, handoff_id, handoff, revision = _nature_fixture()
        try:
            request_path = handoff / "request.json"
            request = json.loads(request_path.read_text(encoding="utf-8"))
            request["epistemic_lock_hash"] = "0" * 64
            request_path.write_text(
                json.dumps(request, ensure_ascii=False), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                import_nature_result(
                    project=project,
                    handoff_id=handoff_id,
                    result_path=revision,
                )
        finally:
            holder.cleanup()

    def test_g09_nature_request_claim_hash_tamper_is_blocked(self) -> None:
        holder, project, handoff_id, handoff, revision = _nature_fixture()
        try:
            request_path = handoff / "request.json"
            request = json.loads(request_path.read_text(encoding="utf-8"))
            request["claim_ledger_hash"] = "f" * 64
            request_path.write_text(
                json.dumps(request, ensure_ascii=False), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                import_nature_result(
                    project=project,
                    handoff_id=handoff_id,
                    result_path=revision,
                )
        finally:
            holder.cleanup()

    def test_g10_nature_request_question_tamper_is_blocked(self) -> None:
        holder, project, handoff_id, handoff, revision = _nature_fixture()
        try:
            request_path = handoff / "request.json"
            request = json.loads(request_path.read_text(encoding="utf-8"))
            request["question_id"] = "Q9"
            request_path.write_text(
                json.dumps(request, ensure_ascii=False), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                import_nature_result(
                    project=project,
                    handoff_id=handoff_id,
                    result_path=revision,
                )
        finally:
            holder.cleanup()

    def test_g11_nonempty_human_entries_allow_zero_change_import(self) -> None:
        entries = [
            {
                "entry_id": "H6-E001",
                "confirmed": True,
                "author_response": "Author boundary note.",
            }
        ]
        holder, project, handoff_id, _, revision = _nature_fixture(entries)
        try:
            _, refined, audit = import_nature_result(
                project=project,
                handoff_id=handoff_id,
                result_path=revision,
            )
            self.assertTrue(audit.accepted)
            self.assertIsNotNone(refined)
        finally:
            holder.cleanup()

    def test_h01_proxy_metric_cannot_infer_real_target_effect(self) -> None:
        contract = _contract(
            evidence_mode="DERIVED",
            claim_kind="OBSERVATION",
            validation_status="VALIDATED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前样本"]},
            assumptions=[],
            required_qualifiers=["当前样本", "代理指标"],
            target_status="PROXY",
        )
        findings = epistemic_realization_findings(
            contract,
            "当前样本中代理指标较高，因此真实效果良好。",
        )
        self.assertIn("PROXY_TO_TARGET", findings)

    def test_h02_interpolation_only_cannot_extrapolate_unseen_range(self) -> None:
        contract = _contract(
            evidence_mode="EMPIRICAL",
            claim_kind="PREDICTION",
            validation_status="VALIDATED",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前样本"]},
            assumptions=[],
            uncertainty={
                "kind": "ESTIMATE",
                "required_phrases": ["模型估计"],
                "sample_size": None,
                "interval": None,
            },
            required_qualifiers=["当前样本", "模型估计"],
            extrapolation_status="INTERPOLATION_ONLY",
        )
        findings = epistemic_realization_findings(
            contract,
            "当前样本的模型估计可外推至未见区间。",
        )
        self.assertIn("INTERPOLATION_TO_EXTRAPOLATION", findings)

    def test_h03_method_claim_cannot_self_grant_exact_proven_authority(self) -> None:
        contract = _contract(
            evidence_mode="EXACT",
            claim_kind="MODEL_PROPERTY",
            validation_status="PROVEN",
            causal_status="NOT_APPLICABLE",
            scope={"universal": False, "required_phrases": ["当前方法"]},
            assumptions=[],
            required_qualifiers=["当前方法"],
        )
        claim = _claim(
            "Q1-C-METHOD",
            "当前方法已严格证明性质 P。",
            contract,
            claim_type="model_property",
        )
        claim["section"] = "method"
        claim["source_experiment"] = "EXP-REAL-001"
        question = {
            "status": "validated",
            "source_experiment": "EXP-REAL-001",
            "result_type": "prediction",
            "selected_model": "forecast",
            "validation": [],
        }
        readiness = claim_epistemic_readiness(
            _ledger(claim),
            semantic_gate_enabled=True,
            question=question,
        )
        self.assertFalse(readiness["passed"])
        codes = {
            code
            for finding in readiness["findings"]
            for code in finding["codes"]
        }
        self.assertIn("VALIDATION_AUTHORITY_EXCEEDS_SOURCE", codes)
        with self.assertRaises(ValueError):
            bind_claim_ledger(
                _ledger(claim),
                semantic_contract_hash="1" * 64,
                source_result_hash="2" * 64,
                evidence_hashes=["3" * 64],
                evidence={"experiment_completed": True},
            )

    def test_h04_nonobject_contract_cannot_report_current_binding(self) -> None:
        claim = _claim("Q1-C001", "registered fact", None)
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
        status = claim_binding_status(
            claim,
            semantic_contract_hash="1" * 64,
            source_result_hash="2" * 64,
            evidence_hashes=["3" * 64],
        )
        self.assertNotEqual(status, "CURRENT")


if __name__ == "__main__":
    unittest.main()
