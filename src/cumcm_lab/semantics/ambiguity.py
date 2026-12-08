"""Ambiguity registry and freeze-blocking gate."""

from __future__ import annotations

import copy
import unicodedata
from collections.abc import Mapping
from typing import Any

from ..workflows.evidence import canonical_json_hash


AMBIGUITY_SEVERITIES = ("P0", "P1", "P2", "P3")
AMBIGUITY_IMPACTS = ("HIGH", "MEDIUM", "LOW")
AMBIGUITY_STATUSES = ("OPEN", "RESOLVED", "ACCEPTED_WITH_ROBUSTNESS")
_ENTRY_REQUIRED = {
    "ambiguity_id", "question", "why_ambiguous", "severity", "impact", "status",
    "allowed_interpretations", "resolution_rule", "evidence_refs", "affected_artifact_ids",
}
_ENTRY_OPTIONAL = {"outcome_invariant_across_interpretations"}


class AmbiguityRegistryError(ValueError):
    """Raised when ambiguity evidence is incomplete."""


def _visible_string(value: Any) -> bool:
    return isinstance(value, str) and any(
        not character.isspace()
        and unicodedata.category(character) not in {"Cc", "Cf", "Cs"}
        for character in unicodedata.normalize("NFC", value)
    )


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).strip().split())


def _question_scope(artifact_id: str) -> str | None:
    parts = artifact_id.split(":")
    if len(parts) < 2 or parts[0] not in {"result", "claim", "paper", "figure"}:
        return None
    return parts[1].split("@", 1)[0]


def validate_ambiguity_registry(payload: Mapping[str, Any]) -> None:
    if not isinstance(payload, Mapping) or type(payload.get("schema_version")) is not int \
            or payload.get("schema_version") != 1:
        raise AmbiguityRegistryError("unsupported ambiguity registry")
    allowed_root = {"schema_version", "registry_id", "entries", "registry_hash"}
    if set(payload) - allowed_root:
        raise AmbiguityRegistryError("ambiguity registry contains unknown fields")
    if not _visible_string(payload.get("registry_id")):
        raise AmbiguityRegistryError("registry_id must be non-empty")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise AmbiguityRegistryError("entries must be an array")
    ids: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise AmbiguityRegistryError(f"entries[{index}] must be an object")
        missing = _ENTRY_REQUIRED - set(entry)
        unknown = set(entry) - _ENTRY_REQUIRED - _ENTRY_OPTIONAL
        if missing or unknown:
            raise AmbiguityRegistryError(
                f"entries[{index}] invalid fields; missing={sorted(missing)} unknown={sorted(unknown)}"
            )
        for field in ("ambiguity_id", "question", "why_ambiguous", "resolution_rule"):
            if not _visible_string(entry.get(field)):
                raise AmbiguityRegistryError(f"entries[{index}].{field}")
        if entry.get("severity") not in AMBIGUITY_SEVERITIES:
            raise AmbiguityRegistryError(f"entries[{index}].severity")
        if entry.get("impact") not in AMBIGUITY_IMPACTS:
            raise AmbiguityRegistryError(f"entries[{index}].impact")
        if entry.get("status") not in AMBIGUITY_STATUSES:
            raise AmbiguityRegistryError(f"entries[{index}].status")
        interpretations = entry.get("allowed_interpretations")
        if not isinstance(interpretations, list) or not interpretations or not all(
            _visible_string(item) for item in interpretations
        ):
            raise AmbiguityRegistryError(f"entries[{index}].allowed_interpretations")
        if len({_normalized(item) for item in interpretations}) != len(interpretations):
            raise AmbiguityRegistryError(f"entries[{index}].allowed_interpretations duplicates")
        evidence = entry.get("evidence_refs")
        if not isinstance(evidence, list) or not all(_visible_string(item) for item in evidence):
            raise AmbiguityRegistryError(f"entries[{index}].evidence_refs")
        if len({_normalized(item) for item in evidence}) != len(evidence):
            raise AmbiguityRegistryError(f"entries[{index}].evidence_refs duplicates")
        affected = entry.get("affected_artifact_ids")
        if (
            not isinstance(affected, list)
            or not affected
            or not all(_visible_string(item) for item in affected)
            or len({_normalized(item) for item in affected}) != len(affected)
        ):
            raise AmbiguityRegistryError(f"entries[{index}].affected_artifact_ids")
        if entry.get("status") != "OPEN" and not evidence:
            raise AmbiguityRegistryError(
                f"entries[{index}] resolved/accepted ambiguity lacks evidence"
            )
        if entry.get("status") == "ACCEPTED_WITH_ROBUSTNESS" and entry.get(
            "outcome_invariant_across_interpretations"
        ) is not True:
            raise AmbiguityRegistryError(
                f"entries[{index}] robustness acceptance lacks invariant outcome"
            )
        ids.append(_normalized(str(entry["ambiguity_id"])))
    if len(ids) != len(set(ids)):
        raise AmbiguityRegistryError("ambiguity ids must be unique")


def ambiguity_registry_hash(payload: Mapping[str, Any]) -> str:
    validate_ambiguity_registry(payload)
    material = {
        "schema_version": 1,
        "registry_id": _normalized(payload["registry_id"]),
        "entries": sorted(
            [
                {
                    "ambiguity_id": _normalized(entry["ambiguity_id"]),
                    "question": _normalized(entry["question"]),
                    "why_ambiguous": _normalized(entry["why_ambiguous"]),
                    "severity": entry["severity"],
                    "impact": entry["impact"],
                    "status": entry["status"],
                    "allowed_interpretations": sorted(
                        _normalized(item) for item in entry["allowed_interpretations"]
                    ),
                    "resolution_rule": _normalized(entry["resolution_rule"]),
                    "outcome_invariant_across_interpretations": entry.get(
                        "outcome_invariant_across_interpretations", False
                    ),
                    "evidence_refs": sorted(_normalized(item) for item in entry["evidence_refs"]),
                    "affected_artifact_ids": sorted(
                        _normalized(item) for item in entry.get("affected_artifact_ids", [])
                    ),
                }
                for entry in payload["entries"]
            ],
            key=lambda item: item["ambiguity_id"],
        ),
    }
    return canonical_json_hash(material)


def bind_ambiguity_registry(payload: Mapping[str, Any]) -> dict[str, Any]:
    bound = copy.deepcopy(dict(payload))
    bound.pop("registry_hash", None)
    validate_ambiguity_registry(bound)
    bound["registry_hash"] = ambiguity_registry_hash(bound)
    return bound


def verify_ambiguity_registry(payload: Mapping[str, Any]) -> None:
    """Reject an unbound or modified ambiguity registry."""

    validate_ambiguity_registry(payload)
    digest = payload.get("registry_hash")
    if not isinstance(digest, str) or digest != ambiguity_registry_hash(payload):
        raise AmbiguityRegistryError("ambiguity registry hash mismatch")


def unresolved_freeze_blockers(
    payload: Mapping[str, Any], *, subject_artifact_id: str | None = None,
    related_artifact_ids: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Return unresolved P0/HIGH ambiguities that prevent a freeze."""

    validate_ambiguity_registry(payload)
    blockers = []
    normalized_subject = (
        _normalized(subject_artifact_id) if subject_artifact_id is not None else None
    )
    normalized_related = {_normalized(item) for item in related_artifact_ids}
    if normalized_subject is not None:
        normalized_related.add(normalized_subject)
    for entry in payload["entries"]:
        affected = {_normalized(item) for item in entry["affected_artifact_ids"]}
        subject_question = (
            _question_scope(normalized_subject) if normalized_subject is not None else None
        )
        affected_questions = {
            question for item in affected if (question := _question_scope(item)) is not None
        }
        in_scope = (
            normalized_subject is None
            or "*" in affected
            or bool(affected & normalized_related)
            or subject_question is not None and subject_question in affected_questions
        )
        if entry["status"] == "OPEN" and (
            entry["severity"] == "P0" or entry["impact"] == "HIGH"
        ) and in_scope:
            blockers.append(_normalized(str(entry["ambiguity_id"])))
    return tuple(blockers)
