"""Versioned artifact indexes and immutable shared-output snapshots."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from ..io.tabular import atomic_write_json, sha256_file


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
V2_CATEGORIES = {
    "immutable_experiment",
    "shared_mutable",
    "derived_snapshot",
    "external_input",
}
V2_POLICIES = {
    "original_strict",
    "snapshot_strict",
    "external_strict",
}


def relative_path(project: Path, path: Path) -> str:
    """Return a normalized project-relative path and reject escapes."""
    project_resolved = project.resolve()
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(project_resolved).as_posix()
    except ValueError as exc:
        raise ValueError(f"Artifact escapes project workspace: {path}") from exc
    _validate_relative_text(relative)
    return relative


def output_record(project: Path, path: Path, kind: str) -> dict[str, str]:
    """Return the stable experiment output record shape."""
    return {"path": relative_path(project, path), "kind": kind}


@dataclass(frozen=True, slots=True)
class ArtifactRecord:
    """Legacy v1 content-addressed artifact metadata."""

    path: str
    kind: str
    sha256: str
    size_bytes: int
    mutable: bool


def artifact_index_version(payload: Mapping[str, Any]) -> int:
    """Detect documented legacy v1 or explicit v2; reject unknown versions."""
    value = payload.get("artifact_index_version", payload.get("schema_version", 1))
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Artifact index version must be an integer, not {value!r}.")
    if value not in {1, 2}:
        raise ValueError(f"Unsupported artifact index version: {value}.")
    return value


def _validate_relative_text(relative: str) -> None:
    if not relative or "\\" in relative:
        raise ValueError(f"Artifact path must be non-empty POSIX relative: {relative!r}")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
        raise ValueError(f"Artifact path traversal is not allowed: {relative!r}")


def _safe_project_file(project: Path, relative: str) -> Path:
    _validate_relative_text(relative)
    project_resolved = project.resolve()
    candidate = project / PurePosixPath(relative)
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_resolved)
    except ValueError as exc:
        raise ValueError(f"Artifact path escapes project workspace: {relative}") from exc
    return candidate


def _is_shared_mutable_path(relative: str, experiment_id: str) -> bool:
    """Distinguish shared pointers from experiment-scoped immutable evidence."""
    path = PurePosixPath(relative)
    run_prefix = ("experiments", "runs", experiment_id)
    if path.parts[:3] == run_prefix:
        return False
    if path.name.startswith(f"{experiment_id}-"):
        return False
    return True


def _artifact_category(relative: str, kind: str, experiment_id: str) -> str:
    path = PurePosixPath(relative)
    if (
        kind == "data"
        and len(path.parts) >= 2
        and path.parts[:2] in {("data", "raw"), ("data", "external")}
    ):
        return "external_input"
    if path.parts[:4] == ("experiments", "runs", experiment_id, "snapshots"):
        return "derived_snapshot"
    if _is_shared_mutable_path(relative, experiment_id):
        return "shared_mutable"
    return "immutable_experiment"


def _artifact_role(relative: str, kind: str) -> str:
    special = {
        "outputs/results-manifest.json": "results_manifest",
        "state/project-state.yaml": "project_state",
    }
    if relative in special:
        return special[relative]
    path = PurePosixPath(relative)
    if path.name == "warnings-snapshot.json":
        return "experiment_warnings"
    if path.name == "experiment.json":
        return "experiment_detail"
    if path.name == "run-summary.json":
        return "run_summary"
    normalized = re.sub(r"[^a-z0-9._-]+", "_", relative.lower())
    return f"{kind}:{normalized}"


def _content_type(path: Path) -> str:
    overrides = {
        ".csv": "text/csv",
        ".json": "application/json",
        ".md": "text/markdown",
        ".yaml": "application/yaml",
        ".yml": "application/yaml",
    }
    return overrides.get(
        path.suffix.lower(),
        mimetypes.guess_type(path.name)[0] or "application/octet-stream",
    )


def _document_schema_version(path: Path, content: bytes) -> int | None:
    if path.suffix.lower() not in {".json", ".yaml", ".yml"}:
        return None
    try:
        import json

        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(payload, Mapping):
        return None
    for field in (
        "schema_version",
        "manifest_version",
        "state_version",
        "artifact_index_version",
    ):
        value = payload.get(field)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _snapshot_relative(
    *,
    experiment_id: str,
    original_relative: str,
) -> str:
    return (
        PurePosixPath("experiments")
        / "runs"
        / experiment_id
        / "snapshots"
        / PurePosixPath(original_relative)
    ).as_posix()


def _atomic_snapshot(path: Path, content: bytes) -> None:
    """Create one immutable-by-contract snapshot without replacing prior bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise FileExistsError(f"Snapshot target is not a regular file: {path}")
        if path.read_bytes() != content:
            raise FileExistsError(f"Refusing to replace immutable snapshot: {path}")
        return
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            raise FileExistsError(f"Refusing to replace immutable snapshot: {path}")
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _v2_record(
    *,
    project: Path,
    experiment_id: str,
    relative: str,
    kind: str,
) -> dict[str, Any]:
    source = _safe_project_file(project, relative)
    if not source.is_file():
        raise FileNotFoundError(f"Registered artifact does not exist: {relative}")
    if source.is_symlink():
        raise ValueError(f"Artifact symlinks are not accepted: {relative}")
    content = source.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    category = _artifact_category(relative, kind, experiment_id)
    snapshot_relative: str | None = None
    snapshot_size: int | None = None
    snapshot_sha256: str | None = None
    if category == "shared_mutable":
        snapshot_relative = _snapshot_relative(
            experiment_id=experiment_id,
            original_relative=relative,
        )
        snapshot = _safe_project_file(project, snapshot_relative)
        run_snapshots = (
            project / "experiments" / "runs" / experiment_id / "snapshots"
        ).resolve()
        try:
            snapshot.resolve().relative_to(run_snapshots)
        except ValueError as exc:
            raise ValueError(
                f"Snapshot escapes experiment directory: {snapshot_relative}"
            ) from exc
        _atomic_snapshot(snapshot, content)
        snapshot_size = len(content)
        snapshot_sha256 = digest
    policy = {
        "immutable_experiment": "original_strict",
        "shared_mutable": "snapshot_strict",
        "derived_snapshot": "original_strict",
        "external_input": "external_strict",
    }[category]
    return {
        "role": _artifact_role(relative, kind),
        "kind": kind,
        "category": category,
        "original_mutability": category,
        "original_path": relative,
        "size_bytes": len(content),
        "sha256": digest,
        "snapshot_path": snapshot_relative,
        "snapshot_size_bytes": snapshot_size,
        "snapshot_sha256": snapshot_sha256,
        "content_type": _content_type(source),
        "document_schema_version": _document_schema_version(source, content),
        "verification_policy": policy,
    }


def _deduplicated_outputs(
    outputs: Iterable[Mapping[str, Any]],
) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    seen: dict[str, str] = {}
    for output in outputs:
        relative = str(output.get("path", ""))
        kind = str(output.get("kind", "other"))
        if not relative:
            continue
        _validate_relative_text(relative)
        previous = seen.get(relative)
        if previous is not None and previous != kind:
            raise ValueError(
                f"Conflicting artifact kinds for {relative}: {previous}, {kind}"
            )
        if previous is None:
            seen[relative] = kind
            result.append((relative, kind))
    return result


def build_artifact_index(
    *,
    project: Path,
    experiment_id: str,
    question_id: str,
    outputs: Iterable[Mapping[str, Any]],
    destination: Path,
    status: str = "succeeded",
    index_version: int = 2,
) -> dict[str, Any]:
    """Build v2 by default; v1 remains available only for compatibility tests."""
    if index_version not in {1, 2}:
        raise ValueError(f"Unsupported artifact index version: {index_version}.")
    destination_relative = relative_path(project, destination)
    registered = _deduplicated_outputs(outputs)
    implicit: list[tuple[str, str]] = []
    experiment_relative = (
        PurePosixPath("experiments")
        / "runs"
        / experiment_id
        / "experiment.json"
    ).as_posix()
    if (project / experiment_relative).is_file():
        implicit.append((experiment_relative, "log"))
    if status == "succeeded":
        for relative, kind in (
            ("outputs/results-manifest.json", "manifest"),
            ("state/project-state.yaml", "state"),
        ):
            if (project / relative).is_file():
                implicit.append((relative, kind))
    registered = _deduplicated_outputs(
        [
            *({"path": path, "kind": kind} for path, kind in registered),
            *({"path": path, "kind": kind} for path, kind in implicit),
        ]
    )
    registered = [
        (relative, kind)
        for relative, kind in registered
        if relative != destination_relative
    ]
    if index_version == 1:
        records: list[ArtifactRecord] = []
        for relative, kind in registered:
            path = _safe_project_file(project, relative)
            if path.is_file():
                records.append(
                    ArtifactRecord(
                        path=relative,
                        kind=kind,
                        sha256=sha256_file(path),
                        size_bytes=path.stat().st_size,
                        mutable=_is_shared_mutable_path(relative, experiment_id),
                    )
                )
        payload: dict[str, Any] = {
            "schema_version": 1,
            "experiment_id": experiment_id,
            "question_id": question_id,
            "artifacts": [asdict(record) for record in records],
        }
    else:
        v2_records = [
            _v2_record(
                project=project,
                experiment_id=experiment_id,
                relative=relative,
                kind=kind,
            )
            for relative, kind in registered
            if _safe_project_file(project, relative).is_file()
        ]
        roles = [str(record["role"]) for record in v2_records]
        if len(roles) != len(set(roles)):
            raise ValueError("Artifact Index v2 contains conflicting duplicate roles.")
        payload = {
            "schema_version": 2,
            "artifact_index_version": 2,
            "experiment_id": experiment_id,
            "question_id": question_id,
            "status": status,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "artifacts": v2_records,
        }
    atomic_write_json(destination, payload)
    return payload


def _verify_v1(project: Path, payload: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, list):
        return ["artifacts must be an array"]
    for index, item in enumerate(artifacts):
        if not isinstance(item, Mapping):
            errors.append(f"artifacts[{index}] must be an object")
            continue
        relative = item.get("path")
        if not isinstance(relative, str) or not relative:
            errors.append(f"artifacts[{index}].path is invalid")
            continue
        try:
            path = _safe_project_file(project, relative)
        except ValueError as exc:
            errors.append(f"path:{relative}:{exc}")
            continue
        if not path.is_file():
            errors.append(f"missing:{relative}")
            continue
        mutable = item.get("mutable", False)
        if not isinstance(mutable, bool):
            errors.append(f"mutable:{relative}")
            continue
        if mutable:
            continue
        if path.stat().st_size != item.get("size_bytes"):
            errors.append(f"size:{relative}")
        if sha256_file(path) != item.get("sha256"):
            errors.append(f"sha256:{relative}")
    return errors


def _verify_hash_fields(item: Mapping[str, Any], prefix: str) -> list[str]:
    errors: list[str] = []
    digest = item.get(f"{prefix}sha256")
    size = item.get(f"{prefix}size_bytes")
    if not isinstance(digest, str) or SHA256_PATTERN.fullmatch(digest) is None:
        errors.append(f"{prefix}sha256")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        errors.append(f"{prefix}size_bytes")
    return errors


def _verify_v2(project: Path, payload: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    required_top = {
        "schema_version",
        "artifact_index_version",
        "experiment_id",
        "question_id",
        "status",
        "created_at",
        "artifacts",
    }
    if set(payload) != required_top:
        errors.append("schema:top-level-fields")
    if payload.get("schema_version") != 2 or payload.get("artifact_index_version") != 2:
        errors.append("schema:version")
    experiment_id = payload.get("experiment_id")
    if not isinstance(experiment_id, str) or not experiment_id:
        errors.append("schema:experiment_id")
        return errors
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, list):
        return [*errors, "artifacts must be an array"]
    required_item = {
        "role",
        "kind",
        "category",
        "original_mutability",
        "original_path",
        "size_bytes",
        "sha256",
        "snapshot_path",
        "snapshot_size_bytes",
        "snapshot_sha256",
        "content_type",
        "document_schema_version",
        "verification_policy",
    }
    seen_roles: dict[str, str] = {}
    seen_paths: dict[str, str] = {}
    run_snapshots = (
        project / "experiments" / "runs" / experiment_id / "snapshots"
    ).resolve()
    for index, item in enumerate(artifacts):
        label = f"artifacts[{index}]"
        if not isinstance(item, Mapping):
            errors.append(f"{label}:object")
            continue
        if set(item) != required_item:
            errors.append(f"{label}:fields")
        role = item.get("role")
        relative = item.get("original_path")
        category = item.get("category")
        policy = item.get("verification_policy")
        if not isinstance(role, str) or not role:
            errors.append(f"{label}:role")
            continue
        if not isinstance(relative, str) or not relative:
            errors.append(f"{label}:original_path")
            continue
        if role in seen_roles and seen_roles[role] != relative:
            errors.append(f"duplicate-role:{role}")
        seen_roles[role] = relative
        if relative in seen_paths and seen_paths[relative] != role:
            errors.append(f"duplicate-path:{relative}")
        seen_paths[relative] = role
        if category not in V2_CATEGORIES:
            errors.append(f"category:{relative}")
            continue
        if item.get("original_mutability") != category:
            errors.append(f"mutability:{relative}")
        if policy not in V2_POLICIES:
            errors.append(f"policy:{relative}")
            continue
        errors.extend(
            f"{field}:{relative}"
            for field in _verify_hash_fields(item, "")
        )
        try:
            original = _safe_project_file(project, relative)
        except ValueError as exc:
            errors.append(f"path:{relative}:{exc}")
            continue
        if policy in {"original_strict", "external_strict"}:
            if not original.is_file():
                errors.append(f"missing:{relative}")
            else:
                if original.stat().st_size != item.get("size_bytes"):
                    errors.append(f"size:{relative}")
                if sha256_file(original) != item.get("sha256"):
                    errors.append(f"sha256:{relative}")
        if policy == "snapshot_strict":
            snapshot_relative = item.get("snapshot_path")
            if not isinstance(snapshot_relative, str) or not snapshot_relative:
                errors.append(f"snapshot-path:{relative}")
                continue
            try:
                snapshot = _safe_project_file(project, snapshot_relative)
                snapshot.resolve().relative_to(run_snapshots)
            except ValueError as exc:
                errors.append(f"snapshot-path:{relative}:{exc}")
                continue
            errors.extend(
                f"{field}:{relative}"
                for field in _verify_hash_fields(item, "snapshot_")
            )
            if item.get("snapshot_sha256") != item.get("sha256"):
                errors.append(f"snapshot-source-sha256:{relative}")
            if item.get("snapshot_size_bytes") != item.get("size_bytes"):
                errors.append(f"snapshot-source-size:{relative}")
            if not snapshot.is_file():
                errors.append(f"missing-snapshot:{snapshot_relative}")
            else:
                if snapshot.stat().st_size != item.get("snapshot_size_bytes"):
                    errors.append(f"snapshot-size:{snapshot_relative}")
                if sha256_file(snapshot) != item.get("snapshot_sha256"):
                    errors.append(f"snapshot-sha256:{snapshot_relative}")
        elif any(
            item.get(field) is not None
            for field in ("snapshot_path", "snapshot_size_bytes", "snapshot_sha256")
        ):
            errors.append(f"unexpected-snapshot:{relative}")
    return errors


def verify_artifact_index(project: Path, payload: Mapping[str, Any]) -> list[str]:
    """Return version-dispatched integrity errors without modifying the project."""
    try:
        version = artifact_index_version(payload)
    except ValueError as exc:
        return [str(exc)]
    return _verify_v1(project, payload) if version == 1 else _verify_v2(project, payload)


__all__ = [
    "ArtifactRecord",
    "artifact_index_version",
    "build_artifact_index",
    "output_record",
    "relative_path",
    "verify_artifact_index",
]
