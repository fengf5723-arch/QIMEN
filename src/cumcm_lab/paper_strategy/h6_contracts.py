"""Versioned H6 final-conclusion contract and paper-facing normalization."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .types import GateAssessment, HumanEntry


H6_CONTRACT_VERSION = "2025-A-H6-v1"
LEGACY_H6_CONTRACT_VERSION = "legacy-fixed-prompts-v1"


@dataclass(frozen=True, slots=True)
class H6View:
    contract_version: str
    question_id: str
    entries: tuple[HumanEntry, ...]
    completed: bool
    errors: tuple[str, ...]


def formal_question_id(question_id: str) -> str:
    return f"H6-{question_id}-F1"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_h6_payload(
    payload: Mapping[str, Any],
    entries: Iterable[HumanEntry],
    *,
    question_id: str,
    legacy_prompts: Sequence[str],
    allow_synthetic: bool = False,
) -> H6View:
    """Validate either legacy fixed prompts or one 2025-A H6 response."""

    values = tuple(entries)
    contract_version = str(payload.get("contract_version", "")).strip()
    accepted_sources = {"human", *(("synthetic_test",) if allow_synthetic else ())}
    if not contract_version:
        completed = tuple(
            entry
            for entry in values
            if entry.confirmed and entry.author_response.strip() and entry.source in accepted_sources
        )
        missing = tuple(prompt for prompt in legacy_prompts if prompt not in {item.prompt for item in completed})
        return H6View(
            LEGACY_H6_CONTRACT_VERSION,
            question_id,
            completed,
            not missing,
            tuple(f"missing legacy prompt: {item}" for item in missing),
        )
    if contract_version != H6_CONTRACT_VERSION:
        return H6View(contract_version, question_id, (), False, ("unsupported H6 contract version",))

    errors: list[str] = []
    if payload.get("gate_id") != "H6":
        errors.append("gate_id must be H6")
    if payload.get("question_id") != question_id:
        errors.append("question_id does not match requested question")
    formal = payload.get("formal_question")
    if not isinstance(formal, Mapping):
        errors.append("formal_question must be an object")
    elif (
        formal.get("question_id") != question_id
        or formal.get("formal_question_id") != formal_question_id(question_id)
        or not str(formal.get("prompt", "")).strip()
        or formal.get("requires_author_answer") is not True
    ):
        errors.append("formal_question is incomplete or mapped to another question")
    if payload.get("status") != "confirmed":
        errors.append("status must be confirmed")
    if payload.get("source") not in accepted_sources:
        errors.append("H6 source must be human")
    if payload.get("confirmation_method") != "direct_author_chat":
        errors.append("H6 confirmation_method must be direct_author_chat")
    if payload.get("author_response_status") != "confirmed":
        errors.append("H6 author_response_status must be confirmed")
    if len(values) != 1:
        errors.append("versioned H6 requires exactly one author-response entry")
        return H6View(contract_version, question_id, (), False, tuple(errors))
    entry = values[0]
    if entry.question_id != question_id or entry.section != "H6":
        errors.append("H6 entry identity does not match formal question")
    if not entry.author_response.strip() or not entry.confirmed:
        errors.append("H6 author response is not confirmed")
    if entry.source not in accepted_sources:
        errors.append("H6 entry source must be human")
    if _digest(entry.author_response) != payload.get("author_response_sha256"):
        errors.append("H6 author response SHA-256 mismatch")
    if errors:
        return H6View(contract_version, question_id, (), False, tuple(errors))
    return H6View(contract_version, question_id, (entry,), True, ())


def assessment_from_h6_view(view: H6View) -> GateAssessment:
    return GateAssessment(
        gate_id="H6",
        completed=view.completed,
        missing_prompts=view.errors,
        entry_ids=tuple(item.entry_id for item in view.entries),
    )
