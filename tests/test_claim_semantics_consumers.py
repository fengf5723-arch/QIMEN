from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.claim_ledger import (
    claim_epistemic_readiness,
    enable_claim_semantics_gate,
    make_epistemic_contract,
)
from cumcm_lab.paper_strategy.nature_adapter import create_handoff
from cumcm_lab.paper_strategy.pipeline import enhance_paper, prepare_paper
from cumcm_lab.paper_strategy.revision_audit import audit_revision, import_nature_result
from cumcm_lab.paper_strategy.validation import (
    all_question_reports_pass,
    paper_prose_findings,
)
from cumcm_lab.reporting import paper_renderer
from tests.paper_strategy_helpers import complete_human_inputs, make_project
from tests.modeling_reasoning_helpers import install_reasoning_contract


def _paper_claim(text: str, contract: dict[str, object]) -> dict[str, object]:
    return {
        "claim_id": "Q1-C1",
        "question_id": "Q1",
        "section": "results",
        "claim_text": text,
        "claim_type": "comparison",
        "claim_strength": "measured",
        "source_experiment": "EXP-Q1-001",
        "source_table": None,
        "source_figure": None,
        "source_data": "outputs/results-manifest.json",
        "source_artifact": "outputs/results-manifest.json",
        "source_human_gate": None,
        "human_reasoning_entry": None,
        "citation_ids": [],
        "verification_status": "verified",
        "allowed_wording": "scoped",
        "forbidden_wording": "upgrade",
        "numeric_values": [],
        "number_evidence": [],
        "limitation": None,
        "epistemic_contract": contract,
    }


def _write_result_manifest(project: Path) -> None:
    outputs = project / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    validation = project / "analysis" / "independent-check.json"
    validation.parent.mkdir(parents=True, exist_ok=True)
    validation.write_text('{"passed": true}', encoding="utf-8")
    (outputs / "results-manifest.json").write_text(
        json.dumps(
            {
                "questions": {
                    "Q1": {
                        "status": "validated",
                        "source_experiment": "EXP-Q1-001",
                        "result_type": "optimization",
                        "solution_status": "feasible",
                        "proven_optimal": False,
                        "validation": ["analysis/independent-check.json"],
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    install_reasoning_contract(
        project,
        "Q1",
        "EXP-Q1-001",
        selected_model="search",
    )


def _feasible_claim() -> dict[str, object]:
    contract = make_epistemic_contract(
        evidence_mode="NUMERICAL",
        claim_kind="FEASIBILITY",
        validation_status="VALIDATED",
        required_qualifiers=["在当前登记结果范围内", "当前可行解"],
        optimality_status="FEASIBLE",
    )
    return _paper_claim(
        "在当前登记结果范围内，当前可行解 A 通过硬约束检查。",
        contract,
    )


class ClaimSemanticsConsumerTests(unittest.TestCase):
    def _findings(
        self,
        question: dict[str, object],
        text: str,
        contract: dict[str, object] | None = None,
    ) -> set[str]:
        audit = getattr(paper_renderer, "result_fragment_findings", None)
        self.assertIsNotNone(audit, "renderer must expose its deterministic semantic gate")
        return set(audit(question, text, epistemic_contract=contract))

    def test_optimization_renderer_blocks_best_observed_to_global(self) -> None:
        findings = self._findings(
            {"result_type": "optimization", "proven_optimal": False},
            "该方案是全局最优方案。",
        )
        self.assertIn("EMPIRICAL_TO_GLOBAL_OPTIMUM", findings)

    def test_optimization_renderer_rejects_inconsistent_proof_flag(self) -> None:
        findings = self._findings(
            {
                "result_type": "optimization",
                "proven_optimal": True,
                "solution_status": "feasible",
            },
            "求解器报告已证明最优。",
        )
        self.assertIn("RESULT_STATUS_INCONSISTENT", findings)

    def test_statistics_renderer_blocks_observational_to_causal(self) -> None:
        findings = self._findings(
            {"result_type": "statistics"},
            "提高 X 导致 Y 增加。",
        )
        self.assertIn("ASSOCIATION_TO_CAUSAL", findings)

    def test_forecast_renderer_blocks_guaranteed_future_accuracy(self) -> None:
        findings = self._findings(
            {"result_type": "prediction"},
            "该模型未来一定预测准确。",
        )
        self.assertIn("PREDICTION_GUARANTEE_UPGRADE", findings)

    def test_engineering_renderer_blocks_finite_simulation_to_universal_proof(self) -> None:
        contract = make_epistemic_contract(
            evidence_mode="SIMULATION",
            claim_kind="OBSERVATION",
            validation_status="EMPIRICAL",
            required_qualifiers=["theta∈[0.4,0.8]", "5000 次仿真"],
        )
        findings = self._findings(
            {"result_type": "engineering"},
            "系统对所有参数始终稳定，已严格证明失效不可能发生。",
            contract,
        )
        self.assertTrue(
            {"SIMULATION_TO_PROOF", "LOCAL_TO_GLOBAL", "NO_COUNTEREXAMPLE_TO_IMPOSSIBILITY"}
            <= findings
        )

    def test_managed_nature_handoff_rejects_missing_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text("safe author", encoding="utf-8")
            with self.assertRaises(ValueError):
                create_handoff(
                    project=project,
                    question_id="Q1",
                    skill_name="nature-writing",
                    author_draft=author,
                    ledger={"schema_version": 1, "question_id": "Q1", "claims": []},
                    human_entries=[],
                    figure_contracts=[],
                )

    def test_managed_nature_handoff_rejects_strong_author_prose(self) -> None:
        contract = make_epistemic_contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            validation_status="EMPIRICAL",
            required_qualifiers=["当前搜索"],
            optimality_status="BEST_OBSERVED",
        )
        claim = _paper_claim("A 在当前搜索中经验成本最低。", contract)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text("A 是已证明的全局最优解。", encoding="utf-8")
            with self.assertRaises(ValueError):
                create_handoff(
                    project=project,
                    question_id="Q1",
                    skill_name="nature-writing",
                    author_draft=author,
                    ledger={"schema_version": 1, "question_id": "Q1", "claims": [claim]},
                    human_entries=[],
                    figure_contracts=[],
                )

    def test_legacy_nature_handoff_stays_readable_but_unmanaged(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            author = project / "author.md"
            author.write_text("legacy author", encoding="utf-8")
            _, _, request = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger={"claims": []},
                human_entries=[],
                figure_contracts=[],
            )
            self.assertEqual(request.get("claim_epistemic_mode"), "legacy_unmanaged")

    def test_nature_import_cannot_delete_required_scope_qualifier(self) -> None:
        claim = _feasible_claim()
        ledger = {"schema_version": 1, "question_id": "Q1", "claims": [claim]}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            strategy = project / "paper" / "strategy"
            strategy.mkdir(parents=True)
            _write_result_manifest(project)
            (strategy / "Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False),
                encoding="utf-8",
            )
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text(str(claim["claim_text"]), encoding="utf-8")
            handoff_id, _, _ = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger=ledger,
                human_entries=[],
                figure_contracts=[],
            )
            revision = project / "revision.md"
            revision.write_text("当前可行解 A 通过硬约束检查。", encoding="utf-8")
            _, refined, audit = import_nature_result(
                project=project,
                handoff_id=handoff_id,
                result_path=revision,
            )
            self.assertFalse(audit.accepted)
            self.assertIsNone(refined)
            self.assertIn(
                "EPISTEMIC_QUALIFIER_DELETED",
                {item["code"] for item in audit.findings},
            )

    def test_refined_draft_is_a_claim_gated_fact_consumer(self) -> None:
        contract = make_epistemic_contract(
            evidence_mode="EMPIRICAL",
            claim_kind="EMPIRICAL_BEST",
            validation_status="EMPIRICAL",
            required_qualifiers=["当前搜索"],
            optimality_status="BEST_OBSERVED",
        )
        claim = _paper_claim("A 在当前搜索中经验成本最低。", contract)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            draft = project / "paper" / "drafts" / "Q1-refined.md"
            draft.parent.mkdir(parents=True)
            draft.write_text("A 是已证明的全局最优方案。", encoding="utf-8")
            findings = paper_prose_findings(
                project,
                "Q1",
                {"schema_version": 1, "question_id": "Q1", "claims": [claim]},
            )
            self.assertIn(
                "EMPIRICAL_TO_GLOBAL_OPTIMUM",
                {item["code"] for item in findings},
            )

    def test_cached_paper_gate_is_bound_to_final_prose_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = make_project(Path(directory))
            prepare_paper(project=project, question_id="Q1", mode="learning")
            complete_human_inputs(project)
            summary = enhance_paper(project=project, question_id="Q1")
            self.assertEqual(summary.status, "enhanced")
            self.assertTrue(all_question_reports_pass(project, "paper-gates"))
            refined = project / "paper" / "drafts" / "Q1-refined.md"
            refined.write_text(
                refined.read_text(encoding="utf-8") + "\n排版注记。\n",
                encoding="utf-8",
            )
            self.assertFalse(all_question_reports_pass(project, "paper-gates"))

    def test_nature_request_mode_tamper_cannot_downgrade_managed_handoff(self) -> None:
        claim = _feasible_claim()
        ledger = {"schema_version": 1, "question_id": "Q1", "claims": [claim]}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            _write_result_manifest(project)
            strategy = project / "paper" / "strategy"
            strategy.mkdir(parents=True)
            (strategy / "Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
            )
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text(claim["claim_text"], encoding="utf-8")
            handoff_id, handoff, _ = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger=ledger,
                human_entries=[],
                figure_contracts=[],
            )
            request_path = handoff / "request.json"
            request = json.loads(request_path.read_text(encoding="utf-8"))
            request["claim_epistemic_mode"] = "legacy_unmanaged"
            request_path.write_text(json.dumps(request), encoding="utf-8")
            revision = project / "revision.md"
            revision.write_text(claim["claim_text"], encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cannot downgrade"):
                import_nature_result(
                    project=project,
                    handoff_id=handoff_id,
                    result_path=revision,
                )

    def test_nature_safe_style_edit_with_claim_id_remains_consumable(self) -> None:
        claim = _feasible_claim()
        ledger = {"schema_version": 1, "question_id": "Q1", "claims": [claim]}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            _write_result_manifest(project)
            strategy = project / "paper" / "strategy"
            strategy.mkdir(parents=True)
            (strategy / "Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
            )
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text(
                f"- [Q1-C1] {claim['claim_text']}", encoding="utf-8"
            )
            handoff_id, _, _ = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger=ledger,
                human_entries=[],
                figure_contracts=[],
            )
            revision = project / "revision.md"
            revision.write_text(
                "- [Q1-C1] 当前可行解 A 在当前登记结果范围内通过硬约束检查。",
                encoding="utf-8",
            )
            _, refined, audit = import_nature_result(
                project=project,
                handoff_id=handoff_id,
                result_path=revision,
            )
            self.assertTrue(audit.accepted)
            self.assertIsNotNone(refined)

    def test_nature_locked_input_tamper_is_rejected(self) -> None:
        claim = _feasible_claim()
        ledger = {"schema_version": 1, "question_id": "Q1", "claims": [claim]}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "analysis").mkdir()
            _write_result_manifest(project)
            strategy = project / "paper" / "strategy"
            strategy.mkdir(parents=True)
            (strategy / "Q1-claim-ledger.json").write_text(
                json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
            )
            enable_claim_semantics_gate(project)
            author = project / "author.md"
            author.write_text(claim["claim_text"], encoding="utf-8")
            handoff_id, handoff, _ = create_handoff(
                project=project,
                question_id="Q1",
                skill_name="nature-writing",
                author_draft=author,
                ledger=ledger,
                human_entries=[],
                figure_contracts=[],
            )
            (handoff / "limitations.md").write_text(
                "# Locked limitations\n\n", encoding="utf-8"
            )
            revision = project / "revision.md"
            revision.write_text(claim["claim_text"], encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "locked file changed"):
                import_nature_result(
                    project=project,
                    handoff_id=handoff_id,
                    result_path=revision,
                )

    def test_nature_number_variable_and_unit_swap_is_not_style(self) -> None:
        audit = audit_revision(
            "A=1，B=2 nm。",
            "A=2，B=1 m。",
            locked_limitations=[],
            locked_author_views=[],
        )
        self.assertFalse(audit.accepted)
        self.assertTrue(
            {"VARIABLE_VALUE_OR_UNIT_CHANGE", "NUMBER_UNIT_CHANGE"}
            <= {item["code"] for item in audit.findings}
        )

    def test_locked_limitation_cannot_be_preserved_only_as_a_negated_quote(self) -> None:
        limitation = "结论仅适用于当前样本。"
        audit = audit_revision(
            limitation,
            f"以下限制已不再适用：{limitation}",
            locked_limitations=[limitation],
            locked_author_views=[],
        )
        self.assertFalse(audit.accepted)
        self.assertIn(
            "LIMITATION_NEGATED", {item["code"] for item in audit.findings}
        )

    def test_source_result_ceiling_rejects_forged_causal_contract(self) -> None:
        causal = make_epistemic_contract(
            evidence_mode="EXPERIMENTAL",
            claim_kind="CAUSAL",
            validation_status="VALIDATED",
            required_qualifiers=["随机实验"],
            causal_status="CAUSAL_SUPPORTED",
        )
        claim = _paper_claim("随机实验支持 X 导致 Y 增加。", causal)
        readiness = claim_epistemic_readiness(
            {"schema_version": 1, "question_id": "Q1", "claims": [claim]},
            semantic_gate_enabled=True,
            question={
                "result_type": "statistics",
                "status": "validated",
                "source_experiment": "EXP-Q1-001",
            },
        )
        self.assertFalse(readiness["passed"])
        codes = {
            code
            for finding in readiness["findings"]
            for code in finding["codes"]
        }
        self.assertIn("CAUSAL_AUTHORITY_EXCEEDS_SOURCE", codes)


if __name__ == "__main__":
    unittest.main()
