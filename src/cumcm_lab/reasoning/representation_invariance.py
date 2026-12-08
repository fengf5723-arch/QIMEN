"""Failure-driven checks for physical identity across computational copies.

The semantic identity layer restores authoritative fragment identities.  This
module answers the next modeling question: once one physical object has been
split into fragments, time copies, scenario copies, or virtual images, did the
formulation preserve the physical properties that must survive that change of
representation?

The checks are deliberately small and solver-independent.  They consume an
author-written physical-object ledger and an observed algorithm mapping; they
do not infer identity from geometry or manufacture source authority.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from .physical_consistency import PhysicalCheck


IdentityResolution = Literal["PRESERVE_IDENTITY", "UNRESOLVED"]


@dataclass(frozen=True, slots=True)
class PhysicalObjectLedgerEntry:
    """One physical object and the representations created from it."""

    physical_entity: str
    computational_representations: tuple[str, ...]
    identity_preserved_properties: tuple[str, ...]
    properties_changed_by_transformation: tuple[str, ...]
    source_evidence: tuple[str, ...]
    ambiguity: str | None = None
    resolution: IdentityResolution = "PRESERVE_IDENTITY"

    def __post_init__(self) -> None:
        if not self.physical_entity:
            raise ValueError("physical_entity must be non-empty")
        representations = self.computational_representations
        if not representations or any(not value for value in representations):
            raise ValueError("computational representations must be non-empty")
        if len(representations) != len(set(representations)):
            raise ValueError("computational representations must be unique")
        preserved = set(self.identity_preserved_properties)
        changed = set(self.properties_changed_by_transformation)
        if not preserved:
            raise ValueError("at least one identity-preserved property is required")
        if "" in preserved or "" in changed:
            raise ValueError("property names must be non-empty")
        if preserved & changed:
            raise ValueError("a property cannot be both preserved and changed")
        if not self.source_evidence or any(not value for value in self.source_evidence):
            raise ValueError("source_evidence must identify the authority for identity")
        if self.resolution not in {"PRESERVE_IDENTITY", "UNRESOLVED"}:
            raise ValueError("unsupported identity resolution")
        if self.resolution == "UNRESOLVED" and not self.ambiguity:
            raise ValueError("an unresolved identity requires an explicit ambiguity")


@dataclass(frozen=True, slots=True)
class PhysicalObjectLedger:
    """A minimal, non-overlapping ledger of load-bearing physical objects."""

    entries: tuple[PhysicalObjectLedgerEntry, ...]

    def __post_init__(self) -> None:
        if not self.entries:
            raise ValueError("physical object ledger must not be empty")
        entities = [entry.physical_entity for entry in self.entries]
        if len(entities) != len(set(entities)):
            raise ValueError("physical entities must be unique")
        representations = [
            representation
            for entry in self.entries
            for representation in entry.computational_representations
        ]
        if len(representations) != len(set(representations)):
            raise ValueError("one representation cannot belong to two physical objects")


@dataclass(frozen=True, slots=True)
class RepresentationMap:
    """Observed algorithm mapping from representation ids to entity ids."""

    representation_to_entity: Mapping[str, str]
    virtual_representations: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        mapping = dict(self.representation_to_entity)
        if not mapping or any(not key or not value for key, value in mapping.items()):
            raise ValueError("representation mapping must contain non-empty ids")
        virtual = frozenset(self.virtual_representations)
        unknown = sorted(virtual - set(mapping))
        if unknown:
            raise ValueError(f"virtual representations are not mapped: {unknown}")
        object.__setattr__(self, "representation_to_entity", MappingProxyType(mapping))
        object.__setattr__(self, "virtual_representations", virtual)


def _connected(representations: tuple[str, ...], edges: set[tuple[str, str]]) -> bool:
    if len(representations) <= 1:
        return True
    allowed = set(representations)
    adjacency: dict[str, set[str]] = defaultdict(set)
    for left, right in edges:
        if left in allowed and right in allowed:
            adjacency[left].add(right)
            adjacency[right].add(left)
    seen = {representations[0]}
    queue: deque[str] = deque(seen)
    while queue:
        node = queue.popleft()
        for neighbour in adjacency[node] - seen:
            seen.add(neighbour)
            queue.append(neighbour)
    return seen == allowed


def audit_representation_invariance(
    ledger: PhysicalObjectLedger,
    representation_map: RepresentationMap,
    *,
    identity_edges: Iterable[tuple[str, str]] = (),
    counted_representations_by_property: Mapping[str, Iterable[str]] | None = None,
    state_predecessors: Mapping[str, str | None] | None = None,
) -> dict[str, PhysicalCheck]:
    """Audit identity, connectivity, accounting, state, and virtual-copy rules.

    ``counted_representations_by_property`` declares which computational rows
    were independently charged, counted, or treated as fully satisfied for a
    preserved physical property.  Exactly one representative may carry each
    such once-per-object property.  ``state_predecessors`` uses the ledger's
    representation order as the declared physical lineage.
    """

    observed = representation_map.representation_to_entity
    expected_representations = {
        representation
        for entry in ledger.entries
        for representation in entry.computational_representations
    }
    missing = sorted(expected_representations - set(observed))
    extra = sorted(set(observed) - expected_representations)
    mapping_errors: list[str] = []
    unresolved = 0
    for entry in ledger.entries:
        if entry.resolution == "UNRESOLVED":
            unresolved += 1
            continue
        for representation in entry.computational_representations:
            if observed.get(representation) != entry.physical_entity:
                mapping_errors.append(representation)
    mapping_metric = len(missing) + len(extra) + len(mapping_errors)
    if mapping_metric:
        mapping_status = "FAIL"
    elif unresolved:
        mapping_status = "DIAGNOSTIC"
    else:
        mapping_status = "PASS"

    edge_set = {tuple(edge) for edge in identity_edges}
    disconnected = [
        entry.physical_entity
        for entry in ledger.entries
        if entry.resolution == "PRESERVE_IDENTITY"
        and "connectivity" in entry.identity_preserved_properties
        and not _connected(entry.computational_representations, edge_set)
    ]

    counted = {
        property_name: tuple(representations)
        for property_name, representations in (
            counted_representations_by_property or {}
        ).items()
    }
    accounting_errors: list[str] = []
    for entry in ledger.entries:
        if entry.resolution != "PRESERVE_IDENTITY":
            continue
        representations = set(entry.computational_representations)
        for property_name in entry.identity_preserved_properties:
            if property_name not in counted:
                continue
            count = sum(item in representations for item in counted[property_name])
            if count != 1:
                accounting_errors.append(f"{entry.physical_entity}:{property_name}:{count}")

    predecessors = dict(state_predecessors or {})
    lineage_errors: list[str] = []
    for entry in ledger.entries:
        if (
            entry.resolution != "PRESERVE_IDENTITY"
            or "state_continuity" not in entry.identity_preserved_properties
        ):
            continue
        for previous, current in zip(
            entry.computational_representations,
            entry.computational_representations[1:],
        ):
            if predecessors.get(current) != previous:
                lineage_errors.append(current)

    representation_to_entry = {
        representation: entry
        for entry in ledger.entries
        for representation in entry.computational_representations
    }
    virtual_errors = [
        representation
        for representation in representation_map.virtual_representations
        if representation not in representation_to_entry
        or representation_to_entry[representation].resolution != "PRESERVE_IDENTITY"
        or observed.get(representation)
        != representation_to_entry[representation].physical_entity
    ]

    return {
        "identity_mapping": PhysicalCheck(
            mapping_status,
            float(mapping_metric + unresolved),
            0.0,
            "representations must retain source-authorized physical identity; "
            f"missing={missing}; extra={extra}; mismapped={sorted(mapping_errors)}; "
            f"unresolved={unresolved}",
            "SEMANTIC_CONSISTENCY",
        ),
        "identity_connectivity": PhysicalCheck(
            "PASS" if not disconnected else "FAIL",
            float(len(disconnected)),
            0.0,
            "connectivity preserved by physical identity cannot be recomputed as an "
            "ordinary geometric relation; disconnected=" + ",".join(disconnected),
            "PHYSICAL_CONSISTENCY",
        ),
        "single_accounting": PhysicalCheck(
            "PASS" if not accounting_errors else "FAIL",
            float(len(accounting_errors)),
            0.0,
            "once-per-object properties cannot be duplicated across computational copies; "
            "violations=" + ",".join(accounting_errors),
            "SEMANTIC_CONSISTENCY",
        ),
        "state_continuity": PhysicalCheck(
            "PASS" if not lineage_errors else "FAIL",
            float(len(lineage_errors)),
            0.0,
            "time-state copies must continue the same physical object rather than reset; "
            "broken=" + ",".join(sorted(lineage_errors)),
            "PHYSICAL_CONSISTENCY",
        ),
        "virtual_copy_identity": PhysicalCheck(
            "PASS" if not virtual_errors else "FAIL",
            float(len(virtual_errors)),
            0.0,
            "virtual images are computational copies, not new physical entities; invalid="
            + ",".join(sorted(virtual_errors)),
            "SEMANTIC_CONSISTENCY",
        ),
    }
