"""Contract tests for the producer-neutral Handoff Contract.

These tests do not exercise Fast Draft's scientific logic; they prove that the
generic contract behaves for *any* producer and that a producer cannot bypass
QIMEN gates by claiming success.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.contracts import handoff as contract
from cumcm_lab.contracts.capability import default_registry
from cumcm_lab.runtime.resources import bundle_resource


def generation() -> dict:
    return {"started_at": "2026-01-01T00:00:00+00:00",
            "finished_at": "2026-01-01T00:00:01+00:00",
            "interface": "unit-test"}


def sample_manifest(**overrides) -> dict:
    base = {
        "producer": "qimen-fast-draft",
        "capability": "fast-draft.candidate",
        "task_id": "paper",
        "claims": [],
        "evidence": [],
        "artifacts": [],
        "verification_status": "PARTIAL",
        "human_review_required": True,
        "human_review": {},
        "producer_payload": {"draft_id": "paper", "revision": 1},
        "generation_record": generation(),
    }
    base.update(overrides)
    return contract.build_handoff(**base)


class SchemaParityTests(unittest.TestCase):
    def test_builder_keys_match_schema_required_set(self):
        document = json.loads(
            bundle_resource("schemas", "handoff-manifest.schema.json").read_text(encoding="utf-8")
        )
        built = sample_manifest()
        self.assertEqual(set(built), set(document["required"]))

    def test_status_vocabulary_matches_schema_enum(self):
        document = json.loads(
            bundle_resource("schemas", "handoff-manifest.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            tuple(document["properties"]["verification_status"]["enum"]), contract.HANDOFF_STATUS
        )

    def test_every_purpose_has_a_gate_owner(self):
        for purpose in contract.CONSUMPTION_PURPOSES:
            self.assertIn(purpose, contract.PURPOSE_GATE_OWNER)

    def test_architecture_is_not_wired_to_one_producer(self):
        source = Path(bundle_resource("src", "cumcm_lab", "contracts", "handoff.py")).read_text(encoding="utf-8")
        self.assertNotIn("verify_fast_draft_handoff", source)
        self.assertIn("def verify_handoff(", source)


class RegistryTests(unittest.TestCase):
    def test_internal_producers_are_available_without_external_systems(self):
        registry = default_registry()
        for provider in ("qimen-fast-draft", "qimen-experiment", "qimen-figure",
                         "qimen-review", "qimen-argument"):
            self.assertEqual(registry.availability(provider).status, "AVAILABLE")

    def test_unknown_provider_is_unavailable_and_does_not_raise(self):
        registry = default_registry()
        self.assertEqual(registry.availability("nature-writing").status, "UNAVAILABLE")
        self.assertIsNone(registry.resolve("nature-writing"))


class NoBypassTests(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.project = Path(self._temporary.name)
        self.folder = self.project / "handoffs" / "handoff-abc123"
        self.folder.mkdir(parents=True)

    def tearDown(self):
        self._temporary.cleanup()

    def _write(self, manifest: dict, name: str = "handoff-manifest.json") -> Path:
        path = self.folder / name
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def test_unregistered_producer_cannot_enter_the_pipeline(self):
        manifest = sample_manifest(producer="nature-writing", capability="writing.polish")
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("PRODUCER_NOT_REGISTERED" in item for item in result["findings"]))

    def test_declared_capability_is_required(self):
        contract.register_producer(contract.HandoffProducer(
            provider_id="qimen-figure", capability="figure.artifact",
            revalidate=lambda *args: None))
        manifest = sample_manifest(producer="qimen-figure", capability="review.findings")
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("CAPABILITY_NOT_DECLARED" in item for item in result["findings"]))

    def test_delivery_requires_human_review_even_with_a_noop_adapter(self):
        contract.register_producer(contract.HandoffProducer(
            provider_id="qimen-figure", capability="figure.artifact",
            revalidate=lambda *args: None))
        manifest = sample_manifest(producer="qimen-figure", capability="figure.artifact")
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="delivery", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "NEEDS_HUMAN")
        self.assertTrue(any("HUMAN_REVIEW_REQUIRED_FOR_DELIVERY" in item for item in result["findings"]))

    def test_producer_claim_of_verified_is_still_revalidated(self):
        contract.register_producer(contract.HandoffProducer(
            provider_id="qimen-figure", capability="figure.artifact",
            revalidate=lambda *args: (_ for _ in ()).throw(ValueError("GATE_REFUSED"))))
        manifest = sample_manifest(producer="qimen-figure", capability="figure.artifact",
                                   verification_status="VERIFIED",
                                   human_review={"basis": "synthetic"})
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertIn("GATE_REFUSED", " ".join(result["findings"]))

    def test_delivery_staging_manifest_is_not_a_producer_handoff(self):
        manifest = sample_manifest()
        manifest["manifest_kind"] = "delivery-staging"
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("NOT_A_PRODUCER_HANDOFF" in item for item in result["findings"]))

    def test_manifest_outside_the_project_is_refused(self):
        manifest = sample_manifest()
        outside = Path(self._temporary.name).parent / "outside-handoff.json"
        outside.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        result = contract.verify_handoff(self.project, outside, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("HANDOFF_OUTSIDE_PROJECT" in item for item in result["findings"]))

    def test_absolute_and_traversing_references_are_refused(self):
        for bad in ("/etc/passwd", "../escape.json", "C:/windows/system32/x.json"):
            manifest = sample_manifest(
                artifacts=[{"path": bad, "sha256": "0" * 64, "size_bytes": 1}])
            path = self._write(manifest)
            result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
            self.assertFalse(result["passed"], bad)

    def test_fast_draft_location_is_the_only_accepted_one(self):
        import cumcm_lab.paper_strategy.fast_draft  # noqa: F401  (registers the adapter)
        manifest = sample_manifest()
        path = self._write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertFalse(result["passed"])
        self.assertTrue(
            any("HANDOFF_LOCATION_MISMATCH" in item for item in result["findings"]),
            result["findings"],
        )

    def test_verification_records_are_appended_not_overwritten(self):
        contract.register_producer(contract.HandoffProducer(
            provider_id="qimen-figure", capability="figure.artifact",
            revalidate=lambda *args: None))
        manifest = sample_manifest(producer="qimen-figure", capability="figure.artifact",
                                   human_review={"basis": "synthetic"})
        path = self._write(manifest)
        first = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        second = contract.verify_handoff(self.project, path, purpose="review", actual_inputs=[])
        self.assertNotEqual(first["verification_id"], second["verification_id"])
        records = list((self.folder / "verifications").glob("*.json"))
        self.assertEqual(len(records), 2)


if __name__ == "__main__":
    unittest.main()
