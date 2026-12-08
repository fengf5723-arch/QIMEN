from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.artifact_profiles import paper_artifact_metadata
from cumcm_lab.paper_strategy.claim_consistency import (
    ClaimEvidenceBinding,
    audit_claim_evidence,
)


class ClaimEvidenceConsistencyTests(unittest.TestCase):
    def _project(self, root: Path, *, village_events: int = 1) -> dict[str, object]:
        code = root / "src" / "policy.py"
        trace = root / "experiments" / "runs" / "EXP-1" / "trace.json"
        code.parent.mkdir(parents=True)
        trace.parent.mkdir(parents=True)
        code.write_text("def online_direct():\n    return 'village_purchase'\n", encoding="utf-8")
        trace.write_text(json.dumps({"village_purchase_events": village_events}), encoding="utf-8")
        return {
            "questions": {
                "Q4": {
                    "objective_value": 9410,
                    "policy_events": {"village_purchase_events": village_events},
                }
            }
        }

    def test_implemented_event_claim_requires_code_trace_result_and_positive_count(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            manifest = self._project(project, village_events=0)
            binding = ClaimEvidenceBinding(
                claim_key="POLICY_USES_VILLAGE_REPLENISHMENT",
                claim_text="策略实施滚动补给。",
                code_path="src/policy.py",
                code_symbol="village_purchase",
                experiment_trace="experiments/runs/EXP-1/trace.json",
                result_field="questions.Q4.policy_events.village_purchase_events",
                evidence_rule="positive_event_count",
                downgrade_text="策略可扩展为滚动补给。",
            )

            report = audit_claim_evidence(project, manifest, [binding])

            self.assertFalse(report.passed)
            self.assertEqual(report.findings[0].code, "CLAIM_EVENT_NOT_OBSERVED")
            self.assertEqual(report.findings[0].suggested_wording, binding.downgrade_text)

    def test_observed_event_claim_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            manifest = self._project(project, village_events=2)
            binding = ClaimEvidenceBinding(
                claim_key="POLICY_USES_VILLAGE_REPLENISHMENT",
                claim_text="策略实施滚动补给。",
                code_path="src/policy.py",
                code_symbol="village_purchase",
                experiment_trace="experiments/runs/EXP-1/trace.json",
                result_field="questions.Q4.policy_events.village_purchase_events",
                evidence_rule="positive_event_count",
            )

            self.assertTrue(audit_claim_evidence(project, manifest, [binding]).passed)

    def test_mutated_paper_value_is_rejected_against_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            manifest = self._project(project)
            binding = ClaimEvidenceBinding(
                claim_key="Q1_TERMINAL_VALUE",
                claim_text="终值为 9409。",
                code_path="src/policy.py",
                code_symbol="online_direct",
                experiment_trace="experiments/runs/EXP-1/trace.json",
                result_field="questions.Q4.objective_value",
                evidence_rule="exact_value",
                paper_value=9409,
            )

            report = audit_claim_evidence(project, manifest, [binding])

            self.assertFalse(report.passed)
            self.assertEqual(report.findings[0].code, "PAPER_RESULT_MISMATCH")

    def test_benchmark_technical_paper_does_not_forge_human_or_submission_state(self) -> None:
        metadata = paper_artifact_metadata(
            profile="benchmark",
            project_state="VALIDATED",
            human_confirmations=[],
        )

        self.assertEqual(metadata["artifact_kind"], "BENCHMARK_TECHNICAL_PAPER")
        self.assertTrue(metadata["complete_technical_paper_allowed"])
        self.assertFalse(metadata["human_confirmed"])
        self.assertFalse(metadata["submission_ready"])
        self.assertEqual(metadata["project_state_after_generation"], "VALIDATED")

    def test_normal_competition_profile_retains_human_boundary(self) -> None:
        metadata = paper_artifact_metadata(
            profile="normal_competition",
            project_state="VALIDATED",
            human_confirmations=[],
        )

        self.assertEqual(metadata["artifact_kind"], "TECHNICAL_PAPER")
        self.assertFalse(metadata["complete_author_paper_allowed"])
        self.assertFalse(metadata["submission_ready"])


if __name__ == "__main__":
    unittest.main()
