from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger, ledger_counts, validate_claim_ledger


class ClaimLedgerTests(unittest.TestCase):
    def test_generated_claims_are_traceable_and_author_judgment_is_labeled(self) -> None:
        question = {"source_experiment": "EXP-Q1-001", "selected_model": "m", "metrics": {"rmse": 1.2}, "limitations": ["limit"]}
        ledger = build_claim_ledger("Q1", question, [{"entry_id": "E", "section": "H4", "author_response": "author view"}])
        self.assertEqual(validate_claim_ledger(ledger), [])
        self.assertEqual(ledger_counts(ledger)["unsupported_count"], 0)
        self.assertIn("author_judgment", {item["verification_status"] for item in ledger["claims"]})
        required_traceability = {
            "source_artifact",
            "source_human_gate",
            "numeric_values",
            "limitation",
        }
        self.assertTrue(
            all(required_traceability <= set(item) for item in ledger["claims"])
        )


if __name__ == "__main__":
    unittest.main()
