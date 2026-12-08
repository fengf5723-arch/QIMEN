"""Read-only readiness doctor wrapper for source checkouts and portable bundles.

Core implementation resides in ``cumcm_lab.qimen_doctor`` so standalone wheel
installs and script invocations share one deterministic engine.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any

try:
    from _bootstrap import _has_bundle_markers, bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.doctor
    from scripts._bootstrap import _has_bundle_markers, bootstrap_bundle


def _cli_bundle_root_hint(argv: list[str]) -> Path | None:
    """Extract --bundle-root before bootstrapping when invoked as a script."""
    for index, token in enumerate(argv):
        if token == "--bundle-root" and index + 1 < len(argv):
            candidate = Path(argv[index + 1]).expanduser().resolve()
            if _has_bundle_markers(candidate):
                return candidate
        elif token.startswith("--bundle-root="):
            raw = token.split("=", 1)[1]
            if raw:
                candidate = Path(raw).expanduser().resolve()
                if _has_bundle_markers(candidate):
                    return candidate
    return None


_CLI_HINT = _cli_bundle_root_hint(sys.argv[1:]) if __name__ == "__main__" else None
if _CLI_HINT is not None and (_CLI_HINT / "src" / "cumcm_lab" / "__init__.py").is_file():
    os.environ["QIMEN_BUNDLE_ROOT"] = str(_CLI_HINT)
    os.environ["CUMCM_BUNDLE_ROOT"] = str(_CLI_HINT)
BUNDLE_ROOT = bootstrap_bundle(_CLI_HINT or __file__)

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


def _rebind_if_bootstrap_injected(bundle: Path) -> None:
    """Avoid false contamination when doctor.py's own bootstrap imported BUNDLE_ROOT."""
    if bundle.resolve() == BUNDLE_ROOT.resolve():
        return
    if not (bundle / "src" / "cumcm_lab" / "__init__.py").is_file():
        return
    loaded = sys.modules.get("cumcm_lab")
    loaded_file = Path(loaded.__file__).resolve() if loaded and getattr(loaded, "__file__", None) else None
    if loaded_file is None or not loaded_file.is_relative_to(BUNDLE_ROOT.resolve()):
        return
    pythonpath_entries = [
        Path(entry).expanduser().resolve()
        for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep)
        if entry.strip()
    ]
    if any(
        entry != (BUNDLE_ROOT / "src").resolve()
        and entry != BUNDLE_ROOT.resolve()
        and entry != (bundle / "src").resolve()
        and entry != bundle.resolve()
        and (entry / "cumcm_lab").exists()
        for entry in pythonpath_entries
    ):
        return
    own_src = str((BUNDLE_ROOT / "src").resolve())
    target_src = str((bundle / "src").resolve())
    while own_src in sys.path:
        sys.path.remove(own_src)
    if target_src in sys.path:
        sys.path.remove(target_src)
    sys.path.insert(0, target_src)
    for mod_name in [
        key for key in list(sys.modules) if key == "cumcm_lab" or key.startswith("cumcm_lab.")
    ]:
        sys.modules.pop(mod_name, None)
    importlib.import_module("cumcm_lab")


def run_doctor(root: Path | None = None) -> dict[str, Any]:
    bundle = locate_bundle_root(root or BUNDLE_ROOT)
    if root is not None:
        _rebind_if_bootstrap_injected(bundle)
        from cumcm_lab.qimen_doctor import run_doctor as rebound_run_doctor

        return rebound_run_doctor(bundle)
    return _pkg_run_doctor(bundle)


def main(argv: list[str] | None = None) -> int:
    effective = list(sys.argv[1:] if argv is None else argv)
    if "--bundle-root" not in effective and not any(tok.startswith("--bundle-root=") for tok in effective):
        effective = ["--bundle-root", str(BUNDLE_ROOT), *effective]
    return _pkg_main(effective, runner=run_doctor)


__all__ = [
    "BUNDLE_ROOT",
    "CORE_SKILLS",
    "FORBIDDEN_PATHS",
    "RUNTIME_SCRIPTS",
    "_format_json_output",
    "_probe_default_python_shadow",
    "_probe_import",
    "_probe_tool",
    "_safe_print",
    "main",
    "run_doctor",
]


if __name__ == "__main__":
    raise SystemExit(main())
