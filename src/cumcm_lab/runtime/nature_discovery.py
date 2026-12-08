"""Read-only Nature discovery shared by both handoff directions."""
from __future__ import annotations
import os, re
from pathlib import Path
from typing import Any, Iterable
from ..core.io import utc_now

NATURE_SKILLS = (
    "nature-writing",
    "nature-polishing",
    "nature-figure",
    "nature-reviewer",
    "nature-reader",
    "nature-citation",
    "nature-shared",
)


def _candidate_skill_roots() -> list[Path]:
    roots: list[Path] = []
    configured = os.environ.get("CODEX_HOME")
    if configured:
        roots.append(Path(configured) / "skills")
    roots.append(Path.home() / ".codex" / "skills")
    cache = Path.home() / ".codex" / "plugins" / "cache"
    if cache.is_dir():
        roots.extend(path for path in cache.glob("*/*/skills") if path.is_dir())
        roots.extend(path for path in cache.glob("*/*/*/skills") if path.is_dir())
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root.resolve()) if root.exists() else str(root)
        if key not in seen:
            unique.append(root)
            seen.add(key)
    return unique


def _frontmatter_version(skill_dir: Path) -> str | None:
    manifest = skill_dir / "manifest.yaml"
    candidates = [manifest, skill_dir / "SKILL.md"]
    for path in candidates:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"(?m)^version:\s*[\"']?([^\s\"']+)", text)
        if match:
            return match.group(1)
    return None


def _find_skill(name: str, roots: Iterable[Path]) -> Path | None:
    for root in roots:
        direct = root / name
        if (direct / "SKILL.md").is_file():
            return direct.resolve()
    return None


def discover_nature_skills(
    roots: Iterable[Path] | None = None,
    names: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Discover requested Nature skills without fabricating availability.

    ``roots`` lets a caller (or a test) supply the search roots explicitly;
    ``names`` lets a caller ask for skills outside ``NATURE_SKILLS``.  Both
    default to the original behaviour.
    """

    search_roots = list(roots) if roots is not None else _candidate_skill_roots()
    requested = tuple(names) if names is not None else NATURE_SKILLS
    checked = utc_now()
    records = []
    for name in requested:
        location = _find_skill(name, search_roots)
        support = False
        version = None
        if location is not None:
            version = _frontmatter_version(location) or "unreported"
            support = any(
                (location / child).exists()
                for child in ("manifest.yaml", "static", "references", "scripts")
            )
        elif name == "nature-shared":
            support = any((root / "_shared").is_dir() for root in search_roots)
        available = location is not None
        if available:
            env_status = "installed"
        elif name == "nature-shared" and support:
            env_status = "environment-dependent"
        else:
            env_status = "absent"
        records.append(
            {
                "skill_name": name,
                "available": available,
                "location": str(location) if location is not None else None,
                "version_or_commit": version,
                "support_files_present": support,
                "environment_status": env_status,
                "last_checked": checked,
            }
        )
    return {
        "schema_version": 1,
        "last_checked": checked,
        "search_roots": [str(path) for path in search_roots],
        "skills": records,
    }


