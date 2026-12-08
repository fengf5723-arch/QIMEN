from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.abstract_builder import technical_abstract
from cumcm_lab.paper_strategy.contribution_synthesis import build_contribution_synthesis
from tests.test_contribution_synthesis import _claim, _confirm, _innovation, _write_json


class AbstractBuilderTests(unittest.TestCase):
    def test_abstract_uses_registered_numeric_claim(self) -> None:
        ledger = {"claims": [{"claim_type": "numerical_result", "verification_status": "verified", "claim_text": "rmse 为 1.25。"}]}
        text = technical_abstract(
            "Q1",
            {"source_experiment": "EXP-Q1-001", "selected_model": "m", "validation": ["v"]},
            ledger,
            allow_legacy_unbound=True,
        )
        self.assertIn("1.25", text)
        self.assertNotIn("核心困难在于同时保持题意匹配", text)

    def _fixture(self, project: Path) -> tuple[dict, dict]:
        ledger = {"claims": [
            _claim(
                f"Q1-N{index}", f"结果 {index} 的误差为 {index}.25。",
                claim_type="numerical_result",
                number_evidence=[{"source_value": index + 0.25}],
            ) for index in range(1, 5)
        ]}
        _write_json(project / "human/innovations/Q1.yaml", {"innovations": [
            _innovation("SECONDARY", "Q1-N3", "accuracy"),
            _innovation("FIRST", "Q1-N4", "accuracy"),
            _innovation("SECOND", "Q1-N2", "accuracy"),
        ]})
        _write_json(project / "paper/strategy/Q2-claim-ledger.json", {"claims": [
            _claim("Q2-N1", "其他问题的结果为 99。", claim_type="numerical_result")
        ]})
        synthesis = _confirm(
            project, ledger, primary=["FIRST", "SECOND"],
            secondary=["SECONDARY"], supporting=["Q1-N2", "Q1-N3"],
        )
        self.assertEqual("CONFIRMED", synthesis["contribution_confirmation"]["status"])
        return ledger, synthesis

    def _abstract(self, ledger: dict, synthesis: dict | None) -> str:
        return technical_abstract(
            "Q1", {"source_experiment": "EXP-Q1", "selected_model": "m"}, ledger,
            allow_legacy_unbound=True, contribution_synthesis=synthesis,
        )

    def test_confirmed_priority_beats_ledger_order_and_deduplicates_results(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            ledger, synthesis = self._fixture(Path(temporary))
            text = self._abstract(ledger, synthesis)
            self.assertLess(text.index("[Q1-N4]"), text.index("[Q1-N2]"))
            self.assertLess(text.index("[Q1-N2]"), text.index("[Q1-N3]"))
            for claim_id in ("Q1-N4", "Q1-N2", "Q1-N3"):
                self.assertEqual(1, text.count(f"[{claim_id}]"))
            self.assertNotIn(ledger["claims"][0]["claim_text"], text)
            self.assertNotIn("Q2-N1", text)
            # Multiple unranked answers require selection, never a first-three fallback.
            fallback = self._abstract(ledger, None)
            self.assertIn("摘要选材待审", fallback)
            for claim in ledger["claims"]:
                self.assertNotIn(claim["claim_text"], fallback)

    def test_pending_and_stale_synthesis_never_fall_back_to_numeric_claims(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            ledger, synthesis = self._fixture(project)
            for status in ("REQUIRED", "STALE"):
                with self.subTest(status=status):
                    changed = copy.deepcopy(synthesis)
                    changed["contribution_confirmation"]["status"] = status
                    text = self._abstract(ledger, changed)
                    for claim in ledger["claims"]:
                        self.assertNotIn(claim["claim_text"], text)
            ledger["claims"][3]["verification_status"] = "unsupported"
            stale = build_contribution_synthesis(project, "Q1", ledger)
            self.assertEqual("STALE", stale["contribution_confirmation"]["status"])
            self.assertNotIn("[Q1-N", self._abstract(ledger, stale))

    def test_incomplete_or_noncurrent_contribution_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            ledger, synthesis = self._fixture(Path(temporary))
            incomplete = copy.deepcopy(synthesis)
            incomplete["formal_contributions"][0]["evidence_closure"]["passed"] = False
            self.assertNotIn("[Q1-N4]", self._abstract(ledger, incomplete))
            for field, value in (
                ("verification_status", "unsupported"),
                ("binding_status", "STALE"),
                ("claim_text", "修改后的未确认含义。"),
                ("question_id", "Q2"),
            ):
                with self.subTest(field=field):
                    changed = copy.deepcopy(ledger)
                    changed["claims"][3][field] = value
                    self.assertNotIn("[Q1-N4]", self._abstract(changed, synthesis))

    def test_all_contribution_evidence_must_remain_current_and_question_local(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            ledger, _ = self._fixture(project)
            innovations = [_innovation("FIRST", "Q1-N4", "accuracy")]
            innovations[0]["evidence_links"].append({
                "claim_id": "Q1-N1", "roles": ["WHY"],
            })
            _write_json(project / "human/innovations/Q1.yaml", {"innovations": innovations})
            synthesis = _confirm(project, ledger, primary=["FIRST"])
            ledger["claims"][0]["verification_status"] = "unsupported"
            self.assertNotIn("[Q1-N4]", self._abstract(ledger, synthesis))
            ledger["claims"][0]["verification_status"] = "verified"
            self.assertIn("[Q1-N4]", self._abstract(ledger, synthesis))
            foreign = copy.deepcopy(synthesis)
            foreign["formal_contributions"][0]["evidence_links"][0]["claim"]["question_id"] = "Q2"
            self.assertNotIn("[Q1-N4]", self._abstract(ledger, foreign))

    def test_unknown_synthesis_version_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported contribution synthesis version"):
            self._abstract({"claims": []}, {"synthesis_version": 999})


if __name__ == "__main__":
    unittest.main()
