"""Explicit, bounded resource discovery for source and portable bundles.

The bundle root is not the Python package root and is never inferred from the
process working directory alone.  Callers may supply it explicitly, configure
``CUMCM_BUNDLE_ROOT``, or rely on a bounded ancestor walk for a bundle marker.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


BUNDLE_ROOT_ENV = "CUMCM_BUNDLE_ROOT"
BUNDLE_MARKERS = ("pyproject.toml", ".agents/skills/qimen-router/SKILL.md")


class ResourceLocationError(RuntimeError):
    """Raised when a required runtime root or resource cannot be resolved."""


def package_root() -> Path:
    """Return the installed ``cumcm_lab`` package directory."""

    return Path(__file__).resolve().parent.parent


def packaged_data_root() -> Path:
    """Return the wheel-embedded runtime resource root, if packaged."""

    return package_root() / "_bundled_data"


def _is_bundle_root(candidate: Path) -> bool:
    return all((candidate / marker).is_file() for marker in BUNDLE_MARKERS)


def _candidate_ancestors(start: Path) -> Iterable[Path]:
    candidate = start.resolve()
    if candidate.is_file():
        candidate = candidate.parent
    yield candidate
    yield from candidate.parents


def locate_bundle_root(
    explicit: Path | str | None = None,
    *,
    start: Path | str | None = None,
) -> Path:
    """Resolve BUNDLE_ROOT without a fixed parent count or disk-wide search."""

    if explicit is not None:
        candidate = Path(explicit).expanduser().resolve()
        if not _is_bundle_root(candidate):
            raise ResourceLocationError(
                f"INVALID_BUNDLE_ROOT: {candidate} lacks required bundle markers"
            )
        return candidate

    origins = [package_root()]
    if start is not None:
        origins.append(Path(start))
    seen: set[Path] = set()
    for origin in origins:
        for candidate in _candidate_ancestors(origin):
            if candidate in seen:
                continue
            seen.add(candidate)
            if _is_bundle_root(candidate):
                return candidate
    configured = os.environ.get("QIMEN_BUNDLE_ROOT") or os.environ.get(BUNDLE_ROOT_ENV)
    if configured:
        candidate = Path(configured).expanduser().resolve()
        if not _is_bundle_root(candidate):
            raise ResourceLocationError(f"INVALID_BUNDLE_ROOT: {candidate} lacks required bundle markers")
        return candidate
    raise ResourceLocationError(
        "BUNDLE_ROOT_NOT_FOUND: pass an explicit root or set CUMCM_BUNDLE_ROOT"
    )


def bundle_resource(
    *parts: str,
    bundle_root: Path | str | None = None,
    must_exist: bool = True,
) -> Path:
    """Resolve a path inside BUNDLE_ROOT (or packaged wheel data) and reject traversal."""

    try:
        root = locate_bundle_root(bundle_root)
    except ResourceLocationError:
        if bundle_root is not None:
            raise
        fallback = packaged_data_root()
        if not fallback.is_dir():
            raise
        root = fallback.resolve()
    candidate = root.joinpath(*parts).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ResourceLocationError(f"RESOURCE_OUTSIDE_BUNDLE: {candidate}") from exc
    if must_exist and not candidate.exists():
        raise ResourceLocationError(f"BUNDLE_RESOURCE_MISSING: {candidate.relative_to(root)}")
    return candidate


REPO_MARKER = ".git"


def locate_repo_root(
    explicit: Path | str | None = None,
    *,
    start: Path | str | None = None,
    bundle_root: Path | str | None = None,
) -> Path | None:
    """Return the enclosing development repository root, or ``None``.

    A portable install has no repository, so this root is optional by design:
    nothing may require REPO_ROOT to run QIMEN.  Resolution uses an explicit
    path or a bounded ancestor walk for the repository marker; it never counts
    parent directories.
    """

    if explicit is not None:
        candidate = Path(explicit).expanduser().resolve()
        if not (candidate / REPO_MARKER).exists():
            raise ResourceLocationError(f"INVALID_REPO_ROOT: {candidate} lacks {REPO_MARKER}")
        return candidate
    origins = [Path(start)] if start is not None else []
    origins.append(Path(bundle_root) if bundle_root is not None else locate_bundle_root(start=start))
    for origin in origins:
        for candidate in _candidate_ancestors(origin):
            if (candidate / REPO_MARKER).exists():
                return candidate
    return None


@dataclass(frozen=True, slots=True)
class RuntimeRoots:
    """Runtime roots with deliberately separate ownership semantics.

    ``REPO_ROOT`` and ``SKILL_ROOT`` are optional because a portable install
    and a publication target respectively may not exist.  ``OUTPUT_ROOT`` is a
    write target and is never used to locate resources.
    """

    skill_root: Path | None
    bundle_root: Path
    package_root: Path
    project_root: Path | None
    workspace_root: Path | None
    repo_root: Path | None = None
    output_root: Path | None = None

    @classmethod
    def resolve(
        cls,
        *,
        skill_root: Path | str | None = None,
        bundle_root: Path | str | None = None,
        project_root: Path | str | None = None,
        workspace_root: Path | str | None = None,
        repo_root: Path | str | None = None,
        output_root: Path | str | None = None,
    ) -> "RuntimeRoots":
        resolved_bundle = locate_bundle_root(bundle_root, start=skill_root)
        resolved_skill = Path(skill_root).resolve() if skill_root is not None else None
        if resolved_skill is not None:
            try:
                resolved_skill.relative_to(resolved_bundle / ".agents" / "skills")
            except ValueError as exc:
                raise ResourceLocationError("SKILL_ROOT_OUTSIDE_BUNDLE") from exc
        resolved_project = Path(project_root).resolve() if project_root is not None else None
        resolved_workspace = (
            Path(workspace_root).resolve() if workspace_root is not None else None
        )
        if output_root is not None:
            resolved_output = Path(output_root).resolve()
        else:
            resolved_output = resolved_project or resolved_workspace
        if resolved_output is not None:
            if resolved_output in {resolved_bundle, *resolved_bundle.parents}:
                raise ResourceLocationError("INVALID_OUTPUT_ROOT: OUTPUT_ROOT must not own resources")
        return cls(
            skill_root=resolved_skill,
            bundle_root=resolved_bundle,
            package_root=package_root(),
            project_root=resolved_project,
            workspace_root=resolved_workspace,
            repo_root=locate_repo_root(repo_root, start=skill_root, bundle_root=resolved_bundle),
            output_root=resolved_output,
        )
