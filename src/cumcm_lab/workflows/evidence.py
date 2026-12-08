"""Domain-neutral configuration and input evidence registration."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from ..io.tabular import sha256_file, update_data_manifest
from .artifacts import relative_path


def canonical_json_hash(payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 over finite JSON-compatible content."""
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """One immutable path/hash/role claim."""

    path: str
    sha256: str
    size_bytes: int
    role: str


class EvidenceRegistry:
    """In-memory evidence view used by common gates and artifact checks."""

    def __init__(self, records: Iterable[EvidenceRecord] = ()) -> None:
        indexed: dict[str, EvidenceRecord] = {}
        for record in records:
            if record.path in indexed and indexed[record.path] != record:
                raise ValueError(f"Conflicting evidence registration: {record.path}")
            indexed[record.path] = record
        self._records = MappingProxyType(indexed)

    @property
    def records(self) -> tuple[EvidenceRecord, ...]:
        return tuple(self._records.values())

    def get(self, path: str) -> EvidenceRecord | None:
        return self._records.get(path)

    def verify(self, project: Path) -> list[str]:
        """Return missing or hash-mismatched relative paths."""
        failures: list[str] = []
        for record in self.records:
            candidate = project / record.path
            if not candidate.is_file():
                failures.append(f"missing:{record.path}")
            elif candidate.stat().st_size != record.size_bytes:
                failures.append(f"size:{record.path}")
            elif sha256_file(candidate) != record.sha256:
                failures.append(f"sha256:{record.path}")
        return failures


def register_input_files(
    *,
    project: Path,
    inputs: Iterable[tuple[Path, str]],
    configuration_hash: str,
    manifest_path: Path | None = None,
) -> tuple[str, Path, tuple[Path, ...], tuple[dict[str, Any], ...]]:
    """Register unique input files and return their combined content hash."""
    target = manifest_path or project / "provenance" / "data-manifest.json"
    unique: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for path, role in inputs:
        resolved = path.resolve()
        if resolved in seen:
            continue
        if not role:
            raise ValueError("Input evidence role must be non-empty.")
        unique.append((resolved, role))
        seen.add(resolved)
    if not unique:
        raise ValueError("At least one input file must be registered.")

    hasher = hashlib.sha256()
    entries: list[dict[str, Any]] = []
    paths: list[Path] = []
    for path, role in unique:
        if not path.is_file():
            raise FileNotFoundError(f"Workflow input does not exist: {path}")
        digest = sha256_file(path)
        stat = path.stat()
        entry = {
            "path": relative_path(project, path),
            "size_bytes": stat.st_size,
            "sha256": digest,
            "modified_at": datetime.fromtimestamp(
                stat.st_mtime,
                timezone.utc,
            ).isoformat(),
            "registered_at": datetime.now(timezone.utc).isoformat(),
            "role": role,
            "source_modified": False,
        }
        update_data_manifest(target, entry)
        entries.append(entry)
        paths.append(path)
        hasher.update(entry["path"].encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(digest.encode("ascii"))
        hasher.update(b"\0")
    hasher.update(configuration_hash.encode("ascii"))
    return hasher.hexdigest(), target, tuple(paths), tuple(entries)
