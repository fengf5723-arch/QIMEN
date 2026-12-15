"""Explicit, bounded resource discovery for source and portable bundles."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

BUNDLE_ROOT_ENV = "CUMCM_BUNDLE_ROOT"
BUNDLE_MARKERS = ("pyproject.toml", ".agents/skills/qimen-router/SKILL.md")
REPO_MARKER = ".git"


class ResourceLocationError(RuntimeError):
    """Raised when a required runtime root or resource cannot be resolved."""


def package_root() -> Path:
    return Path(__file__).resolve().parent.parent


def packaged_data_root() -> Path:
    return package_root() / "_bundled_data"


def _is_bundle_root(candidate: Path) -> bool:
    return all((candidate / marker).is_file() for marker in BUNDLE_MARKERS)


def _candidate_ancestors(start: Path) -> Iterable[Path]:
    cand = start.resolve()
    cand = cand.parent if cand.is_file() else cand
    yield cand
    yield from cand.parents


def locate_bundle_root(explicit: Path | str | None = None, *, start: Path | str | None = None) -> Path:
    if explicit is not None:
        cand = Path(explicit).expanduser().resolve()
        if not _is_bundle_root(cand):
            raise ResourceLocationError(f"INVALID_BUNDLE_ROOT: {cand} lacks required bundle markers")
        return cand
    seen: set[Path] = set()
    for origin in [package_root(), *([Path(start)] if start is not None else [])]:
        for cand in _candidate_ancestors(origin):
            if cand not in seen:
                seen.add(cand)
                if _is_bundle_root(cand):
                    return cand
    if configured := (os.environ.get("QIMEN_BUNDLE_ROOT") or os.environ.get(BUNDLE_ROOT_ENV)):
        cand = Path(configured).expanduser().resolve()
        if not _is_bundle_root(cand):
            raise ResourceLocationError(f"INVALID_BUNDLE_ROOT: {cand} lacks required bundle markers")
        return cand
    raise ResourceLocationError("BUNDLE_ROOT_NOT_FOUND: pass an explicit root or set CUMCM_BUNDLE_ROOT")


def bundle_resource(*parts: str, bundle_root: Path | str | None = None, must_exist: bool = True) -> Path:
    try:
        root = locate_bundle_root(bundle_root)
    except ResourceLocationError:
        if bundle_root is not None or not (fallback := packaged_data_root()).is_dir():
            raise
        root = fallback.resolve()
    cand = root.joinpath(*parts).resolve()
    try:
        cand.relative_to(root)
    except ValueError as exc:
        raise ResourceLocationError(f"RESOURCE_OUTSIDE_BUNDLE: {cand}") from exc
    if must_exist and not cand.exists():
        raise ResourceLocationError(f"BUNDLE_RESOURCE_MISSING: {cand.relative_to(root)}")
    return cand


def locate_repo_root(explicit: Path | str | None = None, *, start: Path | str | None = None, bundle_root: Path | str | None = None) -> Path | None:
    if explicit is not None:
        cand = Path(explicit).expanduser().resolve()
        if not (cand / REPO_MARKER).exists():
            raise ResourceLocationError(f"INVALID_REPO_ROOT: {cand} lacks {REPO_MARKER}")
        return cand
    origins = [*([Path(start)] if start is not None else []), Path(bundle_root) if bundle_root is not None else locate_bundle_root(start=start)]
    for origin in origins:
        for cand in _candidate_ancestors(origin):
            if (cand / REPO_MARKER).exists():
                return cand
    return None


@dataclass(frozen=True, slots=True)
class RuntimeRoots:
    skill_root: Path | None
    bundle_root: Path
    package_root: Path
    project_root: Path | None
    workspace_root: Path | None
    repo_root: Path | None = None
    output_root: Path | None = None

    @classmethod
    def resolve(
        cls, *, skill_root: Path | str | None = None, bundle_root: Path | str | None = None,
        project_root: Path | str | None = None, workspace_root: Path | str | None = None,
        repo_root: Path | str | None = None, output_root: Path | str | None = None,
    ) -> "RuntimeRoots":
        b_root = locate_bundle_root(bundle_root, start=skill_root)
        s_root = Path(skill_root).resolve() if skill_root is not None else None
        if s_root is not None:
            try:
                s_root.relative_to(b_root / ".agents" / "skills")
            except ValueError as exc:
                raise ResourceLocationError("SKILL_ROOT_OUTSIDE_BUNDLE") from exc
        p_root = Path(project_root).resolve() if project_root is not None else None
        w_root = Path(workspace_root).resolve() if workspace_root is not None else None
        o_root = Path(output_root).resolve() if output_root is not None else (p_root or w_root)
        if o_root is not None and o_root in {b_root, *b_root.parents}:
            raise ResourceLocationError("INVALID_OUTPUT_ROOT: OUTPUT_ROOT must not own resources")
        return cls(s_root, b_root, package_root(), p_root, w_root, locate_repo_root(repo_root, start=skill_root, bundle_root=b_root), o_root)
