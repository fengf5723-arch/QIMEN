"""Zero-dependency deterministic IO, UTC timestamp, and SHA-256 helpers."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def encoded(value: Any) -> bytes:
    """Canonical compact UTF-8 JSON bytes (NaN/Inf rejected)."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def digest(value: Any) -> str:
    """Return hex SHA-256 digest of canonical JSON-encoded ``value``."""
    return sha256_bytes(encoded(value))


def _hash_and_size(path: Path, *, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
    """Stream-hash a file and count exact bytes from the same file descriptor."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be a positive integer.")
    hasher = hashlib.sha256()
    total_size = 0
    with Path(path).open("rb") as stream:
        while chunk := stream.read(chunk_size):
            hasher.update(chunk)
            total_size += len(chunk)
    return hasher.hexdigest(), total_size


def file_hash(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Stream-hash a file with SHA-256 without loading huge files into RAM."""
    digest_hex, _ = _hash_and_size(path, chunk_size=chunk_size)
    return digest_hex


def sha256_file(path: Path) -> str:
    """Return hex SHA-256 digest of a file."""
    return file_hash(path)


def read_json(path: Path) -> Any:
    """Read a UTF-8 JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> Path:
    """Write deterministic formatted UTF-8 JSON with LF newlines."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    target.write_text(rendered, encoding="utf-8", newline="\n")
    return target


def atomic_write_json(
    path: Path,
    payload: Any,
    *,
    sort_keys: bool = True,
    allow_nan: bool = True,
) -> Path:
    """Atomically write deterministic UTF-8 JSON via same-directory temp file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered = (
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=sort_keys,
            indent=2,
            allow_nan=allow_nan,
        )
        + "\n"
    )
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def write_text(path: Path, text: str) -> Path:
    """Write UTF-8 text with LF newlines, creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


def evidence_ref(path: Path, root: Path, evidence_id: str) -> dict[str, Any]:
    """Relative path + sha256 + size (streamed in one pass, constant RAM)."""
    resolved_path = Path(path)
    resolved_root = Path(root)
    rel = resolved_path.resolve().relative_to(resolved_root.resolve()).as_posix()
    digest_hex, size_bytes = _hash_and_size(resolved_path)
    return {
        "id": evidence_id,
        "path": rel,
        "sha256": digest_hex,
        "size_bytes": size_bytes,
    }


def copy_snapshot(
    source: Path, dest: Path, *, chunk_size: int = 1024 * 1024
) -> dict[str, Any]:
    """Stream-copy a file to ``dest`` in one pass and return its SHA-256 snapshot metadata."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be a positive integer.")
    src_path = Path(source)
    dst_path = Path(dest)
    hasher = hashlib.sha256()
    total_size = 0
    tmp_path: Path | None = None
    try:
        with src_path.open("rb") as src_handle:
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=dst_path.parent,
                prefix=f".{dst_path.name}.",
                suffix=".tmp",
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(fd, "wb") as dst_handle:
                while chunk := src_handle.read(chunk_size):
                    hasher.update(chunk)
                    dst_handle.write(chunk)
                    total_size += len(chunk)
        os.replace(tmp_path, dst_path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
    return {
        "source": str(src_path),
        "dest": dst_path.as_posix(),
        "sha256": hasher.hexdigest(),
        "size": total_size,
    }
