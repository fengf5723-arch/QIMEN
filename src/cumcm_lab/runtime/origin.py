"""Detect whether this process loaded QIMEN from the current bundle."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

CONTAMINATION_MARKERS = ("CUMCM-Modeling-Lab", "cumcm_modeling_lab")


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _is_standalone_env_install(module_path: Path, bundle: Path) -> bool:
    if (bundle / ".venv").is_dir():
        return False
    if not ({p.lower() for p in module_path.parts} & {"site-packages", "dist-packages"}):
        return False
    prefixes = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
    if not any(_is_relative_to(module_path, p) for p in prefixes):
        return False
    from .resources import _is_bundle_root
    for ancestor in module_path.parents:
        if ancestor == bundle:
            break
        if _is_bundle_root(ancestor):
            return False
    return True


def _platform_remediation_hint() -> str:
    if os.name == "nt":
        return "Run `.\\install.ps1` in this QIMEN directory and launch via `.\\qimen-local.cmd`."
    return "Create a clean `.venv` inside this QIMEN directory and `pip install -e '.[modeling]'`."


def inspect_runtime_origin(bundle_root: Path | str | None = None) -> dict[str, Any]:
    from .resources import ResourceLocationError, locate_bundle_root
    if bundle_root is not None:
        configured = bundle_root
    else:
        try:
            configured = locate_bundle_root()
        except ResourceLocationError:
            configured = os.environ.get("QIMEN_BUNDLE_ROOT") or os.environ.get("CUMCM_BUNDLE_ROOT")
    bundle = Path(configured).expanduser().resolve() if configured else None
    try:
        import cumcm_lab
    except Exception as exc:  # pragma: no cover
        return {
            "ok": False, "status": "EXECUTION_FAILED", "contaminated": False, "detail": str(exc),
            "executable": sys.executable, "prefix": sys.prefix, "module": None,
            "bundle_root": str(bundle) if bundle else None,
        }
    module_path = Path(cumcm_lab.__file__).resolve()
    allowed = [bundle, bundle / "src", bundle / ".venv"] if bundle is not None else []
    contaminated = any(m.lower() in str(module_path).lower() for m in CONTAMINATION_MARKERS)
    if bundle is not None and not contaminated:
        in_bundle = any(_is_relative_to(module_path, r) for r in allowed if r.exists() or r == bundle)
        if not in_bundle and not _is_standalone_env_install(module_path, bundle):
            contaminated = True
    ok = not contaminated
    detail = (
        "QIMEN loaded from the current bundle" if (ok and bundle is not None)
        else ("QIMEN loaded from active Python environment" if ok
              else f"ENVIRONMENT_CONTAMINATION_DETECTED: cumcm_lab was loaded from {module_path}. {_platform_remediation_hint()}")
    )
    return {
        "ok": ok, "status": "PASS" if ok else "ENVIRONMENT_CONTAMINATION", "contaminated": contaminated,
        "detail": detail, "executable": sys.executable, "prefix": sys.prefix,
        "module": str(module_path), "bundle_root": str(bundle) if bundle else None,
    }
