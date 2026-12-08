"""Gate tests: an external provider cannot bypass QIMEN's authority.

A future external provider (the Nature Skills family is the first planned
example) is discovered from a ``qimen-provider.json`` descriptor only.  This
file proves the consequence of that boundary with executable evidence:

* a descriptor, however valid, does not put an external producer inside the
  QIMEN pipeline -- without a registered producer adapter ``verify_handoff``
  refuses the handoff with ``PRODUCER_ADAPTER_MISSING``;
* even an adapter that revalidates nothing (the most permissive adapter that
  exists) cannot push an external product into formal delivery while human
  review is outstanding;
* the ``verification_status`` a manifest declares about itself is never the
  verdict: QIMEN recomputes it, so a self-declared ``VERIFIED`` neither passes
  a refused gate nor survives a gate that rejects the handoff.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest import mock

from cumcm_lab.contracts import handoff as handoff_contract
from cumcm_lab.contracts.capability import (
    DESCRIPTOR_NAME,
    PROVIDER_DIRS_ENV,
    default_registry,
)
from cumcm_lab.contracts.handoff import (
    HandoffProducer,
    build_handoff,
    register_producer,
    registered_producers,
    verify_handoff,
    write_manifest,
)

EXTERNAL_PROVIDER_ID = "nature-writing"
EXTERNAL_CAPABILITY = "writing.polish"
MANIFEST_NAME = "handoff-manifest.json"

_ARTIFACT_BODY = {
    "capability": EXTERNAL_CAPABILITY,
    "edits": [{"span": "abstract.sentence-3", "proposal": "tighten wording"}],
    "note": "language edits only; claim strength unchanged",
}
_EVIDENCE_BODY = (
    "# Polish policy\n\n"
    "Language edits must stay inside the frozen claim strength of the author\n"
    "draft.  This note is producer-side evidence, not QIMEN evidence.\n"
)


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class ExternalHandoffFixture:
    """A discovered external provider plus a schema-compliant handoff."""

    provider_dir: Path
    project: Path
    manifest_path: Path
    artifact_path: Path
    artifact_sha256: str


def build_external_handoff(
    root: Path,
    *,
    verification_status: str = "VERIFIED",
    human_review_required: bool = True,
    human_review: dict[str, Any] | None = None,
    capability: str = EXTERNAL_CAPABILITY,
    entrypoint_present: bool = True,
) -> ExternalHandoffFixture:
    """Create the provider descriptor, the referenced files and the manifest.

    The manifest is built with the contract's own ``build_handoff`` and written
    with ``write_manifest`` so the fixture is validated against
    ``schemas/handoff-manifest.schema.json`` instead of hand-rolled.
    """

    provider_dir = root / "providers" / EXTERNAL_PROVIDER_ID
    provider_dir.mkdir(parents=True)
    descriptor: dict[str, Any] = {
        "provider_id": EXTERNAL_PROVIDER_ID,
        "kind": "external",
        "version": "1",
        "optional": True,
        "capabilities": [EXTERNAL_CAPABILITY],
        "capability_details": [
            {
                "name": EXTERNAL_CAPABILITY,
                "version": "1",
                "description": "propose language edits inside frozen claim strength",
                "produces": ("polished-draft",),
                "requires_human_review": True,
                "contract": "handoff-manifest.schema.json",
            }
        ],
        "entrypoint": "scripts/polish.py",
    }
    (provider_dir / DESCRIPTOR_NAME).write_text(
        json.dumps(descriptor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if entrypoint_present:
        entrypoint = provider_dir / "scripts" / "polish.py"
        entrypoint.parent.mkdir(parents=True)
        entrypoint.write_text(
            "# placeholder entrypoint: a real provider would expose a CLI here\n",
            encoding="utf-8",
        )

    artifact_path = provider_dir.parent.parent / "project" / "handoff" / "artifacts" / "polish-notes.json"
    artifact_path.parent.mkdir(parents=True)
    artifact_path.write_text(
        json.dumps(_ARTIFACT_BODY, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    artifact_bytes = artifact_path.read_bytes()

    evidence_path = artifact_path.parent.parent / "evidence" / "polish-policy.md"
    evidence_path.parent.mkdir(parents=True)
    evidence_path.write_text(_EVIDENCE_BODY, encoding="utf-8")
    evidence_bytes = evidence_path.read_bytes()

    project = artifact_path.parents[2]
    manifest = build_handoff(
        producer=EXTERNAL_PROVIDER_ID,
        capability=capability,
        task_id="nature-writing-task-1",
        claims=[
            {
                "claim_id": "claim-polish-1",
                "statement": "language polish was applied without changing claim strength",
                "strength": "E",
                "evidence_ids": ["evidence-polish-policy"],
                "artifact_ids": ["artifact-polish-notes"],
            }
        ],
        evidence=[
            {
                "id": "evidence-polish-policy",
                "path": "handoff/evidence/polish-policy.md",
                "sha256": sha256_of(evidence_bytes),
                "size_bytes": len(evidence_bytes),
                "role": "producer-policy",
            }
        ],
        artifacts=[
            {
                "id": "artifact-polish-notes",
                "path": "handoff/artifacts/polish-notes.json",
                "sha256": sha256_of(artifact_bytes),
                "size_bytes": len(artifact_bytes),
                "kind": "language-edit-list",
            }
        ],
        verification_status=verification_status,
        human_review_required=human_review_required,
        human_review=human_review,
        generation_record={
            "started_at": "2024-01-01T00:00:00+00:00",
            "finished_at": "2024-01-01T00:00:01+00:00",
            "interface": "cli",
        },
    )
    manifest_path = write_manifest(project, project / "handoff", manifest, MANIFEST_NAME)
    return ExternalHandoffFixture(
        provider_dir=provider_dir,
        project=project,
        manifest_path=manifest_path,
        artifact_path=artifact_path,
        artifact_sha256=sha256_of(artifact_bytes),
    )


def register_adapter(revalidate: Any) -> None:
    register_producer(
        HandoffProducer(
            provider_id=EXTERNAL_PROVIDER_ID,
            capability=EXTERNAL_CAPABILITY,
            revalidate=revalidate,
        )
    )


def noop_adapter(
    project: Path, manifest: dict[str, Any], purpose: str, actual_inputs: list[dict[str, Any]]
) -> None:
    """The most permissive adapter that can exist: it revalidates nothing."""

    return None


def refusing_adapter(
    project: Path, manifest: dict[str, Any], purpose: str, actual_inputs: list[dict[str, Any]]
) -> None:
    raise ValueError("EVIDENCE_HASH_MISMATCH: artifact-polish-notes")


class ExternalHandoffTestCase(unittest.TestCase):
    """Isolates discovery and the process-global producer adapter registry."""

    def setUp(self) -> None:
        environment = mock.patch.dict(os.environ, {PROVIDER_DIRS_ENV: ""})
        environment.start()
        self.addCleanup(environment.stop)
        self._producers = dict(handoff_contract._PRODUCERS)
        self.addCleanup(self.restore_producers)

    def restore_producers(self) -> None:
        handoff_contract._PRODUCERS.clear()
        handoff_contract._PRODUCERS.update(self._producers)


class DescriptorOnlyProviderTests(ExternalHandoffTestCase):
    def test_descriptor_is_accepted_but_does_not_enter_the_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            registry = default_registry([fixture.provider_dir])
            description = registry.describe(EXTERNAL_PROVIDER_ID)
            self.assertIsNotNone(description)
            self.assertEqual(description.kind, "external")
            self.assertTrue(description.non_authoritative)
            self.assertEqual(registry.availability(EXTERNAL_PROVIDER_ID).status, "AVAILABLE")
            self.assertEqual(registry.find(EXTERNAL_CAPABILITY), (EXTERNAL_PROVIDER_ID,))
            self.assertNotIn(EXTERNAL_PROVIDER_ID, registered_producers())
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="review", registry=registry
            )
        self.assertEqual(result["producer"], EXTERNAL_PROVIDER_ID)
        self.assertEqual(result["capability"], EXTERNAL_CAPABILITY)
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "NOT_EVALUATED")
        self.assertEqual(result["gates_revalidated"], [])
        self.assertIn(
            f"PRODUCER_ADAPTER_MISSING: {EXTERNAL_PROVIDER_ID}", result["findings"]
        )

    def test_provider_absent_from_the_registry_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            result = verify_handoff(
                fixture.project,
                fixture.manifest_path,
                purpose="review",
                registry=default_registry([]),
            )
        self.assertFalse(result["passed"])
        self.assertEqual(
            result["findings"], [f"PRODUCER_NOT_REGISTERED: {EXTERNAL_PROVIDER_ID}"]
        )

    def test_capability_not_declared_by_the_descriptor_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp), capability="paper.content")
            registry = default_registry([fixture.provider_dir])
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="review", registry=registry
            )
        self.assertFalse(result["passed"])
        self.assertIn(
            f"CAPABILITY_NOT_DECLARED: {EXTERNAL_PROVIDER_ID}:paper.content",
            result["findings"],
        )

    def test_partially_available_provider_is_still_refused_without_an_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp), entrypoint_present=False)
            registry = default_registry([fixture.provider_dir])
            availability = registry.availability(EXTERNAL_PROVIDER_ID)
            self.assertEqual(availability.status, "PARTIAL")
            self.assertTrue(availability.usable)
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="review", registry=registry
            )
        self.assertFalse(result["passed"])
        self.assertIn(
            f"PRODUCER_ADAPTER_MISSING: {EXTERNAL_PROVIDER_ID}", result["findings"]
        )


class DeliveryGateTests(ExternalHandoffTestCase):
    def test_empty_adapter_still_requires_human_review_for_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            register_adapter(noop_adapter)
            registry = default_registry([fixture.provider_dir])
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="delivery", registry=registry
            )
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "NEEDS_HUMAN")
        self.assertEqual(result["status"], "NEEDS_HUMAN")
        self.assertEqual(result["gate_owner"], "qimen-delivery")
        self.assertEqual(result["findings"], ["HUMAN_REVIEW_REQUIRED_FOR_DELIVERY"])
        self.assertEqual(result["gates_revalidated"], [])

    def test_review_purpose_does_not_smuggle_an_external_product_into_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            register_adapter(noop_adapter)
            registry = default_registry([fixture.provider_dir])
            reviewed = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="review", registry=registry
            )
            delivered = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="delivery", registry=registry
            )
        self.assertTrue(reviewed["passed"])
        self.assertEqual(reviewed["gates_revalidated"], [EXTERNAL_CAPABILITY, "qimen-review"])
        self.assertFalse(delivered["passed"])
        self.assertEqual(delivered["status"], "NEEDS_HUMAN")

    def test_delivery_passes_only_with_human_review_through_the_qimen_gate(self) -> None:
        review = {"reviewer": "human-author", "recorded_at": "2024-01-02T00:00:00+00:00"}
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp), human_review=review)
            register_adapter(noop_adapter)
            registry = default_registry([fixture.provider_dir])
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="delivery", registry=registry
            )
        self.assertTrue(result["passed"])
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["findings"], [])
        self.assertEqual(
            result["gates_revalidated"], [EXTERNAL_CAPABILITY, "qimen-delivery"]
        )


class VerificationStatusRecomputationTests(ExternalHandoffTestCase):
    def test_self_declared_status_is_recomputed_by_qimen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            review = {"reviewer": "human-author", "recorded_at": "2024-01-02T00:00:00+00:00"}
            honest = build_external_handoff(
                root / "honest", verification_status="NOT_EVALUATED", human_review=review
            )
            claim_only = build_external_handoff(root / "claim-only")
            register_adapter(noop_adapter)
            with self.subTest("understated claim is upgraded by QIMEN's own verdict"):
                result = verify_handoff(
                    honest.project,
                    honest.manifest_path,
                    purpose="review",
                    registry=default_registry([honest.provider_dir]),
                )
                self.assertEqual(result["status"], "VERIFIED")
                self.assertTrue(result["passed"])
            with self.subTest("overstated claim does not satisfy the delivery gate"):
                result = verify_handoff(
                    claim_only.project,
                    claim_only.manifest_path,
                    purpose="delivery",
                    registry=default_registry([claim_only.provider_dir]),
                )
                self.assertNotEqual(result["status"], "VERIFIED")
                self.assertEqual(result["status"], "NEEDS_HUMAN")
                self.assertFalse(result["passed"])

    def test_gate_refusal_overrides_a_self_declared_verified_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp), verification_status="VERIFIED")
            register_adapter(refusing_adapter)
            registry = default_registry([fixture.provider_dir])
            result = verify_handoff(
                fixture.project, fixture.manifest_path, purpose="review", registry=registry
            )
        self.assertFalse(result["passed"])
        self.assertEqual(result["status"], "INVALID_EVIDENCE")
        self.assertEqual(
            result["findings"], ["EVIDENCE_HASH_MISMATCH: artifact-polish-notes"]
        )
        self.assertEqual(result["gates_revalidated"], [])


class VerificationRecordTests(ExternalHandoffTestCase):
    def test_refusal_is_recorded_inside_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            register_adapter(noop_adapter)
            result = verify_handoff(
                fixture.project,
                fixture.manifest_path,
                purpose="delivery",
                registry=default_registry([fixture.provider_dir]),
            )
            record_relative = result["verification_record"]
            record_path = fixture.project / record_relative
            self.assertTrue(record_path.is_file())
            record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertTrue(record_relative.startswith("handoff/verifications/verification-"))
        self.assertEqual(record["verification_id"], result["verification_id"])
        self.assertEqual(record["purpose"], "delivery")
        self.assertEqual(record["status"], "NEEDS_HUMAN")
        self.assertFalse(record["passed"])
        self.assertEqual(record["producer"], EXTERNAL_PROVIDER_ID)

    def test_declared_artifact_hash_matches_the_file_on_disk(self) -> None:
        """The fixture must reference real bytes, not a fabricated hash."""

        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_external_handoff(Path(tmp))
            manifest = json.loads(fixture.manifest_path.read_text(encoding="utf-8"))
            declared = manifest["artifacts"][0]["sha256"]
            on_disk = sha256_of(fixture.artifact_path.read_bytes())
        self.assertEqual(manifest["manifest_kind"], "producer-handoff")
        self.assertEqual(manifest["producer"], EXTERNAL_PROVIDER_ID)
        self.assertEqual(declared, on_disk)
        self.assertEqual(declared, fixture.artifact_sha256)


if __name__ == "__main__":
    unittest.main()
