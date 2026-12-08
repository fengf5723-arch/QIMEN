"""Conservative, read-only planning for Artifact Index v1 to v2 migration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..io.tabular import sha256_file
from .artifacts import artifact_index_version, relative_path


def plan_v1_to_v2_migration(
    *,
    project: Path,
    experiment_id: str,
) -> dict[str, Any]:
    """Return an evidence-based dry-run plan and never modify the project."""
    project = project.resolve()
    index_path = (
        project
        / "experiments"
        / "runs"
        / experiment_id
        / "artifact-index.json"
    )
    if not index_path.is_file():
        raise FileNotFoundError(f"Artifact index does not exist: {index_path}")
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Artifact index must be a JSON object.")
    version = artifact_index_version(payload)
    if version == 2:
        return {
            "mode": "dry-run",
            "experiment_id": experiment_id,
            "source_version": 2,
            "target_version": 2,
            "eligible": False,
            "will_modify": False,
            "reasons": ["already_v2"],
            "candidates": [],
        }
    reasons: list[str] = []
    candidates: list[dict[str, Any]] = []
    shared_count = 0
    for item in payload.get("artifacts", []):
        if not isinstance(item, dict):
            reasons.append("malformed_v1_artifact")
            continue
        relative = item.get("path")
        if not isinstance(relative, str) or not relative:
            reasons.append("malformed_v1_path")
            continue
        path = project / relative
        try:
            relative_path(project, path)
        except ValueError:
            reasons.append(f"path_escape:{relative}")
            continue
        mutable = bool(item.get("mutable", False))
        if not mutable:
            continue
        shared_count += 1
        exists = path.is_file()
        current_sha256 = sha256_file(path) if exists else None
        recorded_sha256 = item.get("sha256")
        recoverable = exists and current_sha256 == recorded_sha256
        candidates.append(
            {
                "path": relative,
                "recorded_sha256": recorded_sha256,
                "current_sha256": current_sha256,
                "recoverable": recoverable,
            }
        )
        if not recoverable:
            reasons.append(f"historical_content_unrecoverable:{relative}")
    if shared_count == 0:
        reasons.append("v1_has_no_recoverable_shared_artifact_metadata")
    return {
        "mode": "dry-run",
        "experiment_id": experiment_id,
        "source_version": 1,
        "target_version": 2,
        "eligible": not reasons,
        "will_modify": False,
        "reasons": list(dict.fromkeys(reasons)),
        "candidates": candidates,
        "risk": (
            "A v2 snapshot is valid only when the current shared file hash still "
            "matches the v1 runtime hash. Missing historical bytes must never be "
            "reconstructed or guessed."
        ),
    }


__all__ = ["plan_v1_to_v2_migration"]
