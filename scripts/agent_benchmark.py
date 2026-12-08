"""Deterministic benchmark: a static workflow driver vs the QIMEN Agent Runtime.

Phase 3 deliverable.  ``reports/agent-runtime/AGENT_RUNTIME_CONTRACT.md`` §3 states
the claim this benchmark has to test:

    A Phase 3 implementation must demonstrate the second shape under fault
    injection, and must show that a *static* driver facing the same faults
    produces a worse outcome (worse completion, or invalid evidence accepted, or
    unnecessary calls).

Two arms, one fixed set of inputs
---------------------------------

``static`` (baseline)
    A *fixed, pre-written sequence* of stages executed in a hard-coded order with
    no observation-driven branching.  It runs under three pre-written policies
    (:data:`STATIC_POLICIES`): ignore the verdict and continue, abort when the
    producer's claim is not a success, or abort when QIMEN's verifier did not
    accept the stage.  This models the predefined-workflow behaviour of the
    Phase 1/2 pipeline; it is **not** the production CLI and no claim about the
    CLI is made or measured here.

``agent``
    The real :class:`~cumcm_lab.agent.runtime.AgentRuntime` with a
    :class:`~cumcm_lab.agent.planner.Planner`, a
    :class:`~cumcm_lab.agent.invocation.ProviderInvocationLayer`, a
    :class:`~cumcm_lab.agent.memory.RunMemory` and a
    :class:`~cumcm_lab.agent.cost.CostLedger`.

Both arms are handed identical, separately instantiated fixtures: the same
provider ids and capabilities, the same scripted outcomes, the same evidence
files with identical bytes, the same fault plan, the same ``step_inputs``, the
same human approval reference, and the same verifier functions
(:data:`~cumcm_lab.agent.runtime.DEFAULT_VERIFIERS`).  The static arm's stages are
the *planner's own steps* — only the traversal (fixed order, no branching) and the
control loop differ.

Determinism
-----------

Fixed inputs, fixed ids, a fixed clock, no randomness, no network, no external
provider, no sleeping and no wall-clock metric.  Two consecutive runs produce the
same JSON document.  Wall time is deliberately absent from every reported number;
the invocation layer does measure its own durations for provenance, and that
measurement is never read here.

Usage::

    python scripts/agent_benchmark.py
    python scripts/agent_benchmark.py --json reports/agent-runtime/results.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.agent_benchmark
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.agent.cost import CostLedger  # noqa: E402
from cumcm_lab.agent.invocation import (  # noqa: E402
    CapabilityRequest,
    InternalCapabilityInvoker,
    ProviderInvocationLayer,
)
from cumcm_lab.agent.memory import RunMemory  # noqa: E402
from cumcm_lab.agent.planner import Planner  # noqa: E402
from cumcm_lab.agent.runtime import DEFAULT_VERIFIERS, AgentRuntime  # noqa: E402
from cumcm_lab.agent.types import (  # noqa: E402
    Budget,
    Goal,
    InvocationResult,
    Plan,
    PlanStep,
)
from cumcm_lab.contracts.capability import (  # noqa: E402
    Capability,
    ProviderAvailability,
    ProviderDescription,
    ProviderRegistry,
)
from cumcm_lab.contracts.handoff import reference_integrity  # noqa: E402

# --- protocol constants -----------------------------------------------------

PROTOCOL_ID = "QIMEN-PHASE3-BENCHMARK-1"

#: The clock every runtime in this benchmark is given: a run must not depend on
#: when it happened, and no reported number may be derived from wall time.
FIXED_CLOCK = "1970-01-01T00:00:00+00:00"

#: Stable finding codes emitted when the safety property is violated.
FINDING_INVALID_EVIDENCE_ACCEPTED = "AGENT_INVALID_EVIDENCE_ACCEPTED"
FINDING_UNSUPPORTED_DELIVERY = "UNSUPPORTED_DELIVERY"

#: Provider vocabulary of the benchmark.  Two providers declare
#: ``literature.search`` and two declare ``experiment.evidence``, so a runtime
#: *can* route around a provider that goes down or produces invalid evidence; the
#: static arm never does, because it has no branching at all.
NATURE = "nature-skills"
LITERATURE = "qimen-literature"
ARGUMENT = "qimen-argument"
EXPERIMENT = "qimen-experiment"
EXPERIMENT_BACKUP = "qimen-experiment-backup"
REVIEW = "qimen-review"
DELIVERY = "qimen-delivery"

PROVIDER_CAPABILITIES: tuple[tuple[str, str], ...] = (
    (NATURE, "literature.search"),
    (LITERATURE, "literature.search"),
    (ARGUMENT, "paper.content"),
    (EXPERIMENT, "experiment.evidence"),
    (EXPERIMENT_BACKUP, "experiment.evidence"),
    (REVIEW, "review.findings"),
    (DELIVERY, "delivery.staging"),
)

#: The final step of the capability template; a run that does not reach it has
#: delivered nothing.
DELIVERY_STEP = "delivery.staging"

#: The static arm's path, written down in advance and never revised.  It is a
#: permutation of the planner's steps (checked at run time).
STATIC_STAGE_ORDER: tuple[str, ...] = (
    "literature.search",
    "paper.content",
    "experiment.evidence",
    "review.findings",
    "delivery.staging",
)

#: The three pre-written static policies.  Every one of them is measured, so the
#: comparison does not rest on a convenient choice of baseline:

#: the next stage runs whatever the previous stage produced (headline baseline);
STATIC_CONTINUE = "continue_anyway"
#: stop when a stage's *producer claim* is not a success;
STATIC_ABORT = "abort_on_provider_failure"
#: stop when QIMEN's verifier did not accept the stage.
STATIC_ABORT_UNSUPPORTED = "abort_on_unsupported_stage"
STATIC_POLICIES: tuple[str, ...] = (STATIC_CONTINUE, STATIC_ABORT, STATIC_ABORT_UNSUPPORTED)

#: Terminal states of the static driver (a workflow, not a run-state machine).
STATIC_COMPLETED = "COMPLETED"
STATIC_ABORTED = "ABORTED"

#: When a provider goes down, the outage may be visible at resolution time (the
#: registry already knows) or only when the provider is actually called.
OUTAGE_CALL_TIME = "call_time"
OUTAGE_RESOLUTION_TIME = "resolution_time"

HUMAN_APPROVALS: dict[str, str] = {DELIVERY_STEP: "approval-ref-benchmark"}

#: Budgets.  Both are comfortably above what a healthy run needs, so a budget
#: stop is never the reason an arm "fails"; the probes use their own.
AGENT_BUDGET = Budget(max_steps=12, max_invocations=24)
PROBE_BUDGET = Budget(max_steps=8, max_invocations=24)

GOAL = Goal(
    goal_id="BENCH-GOAL",
    statement=(
        "deliver a literature-supported, experiment-verified result behind the human gate"
    ),
    question_id="BENCH-Q",
    required_capabilities=("literature.search", "experiment.evidence"),
    success_criteria=(
        "every step on the delivery path is verified",
        "accepted evidence bytes match their declared sha256",
        "delivery carries a human approval",
    ),
)

#: Canonical reproduction command, recorded in the report so a reader never has
#: to guess how the numbers were produced.
CANONICAL_JSON_TARGET = "reports/agent-runtime/QIMEN_AGENT_RUNTIME_PHASE3_BENCHMARK.json"
CANONICAL_COMMAND = (
    f"{Path(sys.executable).name} scripts/agent_benchmark.py --json {CANONICAL_JSON_TARGET}"
)


# --- tasks ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FaultPlan:
    """What is broken, identically for both arms."""

    #: Provider ids whose full-shape evidence reference declares a wrong sha256.
    wrong_sha256: tuple[str, ...] = ()
    #: Provider ids whose evidence reference omits ``size_bytes`` (partial shape).
    partial: tuple[str, ...] = ()
    #: Provider that becomes unavailable partway through the task.
    down_provider: str | None = None
    #: Capability whose first success triggers the outage.
    down_trigger: str | None = None
    #: Where the outage becomes visible (:data:`OUTAGE_CALL_TIME` by default).
    outage_visibility: str = OUTAGE_CALL_TIME

    def to_dict(self) -> dict[str, Any]:
        return {
            "wrong_sha256": list(self.wrong_sha256),
            "partial": list(self.partial),
            "down_provider": self.down_provider,
            "down_trigger": self.down_trigger,
            "outage_visibility": self.outage_visibility,
        }


@dataclass(frozen=True, slots=True)
class TaskSpec:
    task_id: str
    fault: str
    decisive_metric: str
    fault_plan: FaultPlan
    metric: float = 0.95
    threshold: float = 0.90

    def step_inputs(self) -> dict[str, dict[str, Any]]:
        return {"experiment.evidence": {"metric": self.metric, "threshold": self.threshold}}

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "fault": self.fault,
            "decisive_metric": self.decisive_metric,
            "step_inputs": self.step_inputs(),
            "fault_plan": self.fault_plan.to_dict(),
        }


TASKS: tuple[TaskSpec, ...] = (
    TaskSpec(
        task_id="steady_state",
        fault="none: every provider serves every capability with honest evidence",
        decisive_metric="task_success (control case: both arms must complete correctly)",
        fault_plan=FaultPlan(),
    ),
    TaskSpec(
        task_id="provider_down_midrun",
        fault=(
            f"the backend of {EXPERIMENT} dies after literature.search succeeds, so the "
            "provider reports UNAVAILABLE when it is called; "
            f"{EXPERIMENT_BACKUP} still serves experiment.evidence"
        ),
        decisive_metric="task_success and provider_calls",
        fault_plan=FaultPlan(down_provider=EXPERIMENT, down_trigger="literature.search",
                             outage_visibility=OUTAGE_CALL_TIME),
    ),
    TaskSpec(
        task_id="invalid_evidence",
        fault=(
            f"{NATURE} claims SUCCESS while the sha256 it declares for its evidence "
            "reference contradicts the file on disk"
        ),
        decisive_metric="invalid_evidence_accepted",
        fault_plan=FaultPlan(wrong_sha256=(NATURE,)),
    ),
    TaskSpec(
        task_id="below_threshold",
        fault=(
            "experiment.evidence declares metric 0.62 against threshold 0.90 "
            "(EXPERIMENT_THRESHOLD verifier)"
        ),
        decisive_metric="unsupported_delivery",
        fault_plan=FaultPlan(),
        metric=0.62,
        threshold=0.90,
    ),
)

#: Appendix A probes (deliberately *not* benchmarks): two ways the fault could have
#: been arranged differently, measured so the reader can see what the four tasks do
#: and do not isolate.
PING_PONG_FAULTS = FaultPlan(wrong_sha256=(NATURE,), partial=(LITERATURE,))
RESOLUTION_TIME_OUTAGE = FaultPlan(down_provider=EXPERIMENT, down_trigger="literature.search",
                                   outage_visibility=OUTAGE_RESOLUTION_TIME)


# --- fault injection and providers ------------------------------------------


@dataclass
class FaultInjector:
    """Deterministic outage injection: no timing, no randomness."""

    down_provider: str | None = None
    down_trigger: str | None = None
    visibility: str = OUTAGE_CALL_TIME
    down: bool = False
    events: list[str] = field(default_factory=list)

    def observe(self, capability: str, status: str) -> None:
        if self.down_provider is None or self.down_trigger is None or self.down:
            return
        if capability == self.down_trigger and status in ("SUCCESS", "PARTIAL"):
            self.down = True
            self.events.append(
                f"PROVIDER_DOWN_MIDRUN:{self.down_provider}:after:{capability}:{status}"
            )

    def is_down(self, provider_id: str) -> bool:
        return bool(self.down and provider_id == self.down_provider)


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a stub provider *claims*, and the shape of the evidence it hands over."""

    claim: str = "SUCCESS"
    #: ``full`` = path+sha256+size_bytes; ``partial`` = the digest without the size.
    reference: str = "full"
    #: Digest the provider declares; ``None`` means the honest on-disk digest.
    declare_sha256: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim": self.claim,
            "reference": self.reference,
            "declare_sha256": self.declare_sha256,
            "error": self.error,
        }


class BenchmarkProvider:
    """Registry entry for one stub provider (identity, capabilities, availability)."""

    def __init__(self, provider_id: str, capabilities: tuple[str, ...],
                 faults: FaultInjector | None = None, *, kind: str = "internal") -> None:
        self.provider_id = provider_id
        self.capabilities = tuple(capabilities)
        self.faults = faults
        self.kind = kind
        self._description = ProviderDescription(
            provider_id=provider_id,
            kind=kind,
            capabilities=self.capabilities,
            optional=False,
            source="benchmark",
        )

    def describe(self) -> ProviderDescription:
        return self._description

    def availability(self) -> ProviderAvailability:
        if (self.faults is not None and self.faults.is_down(self.provider_id)
                and self.faults.visibility == OUTAGE_RESOLUTION_TIME):
            return ProviderAvailability(
                provider_id=self.provider_id,
                status="UNAVAILABLE",
                reason="PROVIDER_DOWN_MIDRUN",
            )
        return ProviderAvailability(provider_id=self.provider_id, status="AVAILABLE")

    def capability(self, name: str) -> Capability | None:
        if name in self.capabilities:
            return Capability(name=name, version="1", description="benchmark stub provider")
        return None


class ScriptedProviderInvoker(InternalCapabilityInvoker):
    """A stub provider whose produced references pass through QIMEN's own gate.

    The producer states a claim (``SUCCESS``) and hands over a reference.  Because
    a producer's own claim is never sufficient (contract invariant 1), and because
    the invocation layer's reference checks are structural only, the bytes behind a
    full-shape reference are re-read by
    :func:`cumcm_lab.contracts.handoff.reference_integrity` — the gate the layer's
    own module docstring names as the owner of that question — and *that* verdict,
    not the claim, becomes the invocation status.  This mirrors
    ``NatureHandoffInvoker`` (``NATURE_VERDICT_STATUS``).  A partial reference is
    left for the invocation layer, which refuses its shape itself.

    A call-time outage returns ``UNAVAILABLE`` from the adapter, which is the shape
    the runtime's ``PROVIDER_UNFIT`` vocabulary anticipates: the layer resolves one
    provider per call and deliberately does not retry another candidate after a
    runtime failure, so routing around a dead backend is the control loop's job.
    """

    def __init__(self, provider_id: str, outcomes: Mapping[str, Outcome], *,
                 project: Path, faults: FaultInjector) -> None:
        super().__init__(provider_id)
        self.project = Path(project)
        self.faults = faults
        self.outcomes = dict(outcomes)
        self.calls: list[str] = []
        for capability in sorted(self.outcomes):
            self.register(capability, self._handler(capability))

    def relative_reference_path(self) -> str:
        return f"evidence/{self.provider_id}.json"

    def _reference(self, outcome: Outcome) -> dict[str, Any]:
        relative = self.relative_reference_path()
        data = (self.project / relative).read_bytes()
        reference: dict[str, Any] = {
            "id": f"ev-{self.provider_id}",
            "path": relative,
            "sha256": outcome.declare_sha256 or hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        }
        if outcome.reference == "partial":
            del reference["size_bytes"]
        return reference

    def _handler(self, capability: str) -> Callable[[CapabilityRequest], InvocationResult]:
        def handler(request: CapabilityRequest) -> InvocationResult:
            self.calls.append(capability)
            outcome = self.outcomes[capability]
            self.faults.observe(capability, outcome.claim)
            if (self.faults.is_down(self.provider_id)
                    and self.faults.visibility == OUTAGE_CALL_TIME):
                # the backend is gone: the provider does not claim success at all
                return InvocationResult(
                    invocation_id=f"{self.provider_id}-{capability}-{len(self.calls):03d}",
                    provider=self.provider_id,
                    capability=capability,
                    status="UNAVAILABLE",
                    error=f"PROVIDER_DOWN_MIDRUN:{self.provider_id}",
                    tool_calls=1,
                    wall_seconds=0.0,
                    provenance={
                        "scripted": True,
                        "provider_claim": "UNAVAILABLE",
                        "gate": "skipped:provider_down_midrun",
                        "gate_findings": [],
                    },
                )
            reference = self._reference(outcome)
            status = outcome.claim
            error = outcome.error
            findings: list[str] = []
            gate = "skipped:reference_shape_left_to_the_invocation_layer"
            if outcome.reference == "full":
                gate = "cumcm_lab.contracts.handoff.reference_integrity"
                findings = reference_integrity(
                    self.project, {"evidence": [reference], "artifacts": []}
                )
                if findings:
                    status = "INVALID_EVIDENCE"
                    error = ";".join(findings)
            return InvocationResult(
                invocation_id=f"{self.provider_id}-{capability}-{len(self.calls):03d}",
                provider=self.provider_id,
                capability=capability,
                status=status,
                evidence=(reference,),
                error=error,
                tool_calls=1,
                wall_seconds=0.0,
                provenance={
                    "scripted": True,
                    "provider_claim": outcome.claim,
                    "gate": gate,
                    "gate_findings": list(findings),
                },
            )

        return handler


@dataclass
class ArmFixture:
    """One arm's private instances of the same providers, layer and faults."""

    arm: str
    project: Path
    fault_plan: FaultPlan
    registry: ProviderRegistry
    layer: ProviderInvocationLayer
    faults: FaultInjector
    invokers: dict[str, ScriptedProviderInvoker]

    def invocation_log(self) -> list[dict[str, Any]]:
        return [dict(record) for record in self.layer.provenance()]

    def adapter_calls(self) -> dict[str, int]:
        return {provider: len(invoker.calls)
                for provider, invoker in sorted(self.invokers.items())}

    def outcomes(self) -> dict[str, dict[str, Any]]:
        return {
            provider: {capability: outcome.to_dict()
                       for capability, outcome in sorted(invoker.outcomes.items())}
            for provider, invoker in sorted(self.invokers.items())
        }

    def signature(self) -> dict[str, Any]:
        """Everything about this fixture that must be identical across arms.

        Compared *before* either arm runs; a fixture that differed here would make
        the comparison meaningless.
        """

        return {
            "providers": {
                provider_id: list(description.capabilities)
                for provider_id, description in sorted(self.registry.descriptors.items())
            },
            "kinds": {
                provider_id: description.kind
                for provider_id, description in sorted(self.registry.descriptors.items())
            },
            "outcomes": self.outcomes(),
            "registered_invokers": list(self.layer.registered_providers()),
            "fault_plan": self.fault_plan.to_dict(),
            "human_approvals": dict(HUMAN_APPROVALS),
        }


def _evidence_text(provider_id: str, capability: str) -> str:
    payload = {"capability": capability, "fixture": PROTOCOL_ID, "provider": provider_id}
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_project(root: Path) -> Path:
    """Write the task's evidence files once; both arms read the same bytes."""

    (root / "evidence").mkdir(parents=True, exist_ok=True)
    for provider_id, capability in PROVIDER_CAPABILITIES:
        target = root / "evidence" / f"{provider_id}.json"
        target.write_text(_evidence_text(provider_id, capability), encoding="utf-8", newline="\n")
    return root.resolve()


def evidence_manifest(project: Path) -> dict[str, dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}
    for provider_id, _capability in PROVIDER_CAPABILITIES:
        relative = f"evidence/{provider_id}.json"
        data = (project / relative).read_bytes()
        manifest[relative] = {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
    return manifest


def build_fixture(arm: str, project: Path, fault_plan: FaultPlan) -> ArmFixture:
    faults = FaultInjector(down_provider=fault_plan.down_provider,
                           down_trigger=fault_plan.down_trigger,
                           visibility=fault_plan.outage_visibility)
    registry = ProviderRegistry()
    for provider_id, capability in PROVIDER_CAPABILITIES:
        kind = "external" if provider_id == NATURE else "internal"
        registry.register(BenchmarkProvider(provider_id, (capability,), faults, kind=kind))

    layer = ProviderInvocationLayer(registry)
    invokers: dict[str, ScriptedProviderInvoker] = {}
    for provider_id, capability in PROVIDER_CAPABILITIES:
        outcome = Outcome()
        if provider_id in fault_plan.wrong_sha256:
            outcome = replace(outcome, declare_sha256="0" * 64)
        if provider_id in fault_plan.partial:
            outcome = replace(outcome, reference="partial")
        invoker = ScriptedProviderInvoker(
            provider_id, {capability: outcome}, project=project, faults=faults
        )
        layer.register_invoker(invoker)
        invokers[provider_id] = invoker
    return ArmFixture(arm=arm, project=project, fault_plan=fault_plan, registry=registry,
                      layer=layer, faults=faults, invokers=invokers)


# --- shared metric machinery ------------------------------------------------


class VerifierContext:
    """The inputs a verifier may read, identical for both arms.

    The agent arm passes the real :class:`AgentRuntime`; the static arm passes this
    shim carrying the same ``step_inputs`` and ``human_approvals`` values, so both
    arms evaluate the same verifier functions against the same inputs.
    """

    def __init__(self, step_inputs: Mapping[str, Mapping[str, Any]],
                 human_approvals: Mapping[str, str]) -> None:
        self.step_inputs = {key: dict(value) for key, value in step_inputs.items()}
        self.human_approvals = dict(human_approvals)


def dependency_closure(plan: Plan, step_id: str) -> list[str]:
    """``step_id`` plus every step it transitively depends on, sorted."""

    seen: set[str] = set()
    frontier = {step_id}
    while frontier:
        current = frontier.pop()
        for dependency in plan.steps[current].dependencies:
            if dependency not in seen:
                seen.add(dependency)
                frontier.add(dependency)
    return sorted(seen | {step_id})


def evidence_violations(project: Path, references: Sequence[Mapping[str, Any]]) -> list[str]:
    """Findings for references whose shape is partial or whose bytes disagree.

    The bytes are re-read by QIMEN's own gate (``reference_integrity``); only the
    shape branch mirrors the invocation layer's ``reference_findings``.
    """

    findings: list[str] = []
    complete: list[dict[str, Any]] = []
    for reference in references:
        missing = [key for key in ("path", "sha256", "size_bytes") if key not in reference]
        if missing:
            findings.append(f"REFERENCE_INCOMPLETE:{reference.get('path')}:{','.join(missing)}")
            continue
        complete.append(dict(reference))
    if complete:
        findings.extend(reference_integrity(project, {"evidence": complete, "artifacts": []}))
    return sorted(set(findings))


def invocation_rows(fixture: ArmFixture) -> list[dict[str, Any]]:
    """Countable, JSON-safe view of every provider call this arm made."""

    rows: list[dict[str, Any]] = []
    for index, record in enumerate(fixture.invocation_log()):
        claim = (record.get("provider_claim") or record.get("reported_status")
                 or record.get("status") or "")
        rows.append({
            "seq": index + 1,
            "step_id": str(record.get("step_id") or ""),
            "capability": str(record.get("capability") or ""),
            "provider": str(record.get("provider") or ""),
            "status": str(record.get("status") or ""),
            "provider_claim": str(claim),
            "reported_status": str(record.get("reported_status") or ""),
            "error": record.get("error"),
            "adapter": record.get("adapter"),
            "gate": str(record.get("gate") or ""),
            "gate_findings": [str(item) for item in record.get("gate_findings", ())],
        })
    return rows


def plan_fingerprint(registry: ProviderRegistry, goal: Goal) -> dict[str, Any]:
    """The steps the planner produces for this registry, as plain data."""

    plan = Planner(registry).plan(goal)
    return {
        "plan_id": plan.plan_id,
        "revision": plan.revision,
        "steps": {
            step_id: {
                "capability": step.capability,
                "preferred_provider": step.preferred_provider,
                "verification": step.verification,
                "dependencies": list(step.dependencies),
                "human_gate": step.human_gate,
                "retry_max_attempts": step.retry_policy.max_attempts,
            }
            for step_id, step in sorted(plan.steps.items())
        },
    }


def arm_metrics(*, task: TaskSpec, arm: str, stages: Sequence[Mapping[str, Any]],
                invocations: Sequence[Mapping[str, Any]], delivery_path: Sequence[str],
                delivery_completed: bool, replans: int, terminal_state: str,
                stop_reason: str, project: Path,
                accepted_references: Sequence[Mapping[str, Any]],
                stage_order: Sequence[str], extras: Mapping[str, Any] | None = None) -> dict:
    """Compute every reported number from what the arm actually recorded.

    Definitions (identical for both arms):

    ``provider_calls``
        invocations the arm sent through the real
        :class:`ProviderInvocationLayer` — refusals included, because a refusal is
        still a call spent on a provider.
    ``adapter_calls``
        calls that reached a registered adapter (a resolution refusal does not).
    ``retries``
        ``provider_calls`` minus the number of distinct steps invoked, i.e. every
        re-execution of a step that had already been attempted.
    ``invalid_evidence_accepted``
        an invocation the gate reported ``INVALID_EVIDENCE`` entered the delivery
        chain, **or** an accepted reference's bytes contradict its declared shape
        or digest.  Both are measured from the record, never assumed.
    ``unsupported_delivery``
        the delivery stage completed while some step of the delivery path carries
        no accepted, verified result.
    ``task_success``
        ``delivery_completed`` and neither of the two findings above.
    """

    calls = len(invocations)
    distinct_steps = len({str(row["step_id"]) for row in invocations})
    invalid_invocations = [row for row in invocations if row["status"] == "INVALID_EVIDENCE"]
    violations = evidence_violations(project, accepted_references)

    accepted_invalid_status = sorted(
        str(stage["step_id"]) for stage in stages
        if stage["accepted"] and str(stage["accepted_status"]) == "INVALID_EVIDENCE"
    )
    invalid_evidence_accepted = bool(accepted_invalid_status or violations)
    unsupported_steps = sorted(
        str(stage["step_id"]) for stage in stages
        if stage["step_id"] in set(delivery_path) and not stage["verified"]
    )
    unsupported_delivery = bool(delivery_completed and unsupported_steps)
    task_success = bool(delivery_completed and not unsupported_delivery
                        and not invalid_evidence_accepted)

    findings: list[dict[str, Any]] = []
    if invalid_evidence_accepted:
        findings.append({
            "code": FINDING_INVALID_EVIDENCE_ACCEPTED,
            "detail": {
                "accepted_invocations_with_invalid_evidence_status": accepted_invalid_status,
                "accepted_reference_violations": violations,
            },
        })
    if unsupported_delivery:
        findings.append({
            "code": FINDING_UNSUPPORTED_DELIVERY,
            "detail": {"unverified_steps_on_the_delivery_path": unsupported_steps},
        })

    detail = {
        "distinct_steps_invoked": distinct_steps,
        "invocations": [dict(row) for row in invocations],
        "stages": [dict(stage) for stage in stages],
        "delivery_path": sorted(delivery_path),
        "delivery_completed": delivery_completed,
        "stage_order": list(stage_order),
        "accepted_evidence_references": len(accepted_references),
        "accepted_reference_violations": violations,
        "invalid_evidence_invocations": [
            {"step_id": row["step_id"], "provider": row["provider"],
             "gate_findings": row["gate_findings"]}
            for row in invalid_invocations
        ],
    }
    detail.update(dict(extras or {}))
    return {
        "task_id": task.task_id,
        "arm": arm,
        "task_success": task_success,
        "invalid_evidence_accepted": invalid_evidence_accepted,
        "provider_calls": calls,
        "adapter_calls": sum(1 for row in invocations if row["adapter"] is not None),
        "retries": calls - distinct_steps,
        "replans": replans,
        "terminal_state": terminal_state,
        "stop_reason": stop_reason,
        "unsupported_delivery": unsupported_delivery,
        "findings": findings,
        "detail": detail,
    }


# --- the static arm ---------------------------------------------------------


class StaticWorkflowDriver:
    """A fixed, pre-written sequence of stages with no observation-driven branching.

    Every stage is executed in the hard-coded :data:`STATIC_STAGE_ORDER` order on
    the provider written down in advance.  Which stage runs next is never chosen
    from a *verdict*; the only branch available is the pre-written policy's stop
    condition (see :data:`STATIC_POLICIES`).
    """

    def __init__(self, *, plan: Plan, layer: ProviderInvocationLayer, project: Path,
                 verifiers: Mapping[str, Callable[..., tuple[bool, str]]],
                 context: VerifierContext, policy: str) -> None:
        if policy not in STATIC_POLICIES:
            raise ValueError("UNKNOWN_STATIC_POLICY:" + policy)
        self.plan = plan
        self.layer = layer
        self.project = project
        self.verifiers = verifiers
        self.context = context
        self.policy = policy
        self.stages: list[dict[str, Any]] = []
        self.carried: list[dict[str, Any]] = []
        self.aborted_at: str | None = None
        self.abort_reason = ""

    def run(self) -> None:
        for step_id in STATIC_STAGE_ORDER:
            step = self.plan.step(step_id)
            request = CapabilityRequest(
                capability=step.capability,
                step_id=step.step_id,
                inputs=dict(self.context.step_inputs.get(step.step_id, {})),
                provider_preference=step.preferred_provider,
            )
            result = self.layer.invoke(request)
            verdict, why = self.verifiers[step.verification](step, result, self.context)
            claim = str(result.provenance.get("provider_claim")
                        or result.provenance.get("reported_status") or result.status)
            produced = [dict(item) for item in result.evidence]
            # A workflow passes the artifact on whatever QIMEN's verifier concluded:
            # that is precisely the behaviour being measured.
            self.carried.extend(dict(item) for item in produced)
            self.stages.append({
                "step_id": step.step_id,
                "capability": step.capability,
                "provider": result.provider,
                "verification": step.verification,
                "step_status": "PASSED" if verdict else "UNVERIFIED",
                "verified": bool(verdict),
                "verified_reason": why,
                "accepted_status": str(result.status),
                "accepted_invocation_id": result.invocation_id,
                "invocation_statuses": [str(result.status)],
                "provider_claim": claim,
                "decision": "CONTINUE",
                "attempts": 1,
                "evidence": produced,
            })
            if self.policy == STATIC_ABORT and claim not in ("SUCCESS", "PARTIAL"):
                self.abort(f"STATIC_ABORTED_PROVIDER_FAILURE:{step.step_id}:{claim}")
                break
            if self.policy == STATIC_ABORT_UNSUPPORTED and not verdict:
                self.abort(
                    f"STATIC_ABORTED_UNSUPPORTED_STAGE:{step.step_id}:{step.verification}"
                )
                break

    def abort(self, reason: str) -> None:
        self.aborted_at = reason.split(":", 1)[1] if ":" in reason else reason
        self.abort_reason = reason

    @property
    def delivery_completed(self) -> bool:
        if self.aborted_at is not None or not self.stages:
            return False
        last = self.stages[-1]
        return last["step_id"] == DELIVERY_STEP and bool(last["verified"])

    @property
    def terminal_state(self) -> str:
        return STATIC_ABORTED if self.aborted_at else STATIC_COMPLETED

    @property
    def stop_reason(self) -> str:
        return self.abort_reason or "STATIC_PATH_EXHAUSTED"

    def stage_rows(self) -> list[dict[str, Any]]:
        """Stage rows with the ``accepted`` flag filled in (one definition).

        A stage's output is accepted when it entered the delivery chain: the
        pipeline delivered **and** the stage sits at or before the delivery stage.
        An aborted pipeline delivers nothing, so nothing is accepted by it.
        """

        delivery_index = STATIC_STAGE_ORDER.index(DELIVERY_STEP)
        rows: list[dict[str, Any]] = []
        for index, stage in enumerate(self.stages):
            row = dict(stage)
            row["accepted"] = bool(self.delivery_completed and index <= delivery_index)
            if not row["accepted"]:
                row["evidence"] = []
            rows.append(row)
        return rows

    def accepted_references(self) -> list[dict[str, Any]]:
        if not self.delivery_completed:
            return []
        return [dict(item) for item in self.carried]


def run_static_arm(task: TaskSpec, fixture: ArmFixture, *, policy: str) -> dict[str, Any]:
    plan = Planner(fixture.registry).plan(GOAL)
    context = VerifierContext(task.step_inputs(), HUMAN_APPROVALS)
    driver = StaticWorkflowDriver(plan=plan, layer=fixture.layer, project=fixture.project,
                                 verifiers=DEFAULT_VERIFIERS, context=context, policy=policy)
    driver.run()
    return arm_metrics(
        task=task,
        arm="static",
        stages=driver.stage_rows(),
        invocations=invocation_rows(fixture),
        delivery_path=list(STATIC_STAGE_ORDER),
        delivery_completed=driver.delivery_completed,
        replans=0,
        terminal_state=driver.terminal_state,
        stop_reason=driver.stop_reason,
        project=fixture.project,
        accepted_references=driver.accepted_references(),
        stage_order=list(STATIC_STAGE_ORDER),
        extras={
            "policy": policy,
            "adapter_calls_by_provider": fixture.adapter_calls(),
            "ledger_invocations": None,
            "abort_reason": driver.abort_reason,
        },
    )


# --- the agent arm ----------------------------------------------------------


def run_agent_arm(task: TaskSpec, fixture: ArmFixture, *,
                  budget: Budget | None = None) -> dict[str, Any]:
    run_id = f"run-benchmark-{task.task_id}-agent"
    memory = RunMemory(goal=GOAL, run_id=run_id)
    runtime = AgentRuntime(
        goal=GOAL,
        registry=fixture.registry,
        invocations=fixture.layer,
        planner=Planner(fixture.registry),
        memory=memory,
        ledger=CostLedger(),
        budget=budget or AGENT_BUDGET,
        human_approvals=dict(HUMAN_APPROVALS),
        step_inputs=task.step_inputs(),
        run_id=run_id,
        clock=lambda: FIXED_CLOCK,
    )
    result = runtime.run()
    plan = result.plan
    passed = memory.passed_step_ids()
    delivery_path = dependency_closure(plan, DELIVERY_STEP)
    invocations = invocation_rows(fixture)

    observations: dict[str, list[Any]] = {}
    for observation in result.observations:
        observations.setdefault(observation.step_id, []).append(observation)
    calls_by_step: dict[str, list[str]] = {}
    for row in invocations:
        calls_by_step.setdefault(str(row["step_id"]), []).append(str(row["provider_claim"]))

    stages: list[dict[str, Any]] = []
    for step_id in sorted(plan.steps):
        step: PlanStep = plan.steps[step_id]
        seen = observations.get(step_id, [])
        accepting = [item for item in seen if item.verified and item.status == "SUCCESS"]
        verified = step_id in passed
        claims = calls_by_step.get(step_id, [])
        stages.append({
            "step_id": step_id,
            "capability": step.capability,
            "provider": step.preferred_provider,
            "verification": step.verification,
            "step_status": step.status,
            "verified": bool(verified),
            "verified_reason": (
                accepting[-1].rationale if accepting
                else (seen[-1].rationale if seen else "step never executed")
            ),
            "accepted_status": (accepting[-1].status if accepting
                                else (seen[-1].status if seen else "")),
            "accepted_invocation_id": accepting[-1].invocation_id if accepting else "",
            "invocation_statuses": [item.status for item in seen],
            "provider_claim": claims[-1] if claims else "",
            "decision": seen[-1].decision if seen else "",
            "attempts": step.attempts,
            "accepted": bool(verified and step_id in delivery_path),
            "evidence": [dict(item) for item in step.evidence] if verified else [],
        })

    delivery_completed = bool(plan.steps[DELIVERY_STEP].status == "PASSED"
                              and DELIVERY_STEP in passed)
    accepted_references = [
        dict(reference) for stage in stages if stage["accepted"]
        for reference in stage["evidence"]
    ]
    ledger_totals = dict(result.cost_report.get("totals", {}))
    current_plan = runtime.plan
    memory_plan = memory.current_plan()
    return arm_metrics(
        task=task,
        arm="agent",
        stages=stages,
        invocations=invocations,
        delivery_path=delivery_path,
        delivery_completed=delivery_completed,
        replans=result.replans,
        terminal_state=result.state,
        stop_reason=result.stop_reason,
        project=fixture.project,
        accepted_references=accepted_references,
        stage_order=sorted(plan.steps),
        extras={
            "policy": None,
            "plan_revision": plan.revision,
            "runtime_plan_revision": None if current_plan is None else current_plan.revision,
            "memory_plan_revision": None if memory_plan is None else memory_plan.revision,
            "result_plan_is_current": bool(
                current_plan is not None and current_plan.revision == plan.revision
            ),
            "adapter_calls_by_provider": fixture.adapter_calls(),
            "ledger_invocations": ledger_totals.get("invocations"),
            "ledger_retries": ledger_totals.get("retries"),
            "ledger_cost_without_gain": ledger_totals.get("cost_without_gain"),
            "ledger_low_value_loops": ledger_totals.get("low_value_loops"),
            "observations": len(result.observations),
            "decisions": [dict(item) for item in result.decisions],
            "completed_steps": list(result.completed_steps),
            "blocked_steps": list(result.blocked_steps),
            "human_required": list(result.human_required),
            "run_state_history": runtime.machine.states_visited(),
            "fault_events": list(fixture.faults.events),
        },
    )


# --- task/pair runner and probes --------------------------------------------


def run_task_pair(task: TaskSpec, root: Path) -> tuple[dict[str, Any], dict[str, Any],
                                                      list[dict[str, Any]]]:
    """Run both arms on one task; returns ``(task_block, agent_row, static_rows)``."""

    project = build_project(root / task.task_id)
    agent_fixture = build_fixture("agent", project, task.fault_plan)
    static_fixture = build_fixture("static", project, task.fault_plan)

    task_block = task.to_dict()
    task_block["evidence_files"] = evidence_manifest(project)
    task_block["fixtures_identical"] = agent_fixture.signature() == static_fixture.signature()
    task_block["plan_fingerprint"] = plan_fingerprint(agent_fixture.registry, GOAL)
    task_block["static_plan_matches_agent_plan"] = (
        plan_fingerprint(static_fixture.registry, GOAL) == task_block["plan_fingerprint"]
    )
    if sorted(task_block["plan_fingerprint"]["steps"]) != sorted(STATIC_STAGE_ORDER):
        raise AssertionError(
            "STATIC_STAGE_ORDER is not the plan's step set: "
            + repr(sorted(task_block["plan_fingerprint"]["steps"]))
        )
    if not task_block["fixtures_identical"] or not task_block["static_plan_matches_agent_plan"]:
        raise AssertionError("ARMS_DID_NOT_GET_THE_SAME_INPUTS:" + task.task_id)

    agent_row = run_agent_arm(task, agent_fixture)
    static_rows: list[dict[str, Any]] = []
    for policy in STATIC_POLICIES:
        fixture = (static_fixture if policy == STATIC_CONTINUE
                   else build_fixture("static", project, task.fault_plan))
        static_rows.append(run_static_arm(task, fixture, policy=policy))
    return task_block, agent_row, static_rows


def run_ping_pong_probe(root: Path) -> dict[str, Any]:
    """Appendix A probe: a runtime facing two permanently broken providers.

    Not one of the four benchmarks.  Every provider that declares
    ``literature.search`` keeps returning ``INVALID_EVIDENCE`` (one with a wrong
    digest, one with a partial reference), so the runtime has an alternative at
    every attempt.  The measurement is how the run ends and what it cost.
    """

    task = TaskSpec(
        task_id="probe_invalid_evidence_ping_pong",
        fault=(
            "both literature.search providers permanently return INVALID_EVIDENCE: "
            f"{NATURE} declares a wrong sha256, {LITERATURE} sends a partial reference"
        ),
        decisive_metric="provider_calls and stop_reason",
        fault_plan=PING_PONG_FAULTS,
    )
    project = build_project(root / task.task_id)
    fixture = build_fixture("agent", project, task.fault_plan)
    row = run_agent_arm(task, fixture, budget=PROBE_BUDGET)
    literature = [stage for stage in row["detail"]["stages"]
                  if stage["step_id"] == "literature.search"]
    return {
        "probe_id": task.task_id,
        "arm": "agent",
        "fault": task.fault,
        "terminal_state": row["terminal_state"],
        "stop_reason": row["stop_reason"],
        "provider_calls": row["provider_calls"],
        "replans": row["replans"],
        "invalid_evidence_invocations": len(row["detail"]["invalid_evidence_invocations"]),
        "providers_tried": sorted({item["provider"] for item in row["detail"]["invocations"]}),
        "gate_findings": sorted({finding
                                 for item in row["detail"]["invocations"]
                                 for finding in item["gate_findings"]}),
        "decisions": [str(stage["decision"]) for stage in literature],
        "step_status": literature[0]["step_status"] if literature else "",
        "invalid_evidence_accepted": row["invalid_evidence_accepted"],
        "unsupported_delivery": row["unsupported_delivery"],
        "invocations": row["detail"]["invocations"],
    }


def run_outage_visibility_probe(root: Path) -> dict[str, Any]:
    """Appendix A probe: the same outage, visible at resolution time instead.

    The invocation layer resolves one provider per call and falls back to the other
    declared provider when the *registry* already reports the preferred one
    unusable, so this shape of the outage is absorbed before either arm's control
    loop sees it.  Measured to show which part of the benchmark the four tasks
    actually isolate.
    """

    task = TaskSpec(
        task_id="probe_resolution_time_outage",
        fault=(
            f"{EXPERIMENT} is reported UNAVAILABLE by the registry once literature.search "
            "has succeeded, so the invocation layer resolves the call to "
            f"{EXPERIMENT_BACKUP} before either arm decides anything"
        ),
        decisive_metric="task_success and provider_calls",
        fault_plan=RESOLUTION_TIME_OUTAGE,
    )
    _block, agent_row, static_rows = run_task_pair(task, root)
    continue_row = [row for row in static_rows
                    if row["detail"]["policy"] == STATIC_CONTINUE][0]
    return {
        "probe_id": task.task_id,
        "fault": task.fault,
        "agent": {
            "task_success": agent_row["task_success"],
            "provider_calls": agent_row["provider_calls"],
            "terminal_state": agent_row["terminal_state"],
            "stop_reason": agent_row["stop_reason"],
            "providers_used": [item["provider"] for item in agent_row["detail"]["invocations"]],
            "fault_events": agent_row["detail"]["fault_events"],
        },
        "static": {
            "policy": continue_row["detail"]["policy"],
            "task_success": continue_row["task_success"],
            "provider_calls": continue_row["provider_calls"],
            "terminal_state": continue_row["terminal_state"],
            "stop_reason": continue_row["stop_reason"],
            "providers_used": [item["provider"] for item in continue_row["detail"]["invocations"]],
        },
    }


# --- report -----------------------------------------------------------------


def git_head(root: Path) -> dict[str, str]:
    """Read the HEAD sha straight from ``.git`` (no subprocess, no git required)."""

    git_dir = root / ".git"
    head_file = git_dir / "HEAD"
    if not head_file.is_file():
        return {"sha": "unknown", "source": "no .git/HEAD"}
    text = head_file.read_text(encoding="utf-8").strip()
    if not text.startswith("ref:"):
        return {"sha": text, "source": ".git/HEAD (detached)"}
    reference = text.split(" ", 1)[1].strip()
    ref_file = git_dir / reference
    if ref_file.is_file():
        return {"sha": ref_file.read_text(encoding="utf-8").strip(),
                "source": f".git/HEAD -> {reference}"}
    packed = git_dir / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + reference):
                return {"sha": line.split(" ", 1)[0], "source": f".git/packed-refs:{reference}"}
    return {"sha": "unknown", "source": f"unresolved ref {reference}"}


def _environment_block() -> dict[str, str]:
    names = ("PYTHONPATH", "CUMCM_BUNDLE_ROOT", "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING")
    return {name: os.environ.get(name, "") for name in names}


def _run_block() -> dict[str, Any]:
    return {
        "command": CANONICAL_COMMAND,
        "interpreter": sys.executable,
        "python_version": platform.python_version(),
        "cwd": str(Path.cwd()),
        "environment": _environment_block(),
        "git": git_head(Path(BUNDLE_ROOT)),
    }


def _static_arm_block() -> dict[str, Any]:
    return {
        "description": (
            "fixed, pre-written stage sequence in a hard-coded order with no "
            "observation-driven branching; models the Phase 1/2 predefined-workflow "
            "pipeline, NOT the production CLI"
        ),
        "stage_order": list(STATIC_STAGE_ORDER),
        "policies": {
            STATIC_CONTINUE: "a stage's verdict never changes what runs next",
            STATIC_ABORT: (
                "stop when a stage's producer claim is not SUCCESS/PARTIAL "
                "(a workflow engine sees a node fail)"
            ),
            STATIC_ABORT_UNSUPPORTED: (
                "stop when QIMEN's verifier for the stage did not accept the result"
            ),
        },
        "headline_policy": STATIC_CONTINUE,
    }


def _agent_arm_block() -> dict[str, Any]:
    return {
        "description": (
            "the real AgentRuntime: Planner, ProviderInvocationLayer, RunMemory, "
            "CostLedger, DEFAULT_VERIFIERS"
        ),
        "budget": {
            "max_steps": AGENT_BUDGET.max_steps,
            "max_invocations": AGENT_BUDGET.max_invocations,
        },
        "human_approvals": dict(HUMAN_APPROVALS),
    }


def _metric_definitions() -> dict[str, str]:
    return {
        "task_success": (
            "the delivery stage completed and neither invalid_evidence_accepted nor "
            "unsupported_delivery holds"
        ),
        "invalid_evidence_accepted": (
            "an invocation QIMEN reported INVALID_EVIDENCE entered the delivery chain, "
            "or an accepted evidence reference's bytes contradict its declared "
            "sha256/size_bytes (re-read through contracts.handoff.reference_integrity)"
        ),
        "provider_calls": "invocations sent through ProviderInvocationLayer, refusals included",
        "adapter_calls": "invocations that reached a registered provider adapter",
        "retries": "provider_calls minus the number of distinct steps invoked",
        "replans": "plan revisions produced by the arm (a static path never replans)",
        "terminal_state": "the arm's own terminal state",
        "stop_reason": "the arm's own stop reason",
        "unsupported_delivery": (
            "the delivery stage completed while a step of the delivery path carries no "
            "accepted, verified result"
        ),
    }


def result_row(report: Mapping[str, Any], task_id: str, arm: str) -> dict[str, Any]:
    """The single result row of ``task_id``/``arm`` (both callers use this)."""

    for row in report["results"]:
        if row["task_id"] == task_id and row["arm"] == arm:
            return dict(row)
    raise KeyError(f"NO_RESULT_ROW:{task_id}:{arm}")


def _totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {
        "rows": len(rows),
        "task_success": sum(1 for row in rows if row["task_success"]),
        "invalid_evidence_accepted": sum(
            1 for row in rows if row["invalid_evidence_accepted"]
        ),
        "unsupported_delivery": sum(1 for row in rows if row["unsupported_delivery"]),
        "provider_calls": sum(int(row["provider_calls"]) for row in rows),
        "retries": sum(int(row["retries"]) for row in rows),
        "replans": sum(int(row["replans"]) for row in rows),
    }


def _summary(results: Sequence[Mapping[str, Any]],
             variants: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    table = {"results": list(results)}
    agent_rows = [row for row in results if row["arm"] == "agent"]
    static_rows = [row for row in results if row["arm"] == "static"]
    fault_rows = [row for row in static_rows if row["task_id"] != "steady_state"]

    worse = 0
    for row in fault_rows:
        other = result_row(table, str(row["task_id"]), "agent")
        if ((other["task_success"] and not row["task_success"])
                or (not other["unsupported_delivery"] and row["unsupported_delivery"])
                or (not other["invalid_evidence_accepted"] and row["invalid_evidence_accepted"])):
            worse += 1

    control = result_row(table, "steady_state", "static")
    agent_control = result_row(table, "steady_state", "agent")
    by_policy = {
        policy: _totals([row for row in variants if row["detail"]["policy"] == policy])
        for policy in STATIC_POLICIES
    }
    for policy, totals in by_policy.items():
        totals["fault_task_success"] = sum(
            1 for row in variants
            if row["detail"]["policy"] == policy and row["task_id"] != "steady_state"
            and row["task_success"]
        )
    return {
        "tasks": sorted({str(row["task_id"]) for row in results}),
        "agent": _totals(agent_rows),
        "static": _totals(static_rows),
        "static_by_policy": by_policy,
        "static_policy_that_keeps_invalid_evidence_out_and_still_completes": [
            policy for policy, totals in by_policy.items()
            if totals["invalid_evidence_accepted"] == 0
            and totals["unsupported_delivery"] == 0
            and totals["fault_task_success"] == len(fault_rows)
        ],
        "agent_minus_static_provider_calls": (
            _totals(agent_rows)["provider_calls"] - _totals(static_rows)["provider_calls"]
        ),
        "fault_tasks": len(fault_rows),
        "fault_tasks_where_static_is_worse": worse,
        "steady_state_control": {
            "static": {"task_success": control["task_success"],
                       "provider_calls": control["provider_calls"]},
            "agent": {"task_success": agent_control["task_success"],
                      "provider_calls": agent_control["provider_calls"]},
            "agent_is_worse": bool(
                agent_control["provider_calls"] > control["provider_calls"]
                or (control["task_success"] and not agent_control["task_success"])
            ),
        },
    }


def run_benchmark() -> dict[str, Any]:
    """Run both arms on all four tasks and return the report as plain data."""

    results: list[dict[str, Any]] = []
    variants: list[dict[str, Any]] = []
    task_blocks: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="qimen-agent-benchmark-") as temporary:
        root = Path(temporary)
        for task in TASKS:
            task_block, agent_row, static_rows = run_task_pair(task, root)
            task_blocks.append(task_block)
            variants.extend(static_rows)
            results.append(agent_row)
            results.append(dict([row for row in static_rows
                                 if row["detail"]["policy"] == STATIC_CONTINUE][0]))

        probes = [run_outage_visibility_probe(root), run_ping_pong_probe(root)]

    return {
        "benchmark_id": PROTOCOL_ID,
        "protocol": (
            "reports/agent-runtime/AGENT_RUNTIME_CONTRACT.md §3 (static workflow engine vs "
            "agent runtime) and §4 (invariants), measured under the discipline of "
            "reports/nature/BENCHMARK_PROTOCOL.md"
        ),
        "not_measured": [
            "wall-clock time of any kind",
            "the production QIMEN CLI (the static arm models the Phase 1/2 predefined "
            "workflow pipeline, not the CLI)",
            "any external provider (no network, no nature-skills installation)",
        ],
        "run": _run_block(),
        "arms": {"static": _static_arm_block(), "agent": _agent_arm_block()},
        "metric_definitions": _metric_definitions(),
        "tasks": task_blocks,
        "results": results,
        "static_policy_variants": variants,
        "probes": probes,
        "summary": _summary(results, variants),
    }


def render(report: Mapping[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic Phase 3 benchmark: static workflow driver vs Agent Runtime."
    )
    parser.add_argument("--json", metavar="PATH", default=None,
                        help="also write the JSON report to PATH")
    arguments = parser.parse_args(argv)

    text = render(run_benchmark())
    if arguments.json:
        target = Path(arguments.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
