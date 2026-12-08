"""Small deterministic helpers for paper-run artefacts (re-exported from core.io)."""

from __future__ import annotations

from typing import Any

from ..core.io import (
    copy_snapshot,
    evidence_ref,
    read_json,
    sha256_bytes,
    sha256_file,
    utc_now,
    write_json,
    write_text,
)


def _n(value: Any, digits: int = 3) -> str:
    if value is None:
        return "（缺认证数字，未写入）"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


__all__ = [
    "_n",
    "copy_snapshot",
    "evidence_ref",
    "read_json",
    "sha256_bytes",
    "sha256_file",
    "utc_now",
    "write_json",
    "write_text",
]


