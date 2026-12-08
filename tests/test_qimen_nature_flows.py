"""Phase F — three end-to-end QIMEN × Nature flows at the integration boundary.

Scope is honest: these flows exercise QIMEN's real gates and the real Nature
capability adapter, but they stop at the delivery *candidate* boundary — no
paper is generated.  Nature records are labelled synthetic fixtures: the flows
test the machinery, not any statement about the world.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.contracts import handoff as contract
from cumcm_lab.contracts.nature_provider import (
    nature_handoff,
    nature_handoff_location,
    nature_provider,
    nature_registry,
    register_nature_producer,
)


def write_json(path: Path, payload) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(data, encoding="utf-8", newline="\n")
    return path


class QimenNatureFlowTests(unittest.TestCase):
    def setUp(self):
        register_nature_producer()
        self._temporary = tempfile.TemporaryDirectory()
        self.project = Path(self._temporary.name)
        self.provider = nature_provider()
        if not self.provider.availability().usable:
            self.skipTest("NATURE_SKILLS_NOT_INSTALLED: flows need the real Nature adapter")
        self.registry = nature_registry()

    def tearDown(self):
        self._temporary.cleanup()

    def nature_handoff(self, capability: str, *, records=2, conflicts=None, task="flow"):
        skill = self.provider.resolve_skill(capability)
        self.assertIsNotNone(skill, capability)
        raw = write_json(self.project / f"references/nature/{task}-raw.md", "# raw Nature output (fixture)\n")
        entries = []
        claims = []
        for index in range(1, records + 1):
            record_id = f"rec-{index}"
            payload = {"record_id": record_id, "synthetic_fixture": True,
                       "title": f"fixture record {index}",
                       "citation_id": f"10.0000/synthetic.{task}-{index}"}
            relative = f"references/nature/{task}-{record_id}.json"
            write_json(self.project / relative, payload)
            entries.append({"id": record_id, "path": relative,
                            "citation_id": payload["citation_id"], "source": "fixture",
                            "confidence": "D"})
        claims.append({"claim_id": "C1", "statement": "literature supports the assumption",
                       "strength": "C",
                       "evidence_ids": [entry["id"] for entry in entries], "artifact_ids": []})
        manifest = nature_handoff(
            self.project, capability=capability, skill=skill, raw_output=raw,
            records=entries, claims=claims, conflicts=conflicts,
            uncertainties=["synthetic fixture records"], handoff_id=f"handoff-{task}")
        # write it exactly where the producer declares it must live
        path = nature_handoff_location(self.project, manifest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return manifest, path.relative_to(self.project).as_posix()

    # --- Flow 1: literature-enhanced modelling ------------------------------
    def test_flow_1_literature_evidence_is_consumed_by_the_modelling_side(self):
        # QIMEN-side problem abstraction exists first (a real project artefact)
        write_json(self.project / "problem/abstraction.json",
                   {"question_id": "Q1", "objective": "maximise fulfilment",
                    "assumption": "station demand is stationary within a day"})
        manifest, path = self.nature_handoff("literature.search", task="flow1")
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=self.registry)
        self.assertTrue(result["passed"], result["findings"])
        # the literature actually reaches the modelling side as *evidence*, not as prose
        record = next(row for row in manifest["evidence"] if row["kind"] == "literature-record")
        stored = json.loads((self.project / record["path"]).read_text(encoding="utf-8"))
        self.assertEqual(stored["citation_id"], record["citation_id"])
        self.assertTrue(record["citation_id"].startswith("10.0000/"))
        abstraction = json.loads((self.project / "problem/abstraction.json").read_text(encoding="utf-8"))
        self.assertNotIn("citation_id", abstraction)      # no citation pasted into the abstraction
        self.assertEqual(manifest["claims"][0]["evidence_ids"], ["rec-1", "rec-2"])
        # it enhanced nothing automatically: delivery is still refused
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=self.registry)
        self.assertFalse(delivery["passed"])
        self.assertEqual(delivery["verification_status"], "NEEDS_HUMAN")

    # --- Flow 2: Fast Draft + Nature ---------------------------------------
    def test_flow_2_nature_cannot_upgrade_or_approve_a_fast_draft(self):
        manifest, path = self.nature_handoff("writing.polish", task="flow2")
        self.assertTrue(manifest["producer_payload"]["candidate_only"])
        self.assertEqual(manifest["verification_status"], "PARTIAL")   # never self-declared verified
        # a Nature manifest that *claims* verified is still re-verified
        tampered = dict(manifest)
        tampered["verification_status"] = "VERIFIED"
        tampered = json.loads(json.dumps(tampered))
        tampered["evidence"][0]["sha256"] = "0" * 64
        path_tampered = self.project / "nature-handoffs" / "flow2b" / "handoff-manifest.json"
        path_tampered.parent.mkdir(parents=True, exist_ok=True)
        path_tampered.write_text(json.dumps(tampered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = contract.verify_handoff(self.project, path_tampered.relative_to(self.project).as_posix(),
                                         purpose="review", actual_inputs=[], registry=self.registry)
        self.assertFalse(result["passed"])
        self.assertNotEqual(result["verification_status"], "VERIFIED")
        # Nature cannot approve delivery for a candidate-only capability
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=self.registry)
        self.assertFalse(delivery["passed"])
        # and a Nature handoff alone does not satisfy Fast Draft's formal gate:
        # the gate must refuse (raise) or report not-ready, never "ready".
        from cumcm_lab.paper_strategy import fast_draft as fd
        try:
            ready = fd.check_formal_handoff(self.project, "paper", 1, {})
        except (ValueError, FileNotFoundError) as exc:
            self.assertIn(type(exc).__name__, {"ValueError", "FileNotFoundError"})
        else:
            self.assertFalse(ready["ready_for_formal_handoff"], ready)

    # --- Flow 3: conflicting evidence --------------------------------------
    def test_flow_3_conflicting_evidence_is_preserved_and_blocks_delivery(self):
        manifest, path = self.nature_handoff(
            "literature.search", task="flow3",
            conflicts=["rec-1 reports a positive effect, rec-2 reports none"])
        result = contract.verify_handoff(self.project, path, purpose="review",
                                         actual_inputs=manifest["artifacts"], registry=self.registry)
        self.assertFalse(result["passed"])
        self.assertEqual(result["verification_status"], "CONFLICT")
        # the conflict source is explicit and both sides are preserved (no silent pick)
        self.assertEqual(len(manifest["producer_payload"]["conflicts"]), 1)
        records = [row for row in manifest["evidence"] if row["kind"] == "literature-record"]
        self.assertEqual(len(records), 2)
        self.assertEqual(len({row["citation_id"] for row in records}), 2)
        for row in records:
            self.assertTrue((self.project / row["path"]).is_file())
        raw = next(row for row in manifest["evidence"] if row["kind"] == "nature-raw")
        self.assertTrue((self.project / raw["path"]).is_file())
        delivery = contract.verify_handoff(self.project, path, purpose="delivery",
                                           actual_inputs=manifest["artifacts"], registry=self.registry)
        self.assertFalse(delivery["passed"])
        self.assertFalse((self.project / "delivery").exists())


if __name__ == "__main__":
    unittest.main()
