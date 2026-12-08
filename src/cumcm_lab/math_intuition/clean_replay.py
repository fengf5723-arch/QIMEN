"""Materialize a filename-neutral allowlist workspace for independent replay."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


ALLOWED_REPLAY_CATEGORIES = {"problem", "raw_data", "allowed_skills"}
SAFE_REPLAY_SUFFIXES = {
    ".csv",
    ".json",
    ".md",
    ".pdf",
    ".txt",
    ".xls",
    ".xlsx",
    ".yaml",
    ".yml",
}


@dataclass(frozen=True, slots=True)
class ReplayInput:
    source_relative_path: str
    category: str


@dataclass(frozen=True, slots=True)
class ReplayPreparation:
    workspace: Path
    manifest_path: Path
    contamination_status: str
    visible_files: tuple[str, ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def prepare_clean_replay(
    *,
    source_root: Path,
    destination: Path,
    allowed_inputs: Iterable[ReplayInput],
    executor_isolation_confirmed: bool = False,
    forbidden_visible_tokens: Iterable[str] = (),
) -> ReplayPreparation:
    """Copy only explicit inputs under generic names and write an auditable manifest.

    ``CLEAN`` means the caller also confirmed that the replay executor's readable
    workspace root is this destination. Merely creating a folder inside a historical
    repository is recorded as ``PREPARED_NOT_ISOLATED``.
    """

    resolved_source = source_root.resolve(strict=True)
    resolved_destination = destination.resolve()
    if resolved_destination == resolved_source:
        raise ValueError("destination must not replace the source root")
    if resolved_destination.exists() and any(resolved_destination.iterdir()):
        raise FileExistsError("destination must be absent or empty; existing replay is preserved")

    inputs = tuple(allowed_inputs)
    if not inputs:
        raise ValueError("at least one allowlisted replay input is required")
    if len({item.source_relative_path for item in inputs}) != len(inputs):
        raise ValueError("allowlisted source paths must be unique")

    resolved: list[tuple[ReplayInput, Path]] = []
    for item in inputs:
        if item.category not in ALLOWED_REPLAY_CATEGORIES:
            raise ValueError(f"unsupported replay category: {item.category}")
        source = (resolved_source / item.source_relative_path).resolve(strict=True)
        if not _is_relative_to(source, resolved_source):
            raise ValueError("allowlisted inputs must remain inside source_root")
        if not source.is_file():
            raise ValueError("allowlisted replay inputs must be files")
        resolved.append((item, source))

    resolved_destination.mkdir(parents=True, exist_ok=True)
    for category in sorted(ALLOWED_REPLAY_CATEGORIES):
        (resolved_destination / category).mkdir(exist_ok=True)
    (resolved_destination / "scratch").mkdir(exist_ok=True)

    counters: dict[str, int] = {}
    allowed_hashes: dict[str, str] = {}
    copied_files: list[str] = []
    for item, source in resolved:
        counters[item.category] = counters.get(item.category, 0) + 1
        suffix = source.suffix.lower()
        if suffix not in SAFE_REPLAY_SUFFIXES:
            suffix = ".bin"
        target_name = f"source-{counters[item.category]:03d}{suffix}"
        target = resolved_destination / item.category / target_name
        shutil.copy2(source, target)
        relative_target = target.relative_to(resolved_destination).as_posix()
        copied_files.append(relative_target)
        allowed_hashes[relative_target] = _sha256(target)

    forbidden = tuple(token.casefold() for token in forbidden_visible_tokens if token.strip())
    leaked = tuple(
        path
        for path in copied_files
        if any(token in path.casefold() for token in forbidden)
    )
    contamination_status = (
        "CONTAMINATED_VISIBLE_NAME"
        if leaked
        else "CLEAN"
        if executor_isolation_confirmed
        else "PREPARED_NOT_ISOLATED"
    )
    visible_files = tuple(sorted(copied_files + ["manifest.json"]))
    manifest = {
        "schema_version": "cumcm-clean-replay-v2",
        "REPLAY_VISIBLE_FILES": list(visible_files),
        "REPLAY_ALLOWED_HASHES": dict(sorted(allowed_hashes.items())),
        "REPLAY_DENIED_PATHS": [
            "all source-root paths not explicitly allowlisted",
            "all historical answer, paper, review, innovation, and prior-result artifacts",
        ],
        "CONTAMINATION_STATUS": contamination_status,
        "EXECUTOR_ISOLATION_CONFIRMED": executor_isolation_confirmed,
        "SOURCE_FILENAMES_DISCLOSED": False,
        "ALLOWLIST_INPUT_COUNT": len(inputs),
    }
    manifest_path = resolved_destination / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return ReplayPreparation(
        workspace=resolved_destination,
        manifest_path=manifest_path,
        contamination_status=contamination_status,
        visible_files=visible_files,
    )
