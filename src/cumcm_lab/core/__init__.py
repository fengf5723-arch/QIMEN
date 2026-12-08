"""Zero-dependency foundation utilities shared across all QIMEN layers.

This package sits at the bottom of the dependency hierarchy and must never
import from higher-level ``cumcm_lab`` subpackages.
"""

from __future__ import annotations

from .io import (
    atomic_write_json,
    copy_snapshot,
    digest,
    encoded,
    evidence_ref,
    file_hash,
    read_json,
    sha256_bytes,
    sha256_file,
    utc_now,
    write_json,
    write_text,
)

__all__ = [
    "atomic_write_json",
    "copy_snapshot",
    "digest",
    "encoded",
    "evidence_ref",
    "file_hash",
    "read_json",
    "sha256_bytes",
    "sha256_file",
    "utc_now",
    "write_json",
    "write_text",
]
