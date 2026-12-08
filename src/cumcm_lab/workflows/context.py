"""Immutable run identity shared by all workflow domains."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class WorkflowContext:
    """Carry stable lifecycle identity without embedding domain model objects."""

    project_path: Path
    question_id: str
    experiment_id: str
    task_type: str
    config_path: Path
    config_hash: str
    data_hashes: Mapping[str, str]
    package_version: str
    git_commit: str | None
    git_dirty: bool | None
    started_at: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError(f"Unsupported WorkflowContext schema_version: {self.schema_version}")
        for label, value in (
            ("question_id", self.question_id),
            ("experiment_id", self.experiment_id),
            ("task_type", self.task_type),
            ("config_hash", self.config_hash),
            ("package_version", self.package_version),
            ("started_at", self.started_at),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{label} must be a non-empty string.")
        normalized = {
            str(name): str(digest)
            for name, digest in self.data_hashes.items()
            if str(name) and str(digest)
        }
        object.__setattr__(self, "project_path", Path(self.project_path))
        object.__setattr__(self, "config_path", Path(self.config_path))
        object.__setattr__(self, "data_hashes", MappingProxyType(normalized))

    def with_data_hashes(self, data_hashes: Mapping[str, str]) -> WorkflowContext:
        """Return a new context after input registration; never mutate this one."""
        return replace(self, data_hashes=data_hashes)

    def to_dict(self, *, project_relative: bool = False) -> dict[str, Any]:
        """Return a JSON-compatible representation."""
        project_value = "." if project_relative else self.project_path.as_posix()
        try:
            config_value = self.config_path.resolve().relative_to(
                self.project_path.resolve()
            ).as_posix()
        except ValueError:
            config_value = self.config_path.as_posix()
        return {
            "schema_version": self.schema_version,
            "project_path": project_value,
            "question_id": self.question_id,
            "experiment_id": self.experiment_id,
            "task_type": self.task_type,
            "config_path": config_value,
            "config_hash": self.config_hash,
            "data_hashes": dict(self.data_hashes),
            "package_version": self.package_version,
            "git_commit": self.git_commit,
            "git_dirty": self.git_dirty,
            "started_at": self.started_at,
        }

    @classmethod
    def from_dict(
        cls,
        payload: Mapping[str, Any],
        *,
        project_path: Path | None = None,
    ) -> WorkflowContext:
        """Restore a supported serialized context."""
        version = payload.get("schema_version", 1)
        if version != 1:
            raise ValueError(f"Unsupported WorkflowContext schema_version: {version!r}")
        root = project_path or Path(str(payload.get("project_path", ".")))
        config = Path(str(payload["config_path"]))
        if not config.is_absolute():
            config = root / config
        data_hashes = payload.get("data_hashes", {})
        if not isinstance(data_hashes, Mapping):
            raise ValueError("WorkflowContext.data_hashes must be an object.")
        dirty = payload.get("git_dirty")
        if dirty not in {True, False, None}:
            raise ValueError("WorkflowContext.git_dirty must be boolean or null.")
        return cls(
            project_path=root,
            question_id=str(payload["question_id"]),
            experiment_id=str(payload["experiment_id"]),
            task_type=str(payload["task_type"]),
            config_path=config,
            config_hash=str(payload["config_hash"]),
            data_hashes={str(key): str(value) for key, value in data_hashes.items()},
            package_version=str(payload["package_version"]),
            git_commit=(
                str(payload["git_commit"])
                if payload.get("git_commit") is not None
                else None
            ),
            git_dirty=dirty,
            started_at=str(payload["started_at"]),
            schema_version=1,
        )
