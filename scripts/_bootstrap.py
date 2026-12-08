"""Bootstrap direct bundle scripts without depending on process CWD."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _has_bundle_markers(candidate: Path) -> bool:
    return (
        (candidate / "pyproject.toml").is_file()
        and (candidate / ".agents" / "skills" / "qimen-router" / "SKILL.md").is_file()
    )


def _is_importable_bundle(candidate: Path) -> bool:
    return _has_bundle_markers(candidate) and (
        candidate / "src" / "cumcm_lab" / "__init__.py"
    ).is_file()


def bootstrap_bundle(start: Path | str) -> Path:
    """Find the nearest marked bundle, add its src directory, and return it."""

    configured = os.environ.get("QIMEN_BUNDLE_ROOT") or os.environ.get("CUMCM_BUNDLE_ROOT")
    origin = Path(start).resolve()
    if origin.is_file():
        origin = origin.parent
    candidates: list[Path] = []
    for item in (origin, *origin.parents):
        if item not in candidates:
            candidates.append(item)
    configured_path = Path(configured).expanduser().resolve() if configured else None
    if configured_path is not None and configured_path not in candidates:
        candidates.append(configured_path)
    for candidate in candidates:
        if not _has_bundle_markers(candidate):
            continue
        source_root = candidate / "src"
        if str(source_root) in sys.path:
            sys.path.remove(str(source_root))
        sys.path.insert(0, str(source_root))
        os.environ["QIMEN_BUNDLE_ROOT"] = str(candidate)
        os.environ["CUMCM_BUNDLE_ROOT"] = str(candidate)
        return candidate
    raise RuntimeError(
        "BUNDLE_ROOT_NOT_FOUND: set CUMCM_BUNDLE_ROOT or run a script inside a portable bundle"
    )
