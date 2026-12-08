"""Minimal Nature interoperability integration tests.

Three scenarios only, using disposable fake providers:

1. a fake ``nature-literature`` provider returns evidence and QIMEN consumes it;
2. Nature is absent and QIMEN keeps running on its own;
3. Nature returns content without valid evidence and QIMEN refuses delivery.

No real Nature package is installed, imported or modified.  The provider is
reached only through the descriptor + Handoff Contract.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.contracts import handoff as contract
from cumcm_lab.contracts.capability import default_registry
from cumcm_lab.runtime.resources import bundle_resource

PROVIDER_ID = "nature-literature"
CAPABILITY = "literature.search"


def reference(project: Path, relative: str) -> dict:
    data = (project / relative).read_bytes()
    return {"path": relative, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def literature_revalidate(project: Path, manifest: dict, purpose: str,
                          actual_inputs: list[dict]) -> None:
    """Fail-closed adapter: evidence must exist, match, and be bound by claims."""

    declared = {row["id"]: row for row in manifest["evidence"] if row.get("id")}
    declared_paths = {row["path"] for row in manifest["evidence"] + manifest["artifacts"]}
    for row in manifest["evidence"] + manifest["artifacts"]:
        path = (project / row["path"]).resolve()
        if not path.is_file() or not path.is_relative_to(project.resolve()):
            raise ValueError("EVIDENCE_MISSING:" + row["path"])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"] or len(data) != row["size_bytes"]:
            raise ValueError("EVIDENCE_HASH_MISMATCH:" + row["path"])
    for claim in manifest["claims"]:
        bound = [item for item in claim["evidence_ids"] if item in declared]
        if not bound:
            raise ValueError("CLAIM_WITHOUT_EVIDENCE:" + claim["claim_id"])
    for item in actual_inputs:
        if item["path"] not in declared_paths:
            raise ValueError("UNDECLARED_INPUT:" + item["path"])


def fake_provider(directory: Path, *, entrypoint: str = "adapter.py") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "adapter.py").write_text("# disposable fake provider entrypoint\n", encoding="utf-8")
    document = {
        "provider_id": PROVIDER_ID,
        "kind": "external",
        "version": "0.0-test",
        "optional": True,
        "capabilities": [CAPABILITY],
        "capability_details": [{"name": CAPABILITY, "version": "1",
                                "description": "fake literature records",
                                "produces": ["literature-record"],
                                "requires_human_review": True}],
        "entrypoint": entrypoint,
    }
    (directory / "qimen-provider.json").write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return directory


class NatureMinimalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.project = Path(self._temporary.name)
        (self.project / "references" / "literature").mkdir(parents=True)
        (self.project / "references" / "literature" / "paper-1.json").write_text(
            json.dumps({"title": "synthetic record"}, ensure_ascii=False), encoding="utf-8")
        self.folder = self.project / "handoffs" / "handoff-nature1"
        self.folder.mkdir(parents=True)
        contract.register_producer(contract.HandoffProducer(
            provider_id=PROVIDER_ID, capability=CAPABILITY, revalidate=literature_revalidate))

    def tearDown(self):
        self._temporary.cleanup()

    def build_manifest(self, **overrides) -> dict:
        evidence = [reference(self.project, "references/literature/paper-1.json")]
        manifest = contract.build_handoff(
            producer=PROVIDER_ID,
            capability=CAPABILITY,
            task_id="nature-task",
            claims=[{"claim_id": "L1", "statement": "a cited record exists",
                     "strength": "C", "evidence_ids": ["ev-1"], "artifact_ids": []}],
            evidence=[{**evidence[0], "id": "ev-1", "kind": "literature-record"}],
            artifacts=[],
            verification_status="PARTIAL",
            assumptions=["records are synthetic"],
            uncertainties=["no independent verification"],
            human_review_required=True,
            human_review={},
            producer_payload={"records": 1},
            generation_record={"started_at": "2026-01-01T00:00:00+00:00",
                               "finished_at": "2026-01-01T00:00:01+00:00",
                               "interface": "nature-min-test"},
            handoff_id="handoff-nature1",
        )
        manifest.update(overrides)
        return manifest

    def write(self, manifest: dict, name: str = "handoff-manifest.json") -> Path:
        path = self.folder / name
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    # --- scenario 1: evidence returns and QIMEN consumes it -----------------
    def test_1_evidence_is_consumed_and_provenance_is_traceable(self):
        provider_dir = self.project / "fake-nature-literature"
        fake_provider(provider_dir)
        registry = default_registry([provider_dir])
        self.assertEqual(registry.availability(PROVIDER_ID).status, "AVAILABLE")
        manifest = self.build_manifest()
        path = self.write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=registry)
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual(result["verification_status"], "VERIFIED")
        self.assertEqual(result["gate_owner"], "qimen-review")
        # provenance: claim -> evidence id -> declared reference -> real file bytes
        claim = manifest["claims"][0]
        declared = {row.get("kind"): row for row in manifest["evidence"]}
        row = declared["literature-record"]
        self.assertIn("ev-1", claim["evidence_ids"])
        self.assertEqual(row["sha256"],
                         hashlib.sha256((self.project / row["path"]).read_bytes()).hexdigest())
        self.assertTrue((self.folder / "verifications").is_dir())
        self.assertEqual(len(list((self.folder / "verifications").glob("*.json"))), 1)
        # external output still may not enter delivery without a human record
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=registry)
        self.assertFalse(delivery["passed"])
        self.assertEqual(delivery["verification_status"], "NEEDS_HUMAN")

    # --- scenario 2: Nature absent, QIMEN still runs ------------------------
    def test_2_qimen_runs_without_nature_and_never_imports_it(self):
        before = set(sys.modules)
        registry = default_registry([])
        self.assertEqual(registry.availability(PROVIDER_ID).status, "UNAVAILABLE")
        self.assertIsNone(registry.resolve(PROVIDER_ID))
        self.assertEqual(registry.availability("qimen-fast-draft").status, "AVAILABLE")
        manifest = self.build_manifest()
        path = self.write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=[], registry=registry)
        self.assertFalse(result["passed"])
        self.assertTrue(any("PRODUCER_NOT_REGISTERED" in item for item in result["findings"]),
                        result["findings"])
        # the failure is still recorded, and no Nature module was ever imported
        self.assertEqual(len(list((self.folder / "verifications").glob("*.json"))), 1)
        self.assertEqual({name for name in set(sys.modules) - before
                          if name.split(".")[0].startswith("nature")}, set())

    # --- scenario 3: no evidence / conflicting evidence is refused ----------
    def test_3_content_without_valid_evidence_is_refused_for_delivery(self):
        provider_dir = self.project / "fake-nature-literature"
        fake_provider(provider_dir)
        registry = default_registry([provider_dir])

        no_evidence = self.build_manifest(claims=[
            {"claim_id": "L1", "statement": "looks convincing but cites nothing",
             "strength": "E", "evidence_ids": [], "artifact_ids": []}])
        empty = contract.build_handoff(
            producer=PROVIDER_ID, capability=CAPABILITY, task_id="nature-task",
            claims=no_evidence["claims"], evidence=[], artifacts=[],
            verification_status="VERIFIED", human_review_required=True, human_review={},
            producer_payload={}, generation_record=no_evidence["generation_record"],
            handoff_id="handoff-nature1")
        result = contract.verify_handoff(self.project, self.write(empty), purpose="delivery",
                                         actual_inputs=[], registry=registry)
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "NEEDS_HUMAN")

        conflict = self.build_manifest()
        conflict["evidence"][0]["sha256"] = "0" * 64          # tampered hash
        result = contract.verify_handoff(
            self.project, self.write(conflict, "handoff-manifest.json"), purpose="review",
            actual_inputs=[], registry=registry)
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "INVALID_EVIDENCE")
        self.assertTrue(any("EVIDENCE_HASH_MISMATCH" in item for item in result["findings"]))

        # a claim that binds an evidence id the handoff never declares is refused
        # by the generic contract itself, before any producer adapter runs
        unbound = self.build_manifest()
        unbound["claims"][0]["evidence_ids"] = ["ev-does-not-exist"]
        result = contract.verify_handoff(
            self.project, self.write(unbound, "handoff-manifest.json"), purpose="review",
            actual_inputs=[], registry=registry)
        self.assertFalse(result["passed"])
        self.assertTrue(
            any("HANDOFF_CLAIM_EVIDENCE_UNRESOLVED" in item for item in result["findings"]),
            result["findings"])

        # nothing that failed verification may be consumed as a delivery input
        self.assertFalse((self.project / "delivery" / "handoff-manifest.json").exists())
        self.assertEqual(len(list((self.folder / "verifications").glob("*.json"))), 3)

    def test_contract_files_used_by_this_test_exist(self):
        for name in ("handoff-manifest.schema.json",):
            self.assertTrue(bundle_resource("schemas", name).is_file())


if __name__ == "__main__":
    unittest.main()
