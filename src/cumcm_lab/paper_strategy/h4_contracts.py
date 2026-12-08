"""Versioned H4 contracts and normalized paper-facing views."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .types import GateAssessment, HumanEntry


LEGACY_H4_CONTRACT_VERSION = "legacy-fixed-prompts-v1"
H4_CONTRACT_VERSION = "qimen-h4-v1"
SUPPORTED_H4_CONTRACT_VERSIONS = frozenset({H4_CONTRACT_VERSION, "2025-A-H4-v1"})


def h4_contract(question_id: str) -> dict[str, Any]:
    """Return a fresh generic versioned H4 contract template for ``question_id``."""
    qid = str(question_id).strip()
    if not qid:
        raise ValueError("question_id is required")
    formal = [
        {
            "question_id": f"{qid}-F1",
            "prompt": f"您如何解释 {qid} 主模型结果与同口径基线之间的差异？",
            "requires_author_answer": True,
            "role": "formal",
        },
        {
            "question_id": f"{qid}-F2",
            "prompt": f"您是否接受 {qid} 当前求解范围与模型假设的适用边界披露？",
            "requires_author_answer": True,
            "role": "formal",
        },
    ]
    guidance = [
        {
            "question_id": f"{qid}-G1",
            "prompt": f"{qid} 的结果改进主要来自哪项机制或约束结构？",
            "requires_author_answer": True,
            "role": "formal_support",
        },
        {
            "question_id": f"{qid}-G2",
            "prompt": f"{qid} 是否明确区分相关关系/局部可行解与因果结论/全局最优？",
            "requires_author_answer": True,
            "role": "understanding_check",
        },
    ]
    mapping = [
        {"guidance_question_id": f"{qid}-G1", "formal_question_ids": [f"{qid}-F1"]},
        {"guidance_question_id": f"{qid}-G2", "formal_question_ids": [f"{qid}-F2"]},
    ]
    return {
        "contract_version": H4_CONTRACT_VERSION,
        "formal_questions": formal,
        "guidance_questions": guidance,
        "question_mapping": mapping,
        "required_question_ids": [
            *(item["question_id"] for item in formal),
            *(item["question_id"] for item in guidance),
        ],
    }


@dataclass(frozen=True, slots=True)
class NormalizedH4View:
    """One validated H4 view without duplicating an author's response."""

    contract_version: str
    question_id: str
    formal_question_ids: tuple[str, ...]
    guidance_question_ids: tuple[str, ...]
    covered_question_ids: tuple[str, ...]
    entries: tuple[HumanEntry, ...]
    completed: bool
    errors: tuple[str, ...]


def _question_ids(values: object, *, label: str) -> tuple[tuple[str, ...], list[str]]:
    errors: list[str] = []
    if not isinstance(values, list) or not values:
        return (), [f"{label} must be a non-empty array"]
    identifiers: list[str] = []
    for index, value in enumerate(values):
        if not isinstance(value, Mapping):
            errors.append(f"{label}[{index}] must be an object")
            continue
        identifier = str(value.get("question_id", "")).strip()
        prompt = str(value.get("prompt", "")).strip()
        if not identifier:
            errors.append(f"{label}[{index}].question_id is required")
        elif identifier in identifiers:
            errors.append(f"duplicate question id: {identifier}")
        else:
            identifiers.append(identifier)
        if not prompt:
            errors.append(f"{label}[{index}].prompt is required")
        if value.get("requires_author_answer") is not True:
            errors.append(f"{label}[{index}] must declare requires_author_answer=true")
    return tuple(identifiers), errors


def _mapping_errors(
    payload: Mapping[str, Any],
    *,
    formal_ids: Iterable[str],
    guidance_ids: Iterable[str],
) -> list[str]:
    formal = set(formal_ids)
    guidance = set(guidance_ids)
    mappings = payload.get("question_mapping")
    if not isinstance(mappings, list):
        return ["question_mapping must be an array"]
    seen: set[str] = set()
    errors: list[str] = []
    for index, item in enumerate(mappings):
        if not isinstance(item, Mapping):
            errors.append(f"question_mapping[{index}] must be an object")
            continue
        guidance_id = str(item.get("guidance_question_id", "")).strip()
        targets = item.get("formal_question_ids")
        if guidance_id not in guidance:
            errors.append(f"unknown guidance question mapping: {guidance_id or '<empty>'}")
        elif guidance_id in seen:
            errors.append(f"duplicate guidance mapping: {guidance_id}")
        else:
            seen.add(guidance_id)
        if not isinstance(targets, list) or not targets:
            errors.append(f"question_mapping[{index}].formal_question_ids is required")
        else:
            unknown = sorted(str(value) for value in targets if str(value) not in formal)
            if unknown:
                errors.append(f"unknown formal mapping target(s): {unknown}")
    missing = sorted(guidance - seen)
    if missing:
        errors.append(f"unmapped guidance question(s): {missing}")
    return errors


def normalize_h4_payload(
    payload: Mapping[str, Any],
    entries: Iterable[HumanEntry],
    *,
    legacy_prompts: tuple[str, ...],
    allow_synthetic: bool = False,
    expected_question_id: str | None = None,
) -> NormalizedH4View:
    """Normalize a legacy three-prompt or declared versioned H4 contract."""

    entry_values = tuple(entries)
    declared_question_id = str(payload.get("question_id", ""))
    inferred_question_id = entry_values[0].question_id if len(entry_values) == 1 else ""
    question_id = declared_question_id or expected_question_id or inferred_question_id
    contract_version = str(payload.get("contract_version", "")).strip()
    accepted_sources = {"human", *(("synthetic_test",) if allow_synthetic else ())}
    if not contract_version:
        complete_entries = tuple(
            entry
            for entry in entry_values
            if entry.confirmed
            and bool(entry.author_response.strip())
            and entry.source in accepted_sources
        )
        completed_prompts = {entry.prompt for entry in complete_entries}
        missing = tuple(prompt for prompt in legacy_prompts if prompt not in completed_prompts)
        return NormalizedH4View(
            contract_version=LEGACY_H4_CONTRACT_VERSION,
            question_id=question_id,
            formal_question_ids=legacy_prompts,
            guidance_question_ids=(),
            covered_question_ids=tuple(entry.prompt for entry in complete_entries),
            entries=complete_entries,
            completed=not missing,
            errors=tuple(f"missing legacy prompt: {prompt}" for prompt in missing),
        )

    if contract_version not in SUPPORTED_H4_CONTRACT_VERSIONS:
        return NormalizedH4View(
            contract_version=contract_version,
            question_id=question_id,
            formal_question_ids=(),
            guidance_question_ids=(),
            covered_question_ids=(),
            entries=(),
            completed=False,
            errors=(f"unsupported H4 contract version: {contract_version}",),
        )

    formal_ids, errors = _question_ids(
        payload.get("formal_questions"), label="formal_questions"
    )
    if expected_question_id is not None and question_id != expected_question_id:
        errors.append("question_id does not match the requested question")
    guidance_ids, guidance_errors = _question_ids(
        payload.get("guidance_questions"), label="guidance_questions"
    )
    errors.extend(guidance_errors)
    errors.extend(
        _mapping_errors(
            payload,
            formal_ids=formal_ids,
            guidance_ids=guidance_ids,
        )
    )
    if payload.get("gate_id") is not None and payload.get("gate_id") != "H4":
        errors.append("gate_id must be H4")
    if len(entry_values) != 1:
        errors.append("versioned H4 requires exactly one author-response entry")
        entry = None
    else:
        entry = entry_values[0]
    covered: tuple[str, ...] = ()
    if entry is not None:
        if entry.question_id != question_id or entry.section != "H4":
            errors.append("H4 entry identity does not match the declared question")
        raw_entries = payload.get("entries")
        raw_entry = (
            raw_entries[0]
            if isinstance(raw_entries, list) and len(raw_entries) == 1
            and isinstance(raw_entries[0], Mapping)
            else None
        )
        if raw_entry is not None:
            if raw_entry.get("question_id") not in {None, question_id} \
                    or raw_entry.get("section") not in {None, "H4"}:
                errors.append("raw H4 entry identity does not match the declared question")
            response_hash = raw_entry.get("response_sha256")
            if response_hash is not None and (
                not isinstance(response_hash, str)
                or hashlib.sha256(entry.author_response.encode("utf-8")).hexdigest()
                != response_hash
            ):
                errors.append("H4 author response SHA-256 mismatch")
        raw_covered = payload.get("covered_question_ids")
        if not isinstance(raw_covered, list):
            errors.append("covered_question_ids must be an array")
        else:
            covered = tuple(str(value) for value in raw_covered)
            expected = set(formal_ids) | set(guidance_ids)
            if set(covered) != expected or len(covered) != len(expected):
                errors.append(
                    "covered_question_ids must cover every declared formal and guidance question exactly once"
                )
        if not entry.author_response.strip():
            errors.append("author_response is empty")
        if entry.source not in accepted_sources:
            errors.append(f"unaccepted author source: {entry.source}")
        if not entry.confirmed:
            errors.append("author response is not confirmed")
        if payload.get("author_response_status") != "confirmed":
            errors.append("author_response_status must be confirmed")
        if payload.get("confirmation_method") != "direct_author_chat":
            errors.append("confirmation_method must be direct_author_chat")
    return NormalizedH4View(
        contract_version=contract_version,
        question_id=question_id,
        formal_question_ids=formal_ids,
        guidance_question_ids=guidance_ids,
        covered_question_ids=covered,
        entries=(entry,) if entry is not None and not errors else (),
        completed=not errors,
        errors=tuple(errors),
    )


def assessment_from_h4_view(view: NormalizedH4View) -> GateAssessment:
    """Convert a normalized view to the existing paper-gate result type."""

    return GateAssessment(
        gate_id="H4",
        completed=view.completed,
        missing_prompts=view.errors,
        entry_ids=tuple(entry.entry_id for entry in view.entries),
    )
