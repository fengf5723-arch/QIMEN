"""Exemplar figure knowledge base: why excellent-paper visuals work.

The knowledge base stores principle-level distillations, never image copies.
Sources are internal distillations of excellent CUMCM papers' expression
patterns; entries deliberately carry no fabricated paper-level attribution.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..runtime.resources import bundle_resource

EXEMPLAR_KB_VERSION = 1


def default_kb_path() -> Path:
    return bundle_resource("references", "figures", "exemplar-knowledge-base.json")


def __getattr__(name: str) -> object:
    if name == "DEFAULT_KB_PATH":
        return default_kb_path()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@dataclass(frozen=True)
class ExemplarEntry:
    source_id: str
    problem_type: str
    figure_type: str
    paper_section: str
    figure_claim: str
    visual_strengths: tuple[str, ...]
    information_strategy: str
    style_tags: tuple[str, ...]
    reusable_pattern: str
    warning: str
    source_reference: str
    competition_year: int | None = None
    provenance: str = "internal_principle_distillation"

    def to_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "competition_year": self.competition_year,
            "problem_type": self.problem_type,
            "figure_type": self.figure_type,
            "paper_section": self.paper_section,
            "figure_claim": self.figure_claim,
            "visual_strengths": list(self.visual_strengths),
            "information_strategy": self.information_strategy,
            "style_tags": list(self.style_tags),
            "reusable_pattern": self.reusable_pattern,
            "warning": self.warning,
            "source_reference": self.source_reference,
            "provenance": self.provenance,
        }


@dataclass(frozen=True)
class ExemplarKnowledgeBase:
    version: int
    entries: tuple[ExemplarEntry, ...] = field(default_factory=tuple)

    def advice(
        self, *, problem_type: str | None = None, figure_type: str | None = None
    ) -> tuple[ExemplarEntry, ...]:
        problem = (problem_type or "").strip().lower()
        figure = (figure_type or "").strip().lower()
        scored: list[tuple[int, ExemplarEntry]] = []
        for entry in self.entries:
            score = 0
            if problem and (entry.problem_type == problem or entry.problem_type == "any"):
                score += 2 if entry.problem_type == problem else 1
            if figure and entry.figure_type == figure:
                score += 3
            if score:
                scored.append((score, entry))
        scored.sort(key=lambda pair: (-pair[0], pair[1].source_id))
        return tuple(entry for _, entry in scored)


_CACHE: ExemplarKnowledgeBase | None = None


def load_exemplar_kb(path: Path | None = None) -> ExemplarKnowledgeBase:
    global _CACHE
    if path is None and _CACHE is not None:
        return _CACHE
    payload = json.loads((path or default_kb_path()).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("exemplar-knowledge-base.json root must be an object")
    version = payload.get("schema_version")
    if version != EXEMPLAR_KB_VERSION:
        raise ValueError(
            f"Unsupported exemplar KB schema_version: {version}; expected {EXEMPLAR_KB_VERSION}"
        )
    entries: list[ExemplarEntry] = []
    for item in payload.get("entries", []):
        if not isinstance(item, dict) or not item.get("source_id"):
            continue
        year = item.get("competition_year")
        entries.append(
            ExemplarEntry(
                source_id=str(item["source_id"]),
                competition_year=int(year) if isinstance(year, int) else None,
                problem_type=str(item.get("problem_type", "any")).strip().lower(),
                figure_type=str(item.get("figure_type", "")).strip().lower(),
                paper_section=str(item.get("paper_section", "")).strip().lower(),
                figure_claim=str(item.get("figure_claim", "")).strip(),
                visual_strengths=tuple(str(value) for value in item.get("visual_strengths", [])),
                information_strategy=str(item.get("information_strategy", "")).strip(),
                style_tags=tuple(str(value) for value in item.get("style_tags", [])),
                reusable_pattern=str(item.get("reusable_pattern", "")).strip(),
                warning=str(item.get("warning", "")).strip(),
                source_reference=str(item.get("source_reference", "")).strip(),
                provenance=str(item.get("provenance", "internal_principle_distillation")),
            )
        )
    if not entries:
        raise ValueError("exemplar-knowledge-base.json contains no usable entries")
    kb = ExemplarKnowledgeBase(version=int(version), entries=tuple(entries))
    if path is None:
        _CACHE = kb
    return kb
