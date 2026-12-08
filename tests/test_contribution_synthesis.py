from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.contribution_synthesis import (
    abstract_contribution_text,
    build_contribution_synthesis,
    paper_contribution_sections,
)


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _confirm(
    project: Path,
    ledger: dict[str, object],
    *,
    core_id: str | None = None,
    primary: list[str] | None = None,
    secondary: list[str] | None = None,
    supporting: list[str] | None = None,
) -> dict[str, object]:
    path = project / "human" / "contribution-confirmation.json"
    selection = {
        "confirmation_version": 1,
        "confirmed": False,
        "confirmation_fingerprint": "unknown",
        "paper_thought_core_claim_id": core_id,
        "primary_contribution_ids": primary or [],
        "secondary_contribution_ids": secondary or [],
        "supporting_result_claim_ids": supporting or [],
    }
    _write_json(path, selection)
    pending = build_contribution_synthesis(project, "Q1", ledger)
    selection["confirmed"] = True
    selection["confirmation_fingerprint"] = pending["contribution_confirmation"][
        "expected_confirmation_fingerprint"
    ]
    _write_json(path, selection)
    return build_contribution_synthesis(project, "Q1", ledger)


def _claim(
    claim_id: str,
    text: str,
    *,
    claim_type: str = "innovation",
    source_artifact: str | None = None,
    number_evidence: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    claim: dict[str, object] = {
        "claim_id": claim_id,
        "claim_text": text,
        "claim_type": claim_type,
        "verification_status": "verified",
        "source_experiment": "EXP-Q1",
        "number_evidence": number_evidence or [],
    }
    if source_artifact:
        claim["source_artifact"] = source_artifact
    return claim


def _innovation(
    contribution_id: str,
    claim_id: str,
    value_dimension: str,
    *,
    kind: str = "algorithm",
) -> dict[str, object]:
    return {
        "innovation_id": contribution_id,
        "question_id": "Q1",
        "innovation_type": kind,
        "value_dimension": value_dimension,
        "evidence_links": [{
            "claim_id": claim_id,
            "roles": ["WHY", "WHAT", "WHY_VALID", "SO_WHAT"],
        }],
        "baseline_problem": "原问题维数较高。",
        "proposed_change": "利用已证明性质简化模型。",
        "reasoning_source": "由已验证性质推出。",
        "status": "selected_for_paper",
    }


class ContributionSynthesisTests(unittest.TestCase):
    def test_unverified_insight_remains_candidate_and_never_enters_paper(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            insight = project / "analysis" / "math-intuition" / "Q1" / "I1.json"
            _write_json(insight, {
                "insight_id": "I1",
                "status": "FORMALIZED",
                "structural_claim": "尚未验证的统一递推直觉。",
            })
            ledger = {"claims": [
                _claim("Q1-M1", "使用动态规划求解。", claim_type="model_property")
            ]}

            synthesis = build_contribution_synthesis(project, "Q1", ledger)

            self.assertEqual(synthesis["candidate_insights"][0]["insight_id"], "I1")
            self.assertFalse(synthesis["candidate_insights"][0]["paper_thought_core"])
            self.assertIsNone(synthesis["paper_thought_core"])
            self.assertNotIn("统一递推直觉", abstract_contribution_text(synthesis, "Q1"))
            rendered = "\n".join(sum(paper_contribution_sections(synthesis).values(), []))
            self.assertNotIn("统一递推直觉", rendered)

    def test_one_claim_can_close_framework_for_complexity_reduction(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = "analysis/math-intuition/Q1/I1.json"
            _write_json(project / source, {"insight_id": "I1", "status": "VALIDATED"})
            ledger = {"claims": [
                _claim(
                    "Q1-I1",
                    "由单调性可将二维搜索等价降为一维，降低计算复杂度并保持可行解。",
                    source_artifact=source,
                )
            ]}
            _write_json(
                project / "human" / "innovations" / "Q1.yaml",
                {"innovations": [_innovation("ALG-1", "Q1-I1", "complexity_reduction")]},
            )

            pending = build_contribution_synthesis(project, "Q1", ledger)
            self.assertEqual(len(pending["valid_contributions"]), 1)
            self.assertEqual(
                pending["valid_contributions"][0]["evidence_closure"]["covered_roles"],
                ["SO_WHAT", "WHAT", "WHY", "WHY_VALID"],
            )
            self.assertEqual(pending["formal_contributions"], [])

            synthesis = _confirm(
                project, ledger, core_id="Q1-I1", primary=["ALG-1"]
            )
            self.assertEqual(synthesis["contribution_confirmation"]["status"], "CONFIRMED")
            self.assertEqual(synthesis["paper_thought_core"]["claim_id"], "Q1-I1")
            self.assertEqual(len(synthesis["formal_contributions"]), 1)
            body = "\n".join(paper_contribution_sections(synthesis)["body"])
            self.assertEqual(body.count("[Q1-I1]"), 4)

    def test_theoretical_equivalence_and_simpler_model_is_valid_value(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            ledger = {"claims": [
                _claim("Q1-E1", "理论等价变换得到更少变量的简化模型。", claim_type="model_property")
            ]}
            _write_json(
                project / "human" / "innovations" / "Q1.yaml",
                {"innovations": [_innovation(
                    "MODEL-1", "Q1-E1", "model_simplification", kind="model"
                )]},
            )

            synthesis = build_contribution_synthesis(project, "Q1", ledger)

            self.assertTrue(synthesis["valid_contributions"][0]["evidence_closure"]["passed"])

    def test_improvement_wording_without_value_evidence_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            ledger = {"claims": [_claim("Q1-V1", "我们改进了方法。")]}
            _write_json(
                project / "human" / "innovations" / "Q1.yaml",
                {"innovations": [_innovation("ALG-1", "Q1-V1", "robustness")]},
            )

            synthesis = build_contribution_synthesis(project, "Q1", ledger)

            closure = synthesis["candidate_contributions"][0]["evidence_closure"]
            self.assertFalse(closure["passed"])
            self.assertIn("VALUE_EVIDENCE_MISSING", closure["findings"])
            self.assertEqual(synthesis["formal_contributions"], [])

    def test_confirmation_is_once_per_contribution_and_stales_on_claim_loss(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = "analysis/math-intuition/Q1/I1.json"
            _write_json(project / source, {"insight_id": "I1", "status": "VALIDATED"})
            insight = _claim(
                "Q1-I1", "单调性支持降维并降低复杂度。", source_artifact=source
            )
            result = _claim(
                "Q1-N1", "求解变量从 20 个降至 10 个。",
                claim_type="numerical_result",
                number_evidence=[{"source_value": 20}, {"source_value": 10}],
            )
            ledger = {"claims": [insight, result]}
            _write_json(
                project / "human" / "innovations" / "Q1.yaml",
                {"innovations": [_innovation("ALG-1", "Q1-I1", "complexity_reduction")]},
            )
            synthesis = _confirm(
                project,
                ledger,
                core_id="Q1-I1",
                primary=["ALG-1"],
                supporting=["Q1-N1"],
            )
            confirmation = json.loads(
                (project / "human" / "contribution-confirmation.json").read_text(encoding="utf-8")
            )
            self.assertEqual(confirmation["primary_contribution_ids"], ["ALG-1"])
            self.assertNotIn("claim_confirmations", confirmation)
            self.assertEqual(synthesis["contribution_confirmation"]["status"], "CONFIRMED")

            unrelated = project / "analysis" / "math-intuition" / "Q1" / "candidate.json"
            _write_json(unrelated, {"insight_id": "candidate", "status": "RAW"})
            unchanged = build_contribution_synthesis(project, "Q1", ledger)
            self.assertEqual(unchanged["contribution_confirmation"]["status"], "CONFIRMED")

            insight["verification_status"] = "unsupported"
            stale = build_contribution_synthesis(project, "Q1", ledger)
            self.assertEqual(stale["contribution_confirmation"]["status"], "STALE")
            self.assertEqual(stale["formal_contributions"], [])
            self.assertIsNone(stale["paper_thought_core"])


if __name__ == "__main__":
    unittest.main()
