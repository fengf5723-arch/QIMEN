"""Typed fact-authority boundary for writing and external refinement."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..workflows.evidence import canonical_json_hash


PROTECTED_WRITING_FIELDS = (
    "facts",
    "numbers",
    "formulas",
    "units",
    "qualifiers",
    "limitations",
    "claim_strength",
    "author_views",
    "experiments",
    "citations",
    "terminology",
)


@dataclass(frozen=True, slots=True)
class AuthorityDiff:
    accepted: bool
    changed_protected_fields: tuple[str, ...]
    before_hash: str
    after_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "changed_protected_fields": list(self.changed_protected_fields),
            "before_hash": self.before_hash,
            "after_hash": self.after_hash,
        }


def audit_writing_authority(before: Mapping[str, Any], after: Mapping[str, Any]) -> AuthorityDiff:
    """Permit prose changes only when the typed fact authority remains identical."""

    missing = [field for field in PROTECTED_WRITING_FIELDS if field not in before or field not in after]
    if missing:
        raise ValueError("writing authority payload lacks: " + ", ".join(missing))
    before_locked = {field: before[field] for field in PROTECTED_WRITING_FIELDS}
    after_locked = {field: after[field] for field in PROTECTED_WRITING_FIELDS}
    changed = tuple(field for field in PROTECTED_WRITING_FIELDS if before[field] != after[field])
    return AuthorityDiff(
        accepted=not changed,
        changed_protected_fields=changed,
        before_hash=canonical_json_hash(before_locked),
        after_hash=canonical_json_hash(after_locked),
    )
