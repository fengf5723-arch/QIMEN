"""Small rollback primitives shared by workflow finalizers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True, slots=True)
class FileSnapshot:
    """Exact pre-publication bytes; ``None`` means the file did not exist."""

    path: Path
    content: bytes | None

    @classmethod
    def capture(cls, path: Path) -> FileSnapshot:
        return cls(path=path, content=path.read_bytes() if path.is_file() else None)

    def restore(self) -> None:
        if self.content is None:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(self.content)


def capture_files(paths: Iterable[Path]) -> tuple[FileSnapshot, ...]:
    """Capture exact bytes before publishing shared mutable files."""
    return tuple(FileSnapshot.capture(path) for path in paths)


def restore_files(snapshots: Iterable[FileSnapshot]) -> None:
    """Restore a captured set exactly."""
    for snapshot in snapshots:
        snapshot.restore()
