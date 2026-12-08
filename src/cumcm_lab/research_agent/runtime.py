"""Read-only Research Agent adapter for project runtime readiness."""

from __future__ import annotations

from pathlib import Path

from cumcm_lab.runtime import RuntimeReadiness, load_runtime_readiness


def runtime_capabilities(project: Path) -> RuntimeReadiness:
    return load_runtime_readiness(project)


def figure_runtime_blocker(project: Path) -> str | None:
    status = runtime_capabilities(project)
    if status.figure_runtime_ready:
        return None
    return "RUNTIME_BLOCKER: FIGURE_RUNTIME_READY = FALSE"
