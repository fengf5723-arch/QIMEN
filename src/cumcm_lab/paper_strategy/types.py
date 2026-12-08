"""Typed contracts for the paper-quality workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


HUMAN_SOURCES = {"human", "synthetic_test", "imported_note"}
CLAIM_TYPES = {
    "fact",
    "numerical_result",
    "comparison",
    "model_property",
    "interpretation",
    "limitation",
    "innovation",
    "recommendation",
}
CLAIM_STATUSES = {
    "verified",
    "partially_supported",
    "author_judgment",
    "citation_required",
    "unsupported",
    "rejected",
}


@dataclass(frozen=True, slots=True)
class HumanEntry:
    """One author contribution without an AI-generated response."""

    entry_id: str
    question_id: str
    section: str
    prompt: str
    author_response: str
    source: str
    created_at: str
    modified_at: str
    confirmed: bool
    used_in_paper: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "HumanEntry":
        missing = [name for name in cls.__dataclass_fields__ if name not in value]
        if missing:
            raise ValueError("Human entry lacks fields: " + ", ".join(missing))
        source = str(value["source"])
        if source not in HUMAN_SOURCES:
            raise ValueError(f"Unsupported human-entry source: {source}")
        if type(value["confirmed"]) is not bool or type(value["used_in_paper"]) is not bool:
            raise ValueError("Human entry confirmed and used_in_paper must be booleans")
        return cls(
            entry_id=str(value["entry_id"]),
            question_id=str(value["question_id"]),
            section=str(value["section"]),
            prompt=str(value["prompt"]),
            author_response=str(value["author_response"]),
            source=source,
            created_at=str(value["created_at"]),
            modified_at=str(value["modified_at"]),
            confirmed=value["confirmed"],
            used_in_paper=value["used_in_paper"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "question_id": self.question_id,
            "section": self.section,
            "prompt": self.prompt,
            "author_response": self.author_response,
            "source": self.source,
            "created_at": self.created_at,
            "modified_at": self.modified_at,
            "confirmed": self.confirmed,
            "used_in_paper": self.used_in_paper,
        }


@dataclass(frozen=True, slots=True)
class GateAssessment:
    """Deterministic H-gate assessment."""

    gate_id: str
    completed: bool
    missing_prompts: tuple[str, ...] = ()
    entry_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "completed": self.completed,
            "missing_prompts": list(self.missing_prompts),
            "entry_ids": list(self.entry_ids),
        }


@dataclass(frozen=True, slots=True)
class RevisionAuditResult:
    """Safety decision for one imported revision."""

    accepted: bool
    classifications: tuple[str, ...]
    findings: tuple[dict[str, Any], ...]
    safe_change_count: int
    rejected_change_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "classifications": list(self.classifications),
            "findings": list(self.findings),
            "safe_change_count": self.safe_change_count,
            "rejected_change_count": self.rejected_change_count,
        }


@dataclass(frozen=True, slots=True)
class PaperStrategySummary:
    """CLI-facing summary for one paper-quality action."""

    action: str
    question_id: str | None
    status: str
    project_state: str
    experiment_id: str | None = None
    outputs: tuple[Path, ...] = ()
    warnings: tuple[str, ...] = ()
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "question_id": self.question_id,
            "status": self.status,
            "project_state": self.project_state,
            "experiment_id": self.experiment_id,
            "outputs": [str(path) for path in self.outputs],
            "warnings": list(self.warnings),
            "metrics": self.metrics,
        }
