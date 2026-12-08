"""paper-run/<run_id>/ layout.  Nothing here is a formal project state."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from .io import utc_now, write_json

RUN_SUBDIRS = (
    "insight",
    "problem",
    "plan",
    "state",
    "evidence",
    "experiments",
    "figures",
    "tables",
    "claims",
    "paper",
    "reviews",
    "revisions",
    "literature",
    "cost",
    "checkpoints",
    "inputs",
    "final",
)


def new_run_id() -> str:
    return "prun-" + uuid.uuid4().hex[:12]


def create_run(project: Path, *, run_id: str | None = None, goal: str = "") -> Path:
    run_id = run_id or new_run_id()
    run_dir = Path(project) / "paper-run" / run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        raise FileExistsError("PAPER_RUN_EXISTS:" + str(run_dir))
    for name in RUN_SUBDIRS:
        (run_dir / name).mkdir(parents=True, exist_ok=True)
    write_json(
        run_dir / "state" / "run.json",
        {
            "schema_version": 1,
            "run_id": run_id,
            "goal": goal,
            "created_at": utc_now(),
            "status": "CREATED",
            "user_intervention_count": 0,
            "interventions": [],
            "automation_ratio": None,
        },
    )
    return run_dir


def update_state(run_dir: Path, **fields: Any) -> dict[str, Any]:
    path = Path(run_dir) / "state" / "run.json"
    payload = __import__("json").loads(path.read_text(encoding="utf-8"))
    payload.update(fields)
    payload["updated_at"] = utc_now()
    write_json(path, payload)
    return payload


def record_intervention(run_dir: Path, *, gate: str, reason: str, token: str | None) -> dict[str, Any]:
    path = Path(run_dir) / "state" / "run.json"
    payload = __import__("json").loads(path.read_text(encoding="utf-8"))
    items = list(payload.get("interventions") or [])
    items.append({"gate": gate, "reason": reason, "token": token, "at": utc_now()})
    payload["interventions"] = items
    payload["user_intervention_count"] = len(items)
    write_json(path, payload)
    return payload
