from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.figures.spec import sha256_file, validate_figure_spec
from cumcm_lab.paper_strategy.figure_contract import (
    write_figure_contract,
    write_verified_claim_figure_spec,
)
from cumcm_lab.paper_strategy.pipeline import prepare_paper
from tests.paper_strategy_helpers import make_project


class MinimalP2VerifiedClaimFigureSpecTests(unittest.TestCase):
    def test_prepare_paper_reaches_claim_bound_figure_spec(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = make_project(Path(directory))
            summary = prepare_paper(project=project, question_id="Q1", mode="learning")
            self.assertEqual(
                "FIGURE_SPEC_PLANNED", summary.metrics["figure_planning_status"]
            )
            spec_path = project / "paper/figures/specs/FIG-Q1-EVIDENCE-01.json"
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            ledger = json.loads(
                (project / "paper/strategy/Q1-claim-ledger.json").read_text(encoding="utf-8")
            )
            claims = {item["claim_id"]: item for item in ledger["claims"]}
            self.assertEqual(1, len(spec["claim_ids"]))
            self.assertEqual(
                "verified", claims[spec["claim_ids"][0]]["verification_status"]
            )
            self.assertEqual(
                [],
                validate_figure_spec(
                    spec, project=project, verify_hashes=True, claim_ledger=ledger
                ),
            )
            source = spec["source_evidence"][0]
            self.assertEqual(sha256_file(project / source["path"]), source["sha256"])

            claims[spec["claim_ids"][0]]["verification_status"] = "partially_supported"
            findings = validate_figure_spec(
                spec, project=project, verify_hashes=True, claim_ledger=ledger
            )
            self.assertTrue(
                any("Claim is not verified" in finding for finding in findings), findings
            )

    def test_nonvisual_claims_use_table_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = make_project(Path(directory))
            question = json.loads(
                (project / "outputs/results-manifest.json").read_text(encoding="utf-8")
            )["questions"]["Q1"]
            question = dict(question)
            question.pop("metrics", None)
            ledger = {
                "schema_version": 1,
                "question_id": "Q1",
                "claims": [],
            }
            contract_path = write_figure_contract(project, "Q1", question, ledger)
            decision, spec, status = write_verified_claim_figure_spec(
                project, "Q1", question, ledger, contract_path
            )
            self.assertEqual("TABLE_FALLBACK", status)
            self.assertIsNone(spec)
            self.assertEqual("TABLE_FALLBACK", json.loads(decision.read_text())["status"])

    def test_missing_table_uses_text_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            question = {"source_experiment": "EXP-Q1-001"}
            ledger = {"schema_version": 1, "question_id": "Q1", "claims": []}
            decision, spec, status = write_verified_claim_figure_spec(
                project, "Q1", question, ledger, None
            )
            self.assertEqual("TEXT_FALLBACK", status)
            self.assertIsNone(spec)
            self.assertTrue(decision.is_file())


if __name__ == "__main__":
    unittest.main()
