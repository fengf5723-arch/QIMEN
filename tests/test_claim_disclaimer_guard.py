"""Phase 2 — a disclaimer must not trip QIMEN's own causal guard.

Reported defect (Arm A, reproducible): `paper prepare` / `paper audit` exited 1
with `claims[15] epistemic:ASSOCIATION_TO_CAUSAL`, and the offending claim was
QIMEN's **own** auto-generated limitation sentence
「观察性关联、调整后关联和预测关系均不自动构成因果效应。」

Cause: the negated-guardrail pattern accepted `不构成` but not the adverb form
`不自动构成`, so the sentence was treated as asserting a causal effect and the
causal guard fired on a denial of causality.  The fix widens the negation
pattern; a genuine causal claim must still be blocked.
"""

from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger, validate_claim_ledger
from cumcm_lab.semantics.claims import _generic_assertion_findings

QIMEN_DISCLAIMER = "观察性关联、调整后关联和预测关系均不自动构成因果效应。"


class ClaimDisclaimerGuardTests(unittest.TestCase):
    def test_qimen_own_disclaimer_no_longer_asserts_causality(self):
        self.assertEqual(QIMEN_DISCLAIMER in QIMEN_DISCLAIMER, True)
        self.assertNotIn("ASSOCIATION_TO_CAUSAL", _generic_assertion_findings(QIMEN_DISCLAIMER))

    def test_adverb_forms_of_denial_are_all_treated_as_guardrails(self):
        for sentence in (
            "本模型不自动构成因果证据。",
            "该关联不必然构成因果效应。",
            "相关关系不直接构成因果关系。",
            "观察数据不单独构成因果证明。",
            "This association does not imply a causal effect.",
        ):
            self.assertNotIn(
                "ASSOCIATION_TO_CAUSAL",
                _generic_assertion_findings(sentence),
                sentence,
            )

    def test_a_genuine_causal_claim_is_still_blocked(self):
        for sentence in (
            "提高投放量导致满足率上升。",
            "该策略会引起需求下降。",
            "价格变化造成销量上升。",
        ):
            self.assertIn(
                "ASSOCIATION_TO_CAUSAL",
                _generic_assertion_findings(sentence),
                sentence,
            )

    def test_denial_and_assertion_in_one_sentence_still_blocks(self):
        mixed = "相关性不自动构成因果效应，但提高投放量导致满足率上升。"
        self.assertIn("ASSOCIATION_TO_CAUSAL", _generic_assertion_findings(mixed))

    def test_ledger_with_the_disclaimer_limitation_validates(self):
        question = {
            "source_experiment": "EXP-Q1-001",
            "selected_model": "ols_main",
            "result_type": "statistics",
            "metrics": {"r2": 0.79},
            "validation": [{"name": "holdout"}],
            "limitations": [QIMEN_DISCLAIMER],
        }
        ledger = build_claim_ledger("Q1", question)
        findings = validate_claim_ledger(ledger)
        self.assertEqual(findings, [], findings)
        limitation_claims = [
            claim for claim in ledger["claims"]
            if claim["epistemic_contract"]["claim_kind"] == "LIMITATION"
        ]
        self.assertTrue(limitation_claims)


if __name__ == "__main__":
    unittest.main()
