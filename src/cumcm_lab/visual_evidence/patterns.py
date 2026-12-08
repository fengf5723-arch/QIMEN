"""Machine-readable figure pattern library loaded from a versioned JSON file."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..runtime.resources import bundle_resource

PATTERNS_VERSION = 1


def default_patterns_path() -> Path:
    return bundle_resource("references", "figures", "figure-patterns.json")


def __getattr__(name: str) -> object:
    if name == "DEFAULT_PATTERNS_PATH":
        return default_patterns_path()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@dataclass(frozen=True)
class FigurePattern:
    pattern_id: str
    strategy: str
    effect: str
    anti_pattern: str
    trigger_mathematical_objects: frozenset[str] = field(default_factory=frozenset)
    trigger_claim_keywords: frozenset[str] = field(default_factory=frozenset)

    def to_dict(self) -> dict[str, str]:
        return {
            "pattern_id": self.pattern_id,
            "strategy": self.strategy,
            "effect": self.effect,
            "anti_pattern": self.anti_pattern,
        }


_CACHE: tuple[FigurePattern, ...] | None = None


def _load_patterns(path: Path) -> tuple[FigurePattern, ...]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("figure-patterns.json root must be an object")
    version = payload.get("schema_version")
    if version != PATTERNS_VERSION:
        raise ValueError(
            f"Unsupported figure-patterns schema_version: {version}; expected {PATTERNS_VERSION}"
        )
    patterns: list[FigurePattern] = []
    for item in payload.get("patterns", []):
        if not isinstance(item, dict) or not item.get("pattern_id"):
            continue
        trigger = item.get("trigger", {})
        if not isinstance(trigger, dict):
            trigger = {}
        patterns.append(
            FigurePattern(
                pattern_id=str(item["pattern_id"]),
                strategy=str(item.get("strategy", "")).strip(),
                effect=str(item.get("effect", "")).strip(),
                anti_pattern=str(item.get("anti_pattern", "")).strip(),
                trigger_mathematical_objects=frozenset(
                    str(value).strip().lower() for value in trigger.get("mathematical_objects", [])
                ),
                trigger_claim_keywords=frozenset(
                    str(value).strip().lower() for value in trigger.get("claim_keywords", [])
                ),
            )
        )
    if not patterns:
        raise ValueError("figure-patterns.json contains no usable patterns")
    return tuple(patterns)


def load_patterns(path: Path | None = None) -> tuple[FigurePattern, ...]:
    global _CACHE
    if path is None and _CACHE is not None:
        return _CACHE
    patterns = _load_patterns(path or default_patterns_path())
    if path is None:
        _CACHE = patterns
    return patterns


def match_patterns(
    *,
    mathematical_object: str,
    claim: str,
    patterns: tuple[FigurePattern, ...] | None = None,
) -> tuple[FigurePattern, ...]:
    """Return patterns whose trigger matches the math object or claim text."""

    selected = patterns if patterns is not None else load_patterns()
    object_key = mathematical_object.strip().lower()
    claim_text = claim.strip().lower()
    matched: list[FigurePattern] = []
    for pattern in selected:
        if object_key and object_key in pattern.trigger_mathematical_objects:
            matched.append(pattern)
            continue
        if claim_text and any(keyword in claim_text for keyword in pattern.trigger_claim_keywords):
            matched.append(pattern)
    return tuple(matched)
