"""Expose the central revision audit without duplicating logic."""

from __future__ import annotations

from cumcm_lab.paper_strategy.revision_audit import audit_revision

__all__ = ["audit_revision"]
