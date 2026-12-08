"""Run the three real historical tasks and write the real-task audit."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from ..core.io import utc_now, write_json, write_text
from .pipeline import solve_innovation_structure
from .real_tasks import real_task_catalog

FREEZE_IDENTITY = {
    "n_files": 2045,
    "tree_sha256": "bb6d174c492b83f18069ae6090e16c68c47467008ec27765fcf3d5082aba4fb4",
    "manifest_sha256": "f6ae1fb2d559ebeec68ef3a439e162bdb305da07ef0634d4750956593bef8c9b",
}


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_integrity(freeze_root: Path) -> dict[str, Any]:
    identity_path = freeze_root / "CANDIDATE_IDENTITY.json"
    manifest_path = freeze_root / "CANONICAL_MANIFEST.json"
    if not identity_path.is_file() or not manifest_path.is_file():
        return {"status": "FAIL", "reason": "FREEZE_CANDIDATE_MISSING"}
    identity = json.loads(identity_path.read_text(encoding="utf-8"))
    manifest_hash = _sha_file(manifest_path)
    identity_ok = identity == FREEZE_IDENTITY
    manifest_ok = manifest_hash == FREEZE_IDENTITY["manifest_sha256"] == identity.get("manifest_sha256")
    drift = []
    inventory = json.loads(manifest_path.read_text(encoding="utf-8"))
    for row in inventory.get("files", []):
        path = (freeze_root / row["path"]).resolve()
        if not path.is_relative_to(freeze_root.resolve()) or not path.is_file():
            drift.append(row["path"])
        elif path.stat().st_size != row["size"] or _sha_file(path) != row["sha256"]:
            drift.append(row["path"])
    return {
        "status": "PASS" if identity_ok and manifest_ok and not drift and inventory.get("files") else "FAIL",
        "verified_source_files": len(inventory.get("files", [])),
        "source_drift": drift,
        "identity_unchanged": identity_ok,
        "manifest_sha256": manifest_hash,
        "expected_manifest_sha256": FREEZE_IDENTITY["manifest_sha256"],
        "identity": identity,
        "path": str(freeze_root),
        "wrote_to_freeze": False,
    }


def _grade_task(result: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    scores = result.get("scores") or {}
    origin_ok = result.get("insight_origin") == "HUMAN_SEEDED"
    frozen_ok = scores.get("RAW_USER_INSIGHT_PRESERVED") == "PASS"
    ran = result.get("experiment_status") == "RAN"
    return {
        "id": task["id"],
        "stable_id": task["stable_id"],
        "title": task["title"],
        "origin_ok": origin_ok,
        "insight_preserved": frozen_ok,
        "experiment_ran": ran,
        "insight_validation": result.get("insight_validation"),
        "scores": scores,
        "run_dir": result.get("run_dir"),
        "insight_sha256": result.get("insight_sha256"),
        "problem_statement_sha256": task["problem_statement_sha256"],
    }


def cross_task_lessons(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Cross-task lessons (real structural-innovation audit)",
        "",
        "Seeded insights are HUMAN_SEEDED. They are not this user's historical originals.",
        "",
        "## What repeated",
        "",
        "- Feasible-first then optimize-second is the only abstraction that survived all three tasks.",
        "- Certificates were useful when they were task-native (3-minute cover, demand-is-enough, feasible location set).",
        "- A generic 'uncertainty ⊆ execution region' certificate would have been a forced fit on RGV and shadow.",
        "- HUMAN_SEEDED stayed attached to U-CORE; VOI remained AI_SUPPLEMENT.",
        "",
        "## What is geometry-search specific",
        "",
        "- Skeleton / critical covering points paid off on 2011-B.",
        "- Event-point compression (first/last shadow tips) is 2015-A geometry, not a search tour.",
        "- Complementary idle-fill is a schedule analog of blind-spot fill, not a disk cover.",
        "",
        "## Certificates",
        "",
        "| Task | Certificate | Value |",
        "| --- | --- | --- |",
        "| 2011-B | max response ≤ 3 min | completion, not early-stop sensing |",
        "| 2018-B | every CNC demand served | feasibility; NOT a sensing stop |",
        "| 2015-A | feasible location set small enough | sufficient knowledge vs uniqueness |",
        "",
        "## Baseline / ablation failures",
        "",
        "- Uniform every-k on the 12-node police graph is reasonable but weaker than greedy set cover; greedy is the fair baseline.",
        "- Random RGV among demand is too weak to be the only baseline; fixed-order is the contest-plausible one.",
        "- Shadow length-only is the fair 'any team might try curve fitting' baseline.",
        "",
        "## AI supplement boundary",
        "",
        "- VOI minus lambda cost is still AI_SUPPLEMENT.",
        "- Grid-search resolution, travel_scale, and epsilon are AI implementation choices, not user ideas.",
        "",
        "## Formalization distortion risks",
        "",
        "- 2011-B '关键路口' can be over-read as a unique essential-column theorem; it is a covering-boundary heuristic.",
        "- 2018-B '先保证不空转' is not a proof of optimality; two-process tools falsify the one-process idle-fill policy.",
        "- 2015-A '先刻画可行集' is not 'the grid point with smallest MSE is the true city'.",
        "",
        "## Per-task snapshot",
        "",
    ]
    for row in rows:
        lines.append(
            f"- `{row['id']}` ({row['stable_id']}): validation={row.get('insight_validation')} "
            f"experiment={'RAN' if row.get('experiment_ran') else 'NO'} "
            f"origin_ok={row.get('origin_ok')}"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


def run_real_task_audit(project: Path) -> dict[str, Any]:
    started = time.perf_counter()
    project = Path(project)
    project.mkdir(parents=True, exist_ok=True)
    rows = []
    for task in real_task_catalog():
        result = solve_innovation_structure(
            project=project,
            problem=task["problem_statement"],
            insight=task["insight"],
            run_id=task["id"].lower(),
            insight_source=task["source"],
            task_id=task["id"],
            insight_origin="HUMAN_SEEDED",
        )
        rows.append(_grade_task(result, task))
    lessons = cross_task_lessons(rows)
    write_text(project / "CROSS_TASK_LESSONS.md", lessons)
    elapsed = time.perf_counter() - started
    completed = sum(1 for row in rows if row["experiment_ran"] and row["insight_preserved"] and row["origin_ok"])
    summary = {
        "schema_version": 1,
        "created_at": utc_now(),
        "REAL_VALIDATION_TASKS": len(rows),
        "REAL_VALIDATION_COMPLETED": completed,
        "rows": rows,
        "wall_time_s": round(elapsed, 3),
        "CROSS_TASK_LESSONS": str(project / "CROSS_TASK_LESSONS.md"),
    }
    write_json(project / "REAL_TASK_AUDIT_RUN.json", summary)
    return summary
