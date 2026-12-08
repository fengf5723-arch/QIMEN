"""Gate: the Agent Runtime state contract.

Checks that the run-state machine stays guarded, that history stays append-only,
and that the runtime never writes a state directly (bypassing the allow-list).
Anything that cannot be determined is reported as UNKNOWN and fails the gate.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from _bootstrap import bootstrap_bundle  # noqa: E402

bootstrap_bundle(__file__)

from cumcm_lab.agent.types import (  # noqa: E402
    ALLOWED_RUN_TRANSITIONS,
    RUN_STATES,
    STEP_STATUSES,
    assert_transition,
)

#: Edges that must never exist, whatever the recovery story is.
FORBIDDEN_EDGES = (
    ("CREATED", "COMPLETED"),
    ("FAILED", "COMPLETED"),
    ("NEEDS_HUMAN", "COMPLETED"),
    ("BLOCKED", "COMPLETED"),
    ("CANCELLED", "COMPLETED"),
)

#: Direct assignment to the machine state in the runtime would bypass the guard.
#: The lookahead keeps comparisons such as ``==`` out of the match.
DIRECT_STATE_WRITE = re.compile(r"\.state\s*=(?!=)")
#: Mutating history in place is equally unacceptable.
HISTORY_MUTATION = re.compile(r"\.(history)\.(append|insert|pop|clear|remove)\(")


def check_transition_table() -> list[dict]:
    findings: list[dict] = []
    if set(ALLOWED_RUN_TRANSITIONS) != set(RUN_STATES):
        missing = sorted(set(RUN_STATES) - set(ALLOWED_RUN_TRANSITIONS))
        findings.append({"code": "STATE_NOT_IN_TABLE", "detail": ",".join(missing)})
    for source, targets in ALLOWED_RUN_TRANSITIONS.items():
        for target in targets:
            if target not in RUN_STATES:
                findings.append({"code": "UNKNOWN_TARGET_STATE", "detail": f"{source}->{target}"})
            if source == target:
                findings.append({"code": "SELF_TRANSITION", "detail": source})
    for source, target in FORBIDDEN_EDGES:
        if target in ALLOWED_RUN_TRANSITIONS.get(source, ()):
            findings.append({"code": "FORBIDDEN_EDGE", "detail": f"{source}->{target}"})
    return findings


def check_guard_behaviour() -> list[dict]:
    findings: list[dict] = []
    for source, target in FORBIDDEN_EDGES:
        try:
            assert_transition(source, target)
        except Exception:
            continue
        findings.append({"code": "GUARD_DID_NOT_REFUSE", "detail": f"{source}->{target}"})
    return findings


def check_step_statuses() -> list[dict]:
    findings: list[dict] = []
    planner = REPO_ROOT / "src" / "cumcm_lab" / "agent" / "planner.py"
    text = planner.read_text(encoding="utf-8")
    for status in re.findall(r'status\s*=\s*"([A-Z_]+)"', text):
        if status not in STEP_STATUSES:
            findings.append({"code": "UNKNOWN_STEP_STATUS_IN_PLANNER", "detail": status})
    return findings


def check_runtime_uses_the_guard() -> list[dict]:
    findings: list[dict] = []
    runtime = REPO_ROOT / "src" / "cumcm_lab" / "agent" / "runtime.py"
    if not runtime.is_file():
        return [{"code": "RUNTIME_MODULE_MISSING", "detail": str(runtime)}]
    text = runtime.read_text(encoding="utf-8")
    if "transition(" not in text:
        findings.append({"code": "RUNTIME_DOES_NOT_TRANSITION_VIA_MACHINE", "detail": "no transition() call"})
    for match in DIRECT_STATE_WRITE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        line = text[line_start:text.find("\n", match.start())].strip()
        if line.startswith("self.state =") or "machine.state" in line:
            findings.append({"code": "DIRECT_STATE_WRITE", "detail": line[:80]})
    for match in HISTORY_MUTATION.finditer(text):
        findings.append({"code": "RUNTIME_MUTATES_HISTORY", "detail": match.group(0)})
    return findings


def check_memory_is_append_only() -> list[dict]:
    """History collections must not be mutable through the memory API.

    Current-state setters (``set_goal``, ``set_step_status``) are legitimate: what
    may never change is what already happened.
    """

    findings: list[dict] = []
    module = REPO_ROOT / "src" / "cumcm_lab" / "agent" / "memory.py"
    if not module.is_file():
        return [{"code": "MEMORY_MODULE_MISSING", "detail": str(module)}]
    text = module.read_text(encoding="utf-8")
    historical = ("observation", "decision", "failure", "failed_attempt",
                  "plan_revision", "history", "evidence_index")
    for name in re.findall(r"def\s+([a-z_][a-z0-9_]*)\s*\(", text):
        if name.startswith(("add_", "record_", "index_", "verify_", "checkpoint",
                            "resume", "has_", "get_", "load_", "from_")):
            continue
        if name.startswith(("set_", "update_", "delete_", "remove_", "clear_", "overwrite_")) \
                and any(token in name for token in historical):
            findings.append({"code": "MEMORY_EXPOSES_HISTORY_MUTATION", "detail": name})
    return findings


def check_step_status_is_mirrored() -> list[dict]:
    """A plan status that never reaches memory is lost by the checkpoint.

    Every step-status change must go through ``AgentRuntime._set_step_status``,
    which writes the plan and working memory together: a status living only on the
    plan makes ``passed_step_ids()`` report nothing and a resumed run re-executes
    finished work.
    """

    findings: list[dict] = []
    runtime = REPO_ROOT / "src" / "cumcm_lab" / "agent" / "runtime.py"
    if not runtime.is_file():
        return [{"code": "RUNTIME_MODULE_MISSING", "detail": str(runtime)}]
    text = runtime.read_text(encoding="utf-8")
    if "_set_step_status" not in text:
        findings.append({"code": "RUNTIME_DOES_NOT_MIRROR_STEP_STATUS",
                         "detail": "no _set_step_status helper"})
    guard = re.search(r"def _set_step_status\(.*?\n(?=    def )", text, re.S)
    if guard is None:
        findings.append({"code": "STEP_STATUS_MIRROR_UNKNOWN",
                         "detail": "_set_step_status body could not be read"})
        return findings
    if not re.search(r"step\.status\s*=\s*status", guard.group(0)):
        findings.append({"code": "STEP_STATUS_MIRROR_DOES_NOT_SET_STATUS",
                         "detail": "_set_step_status never assigns step.status"})
    for match in re.finditer(r"(?<![\w.])step\.status\s*=(?!=)", text):
        if guard.start() <= match.start() < guard.end():
            continue
        line_start = text.rfind("\n", 0, match.start()) + 1
        line = text[line_start:text.find("\n", match.start())].strip()
        findings.append({"code": "UNMIRRORED_PLAN_STATUS_WRITE", "detail": line[:80]})
    return findings


def check_resume_reuses_the_recorded_plan() -> list[dict]:
    """A resumed run must continue the recorded plan, not re-plan over it."""

    findings: list[dict] = []
    runtime = REPO_ROOT / "src" / "cumcm_lab" / "agent" / "runtime.py"
    if not runtime.is_file():
        return [{"code": "RUNTIME_MODULE_MISSING", "detail": str(runtime)}]
    text = runtime.read_text(encoding="utf-8")
    if "current_plan()" not in text:
        findings.append({
            "code": "RESUME_DISCARDS_RECORDED_PLAN",
            "detail": "the runtime never consults memory.current_plan()",
        })
    # Memory's plan is the object it keeps writing through its own API, so adopting
    # it directly makes _set_step_status write every rationale and evidence row
    # twice.  The runtime must take a copy.
    for match in re.finditer(r"self\.plan\s*=[^\n]*current_plan\(\)[^\n]*", text):
        if "Plan.from_dict(" not in match.group(0):
            findings.append({"code": "RESUME_ADOPTS_LIVE_PLAN", "detail": match.group(0).strip()[:80]})
    return findings


CHECKS = (
    ("transition_table", check_transition_table),
    ("guard_behaviour", check_guard_behaviour),
    ("step_statuses", check_step_statuses),
    ("runtime_guard_usage", check_runtime_uses_the_guard),
    ("memory_append_only", check_memory_is_append_only),
    ("step_status_mirrored", check_step_status_is_mirrored),
    ("resume_reuses_recorded_plan", check_resume_reuses_the_recorded_plan),
)


def run() -> dict:
    results = []
    findings: list[dict] = []
    for name, check in CHECKS:
        try:
            produced = check()
        except Exception as exc:  # a check that cannot run is UNKNOWN, never a pass
            produced = [{"code": "CHECK_UNKNOWN", "detail": f"{name}:{type(exc).__name__}:{exc}"}]
        results.append({"check": name, "findings": len(produced)})
        findings.extend({**item, "check": name} for item in produced)
    return {
        "check": "agent_state_contract",
        "states": list(RUN_STATES),
        "checks": results,
        "findings": findings,
        "unknown_count": sum(1 for item in findings if "UNKNOWN" in item["code"]),
        "passed": not findings,
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for finding in report["findings"]:
        print(f"{finding['code']} [{finding['check']}] {finding['detail']}")
    print(json.dumps({
        "check": report["check"],
        "checks": len(report["checks"]),
        "finding_count": len(report["findings"]),
        "unknown_count": report["unknown_count"],
        "passed": report["passed"],
    }, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
