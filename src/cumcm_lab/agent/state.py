"""Guarded run-state machine for the Agent Runtime.

Transitions are an explicit allow-list (see ``types.ALLOWED_RUN_TRANSITIONS``), so
CREATED/FAILED/NEEDS_HUMAN can never jump straight to COMPLETED.  The history is
append-only: it is the audit trail a reviewer reads, so nothing may rewrite it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .types import AgentContractError, StateRecord, assert_transition


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RunStateMachine:
    run_id: str
    state: str = "CREATED"
    history: list[StateRecord] = field(default_factory=list)
    clock: Callable[[], str] = _utc_now

    def __post_init__(self) -> None:
        if self.state != "CREATED" and not self.history:
            raise AgentContractError("STATE_WITHOUT_HISTORY:" + self.state)
        if self.history and self.history[-1].state != self.state:
            raise AgentContractError(
                f"STATE_HISTORY_MISMATCH:{self.history[-1].state}!={self.state}"
            )

    # --- transitions --------------------------------------------------------
    def transition(self, target: str, reason: str) -> StateRecord:
        assert_transition(self.state, target)
        record = StateRecord(seq=len(self.history) + 1, state=target, reason=reason, at=self.clock())
        self.state = target
        self.history.append(record)
        return record

    def can_transition(self, target: str) -> bool:
        from .types import ALLOWED_RUN_TRANSITIONS

        return target in ALLOWED_RUN_TRANSITIONS.get(self.state, ())

    # --- queries ------------------------------------------------------------
    @property
    def seq(self) -> int:
        return len(self.history)

    def states_visited(self) -> list[str]:
        return [record.state for record in self.history]

    def reason_for(self, state: str) -> str | None:
        for record in reversed(self.history):
            if record.state == state:
                return record.reason
        return None

    def assert_history_consistent(self) -> None:
        """Fail closed if the recorded history is not a legal walk."""

        if not self.history:
            if self.state != "CREATED":
                raise AgentContractError("EMPTY_STATE_HISTORY")
            return
        for index, record in enumerate(self.history):
            if record.seq != index + 1:
                raise AgentContractError(f"STATE_SEQ_GAP:{record.seq}!={index + 1}")
            if index == 0:
                continue
            previous = self.history[index - 1].state
            assert_transition(previous, record.state)
        if self.history[-1].state != self.state:
            raise AgentContractError(
                f"STATE_HISTORY_MISMATCH:{self.history[-1].state}!={self.state}"
            )

    # --- serialization ------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "state": self.state,
            "seq": self.seq,
            "history": [record.to_dict() for record in self.history],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any], *, clock: Callable[[], str] | None = None) -> "RunStateMachine":
        machine = cls(
            run_id=str(payload["run_id"]),
            state=str(payload.get("state", "CREATED")),
            history=[StateRecord.from_dict(item) for item in payload.get("history", [])],
            clock=clock or _utc_now,
        )
        machine.assert_history_consistent()
        return machine
