"""Targeted checks for the registered prediction-result rival bridge."""

from __future__ import annotations

import json
import math
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from cumcm_lab.research_agent import (
    ObservedEvidence,
    RivalDecisionKind,
    execute_registered_prediction_rival_step,
    observed_evidence_from_prediction_result,
)
from scripts.run_real_domain_bridge_demo import build_demo_case


ROOT = Path(__file__).resolve().parents[1]


class RegisteredPredictionRealDomainBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = tempfile.mkdtemp(prefix="cumcm-real-domain-bridge-")
        cls.project = Path(cls._temporary) / "project"
        cls.context, cls.binding, cls.downstream = build_demo_case(cls.project)
        cls.trace = execute_registered_prediction_rival_step(
            cls.context,
            binding=cls.binding,
            post_evidence_payload=cls.downstream,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._temporary, ignore_errors=True)

    def test_real_registered_result_drives_existing_rival_route(self) -> None:
        trace = self.trace
        proposal = trace.selection.context.discrimination_proposal
        decision = trace.outcome.context.rival_decision
        self.assertIsNotNone(proposal)
        self.assertTrue(trace.selection.waiting_for_evidence)
        self.assertEqual(self.binding.candidate.experiment_id, proposal.experiment_id)
        self.assertTrue(trace.execution.experiment_id.startswith("EXP-QBRIDGE-"))
        self.assertEqual("validated", trace.execution.result.status)
        self.assertEqual("PASSED", trace.execution.validation.status)
        self.assertEqual(trace.execution.experiment_id, trace.observation.source_experiment)
        self.assertEqual("rmse", trace.observation.metric)
        self.assertEqual("trips_per_month", trace.observation.unit)
        self.assertEqual("NONE", trace.observation.transformation)
        self.assertLessEqual(trace.observation.observed, 1e-6)
        self.assertEqual(RivalDecisionKind.KEEP_SIMPLE_MODEL, decision.kind)
        self.assertEqual("plan_validation", trace.outcome.routing.action)
        self.assertEqual("SUCCESS", trace.outcome.dispatch.status.value)
        self.assertIn("validation_plan", trace.outcome.dispatch.artifacts)
        provenance = dict(decision.provenance)
        self.assertEqual(trace.execution.experiment_id, provenance["source_experiment"])
        self.assertEqual(trace.observation.artifact_sha256, provenance["artifact_sha256"])

    def test_observation_is_the_raw_manifest_value_not_manual_input(self) -> None:
        manifest = json.loads(
            (self.project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
        )
        raw = manifest["questions"]["QBRIDGE"]["baseline_comparison"]["selected_metric"]
        self.assertEqual(float(raw), self.trace.observation.observed)
        self.assertEqual(
            "/questions/QBRIDGE/baseline_comparison/selected_metric",
            self.trace.observation.payload_pointer,
        )

    def test_wrong_selected_experiment_is_rejected(self) -> None:
        proposal = replace(
            self.trace.selection.context.discrimination_proposal,
            experiment_id="PREDICTION-WRONG-EXPERIMENT",
        )
        with self.assertRaisesRegex(
            ValueError, "SELECTED_EXPERIMENT_DOES_NOT_MATCH_DOMAIN_BINDING"
        ):
            observed_evidence_from_prediction_result(
                binding=self.binding,
                proposal=proposal,
                executed=self.trace.execution,
            )

    def test_failed_registered_run_cannot_become_evidence(self) -> None:
        failed = replace(
            self.trace.execution,
            result=replace(self.trace.execution.result, status="failed"),
        )
        with self.assertRaisesRegex(ValueError, "DOMAIN_RESULT_IS_NOT_VALIDATED"):
            observed_evidence_from_prediction_result(
                binding=self.binding,
                proposal=self.trace.selection.context.discrimination_proposal,
                executed=failed,
            )

    def test_nonfinite_observation_is_rejected(self) -> None:
        for value in (math.nan, math.inf, -math.inf):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "finite numeric"
            ):
                ObservedEvidence("NONFINITE", value)

    def test_stale_configuration_is_rejected(self) -> None:
        stale_hash = "0" * 64
        stale = replace(
            self.binding,
            candidate=replace(
                self.binding.candidate,
                condition_id=f"config-sha256:{stale_hash}",
            ),
            config_sha256=stale_hash,
        )
        with self.assertRaisesRegex(ValueError, "STALE_OR_WRONG_INPUT_CONFIGURATION"):
            observed_evidence_from_prediction_result(
                binding=stale,
                proposal=self.trace.selection.context.discrimination_proposal,
                executed=self.trace.execution,
            )

    def test_metric_and_unit_mismatches_are_rejected(self) -> None:
        for field, value, message in (
            ("metric", "mae", "PREDICTION_METRIC_MISMATCH"),
            ("unit", "rides_per_day", "PREDICTION_UNIT_MISMATCH"),
        ):
            with self.subTest(field=field):
                mismatched = replace(
                    self.binding,
                    candidate=replace(self.binding.candidate, **{field: value}),
                )
                with self.assertRaisesRegex(ValueError, message):
                    observed_evidence_from_prediction_result(
                        binding=mismatched,
                        proposal=self.trace.selection.context.discrimination_proposal,
                        executed=self.trace.execution,
                    )

    def test_manifest_tampering_is_rejected(self) -> None:
        manifest_path = self.project / "outputs" / "results-manifest.json"
        original = manifest_path.read_bytes()
        try:
            manifest = json.loads(original.decode("utf-8"))
            manifest["questions"]["QBRIDGE"]["baseline_comparison"]["selected_metric"] = 9.0
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "REGISTERED_RESULT_ARTIFACT_HASH_MISMATCH"
            ):
                observed_evidence_from_prediction_result(
                    binding=self.binding,
                    proposal=self.trace.selection.context.discrimination_proposal,
                    executed=self.trace.execution,
                )
        finally:
            manifest_path.write_bytes(original)

    def test_bridge_adds_no_case_specific_branch_or_result_writer(self) -> None:
        source = (
            ROOT / "src/cumcm_lab/research_agent/prediction_evidence_bridge.py"
        ).read_text(encoding="utf-8").lower()
        self.assertNotIn("bike", source)
        self.assertNotIn("atomic_write", source)
        self.assertNotIn("update_prediction_manifest", source)


if __name__ == "__main__":
    unittest.main()
