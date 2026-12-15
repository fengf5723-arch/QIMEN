"""Read-only readiness doctor wrapper for source checkouts and portable bundles."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


def _has_bundle_markers(candidate: Path) -> bool:
    return (candidate / "AGENTS.md").is_file() and (
        (candidate / "src" / "cumcm_lab" / "__init__.py").is_file() or (candidate / "pyproject.toml").is_file()
    )


def _resolve_bundle_root(argv: list[str]) -> Path:
    for idx, tok in enumerate(argv):
        raw = argv[idx + 1] if (tok == "--bundle-root" and idx + 1 < len(argv)) else (
            tok.split("=", 1)[1] if tok.startswith("--bundle-root=") else ""
        )
        if raw:
            cand = Path(raw).expanduser().resolve()
            if _has_bundle_markers(cand):
                return cand
    here = Path(__file__).resolve()
    for parent in (here.parent.parent, *here.parents):
        if _has_bundle_markers(parent):
            return parent
    return here.parent.parent


BUNDLE_ROOT = _resolve_bundle_root(sys.argv[1:] if __name__ == "__main__" else [])
if (BUNDLE_ROOT / "src" / "cumcm_lab" / "__init__.py").is_file():
    src_str = str((BUNDLE_ROOT / "src").resolve())
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    os.environ.setdefault("QIMEN_BUNDLE_ROOT", str(BUNDLE_ROOT))

from cumcm_lab.qimen_doctor import (  # noqa: E402
    CORE_SKILLS,
    FORBIDDEN_PATHS,
    RUNTIME_SCRIPTS,
    _format_json_output,
    _probe_default_python_shadow,
    _probe_import,
    _probe_tool,
    _safe_print,
    main as _pkg_main,
    run_doctor as _pkg_run_doctor,
)
from cumcm_lab.runtime.resources import locate_bundle_root  # noqa: E402


def run_doctor(root: Path | None = None) -> dict[str, Any]:
    return _pkg_run_doctor(locate_bundle_root(root or BUNDLE_ROOT))


def main(argv: list[str] | None = None) -> int:
    effective = list(sys.argv[1:] if argv is None else argv)
    if "--bundle-root" not in effective and not any(tok.startswith("--bundle-root=") for tok in effective):
        effective = ["--bundle-root", str(BUNDLE_ROOT), *effective]
    return _pkg_main(effective, runner=run_doctor)


__all__ = [
    "BUNDLE_ROOT", "CORE_SKILLS", "FORBIDDEN_PATHS", "RUNTIME_SCRIPTS",
    "_format_json_output", "_probe_default_python_shadow", "_probe_import",
    "_probe_tool", "_safe_print", "main", "run_doctor",
]

if __name__ == "__main__":
    raise SystemExit(main())
