"""Regression tests for the PROVEN → paper-chain closure (Phase 2, P0).

The defect: `build_claim_ledger` copied a Result's `validation_status` (PROVEN
for a proven-optimal optimisation) onto claims whose own evidence mode was
DERIVED / EMPIRICAL, so `paper prepare` / `paper audit` rejected the ledger with
`PROOF_WITHOUT_EXACT_OR_THEORETICAL_EVIDENCE`.

The rule these tests pin down: a generated claim may inherit a validation status
**no stronger** than its own evidence mode supports, while the Result's own
status stays intact on the claims that actually carry the result.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.claim_ledger import (
    bounded_validation_status,
    build_claim_ledger,
    validate_claim_ledger,
    write_claim_ledger,
)
from cumcm_lab.paper_strategy.epistemic_contracts import result_epistemic_contract

PROVEN_QUESTION = {
    "source_experiment": "EXP-Q1-001",
    "selected_model": "milp_main",
    "result_type": "optimization",
    "solution_status": "optimal",
    "proven_optimal": True,
    "validation": [{"name": "optimality_certificate", "method": "branch_and_bound"}],
    "metrics": {"objective_value": 0.9288},
    "baseline_comparison": {"baseline": "heuristic", "value": 0.79},
    "limitations": ["model assumes stationary demand"],
}

UNPROVEN_QUESTION = {**PROVEN_QUESTION, "proven_optimal": False}


def statuses(ledger: dict) -> list[tuple[str, str, str]]:
    return [
        (
            claim["claim_id"],
            claim["epistemic_contract"]["evidence_mode"],
            claim["epistemic_contract"]["validation_status"],
        )
        for claim in ledger["claims"]
    ]


class ProvenToPaperClosureTests(unittest.TestCase):
    # 1. a genuinely proven result keeps its PROVEN status
    def test_1_proven_result_keeps_proven_status_on_the_claims_that_carry_it(self):
        contract, _ = result_epistemic_contract(PROVEN_QUESTION)
        self.assertEqual(
            (contract["evidence_mode"], contract["validation_status"]),
            ("EXACT", "PROVEN"),
        )
        ledger = build_claim_ledger("Q1", PROVEN_QUESTION)
        self.assertEqual(validate_claim_ledger(ledger), [])
        proven = [
            claim for claim in ledger["claims"]
            if claim["epistemic_contract"]["validation_status"] == "PROVEN"
        ]
        self.assertTrue(proven, "the proven result must survive into the ledger")
        for claim in proven:
            self.assertIn(claim["epistemic_contract"]["evidence_mode"], {"EXACT", "THEORETICAL"})
            self.assertEqual(claim["source_experiment"], "EXP-Q1-001")

    # 2. a derived claim stays derived and is never promoted
    def test_2_derived_claims_are_not_promoted(self):
        ledger = build_claim_ledger("Q1", PROVEN_QUESTION)
        model_property = next(c for c in ledger["claims"] if c["claim_id"].endswith("C001"))
        self.assertEqual(model_property["epistemic_contract"]["evidence_mode"], "DERIVED")
        self.assertEqual(model_property["epistemic_contract"]["validation_status"], "VALIDATED")
        comparison = next(c for c in ledger["claims"] if c["claim_id"].endswith("C002"))
        self.assertEqual(comparison["epistemic_contract"]["evidence_mode"], "EMPIRICAL")
        self.assertEqual(comparison["epistemic_contract"]["validation_status"], "VALIDATED")
        # the clamp only ever lowers
        self.assertEqual(bounded_validation_status("DERIVED", "PROVEN"), "VALIDATED")
        self.assertEqual(bounded_validation_status("EMPIRICAL", "PROVEN"), "VALIDATED")
        self.assertEqual(bounded_validation_status("DERIVED", "CERTIFIED"), "VALIDATED")
        self.assertEqual(bounded_validation_status("DERIVED", "UNVALIDATED"), "UNVALIDATED")
        self.assertEqual(bounded_validation_status("EXACT", "PROVEN"), "PROVEN")
        self.assertEqual(bounded_validation_status("DERIVED", "NOT_A_STATUS"), "VALIDATED")

    # 3. without proof nothing may claim PROVEN
    def test_3_without_proof_no_claim_becomes_proven(self):
        ledger = build_claim_ledger("Q1", UNPROVEN_QUESTION)
        self.assertEqual(validate_claim_ledger(ledger), [])
        self.assertNotIn("PROVEN", {row[2] for row in statuses(ledger)})
        self.assertNotIn("CERTIFIED", {row[2] for row in statuses(ledger)})
        contract, _ = result_epistemic_contract(UNPROVEN_QUESTION)
        self.assertEqual(contract["validation_status"], "VALIDATED")

    # 4. a forged / inconsistent proof is refused
    def test_4_forged_or_inconsistent_proof_is_refused(self):
        with self.assertRaisesRegex(ValueError, "inconsistent proven_optimal and solution_status"):
            result_epistemic_contract({**PROVEN_QUESTION, "solution_status": "infeasible"})
        # a ledger whose claim carries PROVEN under a non-proof evidence mode is
        # exactly the forged shape and must be rejected by the validator
        ledger = build_claim_ledger("Q1", PROVEN_QUESTION)
        ledger["claims"][0]["epistemic_contract"]["validation_status"] = "PROVEN"
        findings = validate_claim_ledger(ledger)
        self.assertTrue(
            any("PROOF_WITHOUT_EXACT_OR_THEORETICAL_EVIDENCE" in item for item in findings),
            findings,
        )

    # 5. external (literature) evidence next to a mathematical proof
    def test_5_literature_evidence_coexists_with_a_proof_without_promotion(self):
        ledger = build_claim_ledger(
            "Q1",
            PROVEN_QUESTION,
            [{"entry_id": "H4-1", "section": "H4", "author_response": "literature-positioned view",
              "confirmed": True}],
        )
        self.assertEqual(validate_claim_ledger(ledger), [])
        modes = {row[2] for row in statuses(ledger)}
        self.assertIn("PROVEN", modes)          # the proof is still there
        author = [c for c in ledger["claims"]
                  if c["epistemic_contract"]["claim_kind"] == "AUTHOR_JUDGMENT"]
        self.assertTrue(author)
        for claim in author:
            self.assertNotEqual(claim["epistemic_contract"]["validation_status"], "PROVEN")

    # 6. literature support alone must not become PROVEN
    def test_6_literature_only_support_never_becomes_proven(self):
        literature_question = {
            "source_experiment": "EXP-Q1-002",
            "selected_model": "review_model",
            "result_type": "prediction",
            "metrics": {"rmse": 0.31},
            "validation": [{"name": "holdout"}],
        }
        ledger = build_claim_ledger(
            "Q1",
            literature_question,
            [{"entry_id": "H4-2", "section": "H4",
              "author_response": "supported by retrieved literature", "confirmed": True}],
        )
        self.assertEqual(validate_claim_ledger(ledger), [])
        self.assertNotIn("PROVEN", {row[2] for row in statuses(ledger)})
        self.assertNotIn("CERTIFIED", {row[2] for row in statuses(ledger)})

    # 7. rebuilding the ledger does not drift
    def test_7_rebuild_does_not_drift_status(self):
        authors = [{"entry_id": "H4-1", "section": "H4",
                    "author_response": "author view", "confirmed": True}]
        first = build_claim_ledger("Q1", PROVEN_QUESTION, authors)
        second = build_claim_ledger("Q1", PROVEN_QUESTION, authors)
        self.assertEqual(statuses(first), statuses(second))
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            (project / "outputs").mkdir(parents=True)
            (project / "paper" / "strategy").mkdir(parents=True)
            path, written = write_claim_ledger(project, "Q1", PROVEN_QUESTION, authors)
            reloaded = json.loads(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(statuses(written), statuses(reloaded))
            self.assertEqual(statuses(reloaded), statuses(first))
            self.assertEqual(validate_claim_ledger(reloaded), [])


if __name__ == "__main__":
    unittest.main()
