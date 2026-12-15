"""Style injection boundary for technical runtime smoke tests."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Mapping

BASE_STYLE_PROFILE = "BASE_RUNTIME_ONLY"


@contextmanager
def style_profile(profile: str = BASE_STYLE_PROFILE, *, overrides: Mapping[str, Any] | None = None) -> Iterator[str]:
    if profile != BASE_STYLE_PROFILE:
        raise ValueError(f"Unknown base runtime style profile: {profile}")
    import matplotlib as mpl
    with mpl.rc_context(rc=dict(overrides or {})):
        yield profile
