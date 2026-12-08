"""Versioned H5 contract normalization with legacy compatibility."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .types import HumanEntry


H5_CONTRACT_VERSION = "2025-A-H5-v1"
H5_DECISION_IDS = (
    "H5-D1-cylinder-cover",
    "H5-D2-layered-search",
    "H5-D3-interval-union",
    "H5-D4-joint-validation",
    "H5-D5-fairness-tradeoff",
    "H5-D6-engineering-governance",
)
H5_FORMAL_IDS = ("H5-F1", "H5-F2", "H5-F3")


@dataclass(frozen=True, slots=True)
class H5View:
    completed: bool
    entries: tuple[HumanEntry, ...]
    errors: tuple[str, ...]


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_h5_decision(
    payload: Mapping[str, Any],
    *,
    question_id: str,
    legacy_prompts: Sequence[str],
    allow_synthetic: bool = False,
) -> H5View:
    """Return one exact global author response for a declared 2025-A question."""

    errors: list[str] = []
    if payload.get("contract_version") != H5_CONTRACT_VERSION:
        return H5View(False, (), ("unsupported H5 contract version",))
    if payload.get("gate_id") != "H5":
        errors.append("gate_id must be H5")
    source = str(payload.get("source", ""))
    accepted_sources = {"human", *(("synthetic_test",) if allow_synthetic else ())}
    if source not in accepted_sources:
        errors.append("H5 source must be human")
    if payload.get("confirmation_method") != "direct_author_chat":
        errors.append("H5 confirmation_method must be direct_author_chat")
    if payload.get("author_response_status") != "confirmed":
        errors.append("H5 author_response_status must be confirmed")
    if payload.get("status") != "confirmed":
        errors.append("H5 status must be confirmed")
    response = str(payload.get("author_response", ""))
    if not response.strip():
        errors.append("H5 author response is empty")
    if _digest(response) != payload.get("author_response_sha256"):
        errors.append("H5 author response SHA-256 mismatch")
    if set(payload.get("covered_prompt_ids", ())) != set((*H5_FORMAL_IDS, *H5_DECISION_IDS)):
        errors.append("H5 prompt or decision coverage is incomplete")
    questions = payload.get("covered_question_ids")
    if not isinstance(questions, list) or question_id not in questions:
        errors.append(f"H5 decision does not cover {question_id}")
    decisions = payload.get("decisions")
    decision_ids = {
        str(item.get("decision_id"))
        for item in decisions or ()
        if isinstance(item, Mapping)
    }
    if decision_ids != set(H5_DECISION_IDS):
        errors.append("H5 decision set is incomplete")
    if errors:
        return H5View(False, (), tuple(errors))
    timestamp = str(payload.get("confirmed_at", ""))
    entry = HumanEntry(
        entry_id="2025-A-H5-author-decision",
        question_id=question_id,
        section="H5",
        prompt="；".join(legacy_prompts),
        author_response=response,
        source=source,
        created_at=timestamp,
        modified_at=timestamp,
        confirmed=True,
        used_in_paper=False,
    )
    return H5View(True, (entry,), ())
