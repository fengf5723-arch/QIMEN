"""Agent Runtime data model (Phase 3).

The runtime is deliberately small and deterministic: a Goal becomes a Plan (a
DAG of steps), the Executor invokes capabilities through resolvable providers,
every result becomes an append-only Observation, and the run state machine moves
only along guarded transitions.

Nothing here stores hidden chain-of-thought.  A step records *decisions* with a
short rationale, dependency edges, evidence references and status — not free-form
internal reasoning.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

# --- vocabularies -----------------------------------------------------------

STEP_STATUSES: tuple[str, ...] = (
    "PENDING", "READY", "RUNNING", "PASSED", "FAILED", "BLOCKED",
    "SKIPPED", "NEEDS_HUMAN", "WAITING_INPUT", "CANCELLED",
)

RUN_STATES: tuple[str, ...] = (
    "CREATED", "PLANNING", "READY", "RUNNING", "VERIFYING", "REPLANNING",
    "BLOCKED", "NEEDS_HUMAN", "WAITING_INPUT", "COMPLETED", "FAILED", "CANCELLED",
)

INVOCATION_STATUSES: tuple[str, ...] = (
    "SUCCESS", "PARTIAL", "UNAVAILABLE", "TIMEOUT", "ERROR",
    "CONFLICT", "NEEDS_HUMAN", "WAITING_INPUT", "INVALID_EVIDENCE",
)

#: Statuses that a retry policy may act on without a plan change.
TRANSIENT_STATUSES: tuple[str, ...] = ("TIMEOUT", "ERROR", "UNAVAILABLE", "PARTIAL")

DECISIONS: tuple[str, ...] = (
    "CONTINUE", "RETRY", "SWITCH_PROVIDER", "REPLAN", "NEEDS_HUMAN", "WAIT", "STOP",
)

#: Guarded run-state transitions.  Anything not listed is refused, in particular
#: CREATED/FAILED/NEEDS_HUMAN -> COMPLETED can only happen through the recovery
#: states that re-establish readiness.
ALLOWED_RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "CREATED": ("PLANNING", "CANCELLED"),
    "PLANNING": ("READY", "REPLANNING", "BLOCKED", "NEEDS_HUMAN", "FAILED", "CANCELLED"),
    "READY": ("RUNNING", "REPLANNING", "BLOCKED", "NEEDS_HUMAN", "WAITING_INPUT", "CANCELLED"),
    "RUNNING": ("VERIFYING", "REPLANNING", "BLOCKED", "NEEDS_HUMAN", "WAITING_INPUT", "FAILED", "CANCELLED"),
    "VERIFYING": ("RUNNING", "REPLANNING", "BLOCKED", "NEEDS_HUMAN", "WAITING_INPUT", "COMPLETED", "FAILED", "CANCELLED"),
    "REPLANNING": ("READY", "BLOCKED", "NEEDS_HUMAN", "FAILED", "CANCELLED"),
    "BLOCKED": ("REPLANNING", "NEEDS_HUMAN", "FAILED", "CANCELLED"),
    "NEEDS_HUMAN": ("PLANNING", "REPLANNING", "RUNNING", "BLOCKED", "CANCELLED"),
    "WAITING_INPUT": ("PLANNING", "REPLANNING", "RUNNING", "BLOCKED", "CANCELLED"),
    "COMPLETED": (),
    "FAILED": ("REPLANNING", "CANCELLED"),
    "CANCELLED": (),
}

#: Run states that mean the run is over.
TERMINAL_RUN_STATES: tuple[str, ...] = ("COMPLETED", "FAILED", "CANCELLED")


class AgentContractError(ValueError):
    """Raised when a plan, transition or invocation violates the runtime contract."""


def _require(value: str, allowed: Iterable[str], code: str) -> str:
    if value not in tuple(allowed):
        raise AgentContractError(f"{code}:{value}")
    return value


def encoded(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --- budgets and cost -------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Budget:
    """Hard ceilings.  ``None`` means "not constrained"."""

    max_steps: int | None = None
    max_invocations: int | None = None
    max_tool_calls: int | None = None
    max_total_retries: int | None = None
    max_wall_seconds: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.__slots__}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "Budget":
        return cls(**{name: payload.get(name) for name in cls.__slots__})


@dataclass(slots=True)
class StepCost:
    invocations: int = 0
    providers: list[str] = field(default_factory=list)
    tool_calls: int = 0
    retries: int = 0
    wall_seconds: float = 0.0
    artifacts: int = 0
    evidence: int = 0
    estimated: bool = True
    low_value_loops: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "invocations": self.invocations,
            "providers": sorted(set(self.providers)),
            "tool_calls": self.tool_calls,
            "retries": self.retries,
            "wall_seconds": round(self.wall_seconds, 6),
            "artifacts": self.artifacts,
            "evidence": self.evidence,
            "estimated": self.estimated,
            "low_value_loops": self.low_value_loops,
        }
        return payload


# --- goal, plan -------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Goal:
    goal_id: str
    statement: str
    question_id: str
    required_capabilities: tuple[str, ...]
    success_criteria: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal_id": self.goal_id,
            "statement": self.statement,
            "question_id": self.question_id,
            "required_capabilities": list(self.required_capabilities),
            "success_criteria": list(self.success_criteria),
        }


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 1
    retry_on: tuple[str, ...] = TRANSIENT_STATUSES

    def to_dict(self) -> dict[str, Any]:
        return {"max_attempts": self.max_attempts, "retry_on": list(self.retry_on)}


@dataclass(slots=True)
class PlanStep:
    step_id: str
    objective: str
    capability: str
    preferred_provider: str | None = None
    dependencies: tuple[str, ...] = ()
    required_inputs: tuple[str, ...] = ()
    expected_outputs: tuple[str, ...] = ()
    verification: str = "PROVIDER_STATUS"
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    human_gate: bool = False
    status: str = "PENDING"
    attempts: int = 0
    original_capability: str | None = None
    decision_rationale: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    # Trusted planner-selected inputs, persisted with the plan for resume.
    input_overrides: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require(self.status, STEP_STATUSES, "UNKNOWN_STEP_STATUS")

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "step_id": self.step_id,
            "objective": self.objective,
            "capability": self.capability,
            "preferred_provider": self.preferred_provider,
            "dependencies": list(self.dependencies),
            "required_inputs": list(self.required_inputs),
            "expected_outputs": list(self.expected_outputs),
            "verification": self.verification,
            "retry_policy": self.retry_policy.to_dict(),
            "human_gate": self.human_gate,
            "status": self.status,
            "attempts": self.attempts,
            "original_capability": self.original_capability,
            "decision_rationale": list(self.decision_rationale),
            "evidence": list(self.evidence),
            "artifacts": list(self.artifacts),
        }
        if self.input_overrides:
            payload["input_overrides"] = dict(self.input_overrides)
        return payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PlanStep":
        policy = payload.get("retry_policy") or {}
        return cls(
            step_id=str(payload["step_id"]),
            objective=str(payload.get("objective", "")),
            capability=str(payload["capability"]),
            preferred_provider=payload.get("preferred_provider"),
            dependencies=tuple(payload.get("dependencies", ())),
            required_inputs=tuple(payload.get("required_inputs", ())),
            expected_outputs=tuple(payload.get("expected_outputs", ())),
            verification=str(payload.get("verification", "PROVIDER_STATUS")),
            retry_policy=RetryPolicy(
                max_attempts=int(policy.get("max_attempts", 1)),
                retry_on=tuple(policy.get("retry_on", TRANSIENT_STATUSES)),
            ),
            human_gate=bool(payload.get("human_gate", False)),
            status=str(payload.get("status", "PENDING")),
            attempts=int(payload.get("attempts", 0)),
            original_capability=payload.get("original_capability"),
            decision_rationale=list(payload.get("decision_rationale", ())),
            evidence=list(payload.get("evidence", ())),
            artifacts=list(payload.get("artifacts", ())),
            input_overrides=dict(payload.get("input_overrides") or {}),
        )


@dataclass(slots=True)
class Plan:
    plan_id: str
    goal_id: str
    steps: dict[str, PlanStep]
    revision: int = 1
    parent_revision: int | None = None
    created_reason: str = "initial plan"

    # --- structure ---------------------------------------------------------
    def step(self, step_id: str) -> PlanStep:
        try:
            return self.steps[step_id]
        except KeyError as exc:
            raise AgentContractError("UNKNOWN_STEP:" + step_id) from exc

    def ready_steps(self) -> list[PlanStep]:
        """Pending steps whose hard dependencies have all passed."""

        ready: list[PlanStep] = []
        for step in self.steps.values():
            if step.status != "PENDING":
                continue
            if all(self.steps[dep].status == "PASSED" for dep in step.dependencies):
                ready.append(step)
        return sorted(ready, key=lambda item: item.step_id)

    def blocked_step_ids(self) -> list[str]:
        """Steps that can never run: transitively downstream of a terminal failure."""

        terminal_bad = {"FAILED", "CANCELLED", "BLOCKED"}
        blocked: set[str] = {
            step.step_id for step in self.steps.values()
            if step.status in terminal_bad
        }
        changed = True
        while changed:
            changed = False
            for step in self.steps.values():
                if step.step_id in blocked or step.status in {"PASSED", "CANCELLED", "FAILED", "BLOCKED"}:
                    continue
                if any(dep in blocked for dep in step.dependencies):
                    blocked.add(step.step_id)
                    changed = True
        return sorted(blocked)

    def downstream_of(self, step_id: str) -> list[str]:
        """Transitive dependants, excluding the step itself."""

        found: set[str] = set()
        frontier = {step_id}
        while frontier:
            current = frontier.pop()
            for step in self.steps.values():
                if current in step.dependencies and step.step_id not in found:
                    found.add(step.step_id)
                    frontier.add(step.step_id)
        return sorted(found)

    def validate(self, *, capabilities: Iterable[str]) -> None:
        """Refuse cycles, unknown capabilities and dangling dependencies."""

        known = set(capabilities)
        for step in self.steps.values():
            if step.capability not in known:
                raise AgentContractError(f"UNKNOWN_CAPABILITY:{step.step_id}:{step.capability}")
            for dep in step.dependencies:
                if dep not in self.steps:
                    raise AgentContractError(f"UNKNOWN_DEPENDENCY:{step.step_id}:{dep}")
                if dep == step.step_id:
                    raise AgentContractError("SELF_DEPENDENCY:" + step.step_id)
        remaining = {step_id: set(step.dependencies) for step_id, step in self.steps.items()}
        while remaining:
            acyclic = [key for key, deps in remaining.items() if not deps]
            if not acyclic:
                raise AgentContractError("CYCLIC_DEPENDENCY:" + ",".join(sorted(remaining)))
            for key in acyclic:
                remaining.pop(key)
            for deps in remaining.values():
                deps.difference_update(acyclic)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "goal_id": self.goal_id,
            "revision": self.revision,
            "parent_revision": self.parent_revision,
            "created_reason": self.created_reason,
            "steps": {key: step.to_dict() for key, step in sorted(self.steps.items())},
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "Plan":
        return cls(
            plan_id=str(payload["plan_id"]),
            goal_id=str(payload["goal_id"]),
            steps={key: PlanStep.from_dict(value)
                   for key, value in (payload.get("steps") or {}).items()},
            revision=int(payload.get("revision", 1)),
            parent_revision=payload.get("parent_revision"),
            created_reason=str(payload.get("created_reason", "")),
        )


# --- observations -----------------------------------------------------------

@dataclass(frozen=True, slots=True)
class InvocationResult:
    invocation_id: str
    provider: str
    capability: str
    status: str
    outputs: tuple[str, ...] = ()
    evidence: tuple[dict[str, Any], ...] = ()
    artifacts: tuple[str, ...] = ()
    error: str | None = None
    tool_calls: int = 0
    wall_seconds: float = 0.0
    started_at: str = ""
    finished_at: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require(self.status, INVOCATION_STATUSES, "UNKNOWN_INVOCATION_STATUS")

    def to_dict(self) -> dict[str, Any]:
        return {
            "invocation_id": self.invocation_id,
            "provider": self.provider,
            "capability": self.capability,
            "status": self.status,
            "outputs": list(self.outputs),
            "evidence": [dict(item) for item in self.evidence],
            "artifacts": list(self.artifacts),
            "error": self.error,
            "tool_calls": self.tool_calls,
            "wall_seconds": round(self.wall_seconds, 6),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "provenance": dict(self.provenance),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "InvocationResult":
        return cls(
            invocation_id=str(payload["invocation_id"]),
            provider=str(payload["provider"]),
            capability=str(payload["capability"]),
            status=str(payload["status"]),
            outputs=tuple(payload.get("outputs", ())),
            evidence=tuple(payload.get("evidence", ())),
            artifacts=tuple(payload.get("artifacts", ())),
            error=payload.get("error"),
            tool_calls=int(payload.get("tool_calls", 0)),
            wall_seconds=float(payload.get("wall_seconds", 0.0)),
            started_at=str(payload.get("started_at", "")),
            finished_at=str(payload.get("finished_at", "")),
            provenance=dict(payload.get("provenance", {})),
        )


@dataclass(frozen=True, slots=True)
class Observation:
    """Append-only record of what an attempt actually produced."""

    observation_id: str
    step_id: str
    invocation_id: str
    provider: str
    capability: str
    status: str
    verified: bool
    decision: str
    rationale: str
    attempt: int
    evidence_ids: tuple[str, ...] = ()
    artifact_paths: tuple[str, ...] = ()
    error: str | None = None
    created_at: str = ""
    inputs_digest: str = ""

    def __post_init__(self) -> None:
        _require(self.status, INVOCATION_STATUSES, "UNKNOWN_OBSERVATION_STATUS")
        _require(self.decision, DECISIONS, "UNKNOWN_DECISION")

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "observation_id": self.observation_id,
            "step_id": self.step_id,
            "invocation_id": self.invocation_id,
            "provider": self.provider,
            "capability": self.capability,
            "status": self.status,
            "verified": self.verified,
            "decision": self.decision,
            "rationale": self.rationale,
            "attempt": self.attempt,
            "evidence_ids": list(self.evidence_ids),
            "artifact_paths": list(self.artifact_paths),
            "error": self.error,
            "created_at": self.created_at,
        }
        if self.inputs_digest:
            payload["inputs_digest"] = self.inputs_digest
        return payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "Observation":
        return cls(
            observation_id=str(payload["observation_id"]),
            step_id=str(payload["step_id"]),
            invocation_id=str(payload["invocation_id"]),
            provider=str(payload["provider"]),
            capability=str(payload["capability"]),
            status=str(payload["status"]),
            verified=bool(payload["verified"]),
            decision=str(payload["decision"]),
            rationale=str(payload.get("rationale", "")),
            attempt=int(payload.get("attempt", 1)),
            evidence_ids=tuple(payload.get("evidence_ids", ())),
            artifact_paths=tuple(payload.get("artifact_paths", ())),
            error=payload.get("error"),
            created_at=str(payload.get("created_at", "")),
            inputs_digest=str(payload.get("inputs_digest", "")),
        )


# --- run state --------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StateRecord:
    seq: int
    state: str
    reason: str
    at: str

    def __post_init__(self) -> None:
        _require(self.state, RUN_STATES, "UNKNOWN_RUN_STATE")

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "state": self.state, "reason": self.reason, "at": self.at}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "StateRecord":
        return cls(seq=int(payload["seq"]), state=str(payload["state"]),
                   reason=str(payload.get("reason", "")), at=str(payload.get("at", "")))


def assert_transition(current: str, target: str) -> None:
    """Guard a run-state transition; raises on any unlisted edge."""

    _require(current, RUN_STATES, "UNKNOWN_RUN_STATE")
    _require(target, RUN_STATES, "UNKNOWN_RUN_STATE")
    if target not in ALLOWED_RUN_TRANSITIONS[current]:
        raise AgentContractError(f"ILLEGAL_STATE_TRANSITION:{current}->{target}")
