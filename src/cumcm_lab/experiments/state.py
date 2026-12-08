"""Evidence-gated project-state transitions shared by modeling workflows."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..io.tabular import atomic_write_json


STATE_ORDER = [
    "INTAKE",
    "PROBLEM_PARSED",
    "DATA_AUDITED",
    "BASELINE_READY",
    "MODEL_SELECTED",
    "IMPLEMENTED",
    "VALIDATED",
    "PAPER_DRAFTED",
    "REVIEWED",
    "SUBMISSION_READY",
]

FLAGS_BY_STATE = {
    "PROBLEM_PARSED": (
        "materials_registered",
        "mode_confirmed",
        "questions_mapped",
        "constraints_recorded",
    ),
    "DATA_AUDITED": ("data_audit_recorded",),
    "BASELINE_READY": ("baseline_defined",),
    "MODEL_SELECTED": ("model_selected", "validation_designed"),
    "IMPLEMENTED": ("code_run", "experiment_registered", "outputs_generated"),
    "VALIDATED": ("validation_completed",),
    "PAPER_DRAFTED": ("paper_traceable",),
    "REVIEWED": ("strict_review_completed",),
    "SUBMISSION_READY": ("submission_checks_completed", "compliance_checked"),
}


REAL_PROBLEM_H6_STATE = "H6_CONFIRMED_AWAITING_AUTHOR"
REAL_PROBLEM_H6_VALIDATION = "state/human-gate-validation-H6.json"


def _bootstrap_real_problem_h6_state(project: Path, state_path: Path) -> None:
    """Create a generic paper-state adapter only for a verified H6 project."""

    status_path = project / "state" / "project-status.json"
    if not status_path.is_file():
        raise FileNotFoundError(state_path)
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if not isinstance(status, dict) or status.get("schema_version") != 1:
        raise ValueError("Unsupported real-problem project-status schema version.")
    if status.get("workflow_state") != REAL_PROBLEM_H6_STATE:
        raise ValueError("Real-problem generic-state adapter requires confirmed H6.")
    if status.get("blocking_human_gates_now") != []:
        raise ValueError("Real-problem H6 state retains blocking human gates.")
    if status.get("human_gate_validation") != REAL_PROBLEM_H6_VALIDATION:
        raise ValueError("Real-problem H6 validation reference is unsupported.")
    validation_path = project / REAL_PROBLEM_H6_VALIDATION
    if not validation_path.is_file():
        raise FileNotFoundError(validation_path)
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if (
        not isinstance(validation, dict)
        or validation.get("schema_version") != 1
        or validation.get("passed") is not True
    ):
        raise ValueError("Real-problem H6 validation is not confirmed.")
    project_name = status.get("project")
    if not isinstance(project_name, str) or not project_name.strip():
        raise ValueError("Real-problem project-status has no project name.")

    now = datetime.now(timezone.utc).isoformat()
    evidence = ["state/project-status.json", REAL_PROBLEM_H6_VALIDATION]
    completion = {
        flag: False
        for flags in FLAGS_BY_STATE.values()
        for flag in flags
    }
    for state_name in STATE_ORDER[: STATE_ORDER.index("VALIDATED") + 1]:
        for flag in FLAGS_BY_STATE.get(state_name, ()):
            completion[flag] = True
    history = [
        {
            "timestamp": now,
            "from_state": None,
            "to_state": "INTAKE",
            "reason": "Initialized generic state for the verified real-problem adapter.",
            "evidence": [],
            "actor": "real-problem-state-adapter",
        }
    ]
    previous = "INTAKE"
    for state_name in STATE_ORDER[1 : STATE_ORDER.index("VALIDATED") + 1]:
        history.append(
            {
                "timestamp": now,
                "from_state": previous,
                "to_state": state_name,
                "reason": "Verified H6 state adapter initialized for the generic paper workflow.",
                "evidence": evidence,
                "actor": "real-problem-state-adapter",
            }
        )
        previous = state_name
    adapter = {
        "state_version": 1,
        "project_name": project_name,
        "current_state": "VALIDATED",
        "updated_at": now,
        "reason": "Verified H6 state adapter initialized for the generic paper workflow.",
        "evidence": evidence,
        "completion": completion,
        "history": history,
    }
    atomic_write_json(state_path, adapter)


def _migrate_legacy_real_problem_h6_history(
    project: Path, state_path: Path, state: dict[str, object]
) -> dict[str, object]:
    """Repair only the former direct-to-VALIDATED H6 adapter history."""

    status_path = project / "state" / "project-status.json"
    history = state.get("history")
    if not status_path.is_file() or not isinstance(history, list) or not history:
        return state
    first = history[0]
    if not isinstance(first, dict) or not (
        first.get("from_state") is None
        and first.get("to_state") == "VALIDATED"
        and first.get("actor") == "real-problem-state-adapter"
    ):
        return state
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if (
        not isinstance(status, dict)
        or status.get("schema_version") != 1
        or status.get("workflow_state") != REAL_PROBLEM_H6_STATE
        or status.get("human_gate_validation") != REAL_PROBLEM_H6_VALIDATION
    ):
        raise ValueError("Unsupported legacy real-problem H6 adapter state.")
    timestamp = first.get("timestamp")
    if not isinstance(timestamp, str) or not timestamp:
        raise ValueError("Legacy real-problem H6 adapter history lacks timestamp.")
    evidence = first.get("evidence")
    if not isinstance(evidence, list) or not all(isinstance(item, str) for item in evidence):
        raise ValueError("Legacy real-problem H6 adapter history lacks valid evidence.")
    prefix: list[dict[str, object]] = [
        {
            "timestamp": timestamp,
            "from_state": None,
            "to_state": "INTAKE",
            "reason": "Migrated legacy verified H6 generic-state adapter history.",
            "evidence": [],
            "actor": "real-problem-state-adapter",
        }
    ]
    previous = "INTAKE"
    for state_name in STATE_ORDER[1 : STATE_ORDER.index("VALIDATED") + 1]:
        prefix.append(
            {
                "timestamp": timestamp,
                "from_state": previous,
                "to_state": state_name,
                "reason": "Migrated legacy verified H6 generic-state adapter history.",
                "evidence": evidence,
                "actor": "real-problem-state-adapter",
            }
        )
        previous = state_name
    state["history"] = [*prefix, *history[1:]]
    atomic_write_json(state_path, state)
    return state


def advance_state(
    *,
    project: Path,
    target: str,
    evidence: dict[str, list[str]],
    actor: str,
    reason: str,
) -> str:
    """Advance one state at a time or refresh evidence at the current state."""
    state_path = project / "state" / "project-state.yaml"
    if not state_path.is_file():
        _bootstrap_real_problem_h6_state(project, state_path)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state = _migrate_legacy_real_problem_h6_history(project, state_path, state)
    current = state.get("current_state")
    if current not in STATE_ORDER:
        raise ValueError(f"Unknown project state: {current}")
    if target not in STATE_ORDER:
        raise ValueError(f"Unknown target project state: {target}")
    current_index = STATE_ORDER.index(current)
    target_index = STATE_ORDER.index(target)
    if current_index > target_index:
        return str(current)
    if current_index == target_index:
        target_evidence = list(evidence.get(target, []))
        if target != "INTAKE" and not target_evidence:
            raise ValueError(f"State evidence refresh lacks evidence for: {target}")
        refreshed_evidence = [
            item
            for state_name in STATE_ORDER[: target_index + 1]
            for item in evidence.get(state_name, [])
        ]
        if target != "INTAKE" and not refreshed_evidence:
            raise ValueError(f"State evidence refresh is empty for: {target}")
        now = datetime.now(timezone.utc).isoformat()
        state.setdefault("history", []).append(
            {
                "timestamp": now,
                "from_state": current,
                "to_state": current,
                "reason": reason,
                "evidence": list(dict.fromkeys(refreshed_evidence)),
                "actor": actor,
            }
        )
        state["updated_at"] = now
        state["reason"] = reason
        state["evidence"] = list(
            dict.fromkeys([*state.get("evidence", []), *refreshed_evidence])
        )
        atomic_write_json(state_path, state)
        return str(current)

    required_states = STATE_ORDER[
        current_index + 1 : target_index + 1
    ]
    missing = [state_name for state_name in required_states if not evidence.get(state_name)]
    if missing:
        raise ValueError(
            "State transition lacks evidence for: " + ", ".join(missing)
        )

    now = datetime.now(timezone.utc).isoformat()
    all_evidence: list[str] = list(state.get("evidence", []))
    for next_state in required_states:
        transition_evidence = list(dict.fromkeys(evidence[next_state]))
        state.setdefault("history", []).append(
            {
                "timestamp": now,
                "from_state": current,
                "to_state": next_state,
                "reason": reason,
                "evidence": transition_evidence,
                "actor": actor,
            }
        )
        for flag in FLAGS_BY_STATE.get(next_state, ()):
            state.setdefault("completion", {})[flag] = True
        all_evidence.extend(transition_evidence)
        current = next_state

    state["current_state"] = target
    state["updated_at"] = now
    state["reason"] = reason
    state["evidence"] = list(dict.fromkeys(all_evidence))
    atomic_write_json(state_path, state)
    return target
