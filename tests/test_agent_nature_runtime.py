"""Nature as the Agent Runtime's dynamic external provider (Phase 3).

Two kinds of evidence live in this module, and they must not be confused:

* **Nature-dependent** — the real ``nature-skills`` adapter invokes the real
  provider and the real QIMEN handoff gate decides the status.  These tests are
  skipped when no external provider is installed (and a skip is reported as
  SKIPPED, never as a pass).
* **Always executable** — the runtime with no external provider at all still
  completes, and a genuinely verified external result still cannot approve a
  human gate by itself.

The fixture under ``tests/fixtures/nature-handoff`` is byte-faithful output of a
real Nature run (see its ``handoff-inputs.json`` provenance block); the hashes
are the ones that run recorded, which matters because the gate re-hashes those
bytes on every invocation.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.agent.cost import CostLedger
from cumcm_lab.agent.invocation import (
    InternalCapabilityInvoker,
    NatureHandoffInvoker,
    ProviderInvocationLayer,
    nature_invocation_layer,
)
from cumcm_lab.agent.memory import RunMemory
from cumcm_lab.agent.planner import Planner
from cumcm_lab.agent.runtime import AgentRuntime
from cumcm_lab.agent.types import Budget, Goal, InvocationResult
from cumcm_lab.contracts.nature_provider import nature_provider, nature_registry

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "nature-handoff"
NATURE = "nature-skills"

# QIMEN's own capabilities, served internally; Nature is deliberately absent here.
INTERNAL_PROVIDERS = {
    "qimen-argument": ("paper.content",),
    "qimen-experiment": ("experiment.evidence",),
    "qimen-review": ("review.findings",),
    "qimen-delivery": ("delivery.staging",),
}


def nature_is_installed() -> bool:
    try:
        return bool(nature_provider().availability().usable)
    except Exception:  # an absent provider must not break the suite
        return False


def fixture_inputs() -> dict:
    payload = json.loads((FIXTURE / "handoff-inputs.json").read_text(encoding="utf-8"))
    return {
        key: payload[key]
        for key in ("raw_output", "records", "claims", "uncertainties",
                    "output_artifacts", "confidence", "purpose")
    }


def stage_project(root: Path) -> Path:
    """Copy the real Nature output into a scratch project.

    The invitation writes its handoff into the project, so a test must never
    point at the fixture itself.
    """

    project = root / "project"
    shutil.copytree(FIXTURE / "project", project)
    return project


class StubProvider:
    """Internal QIMEN capability exposed to the resolver as a provider."""

    def __init__(self, provider_id: str, capabilities: tuple[str, ...]) -> None:
        from cumcm_lab.contracts.capability import (
            Capability,
            ProviderAvailability,
            ProviderDescription,
        )

        self._description = ProviderDescription(
            provider_id=provider_id, kind="internal", capabilities=capabilities, optional=False)
        self._capability = Capability
        self._availability = ProviderAvailability

    def describe(self):
        return self._description

    def availability(self):
        return self._availability(provider_id=self._description.provider_id, status="AVAILABLE")

    def capability(self, name: str):
        if name in self._description.capabilities:
            return self._capability(name=name, version="1", description="internal")
        return None


def evidence(step_id: str) -> dict:
    return {"id": f"ev-{step_id}", "path": f"evidence/{step_id}.json",
            "sha256": "b" * 64, "size_bytes": 12}


def internal_layer(registry) -> ProviderInvocationLayer:
    layer = ProviderInvocationLayer(registry)

    def handler(capability: str, step_id: str):
        def invoke(request) -> InvocationResult:
            return InvocationResult(
                invocation_id=f"{step_id}-{capability}",
                provider=request.provider_preference or "internal",
                capability=capability,
                status="SUCCESS",
                evidence=(evidence(capability),),
                tool_calls=1,
                wall_seconds=0.01,
            )
        return invoke

    for provider_id, capabilities in INTERNAL_PROVIDERS.items():
        invoker = InternalCapabilityInvoker(provider_id)
        for capability in capabilities:
            invoker.register(capability, handler(capability, capabilities[0]))
        layer.register_invoker(invoker)
    return layer


def goal() -> Goal:
    return Goal(goal_id="G-NATURE", statement="literature-supported model with review",
                question_id="Q1",
                required_capabilities=("literature.search", "experiment.evidence"),
                success_criteria=("evidence registered",))


def runtime_with_nature(project: Path, *, approvals: dict[str, str]) -> AgentRuntime:
    registry = nature_registry()
    for provider_id, capabilities in INTERNAL_PROVIDERS.items():
        registry.register(StubProvider(provider_id, capabilities))
    layer = internal_layer(registry)
    layer.register_invoker(NatureHandoffInvoker(project=project, default_purpose="review"))
    return AgentRuntime(
        goal=goal(),
        registry=registry,
        invocations=layer,
        planner=Planner(registry),
        memory=RunMemory(),
        ledger=CostLedger(),
        budget=Budget(max_steps=20),
        human_approvals=dict(approvals),
        step_inputs={"experiment.evidence": {"metric": 0.9, "threshold": 0.8}},
    )


class NatureInvocationTests(unittest.TestCase):
    def test_the_fixture_is_the_real_nature_output_it_claims_to_be(self):
        payload = json.loads((FIXTURE / "handoff-inputs.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["provenance"]["nature_producer"], NATURE)
        self.assertEqual(payload["provenance"]["nature_capability"], "literature.search")
        self.assertTrue(all(row["identical"] for row in payload["file_integrity"]))
        self.assertGreaterEqual(len(payload["records"]), 7)
        self.assertGreaterEqual(len(payload["claims"]), 5)

    @unittest.skipUnless(nature_is_installed(), "no external provider installed")
    def test_real_invocation_status_comes_from_the_qimen_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = stage_project(Path(temporary))
            layer = nature_invocation_layer(project, purpose="review",
                                            registry=nature_registry())
            result = layer.invoke_capability("literature.search", "literature.search",
                                             inputs=fixture_inputs())

            self.assertEqual(result.provider, NATURE)
            self.assertEqual(result.capability, "literature.search")
            self.assertEqual(result.status, "SUCCESS")
            self.assertIsNone(result.error)
            self.assertTrue(result.evidence)

            verification = result.provenance["verification"]
            # QIMEN owns the verdict; the producer does not verify itself.
            self.assertEqual(verification["verification_status"], "VERIFIED")
            self.assertIs(verification["passed"], True)
            self.assertNotEqual(verification["gate_owner"], NATURE)
            self.assertTrue(verification["gate_owner"])

            manifest_path = project / result.outputs[0]
            self.assertTrue(manifest_path.is_file(), "the handoff must exist on disk")

    @unittest.skipUnless(nature_is_installed(), "no external provider installed")
    def test_the_runtime_serves_its_literature_step_from_nature(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = stage_project(Path(temporary))
            engine = runtime_with_nature(project, approvals={"delivery.staging": "approval-ref-1"})
            engine.step_inputs["literature.search"] = fixture_inputs()
            result = engine.run()

            self.assertEqual(result.state, "COMPLETED")
            self.assertEqual(result.completed_steps, sorted(result.plan.steps))
            literature = [item for item in result.observations
                          if item.step_id == "literature.search"]
            self.assertEqual(len(literature), 1)
            self.assertEqual(literature[0].provider, NATURE)
            self.assertTrue(literature[0].verified)
            self.assertEqual(engine.plan.step("literature.search").preferred_provider, NATURE)

    @unittest.skipUnless(nature_is_installed(), "no external provider installed")
    def test_a_real_nature_result_still_cannot_approve_the_human_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = stage_project(Path(temporary))
            engine = runtime_with_nature(project, approvals={})
            engine.step_inputs["literature.search"] = fixture_inputs()
            result = engine.run()

            self.assertEqual(result.state, "NEEDS_HUMAN")
            self.assertIn("delivery.staging", result.human_required)
            self.assertNotIn("delivery.staging", result.completed_steps)
            # the literature step really did pass on a verified external result
            self.assertIn("literature.search", result.completed_steps)

    def test_without_nature_the_run_substitutes_and_still_completes(self):
        registry = nature_registry().__class__()
        for provider_id, capabilities in INTERNAL_PROVIDERS.items():
            registry.register(StubProvider(provider_id, capabilities))
        layer = internal_layer(registry)
        engine = AgentRuntime(
            goal=goal(),
            registry=registry,
            invocations=layer,
            planner=Planner(registry),
            memory=RunMemory(),
            ledger=CostLedger(),
            budget=Budget(max_steps=20),
            human_approvals={"delivery.staging": "approval-ref-1"},
            step_inputs={"experiment.evidence": {"metric": 0.9, "threshold": 0.8}},
        )
        result = engine.run()

        self.assertEqual(result.state, "COMPLETED")
        # the literature requirement was degraded, not met: the step ran QIMEN's
        # own capability and the result says so instead of quietly reporting success
        literature = engine.plan.step("literature.search")
        self.assertEqual(literature.original_capability, "literature.search")
        self.assertEqual(literature.capability, "paper.content")
        self.assertEqual(result.substituted_steps, [{
            "step_id": "literature.search",
            "requested_capability": "literature.search",
            "executed_capability": "paper.content",
        }])
        self.assertNotIn(NATURE, {item.provider for item in result.observations})
        self.assertEqual({item.provider for item in result.observations}, set(INTERNAL_PROVIDERS))
        self.assertTrue(any("capability substituted" in line
                            for line in literature.decision_rationale))


if __name__ == "__main__":
    unittest.main()
