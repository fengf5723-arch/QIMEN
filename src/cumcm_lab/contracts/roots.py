"""The single source of truth for QIMEN runtime-path vocabulary.

Every QIMEN document, script and Skill refers to locations through these
placeholders.  Nothing may resolve a root by counting parent directories, and
nothing may embed a machine-specific absolute path.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..runtime.resources import ResourceLocationError, RuntimeRoots

#: Placeholders that may appear in Skill text and documentation.  Each one has
#: exactly one owning root in :class:`~cumcm_lab.runtime.resources.RuntimeRoots`.
ROOT_SEMANTICS: dict[str, str] = {
    "REPO_ROOT": "development repository root; optional, absent in a portable install",
    "BUNDLE_ROOT": "resolved resource root holding scripts/schemas/references/templates",
    "SKILL_ROOT": "directory of the Skill currently executing",
    "PACKAGE_ROOT": "installed cumcm_lab package directory",
    "PROJECT_ROOT": "the user's task project; owns scientific inputs and evidence",
    "WORKSPACE_ROOT": "scratch and diagnostic space; never a source of truth",
    "OUTPUT_ROOT": "write target for task products; never owns resources",
}

ROOT_PLACEHOLDERS: tuple[str, ...] = tuple(ROOT_SEMANTICS)

#: Roots that a Skill may use to *read* shared resources.
RESOURCE_ROOTS: tuple[str, ...] = ("BUNDLE_ROOT", "SKILL_ROOT", "REPO_ROOT")

#: Roots that own mutable products.
PRODUCT_ROOTS: tuple[str, ...] = ("PROJECT_ROOT", "OUTPUT_ROOT", "WORKSPACE_ROOT")

#: Directory names that are meaningless without an explicit root.  A bare
#: reference such as ``scripts/plan_figures.py`` is ambiguous because it could
#: mean SKILL_ROOT, BUNDLE_ROOT or the process working directory.
AMBIGUOUS_BARE_DIRS: tuple[str, ...] = (
    "scripts",
    "templates",
    "references",
    "schemas",
    "assets",
    "config",
    "docs",
    "src",
    "tests",
)

#: Parent-directory guessing, e.g. ``../../bundle``.  The lookbehind keeps
#: ordinary prose ellipsis such as ``问题一/二/.../X`` from being mistaken for
#: a traversal reference.
PARENT_GUESS = re.compile(r"(?<![\w.\-/\\])(?:\.\./)+[A-Za-z0-9_.-]+")

REFERENCE = re.compile(r"<([A-Z][A-Z0-9_]*)>/([A-Za-z0-9_./-]+)")
BARE_PATH = re.compile(
    r"(?<![<\w/.])(?:" + "|".join(AMBIGUOUS_BARE_DIRS) + r")/[A-Za-z0-9_./-]+"
)
MACHINE_ABSOLUTE = re.compile(r"(?:[A-Za-z]:[\\/]|/(?:home|Users|mnt|Volumes)/)")


@dataclass(frozen=True, slots=True)
class RootReference:
    """A parsed ``<ROOT>/relative/path`` reference."""

    root: str
    relative: str
    raw: str


def parse_root_references(text: str) -> tuple[RootReference, ...]:
    """Return every ``<ROOT>/...`` reference in ``text`` in document order."""

    found: list[RootReference] = []
    for match in REFERENCE.finditer(text):
        root, relative = match.group(1), match.group(2)
        if root not in ROOT_SEMANTICS:
            continue
        found.append(RootReference(root=root, relative=relative.rstrip(".,;:"), raw=match.group(0)))
    return tuple(found)


def root_path(roots: RuntimeRoots, name: str) -> Path | None:
    """Return the path a placeholder refers to, or ``None`` when not applicable."""

    table = {
        "REPO_ROOT": roots.repo_root,
        "BUNDLE_ROOT": roots.bundle_root,
        "SKILL_ROOT": roots.skill_root,
        "PACKAGE_ROOT": roots.package_root,
        "PROJECT_ROOT": roots.project_root,
        "WORKSPACE_ROOT": roots.workspace_root,
        "OUTPUT_ROOT": roots.output_root,
    }
    if name not in table:
        raise ResourceLocationError("UNKNOWN_ROOT_PLACEHOLDER: " + name)
    return table[name]


def resolve_root_reference(roots: RuntimeRoots, reference: RootReference) -> Path:
    """Resolve ``reference`` against ``roots`` and reject traversal escapes."""

    base = root_path(roots, reference.root)
    if base is None:
        raise ResourceLocationError(
            f"ROOT_NOT_AVAILABLE: <{reference.root}> is not defined in this installation"
        )
    candidate = (base / reference.relative).resolve()
    try:
        candidate.relative_to(Path(base).resolve())
    except ValueError as exc:
        raise ResourceLocationError(
            f"REFERENCE_ESCAPES_ROOT: <{reference.root}>/{reference.relative}"
        ) from exc
    return candidate
