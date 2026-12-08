"""Explicit, non-authoritative competition drafts. No project-state transitions.

Argument owns revisions. Plans, previews and handoffs never grant scientific
authority. Existing evidence, human and delivery validators remain authoritative.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from ..runtime.resources import locate_bundle_root

ROOT = locate_bundle_root(start=Path(__file__))

FAST_DRAFT_PRODUCER = "qimen-fast-draft"
FAST_DRAFT_CAPABILITY = "fast-draft.candidate"
HANDOFF_MANIFEST_NAME = "handoff-manifest.json"
SESSION = uuid.uuid4().hex
ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,95}\Z")
TOKEN = re.compile(r"\{\{(NUM|PH|RES):([A-Za-z][A-Za-z0-9_.-]*)\}\}")
PLACEHOLDER = re.compile(r"TODO|TBD|FIXME|待回填|待补|待定|待验证|待确认|占位|PLACEHOLDER", re.I)
STATES = {"placeholder", "provisional", "resolved", "stale", "conflict"}
GLOBAL_BLOCKS = ("abstract", "problem", "symbols", "conclusion", "references", "appendix")
#: The activation record is a closed set. Both ``create_draft`` and
#: ``schemas/paper-draft-index.schema.json`` refuse unknown keys, so the stored
#: authorization is never wider than what the caller actually asked for.
ACTIVATION_KEYS = ("explicit_fast_draft", "instruction_ref", "task_scope")
#: Milestones owned by the immutable draft index (content stage). Preview
#: completion is *not* an index milestone; it is owned by the preview report.
INDEX_MILESTONES = ("FAST_DRAFT_OPEN", "RESULTS_BACKFILL")
#: ``validate_candidate`` reports how much evidence was actually covered. A
#: passed report with zero declared dependencies is not evidence sufficiency.
EVIDENCE_SCOPE_NOTES = {
    "NO_DEPENDENCIES_DECLARED": "no evidence dependency is declared in this revision, so passed only asserts that the controlled text, resource and skeleton rules hold; it is not evidence sufficiency and it is not submission readiness",
    "DECLARED_DEPENDENCIES_CONSUMED": "every declared evidence dependency is referenced by a block and was re-verified and consumed through the existing validators in this check",
    "DECLARED_DEPENDENCIES_INCOMPLETE": "at least one declared evidence dependency is unreferenced by blocks or was not consumed; passed=false whenever that dependency also failed a reference or a finding",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def read(path: Path) -> dict[str, Any]:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError("DUPLICATE_KEY:" + key)
            result[key] = value
        return result
    result = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)
    if not isinstance(result, dict):
        raise ValueError("OBJECT_REQUIRED")
    return result


def ident(value: str) -> str:
    if not ID.fullmatch(value) or value.endswith(".") or value.upper().split(".")[0] in {
        "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10))
    }:
        raise ValueError("INVALID_ID:" + value)
    return value


def safe(project: Path, relative: str) -> Path:
    if not relative or "\\" in relative or ":" in relative:
        raise ValueError("UNSAFE_PATH")
    rel = Path(relative)
    if rel.is_absolute() or any(p in {"..", "."} for p in rel.parts):
        raise ValueError("UNSAFE_PATH")
    root = project.resolve()
    path = root / rel
    for part in [path, *path.parents]:
        if part == root:
            break
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError("LINK_NOT_ALLOWED")
    if not path.resolve().is_relative_to(root):
        raise ValueError("PATH_ESCAPE")
    return path


def exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def stamp(project: Path, path: Path) -> dict[str, Any]:
    root = project.resolve()
    candidate = path if path.is_symlink() else path.resolve()
    try:
        relative = candidate.relative_to(root).as_posix()
    except ValueError:
        relative = (path.parent.resolve() / path.name).relative_to(root).as_posix()
    data = safe(project, relative).read_bytes()
    return {"path": relative, "size_bytes": len(data), "sha256": digest(data)}


def verify_ref(project: Path, ref: dict[str, Any]) -> None:
    if stamp(project, safe(project, ref["path"])) != ref:
        raise ValueError("HASH_MISMATCH:" + ref["path"])


def schema(name: str, payload: dict[str, Any]) -> None:
    Draft202012Validator(read(ROOT / "schemas" / name)).validate(payload)


def draft_root(project: Path, draft_id: str) -> Path:
    return safe(project, "paper/candidates/" + ident(draft_id))


def record_event(project: Path, draft_id: str, event_type: str, **fields: Any) -> dict[str, Any]:
    """Single-writer append-only telemetry; never synthesize missing timestamps."""
    if set(fields) & {"event_id", "timestamp_utc", "session_id", "monotonic_ns", "draft_id"}:
        raise ValueError("TELEMETRY_RESERVED_FIELDS")
    if event_type == "approval_audit_complete":
        verify_ref(project, fields["audit_ref"])
        audit = read(safe(project, fields["audit_ref"]["path"]))
        if audit.get("coverage_complete") is not True or audit.get("draft_id") != draft_id or not audit.get("scope") or not isinstance(audit.get("questions"), list):
            raise ValueError("INCOMPLETE_APPROVAL_AUDIT")
        if any(type(q.get("duplicate")) is not bool or not q.get("instruction_ref") for q in audit["questions"]):
            raise ValueError("UNCLASSIFIED_APPROVAL_QUESTION")
        fields["duplicate_count"] = sum(q["duplicate"] for q in audit["questions"])
        fields["audit_scope"] = audit["scope"]
    if event_type in {"direction_writable", "last_critical_result_consumable"}:
        verify_ref(project, fields["evidence_ref"])
    event = {"event_id": uuid.uuid4().hex, "event_type": event_type, "timestamp_utc": now(),
             "session_id": SESSION, "monotonic_ns": time.monotonic_ns(),
             "draft_id": draft_id, "origin": "tool", **fields}
    path = draft_root(project, draft_id) / "telemetry/events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
        handle.flush()
        os.fsync(handle.fileno())
    return event


def load_revision(project: Path, draft_id: str, revision: int, *, allow_conflicts: bool = False) -> tuple[dict[str, Any], dict[str, str]]:
    path = draft_root(project, draft_id) / "revisions" / f"r{revision:04d}"
    index = read(path / "draft-index.json")
    schema("paper-draft-index.schema.json", index)
    if index["draft_id"] != draft_id or index["revision"] != revision:
        raise ValueError("REVISION_ID_MISMATCH")
    texts = {}
    conflicted = False
    for key, block in index["blocks"].items():
        if block["block_id"] != key:
            raise ValueError("BLOCK_ID_MISMATCH")
        source = path / "blocks" / (ident(key) + ".tex")
        data = safe(project, source.relative_to(project.resolve()).as_posix()).read_bytes()
        if digest(data) != block["content_sha256"]:
            if not allow_conflicts:
                raise ValueError("CONFLICT:" + key)
            conflicted = True
            block["status"] = "conflict"
            block["content_sha256"] = digest(data)
        texts[key] = data.decode("utf-8")
    if set(index["block_order"]) != set(texts) or len(index["block_order"]) != len(texts):
        raise ValueError("BLOCK_ORDER_MISMATCH")
    assembled = path / "assembled.tex"
    if not conflicted and assembled.read_bytes() != assemble(index, texts).encode():
        raise ValueError("ASSEMBLED_CONTENT_MISMATCH")
    return index, texts


def tex_escape(text: str) -> str:
    return "".join({"&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_"}.get(c, c) for c in text)


def assemble(index: dict[str, Any], texts: dict[str, str]) -> str:
    parts = [r"\documentclass[UTF8]{ctexart}", r"\usepackage{amsmath,amssymb,graphicx,longtable}",
             r"\begin{document}"]
    for key in index["block_order"]:
        block = index["blocks"][key]
        text = texts[key]
        def expand(match: re.Match[str]) -> str:
            kind, slot = match.groups()
            if kind == "PH":
                return r"\par\fbox{\texttt{PENDING: " + tex_escape(slot) + r"}}\par"
            if kind == "NUM":
                return tex_escape(block["number_bindings"][slot]["display_value"])
            resource = index["resources"][slot]
            name = resource["sha256"] + Path(resource["path"]).suffix.lower()
            if resource["role"] == "figure":
                return r"\includegraphics[width=.8\linewidth]{resources/" + name + "}"
            return r"\input{resources/" + name + "}"
        parts += [r"\section*{" + tex_escape(block["title"]) + "}", TOKEN.sub(expand, text)]
    return "\n".join([*parts, r"\end{document}", ""])



def performance_report(project: Path, draft_id: str) -> dict[str, Any]:
    path = draft_root(project, draft_id) / "telemetry/events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    issues = []
    if len({e["event_id"] for e in events}) != len(events):
        issues.append("DUPLICATE_EVENT_ID")
    if any(a["timestamp_utc"] > b["timestamp_utc"] for a, b in zip(events, events[1:])):
        issues.append("NON_MONOTONIC_EVENT_TIME")
    def elapsed(start: dict[str, Any] | None, end: dict[str, Any] | None) -> Any:
        if not start or not end:
            return "INCOMPLETE"
        if issues:
            return "UNKNOWN"
        delta = (datetime.fromisoformat(end["timestamp_utc"]) - datetime.fromisoformat(start["timestamp_utc"])).total_seconds()
        if delta < 0:
            return "UNKNOWN"
        if start["session_id"] == end["session_id"]:
            delta = (end["monotonic_ns"] - start["monotonic_ns"]) / 1e9
        return delta if delta >= 0 else "UNKNOWN"
    def first(kind: str, **match: Any) -> dict[str, Any] | None:
        return next((e for e in events if e["event_type"] == kind and all(e.get(k) == v for k, v in match.items())), None)
    updates = []
    for event in events:
        if event["event_type"] != "backfill_applied":
            continue
        updates.append({"revision": event["revision"], "changed_blocks": event["changed_blocks"],
                        "content_changed_blocks": event.get("content_changed_blocks"),
                        "added_blocks": event["added_blocks"], "deleted_blocks": event["deleted_blocks"],
                        "unaffected_hash_preservation": event["unaffected_preserved"] / event["unaffected_count"] if event["unaffected_count"] else "N/A",
                        "seconds_to_backfill_and_preview": elapsed(first("evidence_consumable", plan_id=event["plan_id"]), first("preview_passed", revision=event["revision"]))})
    audit = first("approval_audit_complete")
    ready = next((e for e in reversed(events) if e["event_type"] == "formal_handoff_ready"), None)
    critical = next((e for e in reversed(events) if e["event_type"] == "last_critical_result_consumable" and ready and e["timestamp_utc"] <= ready["timestamp_utc"]), None)
    report = {"schema_version": 1, "draft_id": draft_id,
              "writable_to_complete_preview_seconds": elapsed(first("direction_writable"), first("preview_passed")),
              "activation_to_complete_preview_seconds": elapsed(first("draft_created"), first("preview_passed")),
              "last_critical_result_to_handoff_seconds": elapsed(critical, ready),
              "updates": updates, "duplicate_approval_questions": audit.get("duplicate_count", "UNKNOWN") if audit else "UNKNOWN",
              "approval_audit_ref": audit.get("audit_ref") if audit else None,
              "approval_audit_scope": audit.get("audit_scope") if audit else None,
              "speed_threshold": None, "event_integrity_findings": issues,
              "limitations": ["Synthetic timings are a baseline, not demonstrated speedup.", "Missing conversation audit cannot establish zero duplicate questions."]}
    output = draft_root(project, draft_id) / "telemetry" / ("performance-" + uuid.uuid4().hex + ".json")
    exclusive(output, encoded(report))
    return report
