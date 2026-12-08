"""Dependency DAG, semantic impact analysis, and non-destructive STALE overlays."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..workflows.evidence import canonical_json_hash


TRUST_STATUSES = (
    "FAILED",
    "BLOCKED",
    "UNKNOWN",
    "IMPLEMENTED",
    "VERIFIED",
    "FROZEN",
    "STALE",
)
IMPACT_CLASSES = ("UNCHANGED", "COMPATIBLE", "AFFECTED", "UNKNOWN")
DEPENDENCY_RELATIONS = (
    "CONSUMES",
    "DERIVES_FROM",
    "VALIDATES",
    "BINDS_TO",
    "RENDERS",
)
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class ArtifactNode:
    artifact_id: str
    artifact_type: str
    content_hash: str
    status: str
    path: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.artifact_id, str) or not isinstance(self.artifact_type, str) \
                or not self.artifact_id or not self.artifact_type:
            raise ValueError("artifact id and type must be non-empty")
        if not isinstance(self.content_hash, str):
            raise ValueError("artifact content_hash must be a lowercase SHA-256")
        if _HASH_RE.fullmatch(self.content_hash) is None:
            raise ValueError("artifact content_hash must be a lowercase SHA-256")
        if self.status not in TRUST_STATUSES:
            raise ValueError(f"unsupported artifact trust status: {self.status}")
        if self.path is not None and not isinstance(self.path, str):
            raise ValueError("artifact path must be a string or null")

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "artifact_type": self.artifact_type,
            "content_hash": self.content_hash,
            "status": self.status,
            "path": self.path,
        }


@dataclass(frozen=True, slots=True)
class DependencyEdge:
    upstream: str
    downstream: str
    relation: str
    required: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.upstream, str) or not isinstance(self.downstream, str) \
                or not self.upstream or not self.downstream or self.upstream == self.downstream:
            raise ValueError("dependency edge must join distinct non-empty artifacts")
        if self.relation not in DEPENDENCY_RELATIONS:
            raise ValueError(f"unsupported dependency relation: {self.relation}")
        if type(self.required) is not bool:
            raise ValueError("dependency edge required must be boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "upstream": self.upstream,
            "downstream": self.downstream,
            "relation": self.relation,
            "required": self.required,
        }


class DependencyGraph:
    """Validated acyclic artifact dependency graph."""

    def __init__(self, nodes: Iterable[ArtifactNode], edges: Iterable[DependencyEdge]) -> None:
        indexed: dict[str, ArtifactNode] = {}
        for node in nodes:
            if node.artifact_id in indexed:
                raise ValueError(f"duplicate artifact id: {node.artifact_id}")
            indexed[node.artifact_id] = node
        edge_list = tuple(edges)
        edge_keys = [
            (edge.upstream, edge.downstream, edge.relation, edge.required)
            for edge in edge_list
        ]
        if len(edge_keys) != len(set(edge_keys)):
            raise ValueError("duplicate dependency edge")
        for edge in edge_list:
            if edge.upstream not in indexed or edge.downstream not in indexed:
                raise ValueError("dependency edge references an unknown artifact")
        self.nodes = indexed
        self.edges = edge_list
        self._topological_order()

    def _topological_order(self) -> tuple[str, ...]:
        indegree = {node_id: 0 for node_id in self.nodes}
        children: dict[str, list[str]] = defaultdict(list)
        for edge in self.edges:
            indegree[edge.downstream] += 1
            children[edge.upstream].append(edge.downstream)
        queue = deque(sorted(node_id for node_id, degree in indegree.items() if degree == 0))
        ordered: list[str] = []
        while queue:
            node_id = queue.popleft()
            ordered.append(node_id)
            for child in sorted(children[node_id]):
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(ordered) != len(self.nodes):
            raise ValueError("artifact dependency graph contains a cycle")
        return tuple(ordered)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "DependencyGraph":
        if not isinstance(payload, Mapping) or set(payload) != {"schema_version", "nodes", "edges"}:
            raise ValueError("dependency graph contains missing or unknown fields")
        if type(payload.get("schema_version")) is not int or payload.get("schema_version") != 1:
            raise ValueError("unsupported dependency graph version")
        raw_nodes = payload.get("nodes")
        raw_edges = payload.get("edges")
        if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
            raise ValueError("dependency graph nodes and edges must be arrays")
        nodes: list[ArtifactNode] = []
        for index, item in enumerate(raw_nodes):
            if not isinstance(item, Mapping) or set(item) != {
                "artifact_id", "artifact_type", "content_hash", "status", "path"
            }:
                raise ValueError(f"dependency graph node {index} has missing or unknown fields")
            nodes.append(ArtifactNode(**dict(item)))
        edges: list[DependencyEdge] = []
        for index, item in enumerate(raw_edges):
            if not isinstance(item, Mapping) or set(item) != {
                "upstream", "downstream", "relation", "required"
            }:
                raise ValueError(f"dependency graph edge {index} has missing or unknown fields")
            edges.append(DependencyEdge(**dict(item)))
        return cls(nodes, edges)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "nodes": [self.nodes[node_id].to_dict() for node_id in sorted(self.nodes)],
            "edges": [
                edge.to_dict()
                for edge in sorted(
                    self.edges,
                    key=lambda item: (
                        item.upstream, item.downstream, item.relation, item.required
                    ),
                )
            ],
        }

    @property
    def graph_hash(self) -> str:
        return canonical_json_hash(self.to_dict())

    def required_ancestors(self, artifact_id: str) -> tuple[str, ...]:
        """Return every transitively required upstream artifact.

        Ambiguity and consumability checks use the same validated DAG instead
        of trying to infer dependency scope from artifact-name conventions.
        """

        if artifact_id not in self.nodes:
            raise KeyError(artifact_id)
        parents: dict[str, set[str]] = defaultdict(set)
        for edge in self.edges:
            if edge.required:
                parents[edge.downstream].add(edge.upstream)
        ancestors: set[str] = set()
        frontier = list(parents[artifact_id])
        while frontier:
            node_id = frontier.pop()
            if node_id in ancestors:
                continue
            ancestors.add(node_id)
            frontier.extend(parents[node_id] - ancestors)
        return tuple(sorted(ancestors))


@dataclass(frozen=True, slots=True)
class ImpactReport:
    changed_artifact_id: str
    old_hash: str
    new_hash: str
    impacts: Mapping[str, str]
    status_overlay: Mapping[str, str]
    stale_artifacts: tuple[str, ...]
    minimal_replay_boundary: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "changed_artifact_id": self.changed_artifact_id,
            "old_hash": self.old_hash,
            "new_hash": self.new_hash,
            "impacts": dict(self.impacts),
            "status_overlay": dict(self.status_overlay),
            "stale_artifacts": list(self.stale_artifacts),
            "minimal_replay_boundary": list(self.minimal_replay_boundary),
            "default_action": "DO_NOT_RERUN_UNTIL_REPLAY_BOUNDARY_IS_APPROVED",
        }


def analyze_dependency_impact(
    graph: DependencyGraph,
    *,
    changed_artifact_id: str,
    new_hash: str,
    explicitly_compatible: Iterable[str] = (),
    explicitly_unknown: Iterable[str] = (),
) -> ImpactReport:
    """Propagate one material change through the DAG.

    Silence never implies compatibility. Until a verified compatibility-
    evidence contract exists, compatibility overrides are fail-closed.
    Affected/unknown historical artifacts receive a STALE overlay; their
    immutable bytes and original status remain untouched.
    """

    if changed_artifact_id not in graph.nodes:
        raise KeyError(changed_artifact_id)
    if _HASH_RE.fullmatch(new_hash) is None:
        raise ValueError("new_hash must be a lowercase SHA-256")
    compatible = set(explicitly_compatible)
    unknown = set(explicitly_unknown)
    if compatible:
        raise ValueError(
            "explicit compatibility overrides require a verified evidence contract and are disabled"
        )
    if compatible & unknown:
        raise ValueError("an artifact cannot be both compatible and unknown")
    unknown_ids = (compatible | unknown) - set(graph.nodes)
    if unknown_ids:
        raise KeyError(f"impact overrides reference unknown artifacts: {sorted(unknown_ids)}")

    old_hash = graph.nodes[changed_artifact_id].content_hash
    impacts = {node_id: "UNCHANGED" for node_id in graph.nodes}
    if old_hash != new_hash:
        impacts[changed_artifact_id] = "AFFECTED"
        parents: dict[str, list[str]] = defaultdict(list)
        for edge in graph.edges:
            if edge.required:
                parents[edge.downstream].append(edge.upstream)
        for node_id in graph._topological_order():
            if node_id == changed_artifact_id:
                continue
            parent_impacts = {impacts[parent] for parent in parents[node_id]}
            if not parent_impacts or parent_impacts == {"UNCHANGED"}:
                continue
            if node_id in unknown:
                impacts[node_id] = "UNKNOWN"
            elif node_id in compatible:
                impacts[node_id] = "COMPATIBLE"
            elif "UNKNOWN" in parent_impacts:
                impacts[node_id] = "UNKNOWN"
            elif "AFFECTED" in parent_impacts:
                impacts[node_id] = "AFFECTED"
            elif "COMPATIBLE" in parent_impacts:
                impacts[node_id] = "COMPATIBLE"

    stale = tuple(sorted(
        node_id for node_id, impact in impacts.items() if impact in {"AFFECTED", "UNKNOWN"}
    ))
    status_overlay = {
        node_id: ("STALE" if node_id in stale else graph.nodes[node_id].status)
        for node_id in graph.nodes
    }
    stale_set = set(stale)
    stale_parents: dict[str, set[str]] = defaultdict(set)
    for edge in graph.edges:
        if edge.required and edge.upstream in stale_set:
            stale_parents[edge.downstream].add(edge.upstream)
    boundary = tuple(sorted(
        node_id
        for node_id in stale
        if node_id != changed_artifact_id
        and not any(parent != changed_artifact_id for parent in stale_parents[node_id])
    ))
    return ImpactReport(
        changed_artifact_id=changed_artifact_id,
        old_hash=old_hash,
        new_hash=new_hash,
        impacts=impacts,
        status_overlay=status_overlay,
        stale_artifacts=stale,
        minimal_replay_boundary=boundary,
    )
