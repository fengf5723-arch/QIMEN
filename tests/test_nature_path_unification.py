"""Phase 2 — the two Nature paths share one authority and one verifier.

Old path (compatibility layer): `paper nature-handoff` locks facts/claims/numbers
into an outbound package under `nature-handoffs/<HANDOFF-…>/`, a returned revision
is audited, and `paper import-nature-result` records the outcome.

New path (contract): capability request → provider → inbound handoff →
`verify_handoff`.

These tests pin the unification: one discovery authority for both directions, and
an audited revision that can be judged by the *same* verification entry point.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.contracts import handoff as contract
from cumcm_lab.contracts.nature_provider import (
    ALL_NATURE_SKILLS,
    PROVIDER_ID,
    inbound_handoff_from_revision,
    nature_handoff_location,
    nature_provider,
    nature_registry,
    register_nature_producer,
)
from cumcm_lab.paper_strategy import nature_adapter
from cumcm_lab.paper_strategy.nature_adapter import _provider_availability, create_handoff


def make_project(root: Path) -> tuple[Path, Path]:
    (root / "analysis").mkdir(parents=True, exist_ok=True)
    author = root / "author.md"
    author.write_text("author draft\n", encoding="utf-8")
    return root, author


class SharedAuthorityTests(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.project, self.author = make_project(Path(self._temporary.name))
        self.provider = nature_provider()

    def tearDown(self):
        self._temporary.cleanup()

    def test_legacy_skill_list_is_covered_by_the_single_discovery_authority(self):
        missing = sorted(set(nature_adapter.NATURE_SKILLS) - set(ALL_NATURE_SKILLS))
        self.assertEqual(missing, [], f"provider discovery does not cover {missing}")

    def test_both_paths_report_the_same_availability_for_every_legacy_skill(self):
        for name in nature_adapter.NATURE_SKILLS:
            resolved = _provider_availability(name)
            self.assertEqual(
                resolved["skill_available"],
                self.provider.skill(name) is not None,
                name,
            )

    def test_outbound_request_carries_the_versioned_install_not_a_stale_copy(self):
        roots = [Path(p) for p in self.provider.discovery.get("search_roots", [])]
        versioned = [r for r in roots if "plugins" in r.parts and "cache" in r.parts]
        if not versioned:
            self.skipTest("NO_VERSIONED_PLUGIN_INSTALL: nothing to compare")
        _, directory, request = create_handoff(
            project=self.project, question_id="Q1", skill_name="nature-polishing",
            author_draft=self.author, ledger={"claims": []}, human_entries=[],
            figure_contracts=[])
        self.assertEqual(request["direction"], "outbound")
        self.assertEqual(request["provider_id"], PROVIDER_ID)
        if request["skill_available"]:
            location = str(request["resolved_location"])
            self.assertIn("plugins", Path(location).parts, location)
            self.assertEqual(request["resolved_skill"], "nature-polishing")
            self.assertNotEqual(request["resolved_version"], "unreported")

    def test_unavailable_nature_falls_back_without_crashing_or_faking(self):
        from unittest.mock import patch

        from cumcm_lab.contracts.nature_provider import NatureSkillsProvider

        empty = NatureSkillsProvider({"skills": [], "search_roots": []})
        with patch("cumcm_lab.contracts.nature_provider.nature_provider", return_value=empty):
            _, directory, request = create_handoff(
                project=self.project, question_id="Q1", skill_name="nature-writing",
                author_draft=self.author, ledger={"claims": []}, human_entries=[],
                figure_contracts=[])
            self.assertFalse(request["skill_available"])
            self.assertEqual(request["warning"], "NATURE_SKILL_UNAVAILABLE")
            self.assertIn(request["provider_status"], {"UNAVAILABLE", "PARTIAL"})
            # the locked package is still produced; nothing is invented
            self.assertTrue((directory / "instructions.md").is_file())
            status = json.loads(
                (self.project / "analysis" / "Q1-nature-status.json").read_text(encoding="utf-8"))
            self.assertEqual(status["status"], "NATURE_SKILL_UNAVAILABLE")


class InboundCompositionTests(unittest.TestCase):
    """The old path's audited return becomes a handoff the new path verifies."""

    def setUp(self):
        register_nature_producer()
        self._temporary = tempfile.TemporaryDirectory()
        self.project = Path(self._temporary.name)
        (self.project / "paper").mkdir(parents=True, exist_ok=True)
        self.revision = self.project / "paper" / "returned-revision.md"
        self.revision.write_text("revised prose\n", encoding="utf-8")
        self.locked = self.project / "paper" / "locked-facts.md"
        self.locked.write_text("- [C1] locked fact\n", encoding="utf-8")

    def tearDown(self):
        self._temporary.cleanup()

    def build(self, *, accepted: bool, tamper: bool = False) -> tuple[dict, str]:
        manifest = inbound_handoff_from_revision(
            self.project,
            origin_handoff_id="HANDOFF-Q1-nature-polishing",
            skill_name="nature-polishing",
            capability="writing.polish",
            revision_path=self.revision,
            locked_paths=[self.locked],
            accepted=accepted,
            safe_change_count=4 if accepted else 1,
            rejected_change_count=0 if accepted else 3,
            findings=[] if accepted else ["NUMBER_CHANGED", "LIMITATION_DELETED"],
        )
        path = nature_handoff_location(self.project, manifest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if tamper:
            self.revision.write_text("revised prose, edited after publication\n", encoding="utf-8")
        return manifest, path.relative_to(self.project).as_posix()

    def test_accepted_revision_is_verified_as_external_evidence(self):
        manifest, relative = self.build(accepted=True)
        result = contract.verify_handoff(self.project, relative, purpose="review",
                                         actual_inputs=manifest["artifacts"],
                                         registry=nature_registry())
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual(result["verification_status"], "VERIFIED")
        self.assertEqual(manifest["producer_payload"]["direction"], "inbound-from-revision")
        self.assertEqual(manifest["producer_payload"]["origin_handoff_id"],
                         "HANDOFF-Q1-nature-polishing")
        self.assertFalse(manifest["human_review"])

    def test_tampered_revision_is_refused(self):
        manifest, relative = self.build(accepted=True, tamper=True)
        result = contract.verify_handoff(self.project, relative, purpose="review",
                                         actual_inputs=[], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "INVALID_EVIDENCE")
        self.assertTrue(any("REFERENCE_HASH_MISMATCH" in item for item in result["findings"]),
                        result["findings"])

    def test_rejected_revision_becomes_a_conflict_and_cannot_be_delivered(self):
        manifest, relative = self.build(accepted=False)
        result = contract.verify_handoff(self.project, relative, purpose="review",
                                         actual_inputs=[], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "CONFLICT")
        joined = " ".join(result["findings"])
        self.assertIn("NUMBER_CHANGED", joined)
        self.assertIn("LIMITATION_DELETED", joined)
        delivery = contract.verify_handoff(self.project, relative, purpose="delivery",
                                           actual_inputs=[], registry=nature_registry())
        self.assertFalse(delivery["passed"])
        self.assertFalse((self.project / "delivery").exists())

    def test_capability_mismatch_cannot_dodge_the_evidence_rule(self):
        manifest, relative = self.build(accepted=True)
        manifest["capability"] = "literature.search"       # top level claims literature
        path = self.project / relative                      # payload still says writing.polish
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = contract.verify_handoff(self.project, relative, purpose="review",
                                         actual_inputs=[], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertTrue(any("CAPABILITY_MISMATCH" in item for item in result["findings"]),
                        result["findings"])

    def test_literature_capabilities_still_require_a_citable_record(self):
        manifest, relative = self.build(accepted=True)
        manifest["capability"] = "literature.search"
        manifest["producer_payload"]["capability"] = "literature.search"
        path = self.project / relative
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = contract.verify_handoff(self.project, relative, purpose="review",
                                         actual_inputs=[], registry=nature_registry())
        self.assertFalse(result["passed"])
        self.assertTrue(any("INVALID_EVIDENCE" in item for item in result["findings"]),
                        result["findings"])


if __name__ == "__main__":
    unittest.main()
