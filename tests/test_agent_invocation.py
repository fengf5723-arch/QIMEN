"""Phase 3 — provider invocation layer.

What these tests prove, and what they refuse to fake:

* the layer makes a resolution decision and *reports* it instead of raising;
* a preferred provider that cannot serve falls back in a deterministic order;
* an adapter that raises is reported with its own exception type and message;
* a status the Phase-3 vocabulary does not define is refused (fail closed), and
  evidence or artifacts without the reference shape become ``INVALID_EVIDENCE``;
* an ``InvocationResult`` always names a provider, because cost accounting
  refuses an empty one;
* ``nature-skills`` is really invoked: the handoff is built, written at its
  canonical location and re-verified by the QIMEN gate, so a tampered handoff is
  caught, a delivery purpose without human approval is ``NEEDS_HUMAN``, and the
  producer's own ``verification_status`` never decides the outcome.

The Nature tests run against whatever Nature is really installed.  When the real
discovery finds no skill they are skipped with ``NATURE_SKILLS_NOT_INSTALLED``
in the message; a skip is not a pass.  The literature records they use are
clearly labelled synthetic fixtures: they exercise QIMEN's machinery, not any
statement about the world.  Nature itself is never imported.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from cumcm_lab.agent.invocation import (
    NO_PROVIDER_DECLARES_CAPABILITY,
    PROVIDER_ADAPTER_MISSING,
    UNRESOLVED_PROVIDER,
    CapabilityRequest,
    InternalCapabilityInvoker,
    NatureHandoffInvoker,
    ProviderInvocationLayer,
    ProviderResolver,
    digest_of,
    nature_invocation_layer,
)
from cumcm_lab.agent.types import INVOCATION_STATUSES, InvocationResult
from cumcm_lab.contracts.capability import default_registry
from cumcm_lab.contracts.nature_provider import nature_provider, nature_registry

FIXTURE_CAPABILITY = "experiment.evidence"
FIXTURE_PROVIDER = "qimen-experiment"
NATURE_CAPABILITY = "literature.search"


def write_json(project: Path, relative: str, payload: object) -> Path:
    path = Path(project) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def stamp(project: Path, relative: str, *, identifier: str, kind: str = "unit-test-evidence"):
    """A real reference dictionary: the digest is of the real bytes on disk."""

    data = (Path(project) / relative).read_bytes()
    return {
        "id": identifier,
        "kind": kind,
        "path": Path(relative).as_posix(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }


def descriptor(directory: Path, provider_id: str, capabilities, **extra) -> Path:
    """A real ``qimen-provider.json``, i.e. a real external-provider declaration."""

    directory.mkdir(parents=True, exist_ok=True)
    (directory / "qimen-provider.json").write_text(
        json.dumps(
            {
                "provider_id": provider_id,
                "kind": "external",
                "capabilities": list(capabilities),
                "version": "1",
                **extra,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return directory


class FixtureCase(unittest.TestCase):
    """A throwaway project with real files, so references can be verified."""

    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.project = Path(self._temporary.name)
        (self.project / "references").mkdir(parents=True, exist_ok=True)

    def reference(self, relative: str, *, identifier: str = "ev-1", payload: object = None):
        write_json(
            self.project,
            relative,
            {"record": identifier} if payload is None else payload,
        )
        return stamp(self.project, relative, identifier=identifier)


# --- resolution and fallback ------------------------------------------------

class ResolutionTests(FixtureCase):
    """Two real descriptor providers plus a really-absent Nature provider."""

    def setUp(self):
        super().setUp()
        self.absent_nature = nature_provider(roots=[self.project / "no-nature-here"])
        self.registry = default_registry(
            [
                descriptor(self.project / "providers" / "aa", "aa-external", [NATURE_CAPABILITY]),
                descriptor(self.project / "providers" / "bb", "bb-external", [NATURE_CAPABILITY]),
            ]
        )
        self.registry.register(self.absent_nature)
        self.resolver = ProviderResolver(self.registry)

    def test_candidates_are_sorted_and_deterministic(self):
        self.assertEqual(
            self.resolver.candidates(NATURE_CAPABILITY),
            ("aa-external", "bb-external", "nature-skills"),
        )

    def test_usable_preference_wins_over_sorted_order(self):
        resolution = self.resolver.resolve(NATURE_CAPABILITY, "bb-external")
        self.assertTrue(resolution.usable)
        self.assertEqual(resolution.provider_id, "bb-external")
        self.assertFalse(resolution.fallback)

    def test_unavailable_preference_falls_back_to_the_first_usable_provider(self):
        resolution = self.resolver.resolve(NATURE_CAPABILITY, "nature-skills")
        self.assertTrue(resolution.usable)
        self.assertEqual(resolution.provider_id, "aa-external")
        self.assertTrue(resolution.fallback)
        tried = [item["provider_id"] for item in resolution.attempts]
        self.assertEqual(tried, ["nature-skills", "aa-external"])
        self.assertEqual(resolution.attempts[0]["status"], "UNAVAILABLE")
        self.assertEqual(resolution.attempts[0]["reason"], "NATURE_SKILLS_NOT_INSTALLED")

    def test_preference_that_does_not_declare_the_capability_falls_back(self):
        resolution = self.resolver.resolve(NATURE_CAPABILITY, FIXTURE_PROVIDER)
        self.assertEqual(resolution.provider_id, "aa-external")
        self.assertIn(
            "PREFERRED_PROVIDER_DOES_NOT_DECLARE_CAPABILITY:qimen-experiment",
            resolution.reason,
        )

    def test_unregistered_preference_falls_back(self):
        resolution = self.resolver.resolve(NATURE_CAPABILITY, "not-installed-provider")
        self.assertEqual(resolution.provider_id, "aa-external")
        self.assertIn(
            "PREFERRED_PROVIDER_NOT_REGISTERED:not-installed-provider", resolution.reason
        )

    def test_only_candidate_unavailable_names_the_attempted_provider(self):
        registry = default_registry([])
        registry.register(self.absent_nature)
        resolution = ProviderResolver(registry).resolve(NATURE_CAPABILITY)
        self.assertFalse(resolution.usable)
        self.assertEqual(resolution.status, "UNAVAILABLE")
        self.assertEqual(resolution.reported_provider, "nature-skills")
        self.assertIn("NO_USABLE_PROVIDER", resolution.reason)
        self.assertIn("NATURE_SKILLS_NOT_INSTALLED", resolution.reason)

    def test_capability_nobody_declares_is_unavailable_and_still_names_a_provider(self):
        capability = "nobody.serves.this"
        resolution = self.resolver.resolve(capability)
        self.assertFalse(resolution.usable)
        self.assertEqual(resolution.status, "UNAVAILABLE")
        self.assertEqual(resolution.refusal_status, "UNAVAILABLE")
        self.assertIn(f"{NO_PROVIDER_DECLARES_CAPABILITY}:{capability}", resolution.reason)
        self.assertEqual(resolution.reported_provider, UNRESOLVED_PROVIDER)

        # Regression: cost accounting refuses an InvocationResult without a
        # provider, so even "nobody can serve this" must name a provider.
        layer = ProviderInvocationLayer(self.registry)
        result = layer.invoke(CapabilityRequest(capability, "s1"))
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertTrue(result.provider)
        self.assertEqual(result.provider, UNRESOLVED_PROVIDER)
        self.assertIn(NO_PROVIDER_DECLARES_CAPABILITY, result.error)
        self.assertEqual(result.started_at, result.provenance["started_at"])

    def test_a_broken_descriptor_is_not_invoked(self):
        registry = default_registry(
            [
                descriptor(
                    self.project / "providers" / "escape",
                    "escape-external",
                    ["escape.capability"],
                    entrypoint="../outside.py",
                )
            ]
        )
        result = ProviderInvocationLayer(registry).invoke(
            CapabilityRequest("escape.capability", "s1")
        )
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertEqual(result.provider, "escape-external")
        self.assertIn("NO_USABLE_PROVIDER", result.error)
        self.assertIn("PROVIDER_ENTRYPOINT_OUTSIDE_DIRECTORY", result.error)


# --- layer behaviour with QIMEN-internal callables --------------------------

class LayerTests(FixtureCase):
    def setUp(self):
        super().setUp()
        self.layer = ProviderInvocationLayer(default_registry([]))
        self.invoker = InternalCapabilityInvoker(FIXTURE_PROVIDER)
        self.layer.register_invoker(self.invoker)
        self.calls = []

    def handler(self, fn):
        def wrapped(request):
            self.calls.append(request)
            return fn(request)

        return wrapped

    def register(self, fn) -> None:
        self.invoker.register(FIXTURE_CAPABILITY, self.handler(fn))

    def invoke(self, **kwargs) -> InvocationResult:
        return self.layer.invoke(CapabilityRequest(FIXTURE_CAPABILITY, "s1", {}, **kwargs))

    # --- the success path --------------------------------------------------
    def test_success_path_normalizes_references_and_records_provenance(self):
        reference = self.reference("references/experiment/result-manifest.json")
        self.register(
            lambda request: {
                "status": "SUCCESS",
                "outputs": ["result-manifest"],
                "evidence": [reference],
                "artifacts": ["references/experiment/result-manifest.json"],
                "tool_calls": 2,
                "provenance": {"runner": "unit"},
            }
        )
        result = self.layer.invoke(
            CapabilityRequest(FIXTURE_CAPABILITY, "s1", {"command": "run"})
        )
        self.assertIn(result.status, INVOCATION_STATUSES)
        self.assertEqual(result.status, "SUCCESS")
        self.assertIsNone(result.error)
        self.assertEqual(result.provider, FIXTURE_PROVIDER)
        self.assertEqual(result.capability, FIXTURE_CAPABILITY)
        self.assertEqual(result.evidence, (reference,))
        self.assertEqual(result.artifacts, ("references/experiment/result-manifest.json",))
        self.assertEqual(result.tool_calls, 2)
        self.assertTrue(result.invocation_id)
        self.assertTrue(result.started_at)
        self.assertTrue(result.finished_at)
        self.assertGreater(result.wall_seconds, 0.0)
        # provenance: provider, capability, id, both timestamps, inputs summary,
        # status, error, tool_calls, wall_seconds
        record = result.provenance
        self.assertEqual(record["provider"], FIXTURE_PROVIDER)
        self.assertEqual(record["capability"], FIXTURE_CAPABILITY)
        self.assertEqual(record["invocation_id"], result.invocation_id)
        self.assertEqual(record["step_id"], "s1")
        self.assertEqual(record["status"], "SUCCESS")
        self.assertIsNone(record["error"])
        self.assertEqual(record["tool_calls"], 2)
        self.assertEqual(record["wall_seconds"], round(result.wall_seconds, 6))
        self.assertEqual(record["inputs_digest"], digest_of({"command": "run"}))
        self.assertEqual(record["input_keys"], ["command"])
        self.assertEqual(record["resolution"]["provider_id"], FIXTURE_PROVIDER)
        self.assertEqual(record["adapter"], "InternalCapabilityInvoker")
        self.assertEqual(record["runner"], "unit")  # adapter provenance is kept
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.layer.provenance()), 1)

    def test_artifact_reference_dictionary_keeps_its_digest(self):
        reference = self.reference("references/experiment/figure.svg", identifier="artifact-1")
        self.register(lambda request: {"status": "SUCCESS", "artifacts": [reference]})
        result = self.invoke()
        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.artifacts, ("references/experiment/figure.svg",))
        self.assertEqual(result.evidence, (reference,))

    def test_layer_owns_identity_timestamps_and_wall_time(self):
        self.register(
            lambda request: InvocationResult(
                invocation_id="adapter-says-1",
                provider=FIXTURE_PROVIDER,
                capability=FIXTURE_CAPABILITY,
                status="SUCCESS",
                wall_seconds=999.0,
                started_at="1999-01-01T00:00:00+00:00",
                finished_at="1999-01-01T00:00:00+00:00",
            )
        )
        result = self.invoke()
        self.assertEqual(result.status, "SUCCESS")
        self.assertTrue(result.invocation_id.startswith("invocation-"))
        self.assertLess(result.wall_seconds, 5.0)
        self.assertNotEqual(result.started_at, "1999-01-01T00:00:00+00:00")
        self.assertEqual(result.provenance["adapter_invocation_id"], "adapter-says-1")

    def test_result_invocation_id_equals_the_recorded_provenance_id(self):
        self.register(lambda request: {"status": "SUCCESS"})
        result = self.invoke()
        self.assertEqual(result.provenance["invocation_id"], result.invocation_id)
        self.assertEqual(self.layer.provenance()[0]["invocation_id"], result.invocation_id)

    # --- refusals ----------------------------------------------------------
    def test_capability_nobody_declares_is_unavailable_without_crashing(self):
        result = self.layer.invoke(CapabilityRequest("unknown.capability", "s1"))
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertTrue(result.provider)
        self.assertIn(NO_PROVIDER_DECLARES_CAPABILITY, result.error)
        self.assertEqual(self.calls, [])

    def test_missing_adapter_is_unavailable(self):
        layer = ProviderInvocationLayer(default_registry([]))
        result = layer.invoke(CapabilityRequest(FIXTURE_CAPABILITY, "s1"))
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertEqual(result.provider, FIXTURE_PROVIDER)
        self.assertEqual(result.error, f"{PROVIDER_ADAPTER_MISSING}:{FIXTURE_PROVIDER}")
        self.assertEqual(result.provenance["adapter"], None)

    def test_adapter_that_declines_the_capability_is_unavailable(self):
        self.layer.register_invoker(InternalCapabilityInvoker(FIXTURE_PROVIDER))
        result = self.invoke()
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertIn(
            f"PROVIDER_ADAPTER_UNSUPPORTED_CAPABILITY:{FIXTURE_PROVIDER}", result.error
        )

    def test_timeout_error_becomes_timeout(self):
        def boom(request):
            raise TimeoutError("deadline exceeded after 30s")

        self.register(boom)
        result = self.invoke()
        self.assertEqual(result.status, "TIMEOUT")
        self.assertIn("deadline exceeded after 30s", result.error)
        self.assertEqual(result.provider, FIXTURE_PROVIDER)

    def test_other_exception_becomes_error_and_keeps_type_and_message(self):
        def boom(request):
            raise ValueError("solver diverged at iteration 7")

        self.register(boom)
        result = self.invoke()
        self.assertEqual(result.status, "ERROR")
        self.assertIn("ValueError", result.error)
        self.assertIn("solver diverged at iteration 7", result.error)
        self.assertEqual(result.provenance["status"], "ERROR")

    def test_a_call_that_blew_its_budget_is_not_reported_as_success(self):
        reference = self.reference("references/experiment/slow.json")

        def slow(request):
            time.sleep(0.02)
            return {"status": "SUCCESS", "evidence": [reference]}

        self.register(slow)
        result = self.invoke(timeout_seconds=0.001)
        self.assertEqual(result.status, "TIMEOUT")
        self.assertIn("TIMEOUT_EXCEEDED", result.error)

    def test_status_outside_the_vocabulary_is_refused(self):
        forged = InvocationResult(
            invocation_id="forged",
            provider=FIXTURE_PROVIDER,
            capability=FIXTURE_CAPABILITY,
            status="SUCCESS",
        )
        object.__setattr__(forged, "status", "TOTALLY_FINE")  # bypass the constructor
        self.register(lambda request: forged)
        result = self.invoke()
        self.assertEqual(result.status, "ERROR")
        self.assertIn("UNKNOWN_INVOCATION_STATUS:TOTALLY_FINE", result.error)

    def test_an_adapter_cannot_even_construct_an_illegal_status(self):
        def forged(request):
            return InvocationResult(
                invocation_id="forged",
                provider=FIXTURE_PROVIDER,
                capability=FIXTURE_CAPABILITY,
                status="TOTALLY_FINE",
            )

        self.register(forged)
        result = self.invoke()
        self.assertEqual(result.status, "ERROR")
        self.assertIn("UNKNOWN_INVOCATION_STATUS:TOTALLY_FINE", result.error)

    def test_a_non_result_return_value_is_refused(self):
        self.register(lambda request: "SUCCESS")
        result = self.invoke()
        self.assertEqual(result.status, "ERROR")
        self.assertIn("INVOCATION_RESULT_TYPE_UNSUPPORTED:str", result.error)

    def test_adapter_may_not_answer_under_another_identity(self):
        self.register(
            lambda request: InvocationResult(
                invocation_id="i", provider="someone-else",
                capability=FIXTURE_CAPABILITY, status="SUCCESS",
            )
        )
        result = self.invoke()
        self.assertEqual(result.status, "ERROR")
        self.assertIn("RESULT_PROVIDER_MISMATCH:qimen-experiment:someone-else", result.error)

    def test_a_request_without_a_capability_is_refused_not_raised(self):
        result = self.layer.invoke(CapabilityRequest("", "s1"))
        self.assertEqual(result.status, "ERROR")
        self.assertIn("CAPABILITY_REQUIRED", result.error)
        self.assertTrue(result.provider)

    def test_an_unhandled_exception_is_never_swallowed(self):
        def boom(request):
            raise RuntimeError("provider adapter exploded")

        self.register(boom)
        result = self.invoke()
        self.assertNotEqual(result.status, "SUCCESS")
        self.assertIn("provider adapter exploded", result.error)
        self.assertIn("RuntimeError", result.error)

    # --- evidence shape ----------------------------------------------------
    def test_evidence_without_a_reference_shape_is_invalid_evidence(self):
        self.register(
            lambda request: {
                "status": "SUCCESS",
                "evidence": [{"path": "references/experiment/x.json"}],
            }
        )
        result = self.invoke()
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertIn("REFERENCE_INCOMPLETE", result.error)
        # the adapter's own claim is recorded, but it did not decide the outcome
        self.assertEqual(result.provenance["reported_status"], "SUCCESS")

    def test_evidence_as_a_bare_name_is_invalid_evidence(self):
        self.register(
            lambda request: {
                "status": "SUCCESS",
                "evidence": ["references/experiment/x.json"],
            }
        )
        result = self.invoke()
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertIn("REFERENCE_NOT_OBJECT:evidence[0]", result.error)

    def test_id_and_path_reference_is_accepted_but_a_missing_path_is_not(self):
        self.register(
            lambda request: {
                "status": "SUCCESS",
                "evidence": [{"id": "rec-1", "path": "references/experiment/x.json"}],
            }
        )
        self.assertEqual(self.invoke().status, "SUCCESS")
        self.register(
            lambda request: {"status": "SUCCESS", "evidence": [{"id": "rec-1"}]}
        )
        result = self.invoke()
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertIn("REFERENCE_PATH_REQUIRED", result.error)

    def test_unsafe_artifact_paths_are_refused(self):
        for bad in ("/etc/passwd", "../../outside.json", "C:\\Windows\\system32", ""):
            with self.subTest(path=bad):
                self.register(
                    lambda request, bad=bad: {"status": "SUCCESS", "artifacts": [bad]}
                )
                result = self.invoke()
                self.assertEqual(result.status, "INVALID_EVIDENCE")
                self.assertIn("ARTIFACT_PATH_", result.error)

    def test_reference_with_a_broken_digest_shape_is_invalid_evidence(self):
        self.register(
            lambda request: {
                "status": "SUCCESS",
                "evidence": [
                    {
                        "id": "ev-1",
                        "path": "references/experiment/x.json",
                        "sha256": "not-a-digest",
                        "size_bytes": 3,
                    }
                ],
            }
        )
        result = self.invoke()
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertIn("HANDOFF_REFERENCE_SHA256", result.error)

    def test_a_partial_digest_declaration_is_refused_not_downgraded(self):
        # A declared hash must come with the whole shape: otherwise a wrong
        # digest could be dropped by falling back to the id+path shape.
        for reference in (
            {"id": "ev-1", "path": "references/experiment/x.json", "sha256": "0" * 64},
            {"id": "ev-1", "path": "references/experiment/x.json", "size_bytes": 3},
        ):
            with self.subTest(reference=sorted(reference)):
                self.register(
                    lambda request, reference=reference: {
                        "status": "SUCCESS",
                        "evidence": [reference],
                    }
                )
                result = self.invoke()
                self.assertEqual(result.status, "INVALID_EVIDENCE")
                self.assertIn("REFERENCE_INCOMPLETE", result.error)


# --- request -----------------------------------------------------------------

class RequestTests(unittest.TestCase):
    def test_request_is_json_serializable_and_round_trips(self):
        request = CapabilityRequest(
            capability=FIXTURE_CAPABILITY,
            step_id="s1",
            inputs={"script": Path("E:/project/scripts/run.py"), "count": 3},
            provider_preference=FIXTURE_PROVIDER,
            timeout_seconds=30.0,
        )
        payload = json.loads(json.dumps(request.to_dict()))
        self.assertEqual(payload["inputs"]["script"], "E:/project/scripts/run.py")
        restored = CapabilityRequest.from_dict(payload)
        self.assertEqual(restored.to_dict(), request.to_dict())

    def test_a_mapping_request_is_accepted_by_the_layer(self):
        layer = ProviderInvocationLayer(default_registry([]))
        result = layer.invoke(
            {"capability": FIXTURE_CAPABILITY, "step_id": "s2", "provider_preference": "x"}
        )
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertEqual(result.provider, FIXTURE_PROVIDER)


# --- Nature Skills: the real execution path ---------------------------------

class NatureInvocationTests(FixtureCase):
    """Run against whatever Nature is really installed; never a fake verdict."""

    @classmethod
    def setUpClass(cls):
        cls.provider = nature_provider()
        cls.availability = cls.provider.availability()

    def require_nature(self) -> None:
        if not self.availability.usable:
            self.skipTest(
                "NATURE_SKILLS_NOT_INSTALLED: real Nature discovery found no skill ("
                + (self.availability.reason or "no reason reported")
                + ")"
            )
        if self.provider.resolve_skill(NATURE_CAPABILITY) is None:
            self.skipTest(f"NATURE_SKILL_FOR_CAPABILITY_MISSING: {NATURE_CAPABILITY}")

    def nature_inputs(self, **overrides) -> dict:
        raw = self.project / "references/nature/raw-output.md"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text("# raw Nature output (synthetic fixture)\n", encoding="utf-8", newline="\n")
        records = []
        for index, record_id in enumerate(("rec-1", "rec-2"), start=1):
            citation = f"10.0000/synthetic.fixture-{index}"
            relative = f"references/nature/{record_id}.json"
            write_json(
                self.project,
                relative,
                {
                    "record_id": record_id,
                    "synthetic_fixture": True,
                    "title": f"synthetic fixture record {index}",
                    "citation_id": citation,
                    "source": "unit-test-fixture",
                },
            )
            records.append(
                {
                    "id": record_id,
                    "path": relative,
                    "citation_id": citation,
                    "source": "unit-test-fixture",
                    "confidence": "D",
                }
            )
        claims = [
            {
                "claim_id": "C1",
                "statement": "a literature record supports the modelling assumption",
                "strength": "C",
                "evidence_ids": [records[0]["id"]],
                "artifact_ids": [],
            }
        ]
        inputs = {
            "project": str(self.project),
            "raw_output": str(raw),
            "records": records,
            "claims": claims,
            "uncertainties": ["records are synthetic fixtures"],
        }
        inputs.update(overrides)
        return inputs

    def nature_layer(self, **kwargs) -> ProviderInvocationLayer:
        # An explicit registry keeps the test independent of QIMEN_PROVIDER_DIRS.
        return nature_invocation_layer(
            self.project, registry=nature_registry([]), **kwargs
        )

    def test_real_nature_capability_is_invoked_and_verified(self):
        self.require_nature()
        result = self.nature_layer().invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs())
        )
        self.assertEqual(result.status, "SUCCESS", result.error)
        self.assertIsNone(result.error)
        self.assertEqual(result.provider, "nature-skills")
        handoff = result.provenance["handoff"]
        manifest_path = self.project / handoff["manifest_path"]
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["producer"], "nature-skills")
        self.assertEqual(manifest["capability"], NATURE_CAPABILITY)
        # the producer declares PARTIAL; only the QIMEN gate decides SUCCESS
        self.assertEqual(manifest["verification_status"], "PARTIAL")
        verification = result.provenance["verification"]
        self.assertEqual(verification["verification_status"], "VERIFIED")
        self.assertTrue(verification["passed"])
        self.assertTrue((manifest_path.parent / "verifications").is_dir())
        # every reference is real: the digest matches the bytes on disk
        paths = [row["path"] for row in result.evidence]
        self.assertIn("references/nature/raw-output.md", paths)
        self.assertIn("references/nature/rec-1.json", paths)
        self.assertIn(handoff["manifest_path"], paths)
        for row in result.evidence:
            data = (self.project / row["path"]).read_bytes()
            self.assertEqual(row["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["size_bytes"], len(data))
        self.assertEqual(result.outputs, (handoff["manifest_path"],))
        self.assertEqual(result.artifacts, ())

    def test_delivery_purpose_without_human_approval_needs_human(self):
        self.require_nature()
        layer = self.nature_layer(purpose="delivery")
        result = layer.invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs())
        )
        self.assertEqual(result.status, "NEEDS_HUMAN")
        self.assertIn("HUMAN_REVIEW_REQUIRED_FOR_DELIVERY", result.error)
        self.assertFalse((self.project / "delivery").exists())

    def test_conflicting_nature_evidence_is_reported_as_conflict(self):
        self.require_nature()
        inputs = self.nature_inputs(
            conflicts=["rec-1 contradicts rec-2 on the same assumption"]
        )
        result = self.nature_layer().invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", inputs)
        )
        self.assertEqual(result.status, "CONFLICT")
        self.assertIn("EVIDENCE_CONFLICT", result.error)

    def test_a_tampered_handoff_is_invalid_evidence(self):
        self.require_nature()
        project = self.project

        class TamperingInvoker(NatureHandoffInvoker):
            """Disturbs the bytes QIMEN is about to verify, on purpose."""

            def _handoff_written(self, source, manifest, path):
                super()._handoff_written(source, manifest, path)
                self.disturb(Path(source), manifest, Path(path))

            def disturb(self, source: Path, manifest: dict, path: Path) -> None:
                raise NotImplementedError

        class EvidenceTamper(TamperingInvoker):
            def disturb(self, source, manifest, path):
                target = source / "references/nature/rec-1.json"
                target.write_text(
                    target.read_text(encoding="utf-8") + "tampered\n",
                    encoding="utf-8",
                    newline="\n",
                )

        class ManifestTamper(TamperingInvoker):
            def disturb(self, source, manifest, path):
                rewritten = dict(manifest)
                for row in rewritten["evidence"]:
                    row["sha256"] = "0" * 64
                path.write_text(
                    json.dumps(rewritten, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )

        for name, invoker_class in (("evidence", EvidenceTamper), ("manifest", ManifestTamper)):
            with self.subTest(tamper=name):
                layer = ProviderInvocationLayer(nature_registry([]))
                layer.register_invoker(invoker_class(project=project))
                result = layer.invoke(
                    CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs())
                )
                self.assertEqual(result.status, "INVALID_EVIDENCE", result.error)
                self.assertIn("REFERENCE_HASH_MISMATCH", result.error)
                self.assertFalse(result.provenance["verification"]["passed"])

    def test_absent_nature_reports_unavailable_without_raising(self):
        empty = self.project / "no-nature-here"
        empty.mkdir()
        absent = nature_provider(roots=[empty])
        self.assertEqual(absent.availability().status, "UNAVAILABLE")
        registry = default_registry([])
        registry.register(absent)
        layer = ProviderInvocationLayer(registry)
        layer.register_invoker(
            NatureHandoffInvoker(project=self.project, provider_factory=lambda: absent)
        )
        result = layer.invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs())
        )
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertEqual(result.provider, "nature-skills")
        self.assertIn("NATURE_SKILLS_NOT_INSTALLED", result.error)
        # nothing was produced: an unavailable provider is not partially run
        self.assertFalse((self.project / "nature-handoffs").exists())

        # the adapter itself refuses too, even when it is called directly
        direct = NatureHandoffInvoker(
            project=self.project, provider_factory=lambda: absent
        ).invoke(CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs()))
        self.assertEqual(direct.status, "UNAVAILABLE")
        self.assertIn("NATURE_SKILLS_NOT_INSTALLED", direct.error)

    def test_missing_required_input_is_an_error_not_a_silent_success(self):
        self.require_nature()
        inputs = self.nature_inputs()
        inputs.pop("raw_output")
        result = self.nature_layer().invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", inputs)
        )
        self.assertEqual(result.status, "ERROR")
        self.assertIn("NATURE_INPUT_MISSING:raw_output", result.error)

    def test_a_record_without_a_citation_cannot_become_verified(self):
        self.require_nature()
        inputs = self.nature_inputs()
        inputs["records"] = [
            {key: value for key, value in row.items() if key != "citation_id"}
            for row in inputs["records"]
        ]
        result = self.nature_layer().invoke(
            CapabilityRequest(NATURE_CAPABILITY, "s1", inputs)
        )
        self.assertEqual(result.status, "INVALID_EVIDENCE")
        self.assertIn("NATURE_RECORD_WITHOUT_CITATION", result.error)

    def test_an_existing_handoff_is_never_overwritten_by_a_retry(self):
        self.require_nature()
        layer = self.nature_layer()
        request = CapabilityRequest(NATURE_CAPABILITY, "s1", self.nature_inputs())
        first = layer.invoke(request)
        second = layer.invoke(request)
        self.assertEqual((first.status, second.status), ("SUCCESS", "SUCCESS"))
        first_path = self.project / first.provenance["handoff"]["manifest_path"]
        second_path = self.project / second.provenance["handoff"]["manifest_path"]
        self.assertNotEqual(first_path, second_path)
        self.assertTrue(first_path.is_file() and second_path.is_file())


if __name__ == "__main__":
    unittest.main()
