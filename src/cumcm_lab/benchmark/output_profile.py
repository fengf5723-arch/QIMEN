"""Map benchmark exports to one canonical output tree without duplicating truth."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Iterable


def _safe(relative: str) -> str:
    path = PurePosixPath(relative.replace("\\", "/"))
    if not relative or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe benchmark output path: {relative!r}")
    return path.as_posix()


def build_benchmark_export_manifest(
    project: Path,
    mappings: Iterable[tuple[str, str]],
    *,
    canonical_root: str = "outputs",
    requested_root: str = "output",
) -> dict[str, object]:
    """Describe aliases/copies while retaining ``outputs`` as the only authority."""

    canonical = _safe(canonical_root)
    requested = _safe(requested_root)
    if canonical == requested:
        raise ValueError("benchmark export root must differ from canonical output root")
    entries: list[dict[str, str]] = []
    seen_destinations: set[str] = set()
    for source_relative, destination_relative in mappings:
        source_leaf = _safe(source_relative)
        destination_leaf = _safe(destination_relative)
        source = f"{canonical}/{source_leaf}"
        destination = f"{requested}/{destination_leaf}"
        if not (project / source).is_file():
            raise FileNotFoundError(source)
        if destination in seen_destinations:
            raise ValueError(f"duplicate benchmark export destination: {destination}")
        seen_destinations.add(destination)
        entries.append({"source": source, "destination": destination})
    return {
        "schema_version": 1,
        "profile": "benchmark",
        "truth_source": canonical,
        "requested_export_root": requested,
        "export_mode": "mapping_manifest",
        "mappings": entries,
    }
