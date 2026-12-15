"""Sidecar result-manifest collection and SHA-256 anti-drift verification."""

from __future__ import annotations

from .sidecar_manifest import collect_sidecar_manifest, is_default_sidecar_entry, main

__all__ = ["collect_sidecar_manifest", "is_default_sidecar_entry", "main"]
