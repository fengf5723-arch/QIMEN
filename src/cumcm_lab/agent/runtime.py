"""Minimal Agent Runtime execution loop.

    select ready step → invoke capability → observe → verify → decide → act

The loop is what separates this from a workflow engine: the next action is chosen
from the *observed* result, a failure can switch provider, change capability or
replan the DAG, budgets force a stop, and human gates can never be auto-approved.

Bounded by construction: a global step limit, per-step retry budgets, a total cost
budget and repeated-failure escalation (the same step failing the same way twice
is escalated instead of retried again).
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from .planner import Planner
from .state import RunStateMachine
from .types import (
    AgentContractError,
    Budget,
    Goal,
    InvocationResult,
    Observation,
    Plan,
    PlanStep,
)

#: Invocation statuses that a retry may act on.
RETRYABLE = ("TIMEOUT", "ERROR", "PARTIAL")
#: Invocation statuses that mean "this provider cannot serve this now".
PROVIDER_UNFIT = ("UNAVAILABLE", "CONFLICT", "INVALID_EVIDENCE")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]


@dataclass
class RunResult:
    run_id: str
    goal_id: str
    state: str
    stop_reason: str
    plan: Plan
    observations: list[Observation]
    decisions: list[dict[str, Any]]
    cost_report: dict[str, Any]
    completed_steps: list[str]
    blocked_steps: list[str]
    human_required: list[str]
    replans: int
    # steps that completed by executing a different capability than the one the
    # goal asked for: "COMPLETED" must never be read as "the goal was met as stated"
    substituted_steps: list[dict[str, str]] = field(default_factory=list)
    checkpoint_path: str | None = None
    waiting_steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "goal_id": self.goal_id,
            "state": self.state,
            "stop_reason": self.stop_reason,
            "plan_revision": self.plan.revision,
            "plan": self.plan.to_dict(),
            "observations": [item.to_dict() for item in self.observations],
            "decisions": list(self.decisions),
            "cost_report": dict(self.cost_report),
            "completed_steps": list(self.completed_steps),
            "blocked_steps": list(self.blocked_steps),
            "human_required": list(self.human_required),
            "waiting_steps": list(self.waiting_steps),
            "replans": self.replans,
            "substituted_steps": [dict(item) for item in self.substituted_steps],
            "checkpoint_path": self.checkpoint_path,
        }


# --- verifiers --------------------------------------------------------------

def _verify_provider_status(step: PlanStep, result: InvocationResult,
                            runtime: "AgentRuntime") -> tuple[bool, str]:
    if result.status == "SUCCESS":
        return True, "provider reported SUCCESS and QIMEN verified the invocation"
    return False, f"provider status {result.status}"


def _verify_evidence_present(step: PlanStep, result: InvocationResult,
                             runtime: "AgentRuntime") -> tuple[bool, str]:
    if result.status not in ("SUCCESS", "PARTIAL"):
        return False, f"provider status {result.status}"
    valid = [
        item for item in result.evidence
        if isinstance(item, dict) and item.get("path") and item.get("sha256")
    ]
    if not valid:
        return False, "no evidence reference with path+sha256"
    return True, f"{len(valid)} evidence reference(s) with hashes"


def _verify_experiment_threshold(step: PlanStep, result: InvocationResult,
                                 runtime: "AgentRuntime") -> tuple[bool, str]:
    if result.status != "SUCCESS":
        return False, f"provider status {result.status}"
    threshold = runtime.step_inputs.get(step.step_id, {}).get("threshold")
    metric = runtime.step_inputs.get(step.step_id, {}).get("metric")
    if threshold is None or metric is None:
        return False, "EXPERIMENT_THRESHOLD requires metric and threshold inputs"
    try:
        passed = float(metric) >= float(threshold)
    except (TypeError, ValueError):
        return False, "EXPERIMENT_THRESHOLD requires numeric metric and threshold"
    if passed:
        return True, f"metric {metric} >= threshold {threshold}"
    return False, f"metric {metric} < threshold {threshold}"


def _verify_human_approval(step: PlanStep, result: InvocationResult,
                           runtime: "AgentRuntime") -> tuple[bool, str]:
    if result.status != "SUCCESS":
        return False, f"provider status {result.status}"
    if step.step_id not in runtime.human_approvals:
        return False, "HUMAN_APPROVAL_REQUIRED"
    return True, "human approval present"


DEFAULT_VERIFIERS: dict[str, Callable[[PlanStep, InvocationResult, "AgentRuntime"], tuple[bool, str]]] = {
    "PROVIDER_STATUS": _verify_provider_status,
    "EVIDENCE_PRESENT": _verify_evidence_present,
    "EXPERIMENT_THRESHOLD": _verify_experiment_threshold,
    "HUMAN_APPROVAL": _verify_human_approval,
}


@dataclass
class AgentRuntime:
    """Execute a plan against providers, adapting to what is observed."""

    goal: Goal
    registry: Any
    invocations: Any
    planner: Planner | None = None
    memory: Any = None
    ledger: Any = None
    budget: Budget = field(default_factory=Budget)
    verifiers: Mapping[str, Callable[[PlanStep, InvocationResult, "AgentRuntime"], tuple[bool, str]]] = field(
        default_factory=lambda: dict(DEFAULT_VERIFIERS))
    human_approvals: dict[str, str] = field(default_factory=dict)
    step_inputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    checkpoint_path: Path | None = None
    max_replans: int = 2
    run_id: str = ""
    clock: Callable[[], str] = _utc_now

    def __post_init__(self) -> None:
        self.run_id = self.run_id or f"run-{_digest(self.goal.to_dict())}"
        self.planner = self.planner or Planner(self.registry)
        self.machine = RunStateMachine(self.run_id, clock=self.clock)
        self.observations: list[Observation] = []
        self.decisions: list[dict[str, Any]] = []
        self.replans = max(0, len(self.memory.plans) - 1) if self.memory is not None else 0
        self.steps_executed = 0
        self.plan: Plan | None = None
        self._failure_counts: dict[tuple[str, str, str], int] = {}
        self._attempt_inputs: dict[str, str] = {}
        if self.memory is not None:
            for observation in self.memory.observations:
                if (not observation.verified and observation.status != "WAITING_INPUT"
                        and observation.inputs_digest):
                    signature = (observation.step_id, observation.status, observation.inputs_digest)
                    self._failure_counts[signature] = self._failure_counts.get(signature, 0) + 1

    # --- helpers ------------------------------------------------------------
    def _record_decision(self, step_id: str, decision: str, rationale: str) -> None:
        entry = {"step_id": step_id, "decision": decision, "rationale": rationale, "at": self.clock()}
        self.decisions.append(entry)
        if self.memory is not None:
            self.memory.add_decision(step_id, decision, rationale)

    def _next_observation_id(self) -> str:
        """Observation ids stay unique when a run is resumed.

        Memory refuses to write the same observation id twice, so a resumed run
        that restarted its numbering at one would fail closed instead of
        continuing.  The ordinal therefore continues past whatever this run id
        already recorded.
        """

        prefix = f"obs-{self.run_id}-"
        used = len(self.observations)
        if self.memory is not None:
            recorded = sum(1 for item in self.memory.observations
                           if str(item.observation_id).startswith(prefix))
            used = max(used, recorded)
        return f"{prefix}{used + 1:03d}"

    def _set_step_status(self, step: PlanStep, status: str, rationale: str = "",
                         evidence: list[dict[str, Any]] | None = None,
                         artifacts: list[str] | None = None) -> None:
        """Set the step status on the plan *and* mirror it into working memory.

        The plan object is this run's in-flight view; memory is the only thing a
        resumed run can read back, and it keeps its own copy of the plan.  A status
        that exists solely on the plan is lost by the checkpoint, and
        ``passed_step_ids()`` would then report nothing -- so a resume would
        silently re-execute finished work.  Because the two objects are separate,
        each write lands exactly once; the resume path must therefore copy
        ``memory.current_plan()`` rather than adopt the object memory owns.
        """

        step.status = status
        if rationale:
            step.decision_rationale.append(rationale)
        if self.memory is None:
            return
        self.memory.set_step_status(step.step_id, status, rationale=rationale,
                                    attempts=step.attempts, evidence=evidence,
                                    artifacts=artifacts)

    def _checkpoint(self) -> None:
        if self.checkpoint_path is not None and self.memory is not None:
            self.memory.checkpoint(self.checkpoint_path)

    def _budget_verdict(self) -> tuple[bool, str]:
        if self.ledger is None:
            return True, "no ledger"
        verdict = self.ledger.check_budget(self.budget)
        allowed = bool(getattr(verdict, "allowed", False))
        reason = str(getattr(verdict, "reason", ""))
        return allowed, reason

    def _alternatives(self, step: PlanStep) -> list[str]:
        from .planner import capability_catalog

        catalog = capability_catalog(self.registry)
        providers = [item for item in catalog.get(step.capability, ())]
        return sorted(item for item in providers if item != step.preferred_provider)

    def _memory_already_records(self, plan: Plan) -> bool:
        """True when memory holds exactly this revision already.

        Resuming with the recorded plan supplied explicitly is a legitimate call;
        re-recording it would be refused as a duplicate and surface as a confusing
        failure instead of a continued run.
        """

        if self.memory is None:
            return False
        current = self.memory.current_plan()
        return (current is not None and current.plan_id == plan.plan_id
                and current.revision == plan.revision)

    def _reopen_approved_human_steps(self, plan: Plan) -> None:
        """A step parked on a human decision is runnable again once that decision exists.

        ``ready_steps()`` only ever offers ``PENDING`` steps, so without this a run
        resumed after a human said yes would find nothing to do and block forever
        on a decision the human had already made.
        """

        for step in plan.steps.values():
            if step.status == "NEEDS_HUMAN" and step.step_id in self.human_approvals:
                self._set_step_status(
                    step, "PENDING",
                    f"human approval {self.human_approvals[step.step_id]} supplied")

    def _next_step(self, plan: Plan) -> PlanStep | None:
        """Next ready step, never re-executing a step a resumed run already passed."""

        self._reopen_approved_human_steps(plan)
        ready = plan.ready_steps()
        if self.memory is not None:
            passed = set(self.memory.passed_step_ids())
            ready = [step for step in ready if step.step_id not in passed]
        return ready[0] if ready else None

    # --- main loop ----------------------------------------------------------
    def run(self, *, plan: Plan | None = None,
            template: str = "literature-enhanced-modeling",
            knowledge: Mapping[str, Any] | None = None) -> RunResult:
        facts = dict(knowledge or {})
        self.machine.transition("PLANNING", "goal accepted")
        if plan is not None:
            self.plan = plan
            if self.memory is not None and not self._memory_already_records(plan):
                self.memory.add_plan_revision(plan)
        elif self.memory is not None and self.memory.current_plan() is not None:
            # A resumed run continues the recorded plan. Re-planning from scratch
            # would overwrite the statuses and evidence of work already done, and
            # the checkpoint would then be worth nothing.  The runtime takes its own
            # copy: memory owns the durable plan, and _set_step_status writes the
            # plan *and* mirrors into memory -- sharing one object would record
            # every rationale and evidence row twice.
            self.plan = Plan.from_dict(self.memory.current_plan().to_dict())
        else:
            self.plan = self.planner.plan(self.goal, template=template, knowledge=facts)
            if self.memory is not None:
                self.memory.add_plan_revision(self.plan)
        plan = self.plan
        self.machine.transition("READY", "plan validated")
        stop_reason = ""

        while self.machine.state not in ("COMPLETED", "FAILED", "CANCELLED"):
            plan = self.plan
            # Ceilings prevent another invocation, not recognition of completed work.
            if all(step.status in ("PASSED", "SKIPPED") for step in plan.steps.values()):
                if self.machine.state == "READY":
                    self.machine.transition("RUNNING", "resume completed plan without new invocation")
                self.machine.transition("VERIFYING", "plan verification: every step passed")
                self.machine.transition("COMPLETED", "every step passed")
                stop_reason = "all steps passed"
                break
            # A parked external request does not poll a provider or exhaust a
            # retry budget. Only its owning adapter may validate a response and
            # explicitly reopen that step as PENDING in working memory.
            waiting = sorted(key for key, item in plan.steps.items()
                             if item.status == "WAITING_INPUT")
            if waiting and not plan.ready_steps():
                stop_reason = "WAITING_INPUT:" + ",".join(waiting)
                self.machine.transition("WAITING_INPUT", stop_reason)
                self._checkpoint()
                break
            allowed, reason = self._budget_verdict()
            if not allowed:
                self.machine.transition("BLOCKED", reason)
                stop_reason = reason
                break
            if self.budget.max_steps is not None and self.steps_executed >= self.budget.max_steps:
                self.machine.transition("BLOCKED", "BUDGET_EXCEEDED:max_steps")
                stop_reason = "BUDGET_EXCEEDED:max_steps"
                break

            step = self._next_step(plan)
            if step is None:
                blocked = plan.blocked_step_ids()
                if blocked:
                    self.machine.transition("BLOCKED", "blocked by failed dependency: " + ",".join(blocked))
                    stop_reason = "BLOCKED_DEPENDENCY:" + ",".join(blocked)
                else:
                    self.machine.transition("BLOCKED", "no ready step and none runnable")
                    stop_reason = "NO_READY_STEP"
                break

            if step.human_gate and step.step_id not in self.human_approvals:
                self._set_step_status(
                    step, "NEEDS_HUMAN",
                    f"{step.step_id} carries a human gate and no approval was supplied")
                self._record_decision(step.step_id, "NEEDS_HUMAN",
                                      f"{step.step_id} carries a human gate and no approval was supplied")
                self.machine.transition("NEEDS_HUMAN", f"human gate on {step.step_id}")
                stop_reason = "HUMAN_GATE:" + step.step_id
                break

            if self.machine.state == "READY":
                self.machine.transition("RUNNING", f"executing {step.step_id}")
            self.steps_executed += 1
            step.attempts += 1
            self._set_step_status(step, "RUNNING")

            request = self._request(step)
            self._attempt_inputs[step.step_id] = _digest(request.inputs)
            result = self.invocations.invoke(request)

            if result.status == "WAITING_INPUT":
                verified, why = False, result.error or "external input required"
            else:
                verified, why = self._verify(step, result)
            decision = self._decide(step, result, verified, plan)
            observation = self._observe(step, result, verified, why, decision)
            self.observations.append(observation)
            if self.memory is not None:
                self.memory.add_observation(observation)
                if not verified and result.status != "WAITING_INPUT":
                    self.memory.record_failure(step.step_id, step.capability, result.provider,
                                               result.status,
                                               error=result.error or why,
                                               attempt=step.attempts)
            self.machine.transition("VERIFYING", f"verifying {step.step_id}")

            acting = self._act(step, result, verified, decision, plan)
            self._record_decision(step.step_id, decision, acting)
            if self.ledger is not None:
                from .planner import HUMAN_CAPABILITY

                self.ledger.record(
                    step.step_id, result,
                    new_evidence=len(result.evidence) if verified else 0,
                    new_artifacts=len(result.artifacts) if verified else 0,
                    state_advanced=decision in ("CONTINUE", "WAIT"),
                    # a resolved human decision is an ambiguity reduction, not just a pass
                    ambiguity_reduced=(decision == "CONTINUE"
                                       and step.capability == HUMAN_CAPABILITY),
                )
            self._checkpoint()

            if decision in ("NEEDS_HUMAN", "WAIT", "STOP"):
                stop_reason = acting
                break

        # Report the plan the run actually ended on: a replan replaces self.plan,
        # and a stale local reference would describe a superseded revision.
        return self._result(self.plan, stop_reason)

    # --- observation, verification, decision, act ---------------------------
    def _request(self, step: PlanStep) -> Any:
        from .invocation import CapabilityRequest

        return CapabilityRequest(
            capability=step.capability,
            step_id=step.step_id,
            inputs=deepcopy({**self.step_inputs.get(step.step_id, {}), **step.input_overrides}),
            provider_preference=step.preferred_provider,
        )

    def _verify(self, step: PlanStep, result: InvocationResult) -> tuple[bool, str]:
        verifier = self.verifiers.get(step.verification)
        if verifier is None:
            raise AgentContractError("UNKNOWN_VERIFICATION:" + step.verification)
        return verifier(step, result, self)

    def _observe(self, step: PlanStep, result: InvocationResult,
                 verified: bool, why: str, decision: str) -> Observation:
        evidence_ids = tuple(
            str(item.get("id") or item.get("path"))
            for item in result.evidence if isinstance(item, dict)
        )
        return Observation(
            observation_id=self._next_observation_id(),
            step_id=step.step_id,
            invocation_id=result.invocation_id,
            provider=result.provider,
            capability=result.capability,
            status=result.status,
            verified=verified,
            decision=decision,
            rationale=why,
            attempt=step.attempts,
            evidence_ids=evidence_ids if verified else (),
            artifact_paths=tuple(result.artifacts) if verified else (),
            error=result.error,
            created_at=self.clock(),
            inputs_digest=self._attempt_inputs.get(step.step_id, ""),
        )

    def _decide(self, step: PlanStep, result: InvocationResult,
                verified: bool, plan: Plan) -> str:
        if result.status == "WAITING_INPUT":
            return "WAIT"
        if verified:
            return "CONTINUE"
        inputs_digest = self._attempt_inputs.get(step.step_id) or _digest(self._request(step).inputs)
        signature = (step.step_id, result.status, inputs_digest)
        self._failure_counts[signature] = self._failure_counts.get(signature, 0) + 1
        repeated = self._failure_counts[signature] >= 2
        # Invocation ordinals remain monotonic across checkpoints, but a request
        # parked for external input has not spent a scientific retry attempt.
        # Memory already contains prior observations from this run and resumes;
        # do not also count self.observations when memory owns the same records.
        prior = self.memory.observations if self.memory is not None else self.observations
        waiting_calls = sum(item.step_id == step.step_id and item.status == "WAITING_INPUT"
                            for item in prior)
        retry_attempts = step.attempts - waiting_calls
        if result.status in RETRYABLE and retry_attempts < step.retry_policy.max_attempts and not repeated:
            return "RETRY"
        if result.status in PROVIDER_UNFIT and self._alternatives(step):
            return "SWITCH_PROVIDER"
        if repeated and result.status in RETRYABLE:
            # the same failure twice is not worth a third identical attempt
            if self._alternatives(step):
                return "SWITCH_PROVIDER"
            return "REPLAN" if self.replans < self.max_replans else "STOP"
        if step.human_gate or result.status == "NEEDS_HUMAN":
            return "NEEDS_HUMAN"
        if self.replans < self.max_replans:
            return "REPLAN"
        return "STOP"

    def _act(self, step: PlanStep, result: InvocationResult, verified: bool,
             decision: str, plan: Plan) -> str:
        if decision == "CONTINUE":
            step.evidence = [dict(item) for item in result.evidence]
            step.artifacts = list(result.artifacts)
            self._set_step_status(step, "PASSED", "verified: " + step.verification,
                                  evidence=step.evidence, artifacts=step.artifacts)
            self.machine.transition("RUNNING", f"{step.step_id} passed")
            return f"{step.step_id} verified by {step.verification}"

        if decision == "RETRY":
            self._set_step_status(
                step, "PENDING",
                f"attempt {step.attempts} returned {result.status}; retrying within the retry budget")
            self.machine.transition("RUNNING", f"retrying {step.step_id}")
            return f"retry {step.step_id} after {result.status}"

        if decision == "SWITCH_PROVIDER":
            alternatives = self._alternatives(step)
            previous = step.preferred_provider
            step.preferred_provider = alternatives[0] if alternatives else previous
            self._set_step_status(
                step, "PENDING",
                f"provider {previous} returned {result.status}; switching to {step.preferred_provider}")
            self.machine.transition("RUNNING", f"switching provider for {step.step_id}")
            return f"switch {step.step_id} provider {previous} -> {step.preferred_provider}"

        if decision == "REPLAN":
            self.replans += 1
            self.machine.transition("REPLANNING", f"replanning after {result.status} on {step.step_id}")
            facts = self._replan_facts(step, result)
            revised = self.planner.replan(self.goal, self.plan, knowledge=facts,
                                          reason=f"{step.step_id} returned {result.status}")
            self.plan = revised
            if self.memory is not None:
                self.memory.add_plan_revision(revised)
            self.machine.transition("READY", "revised plan validated")
            return f"replan revision {revised.revision}: {sorted(facts)}"

        if decision == "WAIT":
            self._set_step_status(step, "WAITING_INPUT", result.error or "external input required")
            self.machine.transition("WAITING_INPUT", f"{step.step_id} awaits external input")
            return "WAITING_INPUT:" + step.step_id

        if decision == "NEEDS_HUMAN":
            self._set_step_status(step, "NEEDS_HUMAN")
            self.machine.transition("NEEDS_HUMAN", f"{step.step_id} needs a human decision")
            return f"{step.step_id} escalated to a human (status {result.status})"

        if self.replans >= self.max_replans:
            self._set_step_status(step, "BLOCKED", "REPLAN_BUDGET_EXHAUSTED")
            self.machine.transition("BLOCKED", "replan budget exhausted")
            return "REPLAN_BUDGET_EXHAUSTED"

        self._set_step_status(step, "FAILED", f"{step.step_id} failed: {result.status}")
        self.machine.transition("FAILED", f"{step.step_id} failed unrecoverably")
        return f"{step.step_id} failed: {result.status}"

    def _replan_facts(self, step: PlanStep, result: InvocationResult) -> dict[str, Any]:
        facts: dict[str, Any] = {}
        if result.status == "INVALID_EVIDENCE" and step.capability.startswith("literature."):
            facts["literature_evidence_invalid"] = True
        if result.status in ("UNAVAILABLE", "TIMEOUT") and step.preferred_provider:
            facts["unavailable_providers"] = [step.preferred_provider]
        if step.capability == "experiment.evidence":
            facts["experiment_failed"] = True
            facts["experiment_attempts"] = step.attempts
        return facts

    # --- result -------------------------------------------------------------
    def _result(self, plan: Plan, stop_reason: str) -> RunResult:
        completed = sorted(key for key, step in plan.steps.items() if step.status == "PASSED")
        blocked = sorted(key for key, step in plan.steps.items()
                         if step.status in ("BLOCKED", "FAILED"))
        human = sorted(key for key, step in plan.steps.items() if step.status == "NEEDS_HUMAN")
        substituted = [
            {
                "step_id": key,
                "requested_capability": step.original_capability,
                "executed_capability": step.capability,
            }
            for key, step in sorted(plan.steps.items())
            if step.original_capability and step.original_capability != step.capability
        ]
        report = self.ledger.report() if self.ledger is not None else {}
        return RunResult(
            run_id=self.run_id,
            goal_id=self.goal.goal_id,
            state=self.machine.state,
            stop_reason=stop_reason,
            plan=plan,
            observations=list(self.observations),
            decisions=list(self.decisions),
            cost_report=dict(report),
            completed_steps=completed,
            blocked_steps=blocked,
            human_required=human,
            waiting_steps=sorted(key for key, step in plan.steps.items()
                                 if step.status == "WAITING_INPUT"),
            substituted_steps=substituted,
            replans=self.replans,
            checkpoint_path=str(self.checkpoint_path) if self.checkpoint_path else None,
        )
