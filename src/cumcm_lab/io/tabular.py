"""Robust CSV reading and immutable data provenance helpers."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd


@dataclass(frozen=True)
class CsvLoadResult:
    """A loaded CSV and the encoding that succeeded."""

    frame: pd.DataFrame
    encoding: str


def read_csv_robust(
    path: Path,
    encodings: Iterable[str] = ("utf-8-sig", "utf-8", "gb18030"),
) -> CsvLoadResult:
    """Read a CSV with explicit encoding fallbacks and actionable errors."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"CSV file does not exist: {path}")
    failures: list[str] = []
    for encoding in encodings:
        try:
            return CsvLoadResult(pd.read_csv(path, encoding=encoding), encoding)
        except UnicodeDecodeError as exc:
            failures.append(f"{encoding}: {exc}")
        except pd.errors.ParserError as exc:
            raise ValueError(f"CSV parsing failed for {path}: {exc}") from exc
    raise UnicodeError(
        f"Unable to decode {path} with supported encodings. "
        f"Tried: {', '.join(failures)}"
    )


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute a content-based SHA-256 digest."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def file_metadata(
    path: Path,
    frame: pd.DataFrame,
    encoding: str,
    project_root: Path,
) -> dict[str, Any]:
    """Build a reproducible data-source record."""
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(project_root.resolve()).as_posix()
    except ValueError:
        relative = str(resolved)
    stat = resolved.stat()
    return {
        "path": relative,
        "size_bytes": stat.st_size,
        "sha256": sha256_file(resolved),
        "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "rows": int(frame.shape[0]),
        "columns": int(frame.shape[1]),
        "column_names": [str(item) for item in frame.columns],
        "encoding": encoding,
        "registered_at": datetime.now(timezone.utc).isoformat(),
    }


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON atomically in the destination directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def update_data_manifest(
    manifest_path: Path,
    source: dict[str, Any],
) -> dict[str, Any]:
    """Append a new content version unless its SHA-256 is already registered."""
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"manifest_version": 1, "updated_at": "", "data_sources": []}
    sources = manifest.setdefault("data_sources", [])
    if not isinstance(sources, list):
        raise ValueError("data manifest data_sources must be an array")
    digest = source["sha256"]
    if not any(item.get("sha256") == digest for item in sources if isinstance(item, dict)):
        sources.append(source)
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    atomic_write_json(manifest_path, manifest)
    return manifest
