"""QIMEN One-Click Paper Agent (Phase 5).

Orchestrates existing Skills, Fast Draft, Nature provider, Agent Runtime,
Claim Ledger, Review, Typesetter and Delivery.  It does not invent the user's
core modelling idea and does not own Trust or Delivery authority.
"""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "INSIGHT_IMMUTABLE": ("insight", "INSIGHT_IMMUTABLE"),
    "RAW_USER_INSIGHT_FILENAME": ("insight", "RAW_USER_INSIGHT_FILENAME"),
    "TEMPLATE_NAME": ("pipeline", "TEMPLATE_NAME"),
    "build_paper": ("pipeline", "build_paper"),
    "freeze_raw_user_insight": ("insight", "freeze_raw_user_insight"),
    "load_frozen_insight": ("insight", "load_frozen_insight"),
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
