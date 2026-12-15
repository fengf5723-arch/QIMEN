"""Zero-dependency foundation utilities shared across all QIMEN layers."""

from __future__ import annotations

from .io import (
    atomic_write_json, copy_snapshot, digest, encoded, evidence_ref, file_hash,
    read_json, sha256_bytes, sha256_file, utc_now, write_json, write_text,
)

__all__ = [
    "atomic_write_json", "copy_snapshot", "digest", "encoded", "evidence_ref", "file_hash",
    "read_json", "sha256_bytes", "sha256_file", "utc_now", "write_json", "write_text",
]
