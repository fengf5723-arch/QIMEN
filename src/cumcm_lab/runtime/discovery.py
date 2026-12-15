"""Portable discovery for the project modeling runtime and installed fonts."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

PRIVATE_RUNTIME_MARKERS = ("/.cache/codex-runtimes/", "\\.cache\\codex-runtimes\\")
PERL_CANDIDATES = (
    Path(r"C:\Program Files\Git\usr\bin\perl.exe"), Path(r"C:\Program Files\Git\bin\perl.exe"),
    Path(r"C:\msys64\usr\bin\perl.exe"), Path(r"C:\Strawberry\perl\bin\perl.exe"),
)
CHINESE_FONT_CANDIDATES = (
    "Microsoft YaHei", "SimHei", "SimSun", "KaiTi", "DengXian", "PingFang SC", "Songti SC",
    "Hiragino Sans GB", "STHeiti", "Heiti SC", "Noto Sans CJK SC", "Noto Serif CJK SC",
    "Noto Sans CJK JP", "Noto Serif CJK JP", "Source Han Sans SC", "WenQuanYi Zen Hei",
    "WenQuanYi Micro Hei", "Droid Sans Fallback",
)


@dataclass(frozen=True, slots=True)
class RuntimeResolution:
    executable: Path | None
    source: str
    blocker: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeReadiness:
    modeling_runtime_ready: bool
    figure_runtime_ready: bool
    document_runtime_ready: bool
    report_path: Path | None
    blocker: str | None = None


def _is_private_runtime(path: Path) -> bool:
    norm = str(path).replace("/", os.sep).lower()
    return any(m.replace("/", os.sep).lower() in norm for m in PRIVATE_RUNTIME_MARKERS)


def _configured_python(project_root: Path) -> Path | None:
    cfg = project_root / "config" / "modeling-runtime.json"
    if not cfg.is_file():
        return None
    payload = json.loads(cfg.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported modeling runtime config schema_version")
    value = payload.get("python_command")
    if not value:
        return None
    cand = Path(str(value))
    if cand.is_absolute():
        return cand.resolve()
    proj_cand = (project_root / cand).resolve()
    if proj_cand.is_file():
        return proj_cand
    located = shutil.which(str(value))
    return Path(located).resolve() if located else None


def locate_perl() -> RuntimeResolution:
    if (which := shutil.which("perl")) and Path(which).is_file():
        return RuntimeResolution(Path(which).resolve(), "path")
    for cand in PERL_CANDIDATES:
        if cand.is_file():
            return RuntimeResolution(cand.resolve(), "known_location")
    return RuntimeResolution(None, "not_found", "perl was not found on PATH or in known Git/MSYS2 locations")


def ensure_perl_on_process_path() -> RuntimeResolution:
    located = locate_perl()
    if located.executable is not None:
        bindir = str(located.executable.parent)
        current = os.environ.get("PATH", "")
        if bindir not in [item for item in current.split(os.pathsep) if item]:
            os.environ["PATH"] = bindir + os.pathsep + current
    return located


def resolve_modeling_python(project_root: Path) -> RuntimeResolution:
    root = project_root.resolve()
    for rel in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        if (root / rel).is_file():
            return RuntimeResolution((root / rel).resolve(), "project_venv")
    if (configured := _configured_python(root)) is not None:
        if not configured.is_file():
            return RuntimeResolution(None, "project_config", "configured Python does not exist")
        if _is_private_runtime(configured):
            return RuntimeResolution(None, "project_config", "Codex private runtime is not allowed")
        return RuntimeResolution(configured, "project_config")
    cand = Path(shutil.which("python") or sys.executable).resolve()
    if _is_private_runtime(cand):
        return RuntimeResolution(None, "fallback", "only a Codex private runtime was found")
    return RuntimeResolution(cand, "system_fallback")


def discover_fonts() -> dict[str, Any]:
    from matplotlib import font_manager
    lookup = {name.casefold(): name for name in sorted({item.name for item in font_manager.fontManager.ttflist})}
    chinese = [lookup[n.casefold()] for n in CHINESE_FONT_CANDIDATES if n.casefold() in lookup]
    times = lookup.get("times new roman")
    return {"chinese_font_available": bool(chinese), "chinese_font_candidates": chinese, "times_new_roman_available": times is not None, "times_new_roman_name": times}


def load_runtime_readiness(project_root: Path) -> RuntimeReadiness:
    path = project_root.resolve() / ".runtime" / "modeling-runtime-status.json"
    if not path.is_file():
        return RuntimeReadiness(False, False, False, None, "runtime doctor has not been run")
    try:
        payload: Mapping[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return RuntimeReadiness(False, False, False, path, f"invalid runtime status: {exc}")
    return RuntimeReadiness(bool(payload.get("MODELING_RUNTIME_READY")), bool(payload.get("FIGURE_RUNTIME_READY")), bool(payload.get("DOCUMENT_RUNTIME_READY")), path, None)
