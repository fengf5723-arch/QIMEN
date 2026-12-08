"""Solver-independent graph fixtures and deterministic map comparison.

The fixture is a frozen representation extracted from a source document.  It
does not import or introspect any solver graph object.  Solvers and validators
may compile their own representations from the same fixture, while mutations
to either compiled representation remain observable by exact comparison.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class MapFixtureError(ValueError):
    """Raised when a frozen map fixture is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class MapFixture:
    schema_version: int
    question_id: str
    source_file: str
    source_file_sha256: str
    source_page: int
    source_label: str
    fixture_sha256: str
    nodes: frozenset[int]
    start: int
    end: int
    villages: frozenset[int]
    mines: frozenset[int]
    edges: frozenset[tuple[int, int]]


@dataclass(frozen=True, slots=True)
class MapCheck:
    passed: bool
    findings: tuple[dict[str, Any], ...]

    @property
    def codes(self) -> frozenset[str]:
        return frozenset(str(item["code"]) for item in self.findings)


def _edge(value: Any, *, known_nodes: frozenset[int] | None = None) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) != 2:
        raise MapFixtureError("each edge must be a two-item JSON array")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        raise MapFixtureError("edge endpoints must be integer node IDs")
    u, v = int(value[0]), int(value[1])
    if u == v:
        raise MapFixtureError("self-loop is not a source map edge")
    if known_nodes is not None and (u not in known_nodes or v not in known_nodes):
        raise MapFixtureError("edge endpoint is absent from nodes")
    return (u, v) if u < v else (v, u)


def _integer_set(value: Any, field: str, *, allow_empty: bool = True) -> frozenset[int]:
    if not isinstance(value, list) or (not allow_empty and not value):
        raise MapFixtureError(f"{field} must be a JSON array")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        raise MapFixtureError(f"{field} must contain integer node IDs")
    result = frozenset(int(item) for item in value)
    if len(result) != len(value):
        raise MapFixtureError(f"{field} contains duplicate node IDs")
    return result


def _require_text(document: Mapping[str, Any], field: str) -> str:
    value = document.get(field)
    if not isinstance(value, str) or not value.strip():
        raise MapFixtureError(f"{field} must be a non-empty string")
    return value


def _is_connected(
    nodes: frozenset[int], edges: frozenset[tuple[int, int]], start: int, end: int
) -> bool:
    adjacency = {node: set() for node in nodes}
    for u, v in edges:
        adjacency[u].add(v)
        adjacency[v].add(u)
    seen = {start}
    pending = [start]
    while pending:
        node = pending.pop()
        for neighbour in adjacency[node] - seen:
            seen.add(neighbour)
            pending.append(neighbour)
    return end in seen


def load_map_fixture(path: Path) -> MapFixture:
    """Load and validate one explicit, source-bound map fixture."""
    raw = path.read_bytes()
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MapFixtureError(f"map fixture is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise MapFixtureError("map fixture root must be an object")
    if document.get("schema_version") != 1:
        raise MapFixtureError("unsupported map fixture schema_version")

    nodes = _integer_set(document.get("nodes"), "nodes", allow_empty=False)
    start = document.get("start")
    end = document.get("end")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in (start, end)):
        raise MapFixtureError("start and end must be integer node IDs")
    start, end = int(start), int(end)
    if start == end or start not in nodes or end not in nodes:
        raise MapFixtureError("start/end must be distinct members of nodes")

    villages = _integer_set(document.get("villages"), "villages")
    mines = _integer_set(document.get("mines"), "mines")
    if not villages <= nodes or not mines <= nodes:
        raise MapFixtureError("village/mine node is absent from nodes")
    if villages & mines:
        raise MapFixtureError("a node cannot be both village and mine in this fixture")

    raw_edges = document.get("edges")
    if not isinstance(raw_edges, list) or not raw_edges:
        raise MapFixtureError("edges must be a non-empty JSON array")
    edges = frozenset(_edge(item, known_nodes=nodes) for item in raw_edges)
    if len(edges) != len(raw_edges):
        raise MapFixtureError("edges contains duplicate undirected edges")
    if not _is_connected(nodes, edges, start, end):
        raise MapFixtureError("fixture start and end are disconnected")

    source_hash = _require_text(document, "source_file_sha256").lower()
    if not _SHA256_RE.fullmatch(source_hash):
        raise MapFixtureError("source_file_sha256 must be 64 lowercase hex digits")
    source_page = document.get("source_page")
    if isinstance(source_page, bool) or not isinstance(source_page, int) or source_page < 1:
        raise MapFixtureError("source_page must be a positive integer")

    return MapFixture(
        schema_version=1,
        question_id=_require_text(document, "question_id"),
        source_file=_require_text(document, "source_file"),
        source_file_sha256=source_hash,
        source_page=source_page,
        source_label=_require_text(document, "source_label"),
        fixture_sha256=hashlib.sha256(raw).hexdigest(),
        nodes=nodes,
        start=start,
        end=end,
        villages=villages,
        mines=mines,
        edges=edges,
    )


def verify_map_fixture_source(fixture: MapFixture, authority_root: Path) -> Path:
    '''Verify that the declared source stays inside the authority root and matches.'''
    root = authority_root.resolve()
    source = (root / fixture.source_file).resolve()
    try:
        source.relative_to(root)
    except ValueError as exc:
        raise MapFixtureError('source_file escapes the authority root') from exc
    if not source.is_file():
        raise MapFixtureError('declared map source file does not exist')
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    if actual != fixture.source_file_sha256:
        raise MapFixtureError(
            f'map source hash mismatch: expected {fixture.source_file_sha256}, got {actual}'
        )
    return source


def _finding(code: str, **details: Any) -> dict[str, Any]:
    return {"code": code, **details}


def compare_map_candidate(
    fixture: MapFixture, candidate: Mapping[str, Any]
) -> MapCheck:
    """Compare a solver/model map serialization with the frozen fixture."""
    findings: list[dict[str, Any]] = []
    try:
        nodes = _integer_set(candidate.get("nodes"), "nodes", allow_empty=False)
        villages = _integer_set(candidate.get("villages"), "villages")
        mines = _integer_set(candidate.get("mines"), "mines")
        raw_edges = candidate.get("edges")
        if not isinstance(raw_edges, list):
            raise MapFixtureError("edges must be a JSON array")
        edges = frozenset(_edge(item) for item in raw_edges)
        if len(edges) != len(raw_edges):
            raise MapFixtureError("candidate contains duplicate undirected edges")
    except MapFixtureError as exc:
        return MapCheck(False, (_finding("MAP_CANDIDATE_INVALID", message=str(exc)),))

    if candidate.get("question_id") != fixture.question_id:
        findings.append(_finding("MAP_QUESTION_MISMATCH"))
    if nodes != fixture.nodes:
        findings.append(
            _finding(
                "MAP_NODE_MISMATCH",
                missing=sorted(fixture.nodes - nodes),
                extra=sorted(nodes - fixture.nodes),
            )
        )
    if candidate.get("start") != fixture.start:
        findings.append(_finding("MAP_START_MISMATCH"))
    if candidate.get("end") != fixture.end:
        findings.append(_finding("MAP_END_MISMATCH"))
    if villages != fixture.villages:
        findings.append(_finding("MAP_VILLAGE_MISMATCH"))
    if mines != fixture.mines:
        findings.append(_finding("MAP_MINE_MISMATCH"))
    missing = fixture.edges - edges
    extra = edges - fixture.edges
    if missing:
        findings.append(_finding("MAP_MISSING_EDGE", edges=sorted(missing)))
    if extra:
        findings.append(_finding("MAP_EXTRA_EDGE", edges=sorted(extra)))
    return MapCheck(not findings, tuple(findings))


def validate_path(fixture: MapFixture, path: Sequence[int]) -> MapCheck:
    """Validate start/end, node membership and every transition from fixture only."""
    findings: list[dict[str, Any]] = []
    if not path:
        return MapCheck(False, (_finding("PATH_EMPTY"),))
    if path[0] != fixture.start:
        findings.append(_finding("PATH_START_MISMATCH"))
    if path[-1] != fixture.end:
        findings.append(_finding("PATH_END_MISMATCH"))
    for index, node in enumerate(path):
        if isinstance(node, bool) or not isinstance(node, int) or node not in fixture.nodes:
            findings.append(_finding("PATH_UNKNOWN_NODE", index=index, node=node))
    for index, (u, v) in enumerate(zip(path, path[1:])):
        if isinstance(u, int) and isinstance(v, int):
            edge = (u, v) if u < v else (v, u)
            if edge not in fixture.edges:
                findings.append(_finding("PATH_ILLEGAL_EDGE", index=index, edge=edge))
    return MapCheck(not findings, tuple(findings))


def serialize_map_candidate(fixture: MapFixture) -> dict[str, Any]:
    """Compile a plain model-input map without exposing fixture internals."""
    return {
        "question_id": fixture.question_id,
        "nodes": sorted(fixture.nodes),
        "start": fixture.start,
        "end": fixture.end,
        "villages": sorted(fixture.villages),
        "mines": sorted(fixture.mines),
        "edges": [list(edge) for edge in sorted(fixture.edges)],
    }
