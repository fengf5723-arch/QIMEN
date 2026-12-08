"""Agent Runtime — six dynamic scenarios (Phase 3 deliverable).

Every scenario drives the *real* :class:`~cumcm_lab.agent.runtime.AgentRuntime`
against scripted stub providers: the runtime loop, the invocation layer, the
guarded state machine, the planner, working memory, the verifiers and the cost
ledger are the production objects.  Only providers are scripted, and no fault is
injected by mocking the runtime itself.

A  a clean run — every step passes because *its own verifier* accepted it, and a
   provider that says SUCCESS without evidence does not pass;
B  Nature goes away in the middle of the run — the runtime observes it, switches
   provider, still finishes, and erases nothing;
C  wrong evidence — a malformed reference and a declared ``sha256`` that
   contradicts the file on disk can never reach ``delivery.staging``;
D  an experiment below its threshold — not passed, escalated, honestly blocked;
E  an open ambiguity — escalated to a human, parked, and re-opened only by an
   actual approval supplied on the same working memory;
F  budgets — ``max_steps`` / ``max_invocations`` / replan budget stop the run with
   a machine-readable reason, and repeated no-gain work is detected as
   ``LOW_VALUE_LOOP`` instead of being retried forever.

Deterministic by construction: no clock reading, no randomness, no sleeping, no
network.  Nature itself is consulted once, through
``cumcm_lab.contracts.nature_provider`` availability, and the suite passes whether
or not Nature is installed.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Mapping

from cumcm_lab.agent.cost import CostLedger
from cumcm_lab.agent.invocation import (
    CapabilityRequest,
    InternalCapabilityInvoker,
    ProviderInvocationLayer,
)
from cumcm_lab.agent.memory import RunMemory
from cumcm_lab.agent.planner import Planner
from cumcm_lab.agent.runtime import DEFAULT_VERIFIERS, AgentRuntime
from cumcm_lab.agent.types import Budget, Goal, InvocationResult
from cumcm_lab.contracts.capability import (
    Capability,
    ProviderAvailability,
    ProviderDescription,
    ProviderRegistry,
)
from cumcm_lab.contracts.handoff import reference_integrity

# --- vocabulary used by the scenarios ---------------------------------------

NATURE = "nature-skills"
LITERATURE_FALLBACK = "qimen-literature"
ARGUMENT = "qimen-argument"
EXPERIMENT = "qimen-experiment"
REVIEW = "qimen-review"
DELIVERY = "qimen-delivery"
AUTHOR_GATE = "qimen-author-gate"

AMBIGUITY_STEP = "ambiguity.resolution"
DELIVERY_STEP = "delivery.staging"
DELIVERY_APPROVAL = "author-approval-delivery-1"

#: Every capability the literature-enhanced-modeling template needs, served by
#: exactly one provider — except in scenario B, where Nature serves two of them
#: and can therefore be observed disappearing between two calls.
BASE_DECLARATIONS: dict[str, tuple[str, ...]] = {
    NATURE: ("literature.search",),
    ARGUMENT: ("paper.content",),
    EXPERIMENT: ("experiment.evidence",),
    REVIEW: ("review.findings",),
    DELIVERY: ("delivery.staging",),
}

DEFAULT_STEP_INPUTS: dict[str, dict[str, Any]] = {
    "experiment.evidence": {"metric": 0.9, "threshold": 0.8},
}

#: The threshold the experiment step misses in scenarios D and F.
FAILING_STEP_INPUTS: dict[str, dict[str, Any]] = {
    "experiment.evidence": {"metric": 0.5, "threshold": 0.9},
}


def scenario_goal() -> Goal:
    return Goal(
        goal_id="G-scenarios",
        statement="literature-supported model with registered experimental evidence",
        question_id="Q-scenarios",
        required_capabilities=("literature.search", "experiment.evidence"),
        success_criteria=("every step passed its own verification",),
    )


# --- providers and adapters -------------------------------------------------


class StubProvider:
    """Descriptor-backed provider whose availability the test states."""

    def __init__(self, provider_id: str, capabilities: tuple[str, ...], *,
                 status: str = "AVAILABLE", reason: str = "") -> None:
        self._description = ProviderDescription(
            provider_id=provider_id, kind="internal", capabilities=tuple(capabilities),
            optional=False)
        self.status = status
        self.reason = reason

    def describe(self) -> ProviderDescription:
        return self._description

    def availability(self) -> ProviderAvailability:
        return ProviderAvailability(
            provider_id=self._description.provider_id, status=self.status, reason=self.reason)

    def capability(self, name: str) -> Capability | None:
        if name in self._description.capabilities:
            return Capability(name=name, version="1", description="stub")
        return None


class ScriptedInvoker(InternalCapabilityInvoker):
    """Internal invoker with a per-capability script of outcomes.

    The last outcome of a queue is sticky, so a script states "and then always
    this" once instead of repeating itself.
    """

    def __init__(self, provider_id: str, script: Mapping[str, list[dict[str, Any]]]) -> None:
        super().__init__(provider_id)
        self.script = {key: [dict(item) for item in value] for key, value in script.items()}
        self.calls: list[str] = []
        for capability in self.script:
            self.register(capability, self._handler(capability))

    def _handler(self, capability: str):
        def handler(request: CapabilityRequest) -> InvocationResult:
            self.calls.append(capability)
            queue = self.script[capability]
            outcome = queue.pop(0) if len(queue) > 1 else queue[0]
            return InvocationResult(
                invocation_id=f"{self.provider_id}-{capability}-{len(self.calls)}",
                provider=self.provider_id,
                capability=capability,
                status=outcome["status"],
                evidence=tuple(outcome.get("evidence", ())),
                artifacts=tuple(outcome.get("artifacts", ())),
                error=outcome.get("error"),
                tool_calls=1,
                wall_seconds=0.1,
            )
        return handler


class DegradingNatureInvoker(InternalCapabilityInvoker):
    """Nature that serves one call and is gone for every call after it.

    The fault is injected *by the run itself*: the first successful call flips the
    provider's state, which is the shape of an external provider disappearing
    while the run is under way.  Nothing about the runtime is stubbed.
    """

    def __init__(self, provider_id: str, capabilities: tuple[str, ...], *,
                 degrade_after: str) -> None:
        super().__init__(provider_id)
        self.served = tuple(capabilities)
        self.degrade_after = degrade_after
        self.degraded = False
        self.degraded_after_capability: str | None = None
        self.calls: list[str] = []
        for capability in capabilities:
            self.register(capability, self._handler(capability))

    def _handler(self, capability: str):
        def handler(request: CapabilityRequest) -> InvocationResult:
            self.calls.append(capability)
            if self.degraded:
                return InvocationResult(
                    invocation_id=f"{self.provider_id}-{capability}-offline",
                    provider=self.provider_id,
                    capability=capability,
                    status="UNAVAILABLE",
                    error=f"NATURE_UNAVAILABLE_MID_RUN:{capability}",
                    tool_calls=1,
                    wall_seconds=0.1,
                )
            if capability == self.degrade_after:
                self.degraded = True
                self.degraded_after_capability = capability
            return InvocationResult(
                invocation_id=f"{self.provider_id}-{capability}-{len(self.calls)}",
                provider=self.provider_id,
                capability=capability,
                status="SUCCESS",
                evidence=(declared_reference(capability),),
                tool_calls=1,
                wall_seconds=0.1,
            )
        return handler


class IntegrityCheckedInvoker(InternalCapabilityInvoker):
    """A producer that registers real bytes and lets QIMEN's gate verify them.

    The adapter hands over one reference and asks ``reference_integrity`` — the
    handoff gate that owns the question "are these still the declared bytes?" — to
    re-read the file inside the project.  Any finding is reported as
    ``INVALID_EVIDENCE``; a contradiction is never smoothed into SUCCESS.
    """

    def __init__(self, provider_id: str, project: Path, reference: Mapping[str, Any],
                 capability: str) -> None:
        super().__init__(provider_id)
        self.project = Path(project)
        self.reference = dict(reference)
        self.capability = capability
        self.calls = 0
        self.gate_findings: list[str] = []
        self.register(capability, self._handler)

    def _handler(self, request: CapabilityRequest) -> InvocationResult:
        self.calls += 1
        findings = reference_integrity(
            self.project, {"evidence": [dict(self.reference)], "artifacts": []})
        self.gate_findings = list(findings)
        return InvocationResult(
            invocation_id=f"{self.provider_id}-{self.capability}-{self.calls}",
            provider=self.provider_id,
            capability=request.capability,
            status="INVALID_EVIDENCE" if findings else "SUCCESS",
            evidence=() if findings else (dict(self.reference),),
            error=";".join(findings) if findings else None,
            tool_calls=1,
            wall_seconds=0.1,
        )


class RealNatureVerdict:
    """A registry entry for Nature whose availability is the *real* verdict."""

    def __init__(self, availability: Any) -> None:
        self._availability = availability

    def describe(self) -> ProviderDescription:
        return ProviderDescription(
            provider_id=NATURE, kind="external", capabilities=("literature.search",),
            optional=True, source="cumcm_lab.contracts.nature_provider")

    def availability(self) -> Any:
        return self._availability

    def capability(self, name: str) -> Capability | None:
        if name == "literature.search":
            return Capability(name=name, version="1", description="nature")
        return None


class RealNatureVerdictInvoker(InternalCapabilityInvoker):
    """Serves ``literature.search`` only for a usable real Nature verdict."""

    def __init__(self, provider_id: str, *, usable: bool, evidence: Mapping[str, Any]) -> None:
        super().__init__(provider_id)
        self.usable = bool(usable)
        self.evidence = dict(evidence)
        self.calls = 0
        self.register("literature.search", self._handler)

    def _handler(self, request: CapabilityRequest) -> InvocationResult:
        self.calls += 1
        if not self.usable:
            return InvocationResult(
                invocation_id=f"{self.provider_id}-offline",
                provider=self.provider_id,
                capability=request.capability,
                status="UNAVAILABLE",
                error="NATURE_SKILLS_NOT_INSTALLED",
            )
        return InvocationResult(
            invocation_id=f"{self.provider_id}-{self.calls}",
            provider=self.provider_id,
            capability=request.capability,
            status="SUCCESS",
            evidence=(dict(self.evidence),),
            tool_calls=1,
            wall_seconds=0.1,
        )


# --- evidence helpers -------------------------------------------------------


def declared_reference(identifier: str) -> dict[str, Any]:
    """A structurally valid reference (the runtime's verifier reads the shape)."""

    return {
        "id": f"ev-{identifier}",
        "path": f"evidence/{identifier}.json",
        "sha256": "a" * 64,
        "size_bytes": 128,
    }


def grounded_reference(project: Path, relative: str, payload: bytes,
                       identifier: str) -> dict[str, Any]:
    """Write the bytes and reference them with their real digest and size."""

    target = Path(project) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return {
        "id": identifier,
        "path": relative,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size_bytes": len(payload),
    }


def successful(capability: str) -> dict[str, Any]:
    return {"status": "SUCCESS", "evidence": [declared_reference(capability)]}


# --- harness ----------------------------------------------------------------


def build_runtime(
    *,
    declarations: Mapping[str, tuple[str, ...]] | None = None,
    invokers: Mapping[str, InternalCapabilityInvoker] | None = None,
    providers: Mapping[str, Any] | None = None,
    statuses: Mapping[str, tuple[str, str]] | None = None,
    budget: Budget | None = None,
    approvals: Mapping[str, str] | None = None,
    step_inputs: Mapping[str, dict[str, Any]] | None = None,
    memory: RunMemory | None = None,
) -> tuple[AgentRuntime, ProviderInvocationLayer, ProviderRegistry]:
    """Wire a registry, an invocation layer and the real runtime together."""

    plan_declarations = dict(BASE_DECLARATIONS if declarations is None else declarations)
    provider_overrides = dict(providers or {})
    availability = dict(statuses or {})

    registry = ProviderRegistry()
    for provider_id, capabilities in plan_declarations.items():
        if provider_id in provider_overrides:
            registry.register(provider_overrides[provider_id])
            continue
        status, reason = availability.get(provider_id, ("AVAILABLE", ""))
        registry.register(StubProvider(provider_id, tuple(capabilities),
                                       status=status, reason=reason))

    layer = ProviderInvocationLayer(registry)
    assigned = dict(invokers or {})
    for provider_id, capabilities in plan_declarations.items():
        if provider_id in assigned:
            continue
        assigned[provider_id] = ScriptedInvoker(
            provider_id, {capability: [successful(capability)] for capability in capabilities})
    for invoker in assigned.values():
        layer.register_invoker(invoker)

    engine = AgentRuntime(
        goal=scenario_goal(),
        registry=registry,
        invocations=layer,
        planner=Planner(registry),
        memory=RunMemory() if memory is None else memory,
        ledger=CostLedger(),
        budget=Budget(max_steps=20) if budget is None else budget,
        human_approvals=dict(
            {DELIVERY_STEP: DELIVERY_APPROVAL} if approvals is None else approvals),
        step_inputs=dict(DEFAULT_STEP_INPUTS if step_inputs is None else step_inputs),
    )
    return engine, layer, registry


def observations_for(result: Any, step_id: str) -> list[Any]:
    return [item for item in result.observations if item.step_id == step_id]


def decisions_for(result: Any, step_id: str) -> list[str]:
    return [item["decision"] for item in result.decisions if item["step_id"] == step_id]


# --- A — normal run ---------------------------------------------------------


class ScenarioANormalRun(unittest.TestCase):
    """A provider's success claim is never sufficient: QIMEN verifies."""

    def test_a1_a_clean_run_completes_with_every_step_passed_by_its_own_verifier(self):
        engine, _, _ = build_runtime()
        result = engine.run()

        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.stop_reason, "all steps passed")
        self.assertEqual(result.replans, 0)
        self.assertEqual(result.human_required, [])
        self.assertEqual(result.blocked_steps, [])
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))
        for step_id, step in result.plan.steps.items():
            self.assertEqual(step.status, "PASSED", step_id)
            self.assertIn("verified: " + step.verification, step.decision_rationale, step_id)

        # the verdicts came from the runtime's own verifier functions
        self.assertEqual(set(engine.verifiers), set(DEFAULT_VERIFIERS))
        for name, verifier in DEFAULT_VERIFIERS.items():
            self.assertIs(engine.verifiers[name], verifier)

        # ... and each observation records the verifier's own sentence about its own rule
        self.assertEqual(
            {observation.step_id: observation.rationale for observation in result.observations},
            {
                "literature.search": "1 evidence reference(s) with hashes",
                "experiment.evidence": "metric 0.9 >= threshold 0.8",
                "paper.content": "1 evidence reference(s) with hashes",
                "review.findings": "1 evidence reference(s) with hashes",
                "delivery.staging": "human approval present",
            },
        )
        for observation in result.observations:
            self.assertTrue(observation.verified)
            self.assertEqual(observation.decision, "CONTINUE")
            self.assertEqual(observation.status, "SUCCESS")

        # the DAG was respected: a step only ran after its dependencies had passed
        passed: set[str] = set()
        for observation in result.observations:
            step = result.plan.steps[observation.step_id]
            self.assertLessEqual(set(step.dependencies), passed, observation.step_id)
            passed.add(observation.step_id)

        engine.machine.assert_history_consistent()
        visited = engine.machine.states_visited()
        self.assertEqual(visited[0], "PLANNING")
        self.assertEqual(visited[-2:], ["VERIFYING", "COMPLETED"])
        self.assertEqual(visited.count("COMPLETED"), 1)
        self.assertEqual(len(result.observations), len(result.plan.steps))

    def test_a2_a_provider_success_the_verifier_refuses_never_passes_the_step(self):
        cases = {
            "reference without a sha256": {
                "status": "SUCCESS",
                "evidence": [{"id": "ev-lit", "path": "evidence/literature.json"}],
            },
            "no evidence at all": {"status": "SUCCESS", "evidence": []},
        }
        for label, outcome in cases.items():
            with self.subTest(case=label):
                invoker = ScriptedInvoker(NATURE, {"literature.search": [outcome]})
                engine, _, _ = build_runtime(invokers={NATURE: invoker})
                result = engine.run()

                observation = result.observations[0]
                self.assertEqual(observation.step_id, "literature.search")
                self.assertEqual(
                    observation.status, "SUCCESS",
                    "the provider's claim is recorded as it was made, not rewritten")
                self.assertFalse(observation.verified)
                self.assertEqual(observation.rationale, "no evidence reference with path+sha256")
                self.assertEqual(observation.evidence_ids, ())
                self.assertNotEqual(result.plan.steps["literature.search"].status, "PASSED")
                self.assertNotIn("literature.search", result.completed_steps)
                self.assertNotIn("delivery.staging", result.completed_steps)
                self.assertNotEqual(result.state, "COMPLETED")


# --- B — Nature unavailable mid-run -----------------------------------------


class ScenarioBNatureUnavailableMidRun(unittest.TestCase):
    """An external provider that disappears after the run has started."""

    def _degraded(self):
        declarations = dict(BASE_DECLARATIONS)
        declarations[NATURE] = ("literature.search", "paper.content")
        nature = DegradingNatureInvoker(
            NATURE, declarations[NATURE], degrade_after="literature.search")
        engine, layer, _ = build_runtime(declarations=declarations, invokers={NATURE: nature})
        return engine, layer, nature, engine.run()

    def test_b1_nature_vanishing_mid_run_is_observed_and_the_runtime_changes_course(self):
        engine, _, nature, result = self._degraded()

        literature, experiment, refused, switched, review, delivery = result.observations

        # the run started with Nature serving its first call
        self.assertEqual((literature.provider, literature.status, literature.verified),
                         (NATURE, "SUCCESS", True))
        self.assertEqual(nature.degraded_after_capability, "literature.search",
                         "the fault was injected by the first successful call, mid-run")

        # the next call that wants Nature does not get it, and the runtime sees that
        self.assertEqual((refused.provider, refused.status, refused.verified, refused.decision),
                         (NATURE, "UNAVAILABLE", False, "SWITCH_PROVIDER"))
        self.assertEqual(refused.error, "NATURE_UNAVAILABLE_MID_RUN:paper.content")

        # ... so it changes course rather than giving up
        self.assertEqual((switched.provider, switched.status, switched.verified, switched.decision),
                         (ARGUMENT, "SUCCESS", True, "CONTINUE"))
        self.assertEqual(result.plan.steps["paper.content"].preferred_provider, ARGUMENT)
        self.assertEqual([item.step_id for item in result.observations],
                         ["literature.search", "experiment.evidence", "paper.content",
                          "paper.content", "review.findings", "delivery.staging"])
        self.assertEqual((experiment.provider, review.provider, delivery.provider),
                         (EXPERIMENT, REVIEW, DELIVERY))

        # a defensible outcome: every step passed, and the run never had to give up
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.stop_reason, "all steps passed")
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))
        self.assertEqual(result.blocked_steps, [])
        self.assertEqual(result.human_required, [])
        engine.machine.assert_history_consistent()
        self.assertNotIn("BLOCKED", engine.machine.states_visited())
        self.assertNotIn("NEEDS_HUMAN", engine.machine.states_visited())

    def test_b2_the_degraded_run_is_auditable_and_nothing_was_erased(self):
        engine, layer, nature, result = self._degraded()

        # the observation carries the provider, the status and the reason
        refused = [item for item in observations_for(result, "paper.content") if not item.verified]
        self.assertEqual(len(refused), 1)
        self.assertEqual((refused[0].provider, refused[0].status, refused[0].attempt),
                         (NATURE, "UNAVAILABLE", 1))
        self.assertEqual(refused[0].error, "NATURE_UNAVAILABLE_MID_RUN:paper.content")

        # the decision carries the reason, in the run and in working memory
        switches = [item for item in result.decisions if item["decision"] == "SWITCH_PROVIDER"]
        self.assertEqual([item["step_id"] for item in switches], ["paper.content"])
        self.assertEqual(switches[0]["rationale"],
                         "switch paper.content provider nature-skills -> qimen-argument")
        self.assertEqual(decisions_for(result, "paper.content"), ["SWITCH_PROVIDER", "CONTINUE"])
        self.assertEqual([item["decision"] for item in engine.memory.decisions
                          if item["step_id"] == "paper.content"],
                         ["SWITCH_PROVIDER", "CONTINUE"])

        # nothing was erased: the failed attempt survives next to the successful one
        self.assertEqual(list(engine.memory.observations), result.observations)
        self.assertEqual(engine.memory.failed_attempts_for("paper.content"),
                         [{"step_id": "paper.content", "capability": "paper.content",
                           "provider": NATURE, "status": "UNAVAILABLE",
                           "error": "NATURE_UNAVAILABLE_MID_RUN:paper.content", "attempt": 1}])

        # the layer's own provenance shows the two calls in order, with the routing
        calls = [item for item in layer.provenance() if item["capability"] == "paper.content"]
        self.assertEqual([(item["provider"], item["status"]) for item in calls],
                         [(NATURE, "UNAVAILABLE"), (ARGUMENT, "SUCCESS")])
        self.assertEqual(calls[0]["resolution"]["attempts"][0]["provider_id"], NATURE)
        self.assertEqual(calls[1]["resolution"]["preference"], ARGUMENT)
        self.assertEqual(nature.calls, ["literature.search", "paper.content"])

    def test_b3_the_run_stays_functional_whatever_the_real_nature_verdict_is(self):
        """Contract invariant 6, checked against the real Nature availability.

        The verdict is read through the availability contract and used as data: a
        usable Nature serves the step, an unusable one is replaced by the declared
        fallback.  Either way the run must finish honestly, so the suite never
        requires Nature to be installed.
        """
        from cumcm_lab.contracts.nature_provider import nature_provider

        verdict = nature_provider().availability()
        declarations = dict(BASE_DECLARATIONS)
        declarations[LITERATURE_FALLBACK] = ("literature.search",)
        nature_invoker = RealNatureVerdictInvoker(
            NATURE, usable=verdict.usable, evidence=declared_reference("literature.search"))
        engine, layer, _ = build_runtime(
            declarations=declarations,
            invokers={NATURE: nature_invoker},
            providers={NATURE: RealNatureVerdict(verdict)},
        )
        result = engine.run()

        expected_provider = NATURE if verdict.usable else LITERATURE_FALLBACK
        literature = observations_for(result, "literature.search")
        self.assertEqual(len(literature), 1)
        self.assertEqual(literature[0].provider, expected_provider)
        self.assertEqual(literature[0].status, "SUCCESS")
        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))
        self.assertEqual([item["provider"] for item in layer.provenance()
                          if item["capability"] == "literature.search"],
                         [expected_provider])


# --- C — wrong evidence -----------------------------------------------------


class ScenarioCWrongEvidence(unittest.TestCase):
    """Evidence that is wrong in shape, and evidence that is wrong on disk."""

    MALFORMED_CASES = (
        ("absolute path",
         {"id": "ev-marker-a", "path": "/qimen-outside/secret.json"},
         "/qimen-outside/secret.json"),
        ("traversal",
         {"id": "ev-marker-b", "path": "../qimen-outside/secret.json"},
         "../qimen-outside/secret.json"),
        ("declared size without a digest",
         {"id": "ev-marker-c", "path": "evidence/literature.json", "size_bytes": 12},
         "ev-marker-c"),
    )

    def test_c1_a_malformed_reference_becomes_invalid_evidence_and_never_delivers(self):
        for label, reference, marker in self.MALFORMED_CASES:
            with self.subTest(case=label):
                invoker = ScriptedInvoker(NATURE, {"literature.search": [
                    {"status": "SUCCESS", "evidence": [reference]}]})
                engine, layer, _ = build_runtime(invokers={NATURE: invoker})
                result = engine.run()

                observation = result.observations[0]
                self.assertEqual(observation.step_id, "literature.search")
                self.assertEqual(observation.status, "INVALID_EVIDENCE")
                self.assertFalse(observation.verified)
                self.assertEqual(observation.rationale, "provider status INVALID_EVIDENCE")
                self.assertIn("REFERENCE_", observation.error)
                self.assertEqual(observation.evidence_ids, ())

                # the producer's own claim is preserved for the audit, and refused
                first_call = layer.provenance()[0]
                self.assertEqual(first_call["reported_status"], "SUCCESS")
                self.assertEqual(first_call["status"], "INVALID_EVIDENCE")

                # the step is not passed and carries no evidence
                self.assertNotEqual(result.plan.steps["literature.search"].status, "PASSED")
                self.assertEqual(result.plan.steps["literature.search"].evidence, [])
                self.assertEqual(decisions_for(result, "literature.search"), ["REPLAN", "REPLAN", "STOP"])

                # nothing downstream ran, and the run blocks instead of delivering
                self.assertEqual(result.completed_steps, [])
                self.assertEqual(observations_for(result, "delivery.staging"), [])
                self.assertEqual(result.plan.steps["delivery.staging"].evidence, [])
                self.assertEqual(result.state, "BLOCKED")
                self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")
                self.assertTrue(any("previous literature evidence was invalid" in item
                                    for item in result.plan.steps["literature.search"]
                                    .decision_rationale))

                # the refused reference appears nowhere in the recorded run
                self.assertNotIn(marker, json.dumps(result.to_dict()))
                self.assertNotIn(marker, json.dumps(engine.memory.to_dict()))

    def test_c2_a_declared_sha256_contradicting_the_file_on_disk_never_reaches_delivery(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            registered = grounded_reference(
                project, "evidence/literature.json", b"the bytes QIMEN registered", "ev-literature")
            contradicted = dict(registered, sha256=hashlib.sha256(b"other bytes").hexdigest())
            self.assertNotEqual(contradicted["sha256"], registered["sha256"])
            self.assertEqual(
                hashlib.sha256((project / "evidence/literature.json").read_bytes()).hexdigest(),
                registered["sha256"],
                "the file on disk is the registered one; the declaration is the liar")

            # QIMEN's own gate re-reads the bytes and refuses the contradiction
            self.assertEqual(
                reference_integrity(project, {"evidence": [contradicted], "artifacts": []}),
                ["REFERENCE_HASH_MISMATCH:evidence/literature.json"])

            invoker = IntegrityCheckedInvoker(NATURE, project, contradicted, "literature.search")
            engine, _, _ = build_runtime(invokers={NATURE: invoker})
            result = engine.run()

            self.assertEqual(invoker.gate_findings,
                             ["REFERENCE_HASH_MISMATCH:evidence/literature.json"])
            self.assertEqual(invoker.calls, 3, "initial attempt plus both allowed plan revisions")

            observation = result.observations[0]
            self.assertEqual(observation.status, "INVALID_EVIDENCE")
            self.assertFalse(observation.verified)
            self.assertIn("REFERENCE_HASH_MISMATCH", observation.error)

            # the step is not passed, the delivery step never ran, the run blocked
            self.assertNotEqual(result.plan.steps["literature.search"].status, "PASSED")
            self.assertEqual(result.completed_steps, [])
            self.assertEqual(observations_for(result, "delivery.staging"), [])
            self.assertEqual(result.plan.steps["delivery.staging"].evidence, [])
            self.assertNotEqual(result.state, "COMPLETED")
            self.assertEqual(result.state, "BLOCKED")
            self.assertNotIn(contradicted["sha256"], json.dumps(result.to_dict()))
            self.assertNotIn(contradicted["sha256"], json.dumps(engine.memory.to_dict()))

    def test_c3_the_structural_layer_alone_accepts_a_contradicted_sha256(self):
        """Where integrity is *not* decided — pinned down as a documented boundary.

        ``ProviderInvocationLayer`` checks the shape of a reference, not the bytes
        behind it: ``contracts.handoff.reference_integrity`` owns that question, so
        a producer adapter that never calls it is trusted with a declared digest.
        This test fails if the layer ever starts verifying digests, which is the
        signal that scenario C can be simplified.
        """
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            registered = grounded_reference(
                project, "evidence/literature.json", b"registered bytes", "ev-literature")
            contradicted = dict(registered, sha256=hashlib.sha256(b"different bytes").hexdigest())

            engine, layer, _ = build_runtime()
            layer.register_invoker(ScriptedInvoker(NATURE, {"literature.search": [
                {"status": "SUCCESS", "evidence": [contradicted]}]}))
            sole = layer.invoke(CapabilityRequest(
                capability="literature.search", step_id="literature.search"))

            self.assertEqual(sole.status, "SUCCESS")
            self.assertEqual(sole.evidence[0]["sha256"], contradicted["sha256"])
            self.assertNotEqual(sole.evidence[0]["sha256"], registered["sha256"])


# --- D — experiment failure -------------------------------------------------


class ScenarioDExperimentFailure(unittest.TestCase):
    """An experiment that does not meet its declared threshold."""

    def _failing_run(self):
        invoker = ScriptedInvoker(
            EXPERIMENT, {"experiment.evidence": [successful("experiment.evidence")]})
        engine, layer, _ = build_runtime(
            invokers={EXPERIMENT: invoker}, step_inputs=dict(FAILING_STEP_INPUTS))
        return engine, invoker, engine.run()

    def test_d1_a_below_threshold_experiment_is_never_passed_or_claimed_as_completed(self):
        engine, invoker, result = self._failing_run()
        attempts = observations_for(result, "experiment.evidence")

        self.assertEqual(len(attempts), 3)
        for observation in attempts:
            self.assertEqual(observation.status, "SUCCESS",
                             "the provider claimed success on every attempt")
            self.assertFalse(observation.verified)
            self.assertEqual(observation.rationale, "metric 0.5 < threshold 0.9")

        self.assertNotEqual(result.plan.steps["experiment.evidence"].status, "PASSED")
        self.assertNotIn("experiment.evidence", result.completed_steps)
        self.assertNotIn("review.findings", result.completed_steps)
        self.assertNotIn("delivery.staging", result.completed_steps)

        # The last allowed revision ran and still failed verification.
        self.assertEqual(engine.plan.steps["experiment.evidence"].status, "BLOCKED")

        # an honest final state, not COMPLETED with an unsupported claim
        self.assertNotEqual(result.state, "COMPLETED")
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")
        self.assertEqual(result.completed_steps, ["literature.search"])
        self.assertEqual(result.human_required, [])

    def test_d2_repeated_failure_escalates_instead_of_retrying_identically(self):
        engine, invoker, result = self._failing_run()

        # Each permitted plan revision runs once; there is no blind RETRY.
        self.assertEqual(decisions_for(result, "experiment.evidence"), ["REPLAN", "REPLAN", "STOP"])
        self.assertEqual(invoker.calls.count("experiment.evidence"), 3)

        # All failures were recorded with the verifier's reason, not hidden
        failures = engine.memory.failed_attempts_for("experiment.evidence")
        self.assertEqual(len(failures), 3)
        for record in failures:
            self.assertEqual(record["status"], "SUCCESS")
            self.assertEqual(record["error"], "metric 0.5 < threshold 0.9")

        # escalation ran to the replan budget, which is what stopped the run
        self.assertEqual(result.replans, 2)
        self.assertEqual(result.replans, engine.max_replans)
        self.assertEqual(engine.plan.revision, 3)
        self.assertEqual(engine.plan.parent_revision, 2)
        self.assertEqual(engine.machine.reason_for("BLOCKED"), "replan budget exhausted")
        engine.machine.assert_history_consistent()

        # The final revision retains its diagnosis and the exhausted-budget stop.
        self.assertEqual(engine.plan.steps["experiment.evidence"].status, "BLOCKED")
        self.assertTrue(any("did not meet the verification threshold (attempt 2)" in item
                            for item in engine.plan.steps["experiment.evidence"]
                            .decision_rationale))


# --- E — ambiguity ----------------------------------------------------------


class ScenarioEAmbiguityEscalation(unittest.TestCase):
    """An open ambiguity is a wait for authority, not a dead end."""

    AUTHOR_DECISION = "author-decision-0007"

    def _gate_invoker(self) -> ScriptedInvoker:
        return ScriptedInvoker(AUTHOR_GATE, {"human.decision": [successful("human.decision")]})

    def _declarations(self) -> dict[str, tuple[str, ...]]:
        declarations = dict(BASE_DECLARATIONS)
        declarations[AUTHOR_GATE] = ("human.decision",)
        return declarations

    def _parked(self):
        gate = self._gate_invoker()
        engine, layer, _ = build_runtime(
            declarations=self._declarations(), invokers={AUTHOR_GATE: gate})
        result = engine.run(knowledge={"ambiguity_open": True})
        return engine, layer, gate, result

    def _resume(self, memory: RunMemory, approvals: Mapping[str, str], gate: ScriptedInvoker):
        return build_runtime(declarations=self._declarations(), invokers={AUTHOR_GATE: gate},
                             memory=memory, approvals=approvals)

    def test_e1_an_open_ambiguity_stops_the_run_at_needs_human(self):
        engine, layer, gate, result = self._parked()

        self.assertEqual(result.state, "NEEDS_HUMAN")
        self.assertEqual(result.stop_reason, "HUMAN_GATE:" + AMBIGUITY_STEP)
        self.assertEqual(result.human_required, [AMBIGUITY_STEP])
        self.assertNotEqual(result.state, "COMPLETED")
        self.assertEqual(result.completed_steps, [])
        self.assertEqual(result.observations, [])

        gate_step = result.plan.steps[AMBIGUITY_STEP]
        self.assertTrue(gate_step.human_gate)
        self.assertEqual(gate_step.capability, "human.decision")
        self.assertEqual(gate_step.status, "NEEDS_HUMAN")
        self.assertEqual(decisions_for(result, AMBIGUITY_STEP), ["NEEDS_HUMAN"])
        self.assertEqual(result.decisions[-1]["rationale"],
                         f"{AMBIGUITY_STEP} carries a human gate and no approval was supplied")

        # the ambiguity blocks exactly the capabilities that would have to guess
        for capability in ("paper.content", "experiment.evidence"):
            self.assertIn(AMBIGUITY_STEP, result.plan.steps[capability].dependencies)

        engine.machine.assert_history_consistent()
        self.assertEqual(engine.machine.states_visited(), ["PLANNING", "READY", "NEEDS_HUMAN"])

        # never self-approved: the gated capability was never even invoked
        self.assertEqual(gate.calls, [])
        self.assertEqual(list(layer.provenance()), [])

    def test_e2_a_provider_can_never_approve_the_gate_because_it_is_never_asked(self):
        engine, _, gate, _ = self._parked()

        step = engine.memory.current_plan().steps[AMBIGUITY_STEP]
        self.assertEqual(step.status, "NEEDS_HUMAN")
        self.assertEqual(gate.calls, [])
        self.assertEqual(list(engine.memory.provider_results), [])

    def test_e3_only_the_parked_steps_own_approval_reopens_it(self):
        engine, _, gate, first = self._parked()
        memory = engine.memory

        resumed, _, _ = self._resume(memory, {DELIVERY_STEP: DELIVERY_APPROVAL}, gate)
        second = resumed.run()

        # an approval for another step is not an approval for this one
        self.assertNotEqual(second.state, "COMPLETED")
        self.assertEqual(second.state, "BLOCKED")
        self.assertEqual(second.stop_reason, "NO_READY_STEP")
        self.assertEqual(second.human_required, [AMBIGUITY_STEP])
        self.assertEqual(second.plan.steps[AMBIGUITY_STEP].status, "NEEDS_HUMAN")
        self.assertNotIn(AMBIGUITY_STEP, second.completed_steps)
        self.assertNotIn(DELIVERY_STEP, second.completed_steps)
        self.assertEqual(gate.calls, [])

        # the ambiguity does not stop the literature sweep; it stops the two steps
        # that would have to *interpret* the ambiguity
        self.assertEqual([item.step_id for item in second.observations], ["literature.search"])
        for capability in ("paper.content", "experiment.evidence"):
            self.assertNotIn(capability, second.completed_steps)
        self.assertEqual(first.human_required, [AMBIGUITY_STEP])
        resumed.machine.assert_history_consistent()

    def test_e4_the_same_memory_resumed_with_the_human_decision_completes(self):
        engine, _, gate, first = self._parked()
        memory = engine.memory
        self.assertEqual(first.state, "NEEDS_HUMAN")

        approvals = {AMBIGUITY_STEP: self.AUTHOR_DECISION, DELIVERY_STEP: DELIVERY_APPROVAL}
        answered, _, _ = self._resume(memory, approvals, gate)
        result = answered.run()

        self.assertEqual(result.state, "COMPLETED")
        self.assertEqual(result.stop_reason, "all steps passed")
        self.assertEqual(result.human_required, [])
        self.assertEqual(result.completed_steps, sorted(result.plan.steps))
        self.assertEqual(result.plan.steps[AMBIGUITY_STEP].status, "PASSED")
        self.assertEqual(len(memory.plans), 1, "the resumed run continued the recorded plan")
        self.assertEqual(result.plan.revision, 1)

        # the parked step was re-opened by the approval, and that is recorded
        self.assertIn(f"human approval {self.AUTHOR_DECISION} supplied",
                      result.plan.steps[AMBIGUITY_STEP].decision_rationale)
        self.assertEqual(gate.calls, ["human.decision"])

        # the provider said SUCCESS; the *approval* is what the verifier accepted
        gate_observation = observations_for(result, AMBIGUITY_STEP)[0]
        self.assertEqual((gate_observation.provider, gate_observation.status),
                         (AUTHOR_GATE, "SUCCESS"))
        self.assertTrue(gate_observation.verified)
        self.assertEqual(gate_observation.rationale, "human approval present")
        self.assertEqual(decisions_for(result, AMBIGUITY_STEP), ["CONTINUE"])
        answered.machine.assert_history_consistent()


# --- F — budget exhaustion --------------------------------------------------


class ScenarioFBudgetExhaustion(unittest.TestCase):
    """Every ceiling stops the run, and no-gain work is cut off."""

    def test_f1_max_steps_stops_the_run_with_a_machine_readable_reason(self):
        engine, layer, _ = build_runtime(budget=Budget(max_steps=2))
        result = engine.run()

        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "BUDGET_EXCEEDED:max_steps")
        self.assertEqual(engine.machine.reason_for("BLOCKED"), "BUDGET_EXCEEDED:max_steps")
        self.assertEqual(engine.steps_executed, 2)
        self.assertEqual(len(result.observations), 2)
        self.assertEqual(len(result.completed_steps), 2)
        self.assertEqual(result.cost_report["totals"]["invocations"], 2)
        self.assertEqual([item["capability"] for item in layer.provenance()],
                         ["literature.search", "experiment.evidence"])

    def test_f2_max_invocations_blocks_the_next_step_and_bounds_the_call_count(self):
        """``max_invocations=N`` buys exactly ``N`` calls and then stops.

        Regression: the ceiling used to be breached only when usage was strictly
        above it, so a ceiling of ``N`` actually spent ``N + 1`` -- the budget
        under-counted its own overspend.  ``check_budget`` now refuses at the
        ceiling, which is the rule the runtime already applied to ``max_steps``.
        """
        for ceiling in (1, 2, 3):
            with self.subTest(ceiling=ceiling):
                engine, layer, _ = build_runtime(
                    budget=Budget(max_steps=50, max_invocations=ceiling))
                result = engine.run()
                spent = engine.ledger.total_cost().invocations

                self.assertEqual(result.state, "BLOCKED")
                self.assertEqual(result.stop_reason, "BUDGET_EXCEEDED:max_invocations")
                self.assertEqual(engine.machine.reason_for("BLOCKED"),
                                 "BUDGET_EXCEEDED:max_invocations")
                self.assertEqual(spent, ceiling)
                self.assertEqual(spent, len(result.observations))
                self.assertEqual(spent, len(layer.provenance()))
                self.assertNotIn("COMPLETED", engine.machine.states_visited())

    def test_f3_replan_budget_exhaustion_blocks_with_replan_budget_exhausted(self):
        invoker = ScriptedInvoker(
            NATURE, {"literature.search": [{"status": "SUCCESS", "evidence": []}]})
        engine, _, _ = build_runtime(invokers={NATURE: invoker})
        result = engine.run()

        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")
        self.assertEqual(engine.machine.reason_for("BLOCKED"), "replan budget exhausted")
        self.assertEqual(result.replans, engine.max_replans)
        self.assertEqual(engine.plan.revision, 3)
        self.assertEqual(invoker.calls, ["literature.search"] * 3)
        self.assertEqual(len(result.observations), 3)
        self.assertEqual(decisions_for(result, "literature.search"), ["REPLAN", "REPLAN", "STOP"])

        # The exhausted step is blocked and the stop reason names the budget.
        self.assertEqual(result.completed_steps, [])
        self.assertEqual(result.blocked_steps, ["literature.search"])
        self.assertEqual(result.human_required, [])

    def test_f4_repeated_no_gain_execution_is_a_low_value_loop_and_the_run_stops(self):
        invoker = ScriptedInvoker(
            EXPERIMENT, {"experiment.evidence": [successful("experiment.evidence")]})
        engine, _, _ = build_runtime(
            invokers={EXPERIMENT: invoker}, step_inputs=dict(FAILING_STEP_INPUTS))
        result = engine.run()
        ledger = engine.ledger

        self.assertTrue(ledger.low_value_loops())
        self.assertEqual(ledger.low_value_loops(), {"experiment.evidence": 2})
        self.assertTrue(ledger.is_low_value_loop("experiment.evidence"))
        self.assertEqual(ledger.low_value_loop_steps(), ("experiment.evidence",))
        self.assertEqual(ledger.cost_without_gain("experiment.evidence"), 3)
        self.assertEqual(ledger.no_gain_streak("experiment.evidence"), 3)
        self.assertFalse(ledger.is_low_value_loop("literature.search"))
        self.assertEqual(ledger.cost_without_gain("literature.search"), 0)

        # the detection reached the audit report the run returns
        self.assertEqual(result.cost_report["low_value_loops"], {"experiment.evidence": 2})
        self.assertEqual(result.cost_report["low_value_loop_steps"], ["experiment.evidence"])
        self.assertEqual(result.cost_report["totals"]["cost_without_gain"], 3)
        self.assertTrue(result.cost_report["steps"]["experiment.evidence"]["low_value_loop"])

        # One literature call and three experiment attempts consume both revisions.
        self.assertEqual(ledger.total_cost().invocations, 4)
        self.assertEqual(len(observations_for(result, "experiment.evidence")), 3)
        self.assertEqual(result.state, "BLOCKED")

    def test_f5_a_retrying_step_that_never_gains_is_also_cut_off(self):
        invoker = ScriptedInvoker(
            NATURE, {"literature.search": [{"status": "ERROR", "error": "SAME_FAILURE"}]})
        engine, _, _ = build_runtime(invokers={NATURE: invoker})
        result = engine.run()

        decisions = decisions_for(result, "literature.search")
        self.assertEqual(decisions.count("RETRY"), 1, "no second identical retry")
        self.assertIn("REPLAN", decisions)
        self.assertEqual(invoker.calls, ["literature.search"] * 4)
        self.assertNotEqual(result.state, "COMPLETED")
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")

        # every attempt was charged as cost without gain, and the loop was detected
        self.assertEqual(engine.ledger.cost_without_gain("literature.search"), 4)
        self.assertEqual(engine.ledger.low_value_loops(), {"literature.search": 3})
        self.assertTrue(engine.ledger.is_low_value_loop("literature.search"))
        self.assertEqual(engine.ledger.total_cost().invocations, 4)


class RuntimeDefectFindings(unittest.TestCase):
    """Two defects these scenarios found.  Both are fixed; these are the regressions.

    The scenarios were written against the contract, and two of them failed
    against the runtime as it stood.  Neither failure was absorbed by weakening a
    scenario: each was reduced to a minimal reproduction here, the runtime was
    corrected, and the reproductions now pass and stay in the suite.  Nothing here
    is skipped, weakened or swallowed -- if either defect returns, this class fails.
    """

    AUTHOR_DECISION = "author-decision-0009"

    def test_g1_a_stopped_run_returns_the_plan_in_force_not_a_stale_revision(self):
        """``RunResult.plan`` was one revision behind when the replan budget stopped the run.

        ``AgentRuntime.run`` holds the plan twice: in ``self.plan`` and in a
        loop-local ``plan`` alias.  The replan-budget exit happens *after* ``_act``
        replaced ``self.plan`` with the new revision, and ``_result`` was built from
        the alias, so the plan handed to the caller was the one from before the last
        replan -- it still showed the failing step as ``RUNNING`` although the run
        was over, and working memory recorded a revision the result did not mention.
        Fixed: ``run()`` reports ``self.plan``.
        """
        invoker = ScriptedInvoker(
            NATURE, {"literature.search": [{"status": "SUCCESS", "evidence": []}]})
        engine, _, _ = build_runtime(invokers={NATURE: invoker})
        result = engine.run()

        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.stop_reason, "REPLAN_BUDGET_EXHAUSTED")
        self.assertEqual(engine.plan.revision, 3)
        in_flight = sorted(step_id for step_id, step in result.plan.steps.items()
                           if step.status == "RUNNING")
        self.assertEqual(in_flight, [],
                         "the run is over; no step of the plan it returns may be RUNNING")
        self.assertEqual(result.plan.revision, engine.plan.revision,
                         "RunResult.plan is not the plan in force")
        self.assertEqual(result.plan.to_dict(), engine.plan.to_dict())

    def test_g2_a_resumed_run_records_each_step_transition_once(self):
        """A resumed run appended every rationale and every evidence row twice.

        On the resume path ``AgentRuntime.run`` adopted ``RunMemory.current_plan()``
        itself, so the runtime's plan and the memory's plan were the same object;
        ``_set_step_status`` then wrote the status on that object *and* mirrored it
        through ``RunMemory.set_step_status``, which appends the rationale and
        extends ``evidence``/``artifacts`` on that same object a second time.
        Fixed: the resume path takes ``Plan.from_dict(current_plan().to_dict())``,
        so the runtime's in-flight view and memory's durable copy stay separate.
        """
        declarations = dict(BASE_DECLARATIONS)
        declarations[AUTHOR_GATE] = ("human.decision",)
        approvals = {AMBIGUITY_STEP: self.AUTHOR_DECISION, DELIVERY_STEP: DELIVERY_APPROVAL}

        gate = ScriptedInvoker(AUTHOR_GATE, {"human.decision": [successful("human.decision")]})
        parked, _, _ = build_runtime(declarations=declarations, invokers={AUTHOR_GATE: gate})
        first = parked.run(knowledge={"ambiguity_open": True})
        self.assertEqual(first.state, "NEEDS_HUMAN")

        resumed, _, _ = build_runtime(declarations=declarations, invokers={AUTHOR_GATE: gate},
                                      memory=parked.memory, approvals=approvals)
        result = resumed.run()
        self.assertEqual(result.state, "COMPLETED")

        reopenings = [item for item in result.plan.steps[AMBIGUITY_STEP].decision_rationale
                      if item == f"human approval {self.AUTHOR_DECISION} supplied"]
        self.assertEqual(len(reopenings), 1,
                         "the reopening was recorded once per write path, not once")
        rows = result.plan.steps["paper.content"].evidence
        distinct = {json.dumps(row, sort_keys=True) for row in rows}
        self.assertEqual(len(rows), len(distinct),
                         "a resumed run recorded the same evidence reference twice")


if __name__ == "__main__":
    unittest.main()
