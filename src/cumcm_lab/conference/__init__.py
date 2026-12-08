"""Parallel competition-to-IEEE-conference conversion subpackage."""

from __future__ import annotations

from ..core.lazy import make_lazy_getattr

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "audit_conference_dir": ("converter", "audit_conference_dir"),
    "audit_tex_language": ("converter", "audit_tex_language"),
    "convert_to_ieee_conference": ("converter", "convert_to_ieee_conference"),
}

__all__ = [
    "audit_conference_dir",
    "audit_tex_language",
    "convert_to_ieee_conference",
]

__getattr__ = make_lazy_getattr(__name__, _LAZY_EXPORTS, globals())


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
