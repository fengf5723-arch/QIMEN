"""Identity restoration and graph contraction across representation levels."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


TRUSTED_IDENTITY_AUTHORITIES = ("EXPLICIT_SOURCE_ID", "VERIFIED_RECONSTRUCTION")


@dataclass(frozen=True, slots=True)
class IdentityEvidence:
    """One proposed same-entity relation with an explicit authority source."""

    evidence_id: str
    fragment_ids: tuple[str, ...]
    entity_id: str
    authority: str
    confidence: str
    unique: bool

    def __post_init__(self) -> None:
        if not isinstance(self.evidence_id, str) or not self.evidence_id:
            raise ValueError("identity evidence id must be a non-empty string")
        if not isinstance(self.entity_id, str) or not self.entity_id:
            raise ValueError("identity entity id must be a non-empty string")
        if not isinstance(self.fragment_ids, tuple) or not self.fragment_ids or any(
            not isinstance(fragment, str) or not fragment for fragment in self.fragment_ids
        ):
            raise ValueError("identity fragment_ids must be a non-empty tuple of strings")
        if len(self.fragment_ids) != len(set(self.fragment_ids)):
            raise ValueError("identity evidence contains duplicate fragments")
        if not isinstance(self.authority, str) or not self.authority:
            raise ValueError("identity authority must be a non-empty string")
        if self.confidence not in {"LOW", "MEDIUM", "HIGH"}:
            raise ValueError("identity confidence must be LOW, MEDIUM, or HIGH")
        if type(self.unique) is not bool:
            raise ValueError("identity uniqueness must be boolean")


@dataclass(frozen=True, slots=True)
class IdentityResolution:
    fragment_to_entity: Mapping[str, str]
    applied_evidence: tuple[str, ...]
    rejected_evidence: tuple[str, ...]


def restore_fragment_identities(
    fragments: Iterable[str],
    evidence: Iterable[IdentityEvidence],
) -> IdentityResolution:
    """Apply only authoritative, HIGH-confidence, unique identity evidence.

    Geometry or periodic similarity may nominate a candidate, but cannot by
    itself create a cross-record identity relation.
    """

    fragment_ids = tuple(fragments)
    if not fragment_ids or any(not isinstance(item, str) or not item for item in fragment_ids):
        raise ValueError("fragments must contain non-empty unique ids")
    if len(fragment_ids) != len(set(fragment_ids)):
        raise ValueError("fragments must contain non-empty unique ids")
    mapping = {fragment: f"fragment:{fragment}" for fragment in fragment_ids}
    applied: list[str] = []
    rejected: list[str] = []
    seen_evidence_ids: set[str] = set()
    for item in evidence:
        if item.evidence_id in seen_evidence_ids:
            raise ValueError(f"duplicate identity evidence id: {item.evidence_id}")
        seen_evidence_ids.add(item.evidence_id)
        if not item.evidence_id or not item.entity_id:
            raise ValueError("identity evidence and entity ids must be non-empty")
        if not item.fragment_ids or any(fragment not in mapping for fragment in item.fragment_ids):
            raise ValueError("identity evidence references an unknown fragment")
        authorized = (
            item.authority in TRUSTED_IDENTITY_AUTHORITIES
            and item.confidence == "HIGH"
            and item.unique
        )
        if not authorized:
            rejected.append(item.evidence_id)
            continue
        for fragment in item.fragment_ids:
            current = mapping[fragment]
            if not current.startswith("fragment:") and current != item.entity_id:
                raise ValueError(f"conflicting authoritative identity for {fragment}")
            mapping[fragment] = item.entity_id
        applied.append(item.evidence_id)
    return IdentityResolution(mapping, tuple(applied), tuple(rejected))


def identity_mapping_violations(
    fragment_to_entity: Mapping[str, str],
    evidence: Iterable[IdentityEvidence],
) -> tuple[str, ...]:
    """Return authoritative identity relations violated by an algorithm mapping."""

    violations: list[str] = []
    for item in evidence:
        if (
            item.authority in TRUSTED_IDENTITY_AUTHORITIES
            and item.confidence == "HIGH"
            and item.unique
        ):
            identities = {fragment_to_entity.get(fragment) for fragment in item.fragment_ids}
            if None in identities or identities != {item.entity_id}:
                violations.append(item.evidence_id)
    return tuple(violations)


def identity_edges(fragment_to_entity: Mapping[str, str]) -> set[tuple[str, str]]:
    """Connect every entity's fragments to a representative using mandatory edges."""

    by_entity: dict[str, list[str]] = defaultdict(list)
    for fragment, entity in fragment_to_entity.items():
        if not fragment or not entity:
            raise ValueError("fragment and physical-entity ids must be non-empty")
        by_entity[entity].append(fragment)
    edges: set[tuple[str, str]] = set()
    for fragments in by_entity.values():
        ordered = sorted(fragments)
        if ordered:
            root = ordered[0]
            edges.update((root, item) for item in ordered[1:])
    return edges


def contract_fragment_graph(
    fragment_to_entity: Mapping[str, str],
    geometric_edges: Iterable[tuple[str, str]],
) -> set[tuple[str, str]]:
    """Contract fragments to PhysicalEntity nodes and discard self loops."""

    contracted: set[tuple[str, str]] = set()
    for left, right in geometric_edges:
        if left not in fragment_to_entity or right not in fragment_to_entity:
            raise KeyError("geometric edge references an unmapped fragment")
        entity_left = fragment_to_entity[left]
        entity_right = fragment_to_entity[right]
        if entity_left == entity_right:
            continue
        contracted.add(tuple(sorted((entity_left, entity_right))))
    return contracted


def reachable(edges: Iterable[tuple[str, str]], source: str, sink: str) -> bool:
    """Deterministic BFS used to compare graph representations."""

    adjacency: dict[str, set[str]] = defaultdict(set)
    for left, right in edges:
        adjacency[left].add(right)
        adjacency[right].add(left)
    queue: deque[str] = deque([source])
    seen = {source}
    while queue:
        node = queue.popleft()
        if node == sink:
            return True
        for neighbor in sorted(adjacency[node] - seen):
            seen.add(neighbor)
            queue.append(neighbor)
    return False


def physical_and_fragment_reachability_equivalent(
    fragment_to_entity: Mapping[str, str],
    geometric_edges: Iterable[tuple[str, str]],
    source_entity: str,
    sink_entity: str,
) -> bool:
    """Check quotient-graph equivalence for one source/sink pair.

    The fragment graph includes mandatory identity edges. The physical graph is
    its quotient under the same-entity equivalence relation.
    """

    geometric = set(geometric_edges)
    physical = contract_fragment_graph(fragment_to_entity, geometric)
    fragments_by_entity: dict[str, list[str]] = defaultdict(list)
    for fragment, entity in fragment_to_entity.items():
        fragments_by_entity[entity].append(fragment)
    source_fragments = fragments_by_entity.get(source_entity, [])
    sink_fragments = fragments_by_entity.get(sink_entity, [])
    fragment_edges = geometric | identity_edges(fragment_to_entity)
    fragment_connected = any(
        reachable(fragment_edges, source, sink)
        for source in source_fragments
        for sink in sink_fragments
    )
    return fragment_connected == reachable(physical, source_entity, sink_entity)
