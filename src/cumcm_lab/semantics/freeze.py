"""Conditional freeze records bound to semantics, evidence and assumptions."""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from ..workflows.evidence import canonical_json_hash
from .ambiguity import (
    ambiguity_registry_hash as compute_ambiguity_registry_hash,
    unresolved_freeze_blockers,
    verify_ambiguity_registry,
)
from .dependencies import DependencyGraph


FREEZE_STATUSES = ("FROZEN", "STALE", "BLOCKED")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def _validate_hash(value: Any, field: str) -> str:
    if not isinstance(value, str) or _HASH_RE.fullmatch(value) is None:
        raise ValueError(f"{field} must be a lowercase SHA-256")
    return value


def _semantic_ancestor_id(
    graph: DependencyGraph,
    subject_artifact_id: str,
    semantic_contract_hash: str,
) -> str:
    candidates = [
        node_id
        for node_id in graph.required_ancestors(subject_artifact_id)
        if node_id.startswith("semantic:")
        and graph.nodes[node_id].artifact_type in {"SEMANTIC", "SEMANTIC_CONTRACT"}
        and graph.nodes[node_id].content_hash == semantic_contract_hash
    ]
    if len(candidates) != 1:
        raise ValueError(
            "conditional freeze requires exactly one hash-bound semantic:* ancestor"
        )
    return candidates[0]


def _dependency_blocking_reasons(
    graph: DependencyGraph,
    subject_artifact_id: str,
    semantic_artifact_id: str,
) -> tuple[str, ...]:
    required = {
        subject_artifact_id,
        *graph.required_ancestors(subject_artifact_id),
    }
    reasons: list[str] = []
    for node_id in sorted(required):
        node = graph.nodes[node_id]
        if node.status not in {"VERIFIED", "FROZEN"}:
            reasons.append(f"UNVERIFIED_REQUIRED_DEPENDENCY:{node_id}")
        elif (
            node_id != subject_artifact_id
            and node_id != semantic_artifact_id
            and node.path is None
        ):
            reasons.append(f"UNVERIFIABLE_REQUIRED_DEPENDENCY:{node_id}")
    return tuple(reasons)


def build_conditional_freeze(
    *,
    freeze_id: str,
    subject_artifact_id: str,
    subject_hash: str,
    semantic_contract_hash: str,
    dependency_graph: DependencyGraph,
    evidence_hashes: Mapping[str, str],
    assumption_hashes: Mapping[str, str],
    ambiguity_registry: Mapping[str, Any],
    conditions: Sequence[str] = (),
) -> dict[str, Any]:
    """Create a FROZEN record only when no unresolved semantic blocker remains."""

    for field, value in (
        ("subject_hash", subject_hash),
        ("semantic_contract_hash", semantic_contract_hash),
        ("dependency_snapshot_hash", dependency_graph.graph_hash),
    ):
        _validate_hash(value, field)
    verify_ambiguity_registry(ambiguity_registry)
    ambiguity_registry_hash = compute_ambiguity_registry_hash(ambiguity_registry)
    for label, values in (("evidence_hashes", evidence_hashes), ("assumption_hashes", assumption_hashes)):
        if not isinstance(values, Mapping):
            raise ValueError(f"{label} must be an object")
        for key, value in values.items():
            if not isinstance(key, str) or not key:
                raise ValueError(f"{label} keys must be non-empty")
            _validate_hash(value, f"{label}.{key}")
    if not freeze_id or not subject_artifact_id:
        raise ValueError("freeze and subject ids must be non-empty")
    if subject_artifact_id not in dependency_graph.nodes:
        raise ValueError("conditional freeze subject is absent from dependency graph")
    if dependency_graph.nodes[subject_artifact_id].content_hash != subject_hash:
        raise ValueError("conditional freeze subject hash differs from dependency graph")
    if not evidence_hashes:
        raise ValueError("conditional freeze requires at least one evidence hash")
    semantic_artifact_id = _semantic_ancestor_id(
        dependency_graph,
        subject_artifact_id,
        semantic_contract_hash,
    )
    related_artifact_ids = (
        subject_artifact_id,
        *dependency_graph.required_ancestors(subject_artifact_id),
    )
    blockers = unresolved_freeze_blockers(
        ambiguity_registry,
        subject_artifact_id=subject_artifact_id,
        related_artifact_ids=related_artifact_ids,
    )
    dependency_blocking_reasons = _dependency_blocking_reasons(
        dependency_graph, subject_artifact_id, semantic_artifact_id
    )
    blocking_reasons = [
        *[f"UNRESOLVED_SEMANTIC_AMBIGUITY:{item}" for item in blockers],
        *dependency_blocking_reasons,
    ]
    return {
        "schema_version": 1,
        "freeze_id": freeze_id,
        "subject_artifact_id": subject_artifact_id,
        "subject_hash": subject_hash,
        "semantic_contract_hash": semantic_contract_hash,
        "dependency_snapshot_hash": dependency_graph.graph_hash,
        "evidence_hashes": dict(sorted(evidence_hashes.items())),
        "assumption_hashes": dict(sorted(assumption_hashes.items())),
        "ambiguity_registry_hash": ambiguity_registry_hash,
        "ambiguity_blockers": list(blockers),
        "blocking_reasons": blocking_reasons,
        "conditions": list(dict.fromkeys(str(item) for item in conditions if str(item))),
        "status": "BLOCKED" if blocking_reasons else "FROZEN",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def freeze_binding_hash(record: Mapping[str, Any]) -> str:
    material = copy.deepcopy(dict(record))
    material.pop("created_at", None)
    material.pop("status", None)
    material.pop("mismatches", None)
    return canonical_json_hash(material)


def reevaluate_conditional_freeze(
    record: Mapping[str, Any],
    *,
    current_subject_hash: str,
    current_semantic_contract_hash: str,
    current_dependency_graph: DependencyGraph,
    current_evidence_hashes: Mapping[str, str],
    current_assumption_hashes: Mapping[str, str],
    current_ambiguity_registry: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a status overlay; never mutate the historical freeze record."""

    verify_ambiguity_registry(current_ambiguity_registry)
    subject_artifact_id = str(record.get("subject_artifact_id") or "")
    if subject_artifact_id not in current_dependency_graph.nodes:
        raise ValueError("conditional freeze subject is absent from dependency graph")
    if current_dependency_graph.nodes[subject_artifact_id].content_hash != current_subject_hash:
        raise ValueError("current subject hash differs from dependency graph")
    semantic_artifact_id = _semantic_ancestor_id(
        current_dependency_graph,
        subject_artifact_id,
        current_semantic_contract_hash,
    )
    current_ambiguity_registry_hash = compute_ambiguity_registry_hash(
        current_ambiguity_registry
    )
    current = {
        "subject_hash": current_subject_hash,
        "semantic_contract_hash": current_semantic_contract_hash,
        "dependency_snapshot_hash": current_dependency_graph.graph_hash,
        "evidence_hashes": dict(current_evidence_hashes),
        "assumption_hashes": dict(current_assumption_hashes),
        "ambiguity_registry_hash": current_ambiguity_registry_hash,
    }
    mismatches = [field for field, value in current.items() if record.get(field) != value]
    blockers = unresolved_freeze_blockers(
        current_ambiguity_registry,
        subject_artifact_id=subject_artifact_id,
        related_artifact_ids=(
            subject_artifact_id,
            *current_dependency_graph.required_ancestors(subject_artifact_id),
        ),
    )
    dependency_blocking_reasons = _dependency_blocking_reasons(
        current_dependency_graph, subject_artifact_id, semantic_artifact_id
    )
    if blockers or dependency_blocking_reasons:
        status = "BLOCKED"
    elif mismatches:
        status = "STALE"
    else:
        status = "FROZEN"
    return {
        "freeze_id": record.get("freeze_id"),
        "historical_status": record.get("status"),
        "current_status": status,
        "mismatches": mismatches,
        "ambiguity_blockers": list(blockers),
        "blocking_reasons": [
            *[f"UNRESOLVED_SEMANTIC_AMBIGUITY:{item}" for item in blockers],
            *dependency_blocking_reasons,
        ],
    }
