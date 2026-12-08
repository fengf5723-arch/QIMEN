"""Phase E — minimal integration tests against the real, installed Nature Skills.

Scope: capability discovery, handoff production, evidence provenance, and the
refusals that keep external output out of formal delivery.  The literature
records used here are clearly labelled synthetic fixtures: these tests check
QIMEN's machinery, not any statement about the world.

Nature is read-only.  No Nature module is imported; only its published
``manifest.yaml`` / ``SKILL.md`` metadata is read through QIMEN's discovery.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.contracts import handoff as contract
from cumcm_lab.contracts.capability import default_registry
from cumcm_lab.contracts.nature_provider import (
    CAPABILITY_SKILLS,
    CANDIDATE_ONLY_CAPABILITIES,
    PROVIDER_ID,
    nature_handoff,
    nature_provider,
    nature_registry,
    register_nature_producer,
)


def fixture_records(project: Path, *, with_citation: bool = True) -> list[dict]:
    """Two synthetic literature records written as normalized QIMEN records."""

    records = []
    for index, (record_id, doi) in enumerate(
        (("rec-1", "10.0000/synthetic.fixture-one"), ("rec-2", "10.0000/synthetic.fixture-two")),
        start=1,
    ):
        payload = {
            "record_id": record_id,
            "synthetic_fixture": True,
            "title": f"synthetic fixture record {index}",
            "citation_id": doi if with_citation else None,
            "source": "unit-test-fixture",
        }
        relative = f"references/nature/{record_id}.json"
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        records.append({
            "id": record_id,
            "path": relative,
            "citation_id": payload["citation_id"],
            "source": "unit-test-fixture",
            "confidence": "D",
        })
    return records


class NatureRealIntegrationTests(unittest.TestCase):
    """Test 1–4 from Phase E, run against whatever Nature is really installed."""

    @classmethod
    def setUpClass(cls):
        cls.provider = nature_provider()
        cls.nature_available = cls.provider.availability().usable

    def setUp(self):
        register_nature_producer()
        self._temporary = tempfile.TemporaryDirectory()
        self.project = Path(self._temporary.name)
        (self.project / "references").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self._temporary.cleanup()

    def build(self, capability: str, *, conflicts=None, with_citation: bool = True) -> dict:
        skill = self.provider.resolve_skill(capability)
        if skill is None:
            self.skipTest(f"NATURE_SKILL_FOR_CAPABILITY_MISSING: {capability}")
        raw = self.project / "references/nature/raw-output.md"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text("# raw Nature output (fixture)\n", encoding="utf-8")
        records = fixture_records(self.project, with_citation=with_citation)
        claims = [{
            "claim_id": "C1",
            "statement": "a literature record supports the modelling assumption",
            "strength": "C",
            "evidence_ids": [records[0]["id"]],
            "artifact_ids": [],
        }]
        return nature_handoff(
            self.project,
            capability=capability,
            skill=skill,
            raw_output=raw,
            records=records,
            claims=claims,
            uncertainties=["records are synthetic fixtures"],
            conflicts=conflicts,
            handoff_id="handoff-naturetest1",
        )

    def write(self, manifest: dict) -> str:
        folder = self.project / "nature-handoffs" / str(manifest["task_id"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "handoff-manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path.relative_to(self.project).as_posix()

    def test_0_versioned_plugin_copy_wins_over_a_stale_loose_copy(self):
        """A stale ``~/.codex/skills`` copy must never shadow the installed plugin."""

        roots = [Path(p) for p in self.provider.discovery.get("search_roots", [])]
        versioned = [r for r in roots if "plugins" in r.parts and "cache" in r.parts]
        if not versioned:
            self.skipTest("NO_VERSIONED_PLUGIN_INSTALL: nothing to compare")
        for name, skill in self.provider.skills.items():
            loose = [r / name for r in roots if r not in versioned and (r / name / "SKILL.md").is_file()]
            if not loose:
                continue
            self.assertIn("plugins", skill.location.parts,
                          f"{name} resolved to a loose copy: {skill.location}")

    # --- Test 1: Nature available, output flows into QIMEN ------------------
    def test_1_real_nature_capability_reaches_qimen_as_verifiable_evidence(self):
        if not self.nature_available:
            self.skipTest("NATURE_SKILLS_NOT_INSTALLED: real Nature discovery found no skill")
        self.assertEqual(self.provider.availability().status, "AVAILABLE")
        self.assertTrue(self.provider.skill_names())
        for capability in CAPABILITY_SKILLS:
            self.assertIsNotNone(self.provider.capability(capability))
        manifest = self.build("literature.search")
        self.assertEqual(manifest["producer"], PROVIDER_ID)
        self.assertEqual(manifest["verification_status"], "PARTIAL")
        self.assertEqual(manifest["producer_payload"]["candidate_only"], False)
        path = self.write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=nature_registry())
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual(result["verification_status"], "VERIFIED")
        # provenance is complete and the raw/normalized split is explicit
        payload = manifest["producer_payload"]
        self.assertTrue(payload["skill_location"])
        self.assertTrue(Path(payload["skill_location"], "SKILL.md").is_file())
        kinds = {row["kind"] for row in manifest["evidence"]}
        self.assertEqual(kinds, {"nature-raw", "literature-record"})
        record = next(row for row in manifest["evidence"] if row["kind"] == "literature-record")
        for key in ("id", "citation_id", "source", "retrieved_at", "sha256", "size_bytes"):
            self.assertIn(key, record)
        # external output still cannot reach delivery on its own
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=nature_registry())
        self.assertFalse(delivery["passed"])
        self.assertEqual(delivery["verification_status"], "NEEDS_HUMAN")

    # --- Test 2: Nature unavailable, QIMEN unaffected ----------------------
    def test_2_qimen_runs_without_nature_and_never_imports_it(self):
        before = set(sys.modules)
        empty = Path(self._temporary.name) / "no-nature-here"
        empty.mkdir()
        absent = nature_provider(roots=[empty])
        self.assertEqual(absent.availability().status, "UNAVAILABLE")
        self.assertEqual(absent.skill_names(), ())
        # disposable simulation of "Nature not installed": the provider family is
        # known, but nothing is installed, so QIMEN reports UNAVAILABLE.
        registry = default_registry([])
        registry.register(absent)
        self.assertEqual(registry.availability(PROVIDER_ID).status, "UNAVAILABLE")
        self.assertEqual(registry.availability("qimen-fast-draft").status, "AVAILABLE")
        manifest = self.build("literature.search")
        result = contract.verify_handoff(self.project, self.write(manifest), purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=registry)
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "UNAVAILABLE")
        self.assertTrue(any("PRODUCER_UNAVAILABLE" in item for item in result["findings"]),
                        result["findings"])
        self.assertEqual({name for name in set(sys.modules) - before
                          if name.split(".")[0].startswith("nature")}, set())

    # --- Test 3: text without valid evidence --------------------------------
    def test_3_text_without_citation_cannot_become_verified(self):
        if not self.nature_available:
            self.skipTest("NATURE_SKILLS_NOT_INSTALLED: real Nature discovery found no skill")
        with self.assertRaisesRegex(ValueError, "NATURE_RECORD_WITHOUT_CITATION"):
            self.build("literature.search", with_citation=False)
        manifest = self.build("literature.search")
        for row in manifest["evidence"]:
            if row["kind"] == "literature-record":
                row.pop("citation_id")
        result = contract.verify_handoff(self.project, self.write(manifest), purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "INVALID_EVIDENCE")
        # a candidate-only capability never authorises delivery either
        polish = self.build("writing.polish") if self.provider.resolve_skill("writing.polish") else None
        if polish is not None:
            self.assertTrue(polish["producer_payload"]["candidate_only"])
            self.assertIn("writing.polish", CANDIDATE_ONLY_CAPABILITIES)
        self.assertFalse((self.project / "delivery").exists())

    # --- Test 4: conflicting Nature evidence --------------------------------
    def test_4_conflicting_evidence_is_reported_and_blocked(self):
        if not self.nature_available:
            self.skipTest("NATURE_SKILLS_NOT_INSTALLED: real Nature discovery found no skill")
        manifest = self.build("literature.search",
                              conflicts=["rec-1 contradicts rec-2 on the same assumption"])
        path = self.write(manifest)
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "CONFLICT")
        self.assertTrue(any("EVIDENCE_CONFLICT" in item for item in result["findings"]),
                        result["findings"])
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=nature_registry())
        self.assertFalse(delivery["passed"])
        self.assertFalse((self.project / "delivery" / "handoff-manifest.json").exists())
        # the refusal is recorded rather than silently dropped
        records = list((self.project / "nature-handoffs/handoff-naturetest1/verifications").glob("*.json"))
        self.assertEqual(len(records), 2)


if __name__ == "__main__":
    unittest.main()
