"""Working memory for one agent run: append-only history and checkpoint/resume.

What this module is
-------------------
``RunMemory`` is the *working memory* of exactly one agent run.  It records what
the run has already seen and decided so that (a) the runtime does not repeat work
that already succeeded, (b) an interrupted run can be resumed from a checkpoint
without losing history, and (c) the cost module can tell whether an attempt
produced new evidence.

What this module is not
-----------------------
* It is **not** cross-user or cross-project long-term memory: nothing here
  outlives the run it belongs to.
* It is **not** a decision maker.  ``planner``, ``runtime`` and the verifier
  decide; this module only records what they did.
* It never stores hidden chain-of-thought.  A decision is a short ``rationale``
  bound to a step, exactly like :class:`~cumcm_lab.agent.types.Observation`.

Append-only contract
--------------------
``observations``, ``decisions``, ``failed_attempts``, ``provider_results``,
``assumptions``, ``unresolved_issues``, ``artifacts``, indexed ``evidence`` and
the plan *revisions* grow by appending only.  There is deliberately no API that
edits or removes one of those records: writing the same key twice is refused
with ``DUPLICATE_RECORD`` instead of silently overwriting history.  The only
mutable state is the *current* plan object, and even there the runtime moves a
step status through :meth:`RunMemory.set_step_status` (current state, not
history; every replan revision stays in :attr:`RunMemory.plans` forever).

A step counts as passed only when the current plan says ``PASSED`` **and** memory
holds a verified ``SUCCESS`` observation for that step.  A bare plan flag is a
claim, not proof, and is reported separately by
:meth:`RunMemory.plan_passed_step_ids`.

Fail-closed checkpoints
-----------------------
:meth:`RunMemory.checkpoint` writes a self-describing JSON document whose
``checkpoint_id`` is the digest of its own content.  :meth:`RunMemory.resume`
refuses anything unreadable, of an unsupported ``schema_version`` or missing a
required section or record field (``CHECKPOINT_INVALID``), and
:meth:`RunMemory.verify_against_checkpoint` reports item-by-item drift codes
(``EVIDENCE_HASH_DRIFT``, ``PLAN_STATE_DRIFT``, ``FAILED_ATTEMPT_DRIFT``, ...)
instead of assuming that a resumed run equals the checkpoint it came from.
"""

from __future__ import annotations

import copy
import hashlib
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from uuid import uuid4

from .types import (
    DECISIONS,
    INVOCATION_STATUSES,
    RUN_STATES,
    STEP_STATUSES,
    AgentContractError,
    Goal,
    InvocationResult,
    Observation,
    Plan,
    StateRecord,
    encoded,
    read_json,
    write_json,
)

#: Version of the checkpoint document written by :meth:`RunMemory.checkpoint`.
MEMORY_SCHEMA_VERSION: int = 1

#: Invocation status a *verified* observation must carry to pass a step.
PASSING_INVOCATION_STATUS: str = "SUCCESS"

# --- stable error and drift codes -------------------------------------------

DUPLICATE_RECORD = "DUPLICATE_RECORD"
INVALID_ARGUMENT = "INVALID_ARGUMENT"
GOAL_ALREADY_SET = "GOAL_ALREADY_SET"
GOAL_MISMATCH = "GOAL_MISMATCH"
REVISION_OUT_OF_ORDER = "REVISION_OUT_OF_ORDER"
UNKNOWN_STEP = "UNKNOWN_STEP"
UNKNOWN_STEP_STATUS = "UNKNOWN_STEP_STATUS"
UNKNOWN_REVISION = "UNKNOWN_REVISION"
UNKNOWN_DECISION = "UNKNOWN_DECISION"
UNKNOWN_INVOCATION_STATUS = "UNKNOWN_INVOCATION_STATUS"
UNKNOWN_RUN_STATE = "UNKNOWN_RUN_STATE"
INDEX_OUT_OF_RANGE = "INDEX_OUT_OF_RANGE"
EVIDENCE_UNREADABLE = "EVIDENCE_UNREADABLE"
EVIDENCE_FINGERPRINT_MISMATCH = "EVIDENCE_FINGERPRINT_MISMATCH"
ARTIFACT_UNREADABLE = "ARTIFACT_UNREADABLE"
ARTIFACT_FINGERPRINT_MISMATCH = "ARTIFACT_FINGERPRINT_MISMATCH"
CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
CHECKPOINT_UNWRITABLE = "CHECKPOINT_UNWRITABLE"

CHECKPOINT_ID_DRIFT = "CHECKPOINT_ID_DRIFT"
RUN_ID_DRIFT = "RUN_ID_DRIFT"
GOAL_DRIFT = "GOAL_DRIFT"
PLAN_STATE_DRIFT = "PLAN_STATE_DRIFT"
OBSERVATION_DRIFT = "OBSERVATION_DRIFT"
DECISION_DRIFT = "DECISION_DRIFT"
EVIDENCE_SET_DRIFT = "EVIDENCE_SET_DRIFT"
EVIDENCE_HASH_DRIFT = "EVIDENCE_HASH_DRIFT"
EVIDENCE_SIZE_DRIFT = "EVIDENCE_SIZE_DRIFT"
EVIDENCE_PATH_DRIFT = "EVIDENCE_PATH_DRIFT"
EVIDENCE_VERIFIED_DRIFT = "EVIDENCE_VERIFIED_DRIFT"
EVIDENCE_FILE_MISSING = "EVIDENCE_FILE_MISSING"
ARTIFACT_SET_DRIFT = "ARTIFACT_SET_DRIFT"
ARTIFACT_REFERENCE_DRIFT = "ARTIFACT_REFERENCE_DRIFT"
FAILED_ATTEMPT_DRIFT = "FAILED_ATTEMPT_DRIFT"
PROVIDER_RESULT_DRIFT = "PROVIDER_RESULT_DRIFT"
ASSUMPTION_DRIFT = "ASSUMPTION_DRIFT"
UNRESOLVED_ISSUE_DRIFT = "UNRESOLVED_ISSUE_DRIFT"
RUN_STATE_DRIFT = "RUN_STATE_DRIFT"

#: Every code :meth:`RunMemory.verify_against_checkpoint` may report.
DRIFT_CODES: tuple[str, ...] = (
    CHECKPOINT_ID_DRIFT,
    RUN_ID_DRIFT,
    GOAL_DRIFT,
    PLAN_STATE_DRIFT,
    OBSERVATION_DRIFT,
    DECISION_DRIFT,
    EVIDENCE_SET_DRIFT,
    EVIDENCE_HASH_DRIFT,
    EVIDENCE_SIZE_DRIFT,
    EVIDENCE_PATH_DRIFT,
    EVIDENCE_VERIFIED_DRIFT,
    ARTIFACT_SET_DRIFT,
    ARTIFACT_REFERENCE_DRIFT,
    FAILED_ATTEMPT_DRIFT,
    PROVIDER_RESULT_DRIFT,
    ASSUMPTION_DRIFT,
    UNRESOLVED_ISSUE_DRIFT,
    RUN_STATE_DRIFT,
)

# --- checkpoint document layout ---------------------------------------------

#: Keys dropped before the content digest is computed.
ENVELOPE_KEYS: tuple[str, ...] = ("checkpoint_id", "created_at")

CHECKPOINT_SECTIONS: tuple[str, ...] = (
    "run_id",
    "goal",
    "plans",
    "current_plan",
    "observations",
    "decisions",
    "evidence_index",
    "failed_attempts",
    "provider_results",
    "assumptions",
    "unresolved_issues",
    "artifacts",
    "run_state",
    "state_history",
    "seq",
)

#: Every key a resumable checkpoint must carry.
CHECKPOINT_REQUIRED_KEYS: tuple[str, ...] = (
    "schema_version",
    "checkpoint_id",
    "created_at",
) + CHECKPOINT_SECTIONS

_LIST_SECTIONS: tuple[str, ...] = (
    "plans",
    "observations",
    "decisions",
    "failed_attempts",
    "provider_results",
    "assumptions",
    "unresolved_issues",
    "artifacts",
    "state_history",
)

_OPTIONAL_OBJECT_SECTIONS: tuple[str, ...] = ("goal", "current_plan", "run_state")

_RECORD_KEYS: dict[str, tuple[str, ...]] = {
    "decisions": ("step_id", "decision", "rationale", "at", "decision_id"),
    "failed_attempts": ("step_id", "capability", "provider", "status", "error", "attempt"),
    "provider_results": ("step_id", "recorded_at", "result"),
    "assumptions": ("assumption_id", "statement", "step_id", "source", "created_at"),
    "unresolved_issues": ("issue_id", "description", "step_id", "severity", "created_at"),
    "artifacts": (
        "artifact_id",
        "path",
        "sha256",
        "size_bytes",
        "step_id",
        "kind",
        "created_at",
    ),
    "state_history": ("seq", "state", "reason", "at"),
    "plans": (
        "plan_id",
        "goal_id",
        "revision",
        "parent_revision",
        "created_reason",
        "recorded_at",
        "steps",
    ),
}

_EVIDENCE_KEYS: tuple[str, ...] = ("path", "sha256", "size_bytes", "source", "verified")

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class MemoryContractError(AgentContractError):
    """A working-memory contract violation, always carrying a stable ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}" if detail else code)


# --- helpers ----------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _copy(value: Any) -> Any:
    """Deep copy so callers can never mutate recorded history in place."""

    return copy.deepcopy(value)


def _normalize_path(path: str | os.PathLike[str]) -> str:
    text = str(path)
    if not text.strip():
        raise MemoryContractError(INVALID_ARGUMENT, "empty_path")
    return Path(text).as_posix()


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256.match(value))


def _fingerprint(
    path: str | os.PathLike[str],
    *,
    sha256: str | None,
    size_bytes: int | None,
    unreadable_code: str,
    mismatch_code: str,
) -> tuple[str, str, int | None]:
    """Resolve ``(posix_path, sha256, size_bytes)`` for a real file.

    A declared digest or size is never trusted blindly: when the file exists it
    is re-hashed and any disagreement is refused.  A path that does not exist is
    refused unless the caller declares a digest explicitly.
    """

    normalized = _normalize_path(path)
    actual_sha: str | None = None
    actual_size: int | None = None
    if Path(normalized).is_file():
        try:
            actual_sha, actual_size = _hash_file(Path(normalized))
        except OSError as exc:
            raise MemoryContractError(unreadable_code, normalized) from exc

    if sha256 is None:
        if actual_sha is None:
            raise MemoryContractError(unreadable_code, normalized)
        digest = actual_sha
    else:
        if not _is_sha256(sha256):
            raise MemoryContractError(INVALID_ARGUMENT, f"sha256:{sha256}")
        if actual_sha is not None and actual_sha != sha256:
            raise MemoryContractError(
                mismatch_code, f"{normalized}:declared_sha256={sha256}:actual={actual_sha}"
            )
        digest = sha256

    if size_bytes is None:
        size: int | None = actual_size
    else:
        size = int(size_bytes)
        if size < 0:
            raise MemoryContractError(INVALID_ARGUMENT, f"size_bytes:{size}")
        if actual_size is not None and actual_size != size:
            raise MemoryContractError(
                mismatch_code, f"{normalized}:declared_size={size}:actual={actual_size}"
            )
    return normalized, digest, size


def content_digest(payload: Mapping[str, Any]) -> str:
    """Content address of a checkpoint payload (``ckpt-<16 hex>``).

    ``checkpoint_id`` and ``created_at`` are excluded so that re-writing the same
    memory produces the same identifier, while any change to recorded content
    changes it.
    """

    content = {key: value for key, value in payload.items() if key not in ENVELOPE_KEYS}
    return "ckpt-" + hashlib.sha256(encoded(content)).hexdigest()[:16]


def _list_drift_detail(
    live: list[Any], stored: list[Any], key: str | None = None
) -> str:
    if len(live) != len(stored):
        return f"count live={len(live)} checkpoint={len(stored)}"
    for index, (left, right) in enumerate(zip(live, stored)):
        if left == right:
            continue
        detail = f"first_mismatch_index={index}"
        if key and isinstance(left, dict) and key in left:
            detail += f" {key}={left[key]!r}"
        return detail
    return "identical"


@dataclass(frozen=True, slots=True)
class CheckpointReport:
    """Result of comparing a live :class:`RunMemory` with a checkpoint file."""

    checkpoint_id: str
    differences: tuple[dict[str, Any], ...] = ()
    checked: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.differences

    def codes(self) -> tuple[str, ...]:
        return tuple(sorted({str(item["code"]) for item in self.differences}))

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "ok": self.ok,
            "checked": list(self.checked),
            "codes": list(self.codes()),
            "differences": [dict(item) for item in self.differences],
        }


# --- working memory ---------------------------------------------------------


class RunMemory:
    """Append-only working memory of one agent run, with checkpoint/resume.

    The runtime owns the *current* plan object returned by
    :meth:`current_plan`; every historical revision is kept as an immutable
    snapshot in :attr:`plans`, so a replan can never erase what was tried.
    """

    def __init__(self, goal: Goal | None = None, *, run_id: str | None = None) -> None:
        self._run_id = run_id or f"run-{uuid4().hex[:12]}"
        self._goal: Goal | None = None
        self._plans: list[dict[str, Any]] = []
        self._current_plan: Plan | None = None
        self._observations: list[Observation] = []
        self._decisions: list[dict[str, Any]] = []
        self._evidence: dict[str, dict[str, Any]] = {}
        self._failures: list[dict[str, Any]] = []
        self._provider_results: list[dict[str, Any]] = []
        self._assumptions: list[dict[str, Any]] = []
        self._unresolved: list[dict[str, Any]] = []
        self._artifacts: list[dict[str, Any]] = []
        self._state_history: list[dict[str, Any]] = []
        if goal is not None:
            self.set_goal(goal)

    # --- identity and read-only views ---------------------------------------

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def goal(self) -> Goal | None:
        return self._goal

    @property
    def plans(self) -> list[dict[str, Any]]:
        """Every plan revision recorded so far, oldest first (copies)."""

        return _copy(self._plans)

    @property
    def observations(self) -> tuple[Observation, ...]:
        return tuple(self._observations)

    @property
    def decisions(self) -> list[dict[str, Any]]:
        return _copy(self._decisions)

    @property
    def evidence_index(self) -> dict[str, dict[str, Any]]:
        return _copy(self._evidence)

    @property
    def failed_attempts(self) -> list[dict[str, Any]]:
        return _copy(self._failures)

    @property
    def provider_results(self) -> list[dict[str, Any]]:
        return _copy(self._provider_results)

    @property
    def assumptions(self) -> list[dict[str, Any]]:
        return _copy(self._assumptions)

    @property
    def unresolved_issues(self) -> list[dict[str, Any]]:
        return _copy(self._unresolved)

    @property
    def artifacts(self) -> list[dict[str, Any]]:
        return _copy(self._artifacts)

    @property
    def state_history(self) -> list[dict[str, Any]]:
        return _copy(self._state_history)

    @property
    def run_state(self) -> dict[str, Any] | None:
        if not self._state_history:
            return None
        return _copy(self._state_history[-1])

    @property
    def seq(self) -> int:
        """Sequence number of the latest recorded run state (``0`` when none)."""

        if not self._state_history:
            return 0
        return int(self._state_history[-1]["seq"])

    @property
    def checkpoint_id(self) -> str:
        """Content address of the memory as it stands right now."""

        return content_digest(self.to_dict())

    # --- append-only writers ------------------------------------------------

    def set_goal(self, goal: Goal) -> Goal:
        """Bind the run's goal once; a different goal is refused, never merged."""

        if not isinstance(goal, Goal):
            raise MemoryContractError(INVALID_ARGUMENT, "goal")
        if self._goal is not None:
            if self._goal.to_dict() != goal.to_dict():
                raise MemoryContractError(GOAL_ALREADY_SET, self._goal.goal_id)
            return self._goal
        self._goal = goal
        return goal

    def add_plan_revision(self, plan: Plan, *, reason: str = "") -> dict[str, Any]:
        """Append a plan revision; earlier revisions are kept verbatim."""

        if not isinstance(plan, Plan):
            raise MemoryContractError(INVALID_ARGUMENT, "plan")
        if not plan.plan_id:
            raise MemoryContractError(INVALID_ARGUMENT, "plan_id")
        if self._goal is not None and plan.goal_id != self._goal.goal_id:
            raise MemoryContractError(GOAL_MISMATCH, f"{plan.goal_id}!={self._goal.goal_id}")
        for entry in self._plans:
            if entry["plan_id"] == plan.plan_id and entry["revision"] == plan.revision:
                raise MemoryContractError(
                    DUPLICATE_RECORD, f"plan:{plan.plan_id}@{plan.revision}"
                )
        revisions = [
            int(entry["revision"]) for entry in self._plans if entry["plan_id"] == plan.plan_id
        ]
        if revisions and plan.revision <= max(revisions):
            raise MemoryContractError(
                REVISION_OUT_OF_ORDER, f"{plan.plan_id}:{plan.revision}<={max(revisions)}"
            )
        entry = plan.to_dict()
        entry["created_reason"] = reason or plan.created_reason
        entry["recorded_at"] = _now()
        self._plans.append(entry)
        self._current_plan = Plan.from_dict(entry)
        return _copy(entry)

    def set_step_status(
        self,
        step_id: str,
        status: str,
        *,
        rationale: str = "",
        attempts: int | None = None,
        evidence: Iterable[Mapping[str, Any]] | None = None,
        artifacts: Iterable[str] | None = None,
    ) -> dict[str, Any]:
        """Move a step of the *current* plan; history is untouched.

        ``rationale`` is appended to the step's ``decision_rationale`` and
        ``evidence``/``artifacts`` are extended, so nothing recorded on the step
        is replaced.
        """

        plan = self._require_current_plan()
        try:
            step = plan.step(step_id)
        except AgentContractError as exc:
            raise MemoryContractError(UNKNOWN_STEP, step_id) from exc
        if status not in STEP_STATUSES:
            raise MemoryContractError(UNKNOWN_STEP_STATUS, str(status))
        step.status = status
        if attempts is not None:
            step.attempts = int(attempts)
        if rationale:
            step.decision_rationale.append(str(rationale))
        if evidence:
            step.evidence.extend(_copy(list(evidence)))
        if artifacts:
            step.artifacts.extend(str(item) for item in artifacts)
        return _copy(step.to_dict())

    def add_observation(self, observation: Observation) -> Observation:
        """Append one observation; the same id can never be written twice."""

        if not isinstance(observation, Observation):
            raise MemoryContractError(INVALID_ARGUMENT, "observation")
        if any(item.observation_id == observation.observation_id for item in self._observations):
            raise MemoryContractError(
                DUPLICATE_RECORD, f"observation:{observation.observation_id}"
            )
        self._observations.append(observation)
        return observation

    def add_decision(
        self,
        step_id: str,
        decision: str,
        rationale: str = "",
        *,
        at: str | None = None,
        decision_id: str | None = None,
    ) -> dict[str, Any]:
        """Append ``{step_id, decision, rationale, at, decision_id}``."""

        if not step_id:
            raise MemoryContractError(INVALID_ARGUMENT, "step_id")
        if decision not in DECISIONS:
            raise MemoryContractError(UNKNOWN_DECISION, str(decision))
        identifier = str(decision_id) if decision_id else f"D-{len(self._decisions) + 1:04d}"
        if any(item["decision_id"] == identifier for item in self._decisions):
            raise MemoryContractError(DUPLICATE_RECORD, f"decision:{identifier}")
        record = {
            "step_id": str(step_id),
            "decision": str(decision),
            "rationale": str(rationale),
            "at": at or _now(),
            "decision_id": identifier,
        }
        self._decisions.append(record)
        return dict(record)

    def record_failure(
        self,
        step_id: str,
        capability: str,
        provider: str,
        status: str,
        *,
        error: str | None = None,
        attempt: int | None = None,
    ) -> dict[str, Any]:
        """Append a failed attempt so the runtime never retries it blindly.

        ``attempt`` defaults to one more than the highest attempt already
        recorded for the same ``step_id``, so the failure list of a step is a
        monotonic attempt history across providers.

        Re-recording the *same* failure (same step, capability, provider,
        attempt, status and error) is refused as a duplicate.  A different
        outcome on an attempt slot the runtime reuses after a replan is a new
        record, not an overwrite: the counter restarts when a plan revision
        replaces a step, and that must not crash the run.
        """

        for name, value in (
            ("step_id", step_id),
            ("capability", capability),
            ("provider", provider),
        ):
            if not value:
                raise MemoryContractError(INVALID_ARGUMENT, name)
        if status not in INVOCATION_STATUSES:
            raise MemoryContractError(UNKNOWN_INVOCATION_STATUS, str(status))
        if attempt is None:
            attempt = 1 + max(
                (int(item["attempt"]) for item in self._failures if item["step_id"] == step_id),
                default=0,
            )
        number = int(attempt)
        if number < 1:
            raise MemoryContractError(INVALID_ARGUMENT, f"attempt:{number}")
        outcome = (
            str(capability),
            str(provider),
            number,
            str(status),
            None if error is None else str(error),
        )
        for item in self._failures:
            if item["step_id"] != step_id:
                continue
            if (
                item["capability"],
                item["provider"],
                int(item["attempt"]),
                item["status"],
                item["error"],
            ) == outcome:
                raise MemoryContractError(
                    DUPLICATE_RECORD,
                    f"failure:{step_id}:{capability}:{provider}@{number}:{status}",
                )
        record = {
            "step_id": str(step_id),
            "capability": str(capability),
            "provider": str(provider),
            "status": str(status),
            "error": None if error is None else str(error),
            "attempt": number,
        }
        self._failures.append(record)
        return dict(record)

    def record_provider_result(
        self, result: InvocationResult, *, step_id: str | None = None
    ) -> dict[str, Any]:
        """Append a raw provider result; one ``invocation_id`` is recorded once."""

        if not isinstance(result, InvocationResult):
            raise MemoryContractError(INVALID_ARGUMENT, "invocation_result")
        if any(
            item["result"]["invocation_id"] == result.invocation_id
            for item in self._provider_results
        ):
            raise MemoryContractError(DUPLICATE_RECORD, f"invocation:{result.invocation_id}")
        record = {
            "step_id": None if step_id is None else str(step_id),
            "recorded_at": _now(),
            "result": result.to_dict(),
        }
        self._provider_results.append(record)
        return _copy(record)

    def index_evidence(
        self,
        evidence_id: str,
        path: str | os.PathLike[str],
        *,
        source: str = "",
        verified: bool = False,
        sha256: str | None = None,
        size_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Index evidence once as ``{path, sha256, size_bytes, source, verified}``.

        The digest is computed from the file unless the caller declares one, in
        which case the file is still re-hashed and any disagreement is refused.
        """

        identifier = str(evidence_id or "")
        if not identifier:
            raise MemoryContractError(INVALID_ARGUMENT, "evidence_id")
        if identifier in self._evidence:
            raise MemoryContractError(DUPLICATE_RECORD, f"evidence:{identifier}")
        normalized, digest, size = _fingerprint(
            path,
            sha256=sha256,
            size_bytes=size_bytes,
            unreadable_code=EVIDENCE_UNREADABLE,
            mismatch_code=EVIDENCE_FINGERPRINT_MISMATCH,
        )
        record = {
            "path": normalized,
            "sha256": digest,
            "size_bytes": size,
            "source": str(source),
            "verified": bool(verified),
        }
        self._evidence[identifier] = record
        return dict(record)

    def add_artifact(
        self,
        path: str | os.PathLike[str],
        *,
        artifact_id: str | None = None,
        step_id: str | None = None,
        kind: str = "",
        sha256: str | None = None,
        size_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Append an artifact reference; the id defaults to its posix path."""

        normalized, digest, size = _fingerprint(
            path,
            sha256=sha256,
            size_bytes=size_bytes,
            unreadable_code=ARTIFACT_UNREADABLE,
            mismatch_code=ARTIFACT_FINGERPRINT_MISMATCH,
        )
        identifier = str(artifact_id) if artifact_id else normalized
        if any(item["artifact_id"] == identifier for item in self._artifacts):
            raise MemoryContractError(DUPLICATE_RECORD, f"artifact:{identifier}")
        record = {
            "artifact_id": identifier,
            "path": normalized,
            "sha256": digest,
            "size_bytes": size,
            "step_id": None if step_id is None else str(step_id),
            "kind": str(kind),
            "created_at": _now(),
        }
        self._artifacts.append(record)
        return _copy(record)

    def add_assumption(
        self,
        statement: str,
        *,
        step_id: str | None = None,
        source: str = "",
        assumption_id: str | None = None,
    ) -> dict[str, Any]:
        text = str(statement).strip()
        if not text:
            raise MemoryContractError(INVALID_ARGUMENT, "statement")
        identifier = str(assumption_id) if assumption_id else f"A-{len(self._assumptions) + 1:04d}"
        if any(item["assumption_id"] == identifier for item in self._assumptions):
            raise MemoryContractError(DUPLICATE_RECORD, f"assumption:{identifier}")
        record = {
            "assumption_id": identifier,
            "statement": text,
            "step_id": None if step_id is None else str(step_id),
            "source": str(source),
            "created_at": _now(),
        }
        self._assumptions.append(record)
        return dict(record)

    def add_unresolved_issue(
        self,
        description: str,
        *,
        step_id: str | None = None,
        severity: str = "open",
        issue_id: str | None = None,
    ) -> dict[str, Any]:
        text = str(description).strip()
        if not text:
            raise MemoryContractError(INVALID_ARGUMENT, "description")
        identifier = str(issue_id) if issue_id else f"U-{len(self._unresolved) + 1:04d}"
        if any(item["issue_id"] == identifier for item in self._unresolved):
            raise MemoryContractError(DUPLICATE_RECORD, f"unresolved_issue:{identifier}")
        record = {
            "issue_id": identifier,
            "description": text,
            "step_id": None if step_id is None else str(step_id),
            "severity": str(severity),
            "created_at": _now(),
        }
        self._unresolved.append(record)
        return dict(record)

    def record_run_state(
        self, state: str, reason: str = "", *, at: str | None = None
    ) -> dict[str, Any]:
        """Append a run-state record; transition guarding belongs to ``state``."""

        if state not in RUN_STATES:
            raise MemoryContractError(UNKNOWN_RUN_STATE, str(state))
        record = StateRecord(
            seq=len(self._state_history) + 1,
            state=str(state),
            reason=str(reason),
            at=at or _now(),
        ).to_dict()
        self._state_history.append(record)
        return dict(record)

    # --- queries the runtime uses to avoid repeated work ---------------------

    def _require_current_plan(self) -> Plan:
        if self._current_plan is None:
            raise MemoryContractError(INVALID_ARGUMENT, "no_plan")
        return self._current_plan

    def current_plan(self) -> Plan | None:
        """The live working plan (owned by the runtime loop), or ``None``."""

        return self._current_plan

    def plan_revision(self, revision: int) -> Plan:
        """An independent copy of a recorded revision (history is read-only)."""

        for entry in reversed(self._plans):
            if int(entry["revision"]) == int(revision):
                return Plan.from_dict(_copy(entry))
        raise MemoryContractError(UNKNOWN_REVISION, str(revision))

    def has_failed_before(self, capability: str, provider: str | None = None) -> bool:
        """True when this capability (and provider) already failed in this run."""

        for item in self._failures:
            if item["capability"] != capability:
                continue
            if provider is None or item["provider"] == provider:
                return True
        return False

    def failed_attempts_for(self, step_id: str) -> list[dict[str, Any]]:
        return _copy([item for item in self._failures if item["step_id"] == step_id])

    def observations_for(self, step_id: str) -> list[Observation]:
        return [item for item in self._observations if item.step_id == step_id]

    def plan_passed_step_ids(self) -> set[str]:
        """Steps the *current plan* claims as ``PASSED`` (a claim, not proof)."""

        plan = self._current_plan
        if plan is None:
            return set()
        return {step_id for step_id, step in plan.steps.items() if step.status == "PASSED"}

    def passed_step_ids(self) -> set[str]:
        """Steps that are provably done and may be skipped after a resume.

        A step qualifies only when the current plan marks it ``PASSED`` **and** a
        verified ``SUCCESS`` observation exists for it.  The plan flag alone is
        never treated as evidence of work that actually happened.
        """

        plan = self._current_plan
        if plan is None:
            return set()
        passed: set[str] = set()
        for step_id, step in plan.steps.items():
            if step.status != "PASSED":
                continue
            if any(
                item.step_id == step_id
                and item.status == PASSING_INVOCATION_STATUS
                and item.verified
                for item in self._observations
            ):
                passed.add(step_id)
        return passed

    def verified_evidence(self) -> dict[str, dict[str, Any]]:
        return _copy(
            {key: value for key, value in self._evidence.items() if value.get("verified")}
        )

    def evidence_gain_since(self, observation_index: int) -> int:
        """New evidence ids referenced by observations at or after the cursor.

        The cost module records ``len(memory.observations)`` when it last checked
        and passes it back here; evidence already referenced before the cursor
        does not count twice.
        """

        index = int(observation_index)
        if index < 0 or index > len(self._observations):
            raise MemoryContractError(
                INDEX_OUT_OF_RANGE, f"{index} not in 0..{len(self._observations)}"
            )
        before = {
            evidence_id
            for item in self._observations[:index]
            for evidence_id in item.evidence_ids
        }
        after = {
            evidence_id
            for item in self._observations[index:]
            for evidence_id in item.evidence_ids
        }
        return len(after - before)

    # --- checkpoint / resume ------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """The checkpoint content of this memory (no envelope fields)."""

        return {
            "schema_version": MEMORY_SCHEMA_VERSION,
            "run_id": self._run_id,
            "goal": self._goal.to_dict() if self._goal is not None else None,
            "plans": _copy(self._plans),
            "current_plan": (
                self._current_plan.to_dict() if self._current_plan is not None else None
            ),
            "observations": [item.to_dict() for item in self._observations],
            "decisions": _copy(self._decisions),
            "evidence_index": _copy(self._evidence),
            "failed_attempts": _copy(self._failures),
            "provider_results": _copy(self._provider_results),
            "assumptions": _copy(self._assumptions),
            "unresolved_issues": _copy(self._unresolved),
            "artifacts": _copy(self._artifacts),
            "run_state": None if not self._state_history else _copy(self._state_history[-1]),
            "state_history": _copy(self._state_history),
            "seq": self.seq,
        }

    def checkpoint(self, path: str | os.PathLike[str]) -> Path:
        """Write the complete memory, atomically, as one JSON document."""

        target = Path(path)
        payload = self.to_dict()
        payload["checkpoint_id"] = content_digest(payload)
        payload["created_at"] = _now()
        temporary = target.with_name(target.name + ".tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            write_json(temporary, payload)
            os.replace(temporary, target)
        except OSError as exc:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise MemoryContractError(CHECKPOINT_UNWRITABLE, str(target)) from exc
        return target

    @classmethod
    def resume(cls, path: str | os.PathLike[str]) -> "RunMemory":
        """Rebuild a memory from a checkpoint; invalid documents fail closed."""

        payload = load_checkpoint(path)
        return cls._restore(payload)

    @classmethod
    def _restore(cls, payload: Mapping[str, Any]) -> "RunMemory":
        memory = cls(run_id=str(payload["run_id"]))
        memory._goal = _goal_from_dict(payload["goal"])
        memory._plans = _copy(payload["plans"])
        memory._current_plan = (
            Plan.from_dict(payload["current_plan"]) if payload["current_plan"] is not None else None
        )
        memory._observations = [Observation.from_dict(item) for item in payload["observations"]]
        memory._decisions = _copy(payload["decisions"])
        memory._evidence = {
            str(key): _copy(value) for key, value in payload["evidence_index"].items()
        }
        memory._failures = _copy(payload["failed_attempts"])
        memory._provider_results = _copy(payload["provider_results"])
        memory._assumptions = _copy(payload["assumptions"])
        memory._unresolved = _copy(payload["unresolved_issues"])
        memory._artifacts = _copy(payload["artifacts"])
        memory._state_history = _copy(payload["state_history"])
        return memory

    def verify_against_checkpoint(
        self, path: str | os.PathLike[str], *, strict: bool = False
    ) -> CheckpointReport:
        """Compare this memory with a checkpoint file, item by item.

        Returns a report carrying specific drift codes.  With ``strict=True`` the
        first difference is raised as :class:`MemoryContractError` instead.
        """

        payload = load_checkpoint(path)
        live = self.to_dict()
        differences: list[dict[str, Any]] = []

        if live["run_id"] != payload["run_id"]:
            _add(differences, RUN_ID_DRIFT, "run_id", f"{live['run_id']}!={payload['run_id']}")
        if live["goal"] != payload["goal"]:
            _add(differences, GOAL_DRIFT, "goal", "goal differs from the checkpoint")
        if live["plans"] != payload["plans"]:
            _add(
                differences,
                PLAN_STATE_DRIFT,
                "plans",
                _list_drift_detail(live["plans"], payload["plans"], "revision"),
            )
        if live["current_plan"] != payload["current_plan"]:
            _add(
                differences,
                PLAN_STATE_DRIFT,
                "current_plan",
                "current plan state differs from the checkpoint",
            )
        if live["observations"] != payload["observations"]:
            _add(
                differences,
                OBSERVATION_DRIFT,
                "observations",
                _list_drift_detail(live["observations"], payload["observations"], "observation_id"),
            )
        if live["decisions"] != payload["decisions"]:
            _add(
                differences,
                DECISION_DRIFT,
                "decisions",
                _list_drift_detail(live["decisions"], payload["decisions"], "decision_id"),
            )
        differences.extend(_evidence_differences(live["evidence_index"], payload["evidence_index"]))
        if live["failed_attempts"] != payload["failed_attempts"]:
            _add(
                differences,
                FAILED_ATTEMPT_DRIFT,
                "failed_attempts",
                _list_drift_detail(live["failed_attempts"], payload["failed_attempts"], "step_id"),
            )
        if live["provider_results"] != payload["provider_results"]:
            _add(
                differences,
                PROVIDER_RESULT_DRIFT,
                "provider_results",
                _list_drift_detail(live["provider_results"], payload["provider_results"]),
            )
        if live["assumptions"] != payload["assumptions"]:
            _add(
                differences,
                ASSUMPTION_DRIFT,
                "assumptions",
                _list_drift_detail(live["assumptions"], payload["assumptions"], "assumption_id"),
            )
        if live["unresolved_issues"] != payload["unresolved_issues"]:
            _add(
                differences,
                UNRESOLVED_ISSUE_DRIFT,
                "unresolved_issues",
                _list_drift_detail(
                    live["unresolved_issues"], payload["unresolved_issues"], "issue_id"
                ),
            )
        differences.extend(_artifact_differences(live["artifacts"], payload["artifacts"]))
        if live["run_state"] != payload["run_state"] or live["seq"] != payload["seq"]:
            _add(
                differences,
                RUN_STATE_DRIFT,
                "run_state",
                f"state/seq live={live['run_state']}@{live['seq']} "
                f"checkpoint={payload['run_state']}@{payload['seq']}",
            )

        # Two independent checks: the memory no longer hashes to the recorded id
        # (it advanced), and the document no longer hashes to its own recorded id
        # (it was edited after it was written).
        stored_id = str(payload["checkpoint_id"])
        live_id = content_digest(live)
        internal_id = content_digest(payload)
        notes: list[str] = []
        if live_id != stored_id:
            notes.append(f"live={live_id}")
        if internal_id != stored_id:
            notes.append(f"content={internal_id}")
        if notes:
            _add(
                differences,
                CHECKPOINT_ID_DRIFT,
                "checkpoint_id",
                f"recorded={stored_id} " + " ".join(notes),
            )

        report = CheckpointReport(
            checkpoint_id=stored_id,
            differences=tuple(differences),
            checked=VERIFIED_SECTIONS,
        )
        if strict and differences:
            first = differences[0]
            raise MemoryContractError(
                str(first["code"]),
                ";".join(f"{item['code']}@{item['section']}" for item in differences),
            )
        return report

    def check_evidence_files(self) -> list[dict[str, Any]]:
        """Re-hash indexed evidence on disk; findings, never silent acceptance."""

        findings: list[dict[str, Any]] = []
        for evidence_id, record in self._evidence.items():
            path = Path(str(record["path"]))
            if not path.is_file():
                findings.append(
                    {
                        "evidence_id": evidence_id,
                        "code": EVIDENCE_FILE_MISSING,
                        "detail": str(record["path"]),
                    }
                )
                continue
            actual_sha, actual_size = _hash_file(path)
            if actual_sha != record["sha256"]:
                findings.append(
                    {
                        "evidence_id": evidence_id,
                        "code": EVIDENCE_HASH_DRIFT,
                        "detail": f"indexed={record['sha256']} on_disk={actual_sha}",
                    }
                )
            if record["size_bytes"] is not None and actual_size != record["size_bytes"]:
                findings.append(
                    {
                        "evidence_id": evidence_id,
                        "code": EVIDENCE_SIZE_DRIFT,
                        "detail": f"indexed={record['size_bytes']} on_disk={actual_size}",
                    }
                )
        return findings


#: Sections examined by :meth:`RunMemory.verify_against_checkpoint`.
VERIFIED_SECTIONS: tuple[str, ...] = CHECKPOINT_SECTIONS + ("checkpoint_id",)


def _add(differences: list[dict[str, Any]], code: str, section: str, detail: str) -> None:
    differences.append({"code": code, "section": section, "detail": detail})


def _evidence_differences(
    live: Mapping[str, Any], stored: Mapping[str, Any]
) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    only_live = sorted(set(live) - set(stored))
    only_checkpoint = sorted(set(stored) - set(live))
    if only_live or only_checkpoint:
        _add(
            differences,
            EVIDENCE_SET_DRIFT,
            "evidence_index",
            f"only_live={only_live} only_checkpoint={only_checkpoint}",
        )
    for key in sorted(set(live) & set(stored)):
        left = live[key]
        right = stored[key]
        if left.get("sha256") != right.get("sha256"):
            _add(
                differences,
                EVIDENCE_HASH_DRIFT,
                "evidence_index",
                f"{key}:live={left.get('sha256')} checkpoint={right.get('sha256')}",
            )
        if left.get("size_bytes") != right.get("size_bytes"):
            _add(
                differences,
                EVIDENCE_SIZE_DRIFT,
                "evidence_index",
                f"{key}:live={left.get('size_bytes')} checkpoint={right.get('size_bytes')}",
            )
        if left.get("path") != right.get("path"):
            _add(
                differences,
                EVIDENCE_PATH_DRIFT,
                "evidence_index",
                f"{key}:live={left.get('path')} checkpoint={right.get('path')}",
            )
        if bool(left.get("verified")) != bool(right.get("verified")):
            _add(
                differences,
                EVIDENCE_VERIFIED_DRIFT,
                "evidence_index",
                f"{key}:live={left.get('verified')} checkpoint={right.get('verified')}",
            )
    return differences


def _artifact_differences(
    live: list[dict[str, Any]], stored: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    live_index = {str(item.get("artifact_id")): item for item in live}
    stored_index = {str(item.get("artifact_id")): item for item in stored}
    only_live = sorted(set(live_index) - set(stored_index))
    only_checkpoint = sorted(set(stored_index) - set(live_index))
    if only_live or only_checkpoint:
        _add(
            differences,
            ARTIFACT_SET_DRIFT,
            "artifacts",
            f"only_live={only_live} only_checkpoint={only_checkpoint}",
        )
    for key in sorted(set(live_index) & set(stored_index)):
        left = live_index[key]
        right = stored_index[key]
        if left.get("path") != right.get("path") or left.get("sha256") != right.get("sha256"):
            _add(
                differences,
                ARTIFACT_REFERENCE_DRIFT,
                "artifacts",
                f"{key}:live={left.get('path')}@{left.get('sha256')} "
                f"checkpoint={right.get('path')}@{right.get('sha256')}",
            )
    return differences


# --- checkpoint loading (fail closed) ---------------------------------------


def _goal_from_dict(payload: Mapping[str, Any] | None) -> Goal | None:
    if payload is None:
        return None
    return Goal(
        goal_id=str(payload["goal_id"]),
        statement=str(payload["statement"]),
        question_id=str(payload["question_id"]),
        required_capabilities=tuple(str(item) for item in payload["required_capabilities"]),
        success_criteria=tuple(str(item) for item in payload.get("success_criteria", ())),
    )


def _invalid(detail: str, cause: BaseException | None = None) -> MemoryContractError:
    error = MemoryContractError(CHECKPOINT_INVALID, detail)
    if cause is not None:
        error.__cause__ = cause
    return error


def load_checkpoint(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read and structurally validate a checkpoint document.

    Anything unreadable, of another ``schema_version``, missing a required
    section or missing a required record field raises
    ``CHECKPOINT_INVALID`` — a partly readable checkpoint is never resumed.
    """

    try:
        payload = read_json(path)
    except (OSError, ValueError) as exc:  # JSONDecodeError and UnicodeDecodeError included
        raise _invalid(f"unreadable:{path}", exc) from exc
    if not isinstance(payload, dict):
        raise _invalid("root_not_object")
    missing = [key for key in CHECKPOINT_REQUIRED_KEYS if key not in payload]
    if missing:
        raise _invalid("missing:" + ",".join(missing))
    version = payload["schema_version"]
    if version != MEMORY_SCHEMA_VERSION:
        raise _invalid(f"schema_version:{version!r}")
    if not isinstance(payload["checkpoint_id"], str) or not payload["checkpoint_id"]:
        raise _invalid("checkpoint_id")
    if not isinstance(payload["created_at"], str) or not payload["created_at"]:
        raise _invalid("created_at")
    if not isinstance(payload["run_id"], str) or not payload["run_id"]:
        raise _invalid("run_id")
    if not isinstance(payload["seq"], int) or isinstance(payload["seq"], bool):
        raise _invalid("seq")
    for key in _LIST_SECTIONS:
        if not isinstance(payload[key], list):
            raise _invalid(f"shape:{key}")
        for item in payload[key]:
            if not isinstance(item, dict):
                raise _invalid(f"shape:{key}")
    if not isinstance(payload["evidence_index"], dict):
        raise _invalid("shape:evidence_index")
    for key in _OPTIONAL_OBJECT_SECTIONS:
        if payload[key] is not None and not isinstance(payload[key], dict):
            raise _invalid(f"shape:{key}")
    _validate_records(payload)
    return payload


def _validate_records(payload: Mapping[str, Any]) -> None:
    """Refuse records whose required fields are missing or not decodable."""

    for section, keys in _RECORD_KEYS.items():
        for item in payload[section]:
            absent = [key for key in keys if key not in item]
            if absent:
                raise _invalid(f"missing:{section}:" + ",".join(absent))
    for key, value in payload["evidence_index"].items():
        if not isinstance(value, dict):
            raise _invalid(f"shape:evidence_index:{key}")
        absent = [field for field in _EVIDENCE_KEYS if field not in value]
        if absent:
            raise _invalid(f"missing:evidence_index:{key}:" + ",".join(absent))
    try:
        _goal_from_dict(payload["goal"])
        for entry in payload["plans"]:
            Plan.from_dict(entry)
        if payload["current_plan"] is not None:
            Plan.from_dict(payload["current_plan"])
        for item in payload["observations"]:
            Observation.from_dict(item)
        for item in payload["state_history"]:
            StateRecord.from_dict(item)
        for item in payload["provider_results"]:
            if not isinstance(item["result"], dict):
                raise TypeError("result")
            InvocationResult.from_dict(item["result"])
    except MemoryContractError:
        raise
    except (KeyError, TypeError, ValueError, AgentContractError) as exc:
        raise _invalid("undecodable:" + type(exc).__name__, exc) from exc


__all__ = [
    "ARTIFACT_FINGERPRINT_MISMATCH",
    "ARTIFACT_REFERENCE_DRIFT",
    "ARTIFACT_SET_DRIFT",
    "ARTIFACT_UNREADABLE",
    "ASSUMPTION_DRIFT",
    "CHECKPOINT_ID_DRIFT",
    "CHECKPOINT_INVALID",
    "CHECKPOINT_REQUIRED_KEYS",
    "CHECKPOINT_SECTIONS",
    "CHECKPOINT_UNWRITABLE",
    "CheckpointReport",
    "DECISION_DRIFT",
    "DRIFT_CODES",
    "DUPLICATE_RECORD",
    "EVIDENCE_FILE_MISSING",
    "EVIDENCE_FINGERPRINT_MISMATCH",
    "EVIDENCE_HASH_DRIFT",
    "EVIDENCE_PATH_DRIFT",
    "EVIDENCE_SET_DRIFT",
    "EVIDENCE_SIZE_DRIFT",
    "EVIDENCE_UNREADABLE",
    "EVIDENCE_VERIFIED_DRIFT",
    "FAILED_ATTEMPT_DRIFT",
    "GOAL_ALREADY_SET",
    "GOAL_DRIFT",
    "GOAL_MISMATCH",
    "INDEX_OUT_OF_RANGE",
    "INVALID_ARGUMENT",
    "MEMORY_SCHEMA_VERSION",
    "MemoryContractError",
    "OBSERVATION_DRIFT",
    "PASSING_INVOCATION_STATUS",
    "PLAN_STATE_DRIFT",
    "PROVIDER_RESULT_DRIFT",
    "REVISION_OUT_OF_ORDER",
    "RUN_ID_DRIFT",
    "RUN_STATE_DRIFT",
    "RunMemory",
    "UNKNOWN_DECISION",
    "UNKNOWN_INVOCATION_STATUS",
    "UNKNOWN_REVISION",
    "UNKNOWN_RUN_STATE",
    "UNKNOWN_STEP",
    "UNKNOWN_STEP_STATUS",
    "UNRESOLVED_ISSUE_DRIFT",
    "VERIFIED_SECTIONS",
    "content_digest",
    "load_checkpoint",
]
