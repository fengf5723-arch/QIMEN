"""Reproducible environment snapshots without importing optional domains."""

from __future__ import annotations

import importlib.metadata
import fnmatch
import hashlib
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

from .. import __version__


SNAPSHOT_DISTRIBUTIONS = (
    "numpy",
    "pandas",
    "matplotlib",
    "scikit-learn",
    "scipy",
    "statsmodels",
    "jsonschema",
    "pillow",
    "python-docx",
    "cycler",
    "fonttools",
)


def _find_git_repository(candidate: Path) -> Path | None:
    """Return the nearest ordinary .git directory for a candidate path."""
    for directory in (candidate, *candidate.parents):
        marker = directory / ".git"
        if marker.is_dir():
            return marker
    return None


def dependency_snapshot(
    distributions: Iterable[str] = SNAPSHOT_DISTRIBUTIONS,
) -> dict[str, str | None]:
    """Return installed versions without importing optional dependencies."""
    snapshot: dict[str, str | None] = {}
    for distribution in distributions:
        try:
            snapshot[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            snapshot[distribution] = None
    return snapshot


def read_git_head(candidate: Path) -> str | None:
    """Read an exact loose or packed local HEAD without spawning a process."""
    repository = _find_git_repository(candidate)
    if repository is None:
        return None
    try:
        head = (repository / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", head):
        return head.lower()
    if not head.startswith("ref: "):
        return None
    reference = head[5:].strip()
    if not reference or ".." in reference:
        return None
    try:
        value = (repository / Path(reference)).read_text(encoding="utf-8").strip()
    except OSError:
        value = ""
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", value):
        return value.lower()
    packed = repository / "packed-refs"
    if not packed.is_file():
        return None
    try:
        lines = packed.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith(("#", "^")):
            continue
        parts = line.split(" ", 1)
        if (
            len(parts) == 2
            and parts[1] == reference
            and re.fullmatch(r"[0-9a-fA-F]{40,64}", parts[0])
        ):
            return parts[0].lower()
    return None


def _read_ignore_patterns(repository: Path) -> list[str]:
    """Read repository-local ignore rules used by the subprocess-free fallback."""
    patterns: list[str] = []
    for path in (repository.parent / ".gitignore", repository / "info" / "exclude"):
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        patterns.extend(lines)
    return patterns


def _matches_ignore_rule(relative: str, pattern: str, *, is_dir: bool) -> bool:
    """Match the common repository-local .gitignore forms used by this project."""
    rule = pattern.strip()
    if not rule or rule.startswith("#"):
        return False
    if rule.startswith("\\#") or rule.startswith("\\!"):
        rule = rule[1:]
    if rule.startswith("!"):
        rule = rule[1:]
    anchored = rule.startswith("/")
    if anchored:
        rule = rule[1:]
    directory_only = rule.endswith("/")
    rule = rule.rstrip("/")
    if not rule:
        return False
    relative = relative.strip("/")
    components = relative.split("/") if relative else []
    if directory_only:
        if "/" in rule or anchored:
            return relative == rule or relative.startswith(f"{rule}/")
        return any(
            fnmatch.fnmatchcase(component, rule)
            for component in (components if is_dir else components[:-1])
        )
    if "/" in rule or anchored:
        return fnmatch.fnmatchcase(relative, rule)
    return any(fnmatch.fnmatchcase(component, rule) for component in components)


def _is_ignored(relative: str, patterns: Iterable[str], *, is_dir: bool) -> bool:
    """Apply ignore and negation rules in declaration order."""
    ignored = False
    for raw_pattern in patterns:
        stripped = raw_pattern.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _matches_ignore_rule(relative, stripped, is_dir=is_dir):
            ignored = not stripped.startswith("!")
    return ignored


def _read_index_entries(
    repository: Path,
) -> dict[str, tuple[int, int, int, bytes]] | None:
    """Parse a SHA-1 Git index v2/v3, returning tracked-path stat/hash records."""
    index_path = repository / "index"
    try:
        data = index_path.read_bytes()
    except OSError:
        return None
    if len(data) < 32 or data[:4] != b"DIRC":
        return None
    version, count = struct.unpack(">II", data[4:12])
    if version not in {2, 3}:
        return None
    if hashlib.sha1(data[:-20]).digest() != data[-20:]:
        return None
    offset = 12
    entries: dict[str, tuple[int, int, int, bytes]] = {}
    try:
        for _ in range(count):
            entry_start = offset
            fields = struct.unpack(">10I20sH", data[offset : offset + 62])
            mtime_seconds = fields[2]
            mode = fields[6]
            size_bytes = fields[9]
            object_hash = fields[10]
            flags = fields[11]
            offset += 62
            if flags & 0x4000:
                if version < 3 or offset + 2 > len(data) - 20:
                    return None
                extended_flags = struct.unpack(">H", data[offset : offset + 2])[0]
                offset += 2
                if extended_flags:
                    return None
            if (flags >> 12) & 0x3:
                return None
            path_end = data.index(b"\x00", offset, len(data) - 20)
            path = data[offset:path_end].decode("utf-8", errors="surrogateescape")
            offset = path_end + 1
            offset += (-(offset - entry_start)) % 8
            entries[path.replace("\\", "/")] = (
                mtime_seconds,
                size_bytes,
                mode,
                object_hash,
            )
    except (ValueError, struct.error, UnicodeError):
        return None
    return entries


def _git_blob_hash(path: Path, mode: int) -> bytes | None:
    """Return the raw SHA-1 blob hash for a regular file or symbolic link."""
    try:
        if mode & 0o170000 == 0o120000:
            payload = os.readlink(path).encode("utf-8", errors="surrogateescape")
        else:
            payload = path.read_bytes()
    except (OSError, UnicodeError):
        return None
    header = f"blob {len(payload)}\0".encode("ascii")
    return hashlib.sha1(header + payload).digest()


def read_git_dirty(candidate: Path) -> bool | None:
    """Conservatively determine worktree dirtiness without spawning Git."""
    repository = _find_git_repository(candidate.resolve())
    if repository is None:
        return None
    worktree = repository.parent
    entries = _read_index_entries(repository)
    if entries is None:
        return None
    tracked = {path.casefold() for path in entries}
    for relative, (mtime_seconds, size_bytes, mode, object_hash) in entries.items():
        file_type = mode & 0o170000
        if file_type == 0o160000:
            return None
        path = worktree / Path(relative)
        try:
            stat = path.lstat()
        except OSError:
            return True
        if (
            file_type != 0o120000
            and stat.st_size == size_bytes
            and int(stat.st_mtime) == mtime_seconds
        ):
            continue
        current_hash = _git_blob_hash(path, mode)
        if current_hash is None or current_hash != object_hash:
            return True

    patterns = _read_ignore_patterns(repository)
    for directory, directory_names, file_names in os.walk(worktree):
        current = Path(directory)
        if current == repository:
            directory_names.clear()
            continue
        directory_names[:] = [name for name in directory_names if name != ".git"]
        for name in file_names:
            path = current / name
            relative = path.relative_to(worktree).as_posix()
            if relative.casefold() in tracked:
                continue
            if not _is_ignored(relative, patterns, is_dir=False):
                return True
    return False


def _fallback_git_snapshot(candidate: Path) -> tuple[str | None, bool | None]:
    """Return provenance readable directly from .git files."""
    return read_git_head(candidate), read_git_dirty(candidate)


def git_snapshot(candidates: Iterable[Path]) -> tuple[str | None, bool | None]:
    """Return a real Git commit and dirty flag, or nulls when unavailable."""
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen or not resolved.is_dir():
            continue
        seen.add(resolved)
        fallback_commit, fallback_dirty = _fallback_git_snapshot(resolved)
        if shutil.which("git") is None:
            if fallback_commit is not None:
                return fallback_commit, fallback_dirty
            continue
        try:
            repository = subprocess.run(
                [
                    "git",
                    "-c",
                    f"safe.directory={resolved.as_posix()}",
                    "-C",
                    str(resolved),
                    "rev-parse",
                    "--show-toplevel",
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            if fallback_commit is not None:
                return fallback_commit, fallback_dirty
            continue
        if repository.returncode != 0:
            if fallback_commit is not None:
                return fallback_commit, fallback_dirty
            continue
        repository_root = Path(repository.stdout.strip()).resolve()
        safe_option = f"safe.directory={repository_root.as_posix()}"
        try:
            commit = subprocess.run(
                [
                    "git",
                    "-c",
                    safe_option,
                    "-C",
                    str(repository_root),
                    "rev-parse",
                    "HEAD",
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
            )
            status = subprocess.run(
                [
                    "git",
                    "-c",
                    safe_option,
                    "-C",
                    str(repository_root),
                    "status",
                    "--porcelain=v1",
                    "--untracked-files=normal",
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            return fallback_commit, fallback_dirty
        commit_value = commit.stdout.strip() if commit.returncode == 0 else None
        dirty_value = bool(status.stdout) if status.returncode == 0 else None
        return commit_value or None, dirty_value
    return None, None


def runtime_environment_snapshot(project: Path) -> dict[str, Any]:
    """Capture package, Python, dependency, platform, and Git provenance."""
    from ..runtime.resources import locate_bundle_root

    try:
        bundle_root = locate_bundle_root()
    except RuntimeError:
        bundle_root = Path(__file__).resolve().parent
    git_commit, git_dirty = git_snapshot([bundle_root, project])
    python_version = sys.version.split()[0]
    return {
        "python": python_version,
        "python_version": python_version,
        "platform": platform.platform(),
        "package_version": __version__,
        "dependency_snapshot": dependency_snapshot(),
        "git_commit": git_commit,
        "git_dirty": git_dirty,
    }
