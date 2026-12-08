"""Cost accounting and LOW_VALUE_LOOP detection for the Agent Runtime (Phase 3).

The runtime must stop paying for effort that buys nothing.  ``CostLedger`` keeps
the accounting the Executor consults after every invocation and that a checkpoint
or audit report consumes later:

* one :class:`~cumcm_lab.agent.types.StepCost` per step, plus the run counters the
  :class:`~cumcm_lab.agent.types.Budget` ceilings are checked against;
* the ``LOW_VALUE_LOOP`` rule — an execution that produced no new evidence, no new
  artifact, no state advance and no reduction of ambiguity is *cost without gain*;
  a step that repeats that ``threshold`` times in a row is looping and must be
  escaped (switch provider, replan, ask the human, stop) instead of retried again;
* :meth:`CostLedger.check_budget`, which turns a budget into a stable verdict with
  a machine-readable reason code such as ``BUDGET_EXCEEDED:max_invocations``.

The ledger is deterministic: it never reads the system clock.  ``wall_seconds``
is accumulated from the invocation or observation the caller records, so replaying
the same records always yields the same numbers.  ``StepCost.estimated`` stays
``True``: provider-reported durations are estimates, not measurements.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .types import (
    INVOCATION_STATUSES,
    AgentContractError,
    Budget,
    InvocationResult,
    Observation,
    StepCost,
)

#: Finding code for a step that keeps spending without gaining anything.
LOW_VALUE_LOOP = "LOW_VALUE_LOOP"

#: Consecutive no-gain executions after which a step is a LOW_VALUE_LOOP.
DEFAULT_LOW_VALUE_LOOP_THRESHOLD = 2

#: Reason code returned by a budget verdict that refuses to spend more.
BUDGET_EXCEEDED = "BUDGET_EXCEEDED"

#: Reason code returned by a budget verdict that still allows work.
BUDGET_OK = "BUDGET_OK"

#: Budget ceilings, in the fixed order used by ``reason`` and ``exceeded``.
BUDGET_DIMENSIONS: tuple[str, ...] = (
    "max_steps",
    "max_invocations",
    "max_tool_calls",
    "max_total_retries",
    "max_wall_seconds",
)

#: Run counter behind each budget ceiling.
_BUDGET_COUNTER: dict[str, str] = {
    "max_steps": "steps",
    "max_invocations": "invocations",
    "max_tool_calls": "tool_calls",
    "max_total_retries": "retries",
    "max_wall_seconds": "wall_seconds",
}

#: Absolute tolerance for the one float ceiling (seconds accumulated by hand).
#: A run that spent exactly its time budget is *at* the ceiling, not over it, and
#: binary floating point must not turn 0.1 + 0.2 into a budget breach.
_WALL_TOLERANCE = 1e-9

#: Rounding slack allowed between a run total and the sum of its step rows, which
#: are rounded to microseconds individually when reported.
_REPORT_WALL_TOLERANCE = 1e-6

#: Version of the ``report()`` payload, so checkpoints can reject unknown shapes.
REPORT_SCHEMA_VERSION = 1

#: Report fields that must be present before a ledger can be rebuilt from one.
REQUIRED_REPORT_FIELDS: tuple[str, ...] = (
    "schema_version",
    "low_value_loop_threshold",
    "totals",
    "steps",
    "providers",
    "low_value_loops",
    "low_value_loop_steps",
)

#: Reported run counter -> the ledger counter that has to reproduce it.
_TOTAL_COUNTERS: dict[str, str] = {
    "invocations": "_invocations",
    "tool_calls": "_tool_calls",
    "retries": "_retries",
    "artifacts": "_artifacts",
    "evidence": "_evidence",
    "low_value_loops": "_loop_events",
}


@dataclass(frozen=True, slots=True)
class BudgetVerdict:
    """The result of checking a :class:`Budget` against the ledger's counters."""

    allowed: bool
    reason: str
    exceeded: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "exceeded": list(self.exceeded),
        }


# --- input coercion ---------------------------------------------------------

def _field(source: Any, name: str, default: Any = None) -> Any:
    """Read ``name`` from a mapping or an object; missing means ``default``."""

    if isinstance(source, Mapping):
        return source.get(name, default)
    return getattr(source, name, default)


def _count(value: Any, field: str) -> int:
    """Coerce a non-negative integral counter, refusing anything else."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AgentContractError(f"INVALID_COST_VALUE:{field}")
    if isinstance(value, float) and not value.is_integer():
        raise AgentContractError(f"INVALID_COST_VALUE:{field}")
    number = int(value)
    if number < 0:
        raise AgentContractError(f"NEGATIVE_COST_VALUE:{field}")
    return number


def _positive_count(value: Any, field: str) -> int:
    number = _count(value, field)
    if number < 1:
        raise AgentContractError(f"INVALID_COST_VALUE:{field}")
    return number


def _seconds(value: Any, field: str) -> float:
    """Coerce a finite, non-negative duration in seconds."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AgentContractError(f"INVALID_COST_VALUE:{field}")
    number = float(value)
    if not math.isfinite(number):
        raise AgentContractError(f"INVALID_COST_VALUE:{field}")
    if number < 0:
        raise AgentContractError(f"NEGATIVE_COST_VALUE:{field}")
    return number


def _step_key(step_id: Any) -> str:
    if not isinstance(step_id, str) or not step_id.strip():
        raise AgentContractError(f"INVALID_STEP_ID:{step_id!r}")
    return step_id.strip()


def _status_of(source: Any) -> str:
    status = _field(source, "status", None)
    if not isinstance(status, str) or not status:
        raise AgentContractError("MISSING_INVOCATION_STATUS")
    if status not in INVOCATION_STATUSES:
        raise AgentContractError(f"UNKNOWN_INVOCATION_STATUS:{status}")
    return status


def _provider_of(source: Any) -> str:
    provider = _field(source, "provider", None)
    if not isinstance(provider, str) or not provider.strip():
        raise AgentContractError("MISSING_INVOCATION_PROVIDER")
    return provider.strip()


def _provenance_retries(source: Any) -> Any:
    provenance = _field(source, "provenance", None)
    if not isinstance(provenance, Mapping):
        return 0
    retries = provenance.get("retries", 0)
    return 0 if retries is None else retries


# --- report reading ---------------------------------------------------------
#
# ``from_report`` treats a checkpoint payload as untrusted input: a field that is
# absent, of the wrong type or inconsistent with the rest of the report is refused
# with a stable code, because rebuilding a partial ledger silently would restart
# the accounting the checkpoint exists to prevent.

def _report_where(path: str, field: str) -> str:
    return f"{path}.{field}" if path else field


def _report_present(payload: Mapping[str, Any], path: str, field: str) -> Any:
    where = _report_where(path, field)
    if field not in payload:
        raise AgentContractError(f"MISSING_COST_REPORT_FIELD:{where}")
    return payload[field]


def _report_count(payload: Mapping[str, Any], field: str, path: str = "") -> int:
    value = _report_present(payload, path, field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
    return value


def _report_seconds(payload: Mapping[str, Any], field: str, path: str = "") -> float:
    value = _report_present(payload, path, field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
    return number


def _report_flag(payload: Mapping[str, Any], field: str, path: str = "") -> bool:
    value = _report_present(payload, path, field)
    if not isinstance(value, bool):
        raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
    return value


def _report_providers(payload: Mapping[str, Any], field: str, path: str = "") -> list[str]:
    """Read a sorted, unique provider list; emptiness is the caller's business.

    A run that never invoked anything legitimately reports no providers, while a
    step that was charged always names the provider it paid for.
    """

    value = _report_present(payload, path, field)
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
    providers: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise AgentContractError(f"INVALID_COST_REPORT:{_report_where(path, field)}")
        if item not in providers:
            providers.append(item)
    return providers


def _report_mapping(payload: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    value = _report_present(payload, "", field)
    if not isinstance(value, Mapping):
        raise AgentContractError(f"INVALID_COST_REPORT:{field}")
    return value


def _report_list(payload: Mapping[str, Any], field: str) -> list[str]:
    value = _report_present(payload, "", field)
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise AgentContractError(f"INVALID_COST_REPORT:{field}")
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise AgentContractError(f"INVALID_COST_REPORT:{field}")
    return list(value)


class CostLedger:
    """Per-step cost accounting, LOW_VALUE_LOOP detection and budget verdicts.

    A ledger is append-only in practice: :meth:`record` is called once per
    executed attempt and only ever adds to the counters.  Detected loops are kept
    as history (``low_value_loops``) while the predicate
    :meth:`is_low_value_loop` answers for the step's *current* streak.
    """

    def __init__(self, *, low_value_loop_threshold: int = DEFAULT_LOW_VALUE_LOOP_THRESHOLD) -> None:
        self.low_value_loop_threshold = _positive_count(
            low_value_loop_threshold, "low_value_loop_threshold"
        )
        self._steps: dict[str, StepCost] = {}
        self._cost_without_gain: dict[str, int] = {}
        self._no_gain_streak: dict[str, int] = {}
        self._low_value_loops: dict[str, int] = {}
        self._invocations = 0
        self._tool_calls = 0
        self._retries = 0
        self._wall_seconds = 0.0
        self._artifacts = 0
        self._evidence = 0
        self._loop_events = 0

    # --- recording ---------------------------------------------------------

    def record(
        self,
        step_id: str,
        invocation: InvocationResult | Observation | Mapping[str, Any],
        *,
        new_evidence: int = 0,
        new_artifacts: int = 0,
        state_advanced: bool = False,
        ambiguity_reduced: bool = False,
        tool_calls: int | None = None,
        wall_seconds: float | None = None,
        retries: int | None = None,
    ) -> StepCost:
        """Charge one execution of ``step_id`` and return its updated cost.

        ``new_evidence`` / ``new_artifacts`` are the counts the caller has already
        established as *new* (deduplicated against earlier observations); they
        default to ``0`` because an unstated gain is not a gain.

        Gain rule: the execution gained if ``new_evidence > 0`` or
        ``new_artifacts > 0`` or ``state_advanced`` or ``ambiguity_reduced``.
        A no-gain execution is charged to ``cost_without_gain``; when a step
        reaches ``low_value_loop_threshold`` no-gain executions in a row it is
        marked ``LOW_VALUE_LOOP``.  Any gain resets the streak.

        ``tool_calls`` / ``wall_seconds`` / ``retries`` override what the source
        carries, which matters for an :class:`~cumcm_lab.agent.types.Observation`:
        it records no duration and no tool count of its own.  Durations are never
        measured here; the caller supplies them.
        """

        step = _step_key(step_id)
        source = invocation
        _status_of(source)  # refuse unknown/missing statuses instead of counting them
        provider = _provider_of(source)

        calls = _count(
            tool_calls if tool_calls is not None else _field(source, "tool_calls", 0) or 0,
            "tool_calls",
        )
        spent = _seconds(
            wall_seconds if wall_seconds is not None else _field(source, "wall_seconds", 0.0) or 0.0,
            "wall_seconds",
        )
        retry_count = _count(
            retries if retries is not None else _provenance_retries(source), "retries"
        )
        evidence_count = _count(new_evidence, "new_evidence")
        artifact_count = _count(new_artifacts, "new_artifacts")
        gained = bool(
            evidence_count > 0 or artifact_count > 0 or state_advanced or ambiguity_reduced
        )

        cost = self._steps.get(step)
        if cost is None:
            cost = StepCost()
            self._steps[step] = cost
        cost.invocations += 1
        if provider not in cost.providers:
            cost.providers.append(provider)
        cost.tool_calls += calls
        cost.retries += retry_count
        cost.wall_seconds += spent
        cost.artifacts += artifact_count
        cost.evidence += evidence_count
        cost.estimated = True

        if gained:
            self._no_gain_streak[step] = 0
        else:
            self._cost_without_gain[step] = self._cost_without_gain.get(step, 0) + 1
            streak = self._no_gain_streak.get(step, 0) + 1
            self._no_gain_streak[step] = streak
            if streak >= self.low_value_loop_threshold:
                self._low_value_loops[step] = self._low_value_loops.get(step, 0) + 1
                self._loop_events += 1
        cost.low_value_loops = self._low_value_loops.get(step, 0)

        self._invocations += 1
        self._tool_calls += calls
        self._retries += retry_count
        self._wall_seconds += spent
        self._artifacts += artifact_count
        self._evidence += evidence_count
        return cost

    # --- per-step views ----------------------------------------------------

    def step_ids(self) -> tuple[str, ...]:
        """Every step that has been charged, sorted."""

        return tuple(sorted(self._steps))

    def step_cost(self, step_id: str) -> StepCost:
        """The live cost record of ``step_id``; unknown steps are refused."""

        step = _step_key(step_id)
        try:
            return self._steps[step]
        except KeyError as exc:
            raise AgentContractError(f"UNKNOWN_STEP_COST:{step}") from exc

    def cost_without_gain(self, step_id: str | None = None) -> int:
        """No-gain executions of one step, or of the whole run when ``None``."""

        if step_id is None:
            return sum(self._cost_without_gain.values())
        step = _step_key(step_id)
        self.step_cost(step)
        return self._cost_without_gain.get(step, 0)

    def no_gain_streak(self, step_id: str) -> int:
        """Consecutive no-gain executions at the end of ``step_id``'s history."""

        step = _step_key(step_id)
        self.step_cost(step)
        return self._no_gain_streak.get(step, 0)

    def low_value_loops(self) -> dict[str, int]:
        """Detected LOW_VALUE_LOOP events per step, for steps that ever looped.

        The count is cumulative history: it never decreases when a step recovers,
        because the waste already happened and an audit report must still show it.
        Use :meth:`is_low_value_loop` for the step's current condition.
        """

        return {step: self._low_value_loops[step] for step in sorted(self._low_value_loops)}

    def low_value_loop_steps(self) -> tuple[str, ...]:
        """Steps currently stuck in a LOW_VALUE_LOOP, sorted."""

        return tuple(
            step
            for step in sorted(self._steps)
            if self._no_gain_streak.get(step, 0) >= self.low_value_loop_threshold
        )

    def is_low_value_loop(self, step_id: str) -> bool:
        """True while ``step_id``'s current no-gain streak is at the threshold.

        A step that is not in the ledger is not looping: the predicate answers a
        yes/no question and never invents a step.  The numeric accessors above are
        stricter and refuse an unrecorded step instead of returning a fake ``0``.
        """

        return step_id in self._steps and self._no_gain_streak.get(step_id, 0) >= (
            self.low_value_loop_threshold
        )

    # --- totals and budget -------------------------------------------------

    def total_cost(self) -> StepCost:
        """The run-wide cost, from the counters the ledger maintains."""

        providers: list[str] = []
        for step in sorted(self._steps):
            for provider in self._steps[step].providers:
                if provider not in providers:
                    providers.append(provider)
        return StepCost(
            invocations=self._invocations,
            providers=sorted(providers),
            tool_calls=self._tool_calls,
            retries=self._retries,
            wall_seconds=self._wall_seconds,
            artifacts=self._artifacts,
            evidence=self._evidence,
            estimated=True,
            low_value_loops=self._loop_events,
        )

    def _usage(self) -> dict[str, Any]:
        return {
            "steps": len(self._steps),
            "invocations": self._invocations,
            "tool_calls": self._tool_calls,
            "retries": self._retries,
            "wall_seconds": self._wall_seconds,
        }

    def check_budget(self, budget: Budget | Mapping[str, Any]) -> BudgetVerdict:
        """Compare the run counters with the ceilings of ``budget``.

        A ceiling is breached as soon as usage *reaches* it: the budget is then
        spent and the next action is refused.  This is the same rule the runtime
        applies to ``max_steps``; allowing usage to sit one unit above every other
        ceiling let a budget of ``N`` invocations buy ``N + 1`` of them.  ``None``
        means the dimension is unconstrained.  ``exceeded`` lists every breached
        dimension in :data:`BUDGET_DIMENSIONS` order and ``reason`` names the first
        one, so the code is stable no matter which ceilings a caller fills in.
        """

        if isinstance(budget, Budget):
            limits: Budget = budget
        elif isinstance(budget, Mapping):
            limits = Budget.from_dict(budget)
        else:
            raise AgentContractError(f"INVALID_BUDGET:{type(budget).__name__}")

        usage = self._usage()
        exceeded: list[str] = []
        for dimension in BUDGET_DIMENSIONS:
            limit = getattr(limits, dimension)
            if limit is None:
                continue
            if isinstance(limit, bool) or not isinstance(limit, (int, float)):
                raise AgentContractError(f"INVALID_BUDGET_LIMIT:{dimension}")
            ceiling = float(limit)
            if not math.isfinite(ceiling):
                raise AgentContractError(f"INVALID_BUDGET_LIMIT:{dimension}")
            if ceiling < 0:
                raise AgentContractError(f"NEGATIVE_BUDGET_LIMIT:{dimension}")
            if usage[_BUDGET_COUNTER[dimension]] - ceiling >= -_WALL_TOLERANCE:
                exceeded.append(dimension)

        if exceeded:
            return BudgetVerdict(
                allowed=False,
                reason=f"{BUDGET_EXCEEDED}:{exceeded[0]}",
                exceeded=tuple(exceeded),
            )
        return BudgetVerdict(allowed=True, reason=BUDGET_OK, exceeded=())

    # --- reporting ---------------------------------------------------------

    def report(self, budget: Budget | Mapping[str, Any] | None = None) -> dict[str, Any]:
        """A JSON-serializable snapshot for checkpoints and audit reports.

        Every key is always present, so consumers can rely on the shape:
        run totals (including ``cost_without_gain`` and ``low_value_loops``), the
        per-step cost records with their streak state, the loop history, the steps
        currently looping, and the budget verdict when a budget is supplied.
        """

        total = self.total_cost()
        verdict = self.check_budget(budget) if budget is not None else None
        return {
            "schema_version": REPORT_SCHEMA_VERSION,
            "estimated": True,
            "low_value_loop_threshold": self.low_value_loop_threshold,
            "totals": {
                "steps": len(self._steps),
                "invocations": total.invocations,
                "tool_calls": total.tool_calls,
                "retries": total.retries,
                "wall_seconds": round(total.wall_seconds, 6),
                "artifacts": total.artifacts,
                "evidence": total.evidence,
                "cost_without_gain": self.cost_without_gain(),
                "low_value_loops": total.low_value_loops,
            },
            "providers": list(total.providers),
            "steps": {
                step: {
                    **self._steps[step].to_dict(),
                    "cost_without_gain": self._cost_without_gain.get(step, 0),
                    "no_gain_streak": self._no_gain_streak.get(step, 0),
                    "low_value_loop": self.is_low_value_loop(step),
                }
                for step in sorted(self._steps)
            },
            "low_value_loops": self.low_value_loops(),
            "low_value_loop_steps": list(self.low_value_loop_steps()),
            "budget": verdict.to_dict() if verdict is not None else None,
        }

    @classmethod
    def from_report(cls, payload: Mapping[str, Any]) -> "CostLedger":
        """Rebuild a ledger from a :meth:`report` payload (checkpoint/resume).

        This is the inverse of :meth:`report`: a resumed run keeps its per-step
        counters, its ``cost_without_gain`` totals, its loop history and its
        no-gain streaks, so the next no-gain execution continues the streak that
        was already burning quota instead of restarting the count at zero.

        The payload is untrusted.  A non-mapping report, an absent required field,
        a field of the wrong type, an unknown ``schema_version`` or a report whose
        totals disagree with its own step rows raises
        :class:`~cumcm_lab.agent.types.AgentContractError` with a stable code
        (``INVALID_COST_REPORT:<field>``, ``MISSING_COST_REPORT_FIELD:<field>``,
        ``UNSUPPORTED_COST_REPORT_VERSION:<value>``,
        ``INCONSISTENT_COST_REPORT:<field>``) — never a silently zeroed ledger.

        ``estimated`` and ``budget`` are informational: the ledger recomputes the
        verdict from the restored counters, so the caller passes the same budget
        to :meth:`check_budget` or :meth:`report` again.
        """

        if not isinstance(payload, Mapping):
            raise AgentContractError(f"INVALID_COST_REPORT:{type(payload).__name__}")
        for field in REQUIRED_REPORT_FIELDS:
            if field not in payload:
                raise AgentContractError(f"MISSING_COST_REPORT_FIELD:{field}")
        version = payload["schema_version"]
        # bool is an int in Python; a checkpoint that wrote ``true`` is not version 1.
        unknown_version = isinstance(version, bool) or not isinstance(version, int)
        if unknown_version or version != REPORT_SCHEMA_VERSION:
            raise AgentContractError(f"UNSUPPORTED_COST_REPORT_VERSION:{version!r}")

        ledger = cls(low_value_loop_threshold=payload["low_value_loop_threshold"])

        totals = payload["totals"]
        if not isinstance(totals, Mapping):
            raise AgentContractError("INVALID_COST_REPORT:totals")
        steps = payload["steps"]
        if not isinstance(steps, Mapping):
            raise AgentContractError("INVALID_COST_REPORT:steps")

        ledger._invocations = _report_count(totals, "invocations", "totals")
        ledger._tool_calls = _report_count(totals, "tool_calls", "totals")
        ledger._retries = _report_count(totals, "retries", "totals")
        ledger._artifacts = _report_count(totals, "artifacts", "totals")
        ledger._evidence = _report_count(totals, "evidence", "totals")
        ledger._wall_seconds = _report_seconds(totals, "wall_seconds", "totals")

        for raw_id, row in steps.items():
            if not isinstance(raw_id, str) or not raw_id.strip():
                raise AgentContractError(f"INVALID_COST_REPORT:steps.{raw_id!r}")
            step = raw_id.strip()
            if not isinstance(row, Mapping):
                raise AgentContractError(f"INVALID_COST_REPORT:steps.{step}")
            path = f"steps.{step}"
            providers = _report_providers(row, "providers", path)
            if not providers:
                raise AgentContractError(f"INCONSISTENT_COST_REPORT:{path}.providers")
            loops = _report_count(row, "low_value_loops", path)
            ledger._steps[step] = StepCost(
                invocations=_report_count(row, "invocations", path),
                providers=providers,
                tool_calls=_report_count(row, "tool_calls", path),
                retries=_report_count(row, "retries", path),
                wall_seconds=_report_seconds(row, "wall_seconds", path),
                artifacts=_report_count(row, "artifacts", path),
                evidence=_report_count(row, "evidence", path),
                estimated=_report_flag(row, "estimated", path),
                low_value_loops=loops,
            )
            ledger._cost_without_gain[step] = _report_count(row, "cost_without_gain", path)
            ledger._no_gain_streak[step] = _report_count(row, "no_gain_streak", path)
            if loops:
                ledger._low_value_loops[step] = loops
            ledger._loop_events += loops
            if _report_flag(row, "low_value_loop", path) != ledger.is_low_value_loop(step):
                raise AgentContractError(f"INCONSISTENT_COST_REPORT:{path}.low_value_loop")
            if ledger._cost_without_gain[step] < ledger._no_gain_streak[step]:
                raise AgentContractError(f"INCONSISTENT_COST_REPORT:{path}.cost_without_gain")
            if ledger.is_low_value_loop(step) and not loops:
                raise AgentContractError(f"INCONSISTENT_COST_REPORT:{path}.low_value_loops")

        if _report_count(totals, "steps", "totals") != len(ledger._steps):
            raise AgentContractError("INCONSISTENT_COST_REPORT:totals.steps")
        for field, attribute in _TOTAL_COUNTERS.items():
            recorded = _report_count(totals, field, "totals")
            summed = sum(getattr(cost, field) for cost in ledger._steps.values())
            if recorded != summed or getattr(ledger, attribute) != recorded:
                raise AgentContractError(f"INCONSISTENT_COST_REPORT:totals.{field}")
        if _report_count(totals, "cost_without_gain", "totals") != ledger.cost_without_gain():
            raise AgentContractError("INCONSISTENT_COST_REPORT:totals.cost_without_gain")

        rows_seconds = sum(cost.wall_seconds for cost in ledger._steps.values())
        slack = _REPORT_WALL_TOLERANCE * (1 + len(ledger._steps))
        if abs(ledger._wall_seconds - rows_seconds) > slack:
            raise AgentContractError("INCONSISTENT_COST_REPORT:totals.wall_seconds")

        if _report_providers(payload, "providers") != list(ledger.total_cost().providers):
            raise AgentContractError("INCONSISTENT_COST_REPORT:providers")
        if dict(_report_mapping(payload, "low_value_loops")) != ledger.low_value_loops():
            raise AgentContractError("INCONSISTENT_COST_REPORT:low_value_loops")
        if _report_list(payload, "low_value_loop_steps") != list(ledger.low_value_loop_steps()):
            raise AgentContractError("INCONSISTENT_COST_REPORT:low_value_loop_steps")

        return ledger
