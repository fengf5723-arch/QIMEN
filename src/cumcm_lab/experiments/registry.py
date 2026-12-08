"""Append-only experiment identity with explicit pending/success/failure updates."""

from __future__ import annotations

import csv
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .. import __version__
from ..io.tabular import atomic_write_json
from ..workflows.artifacts import (
    build_artifact_index,
    output_record,
    verify_artifact_index,
)
from ..workflows.context import WorkflowContext
from ..workflows.environment import (
    SNAPSHOT_DISTRIBUTIONS,
    dependency_snapshot as _dependency_snapshot,
    git_snapshot as _git_snapshot,
    read_git_head as _read_git_head,
    runtime_environment_snapshot,
)
from ..workflows.evidence import canonical_json_hash
from .warnings import WarningRegistry


FIELDNAMES = [
    "experiment_id",
    "question_id",
    "timestamp",
    "model_name",
    "baseline_or_candidate",
    "code_entry",
    "code_version",
    "data_version",
    "parameters",
    "random_seed",
    "runtime_environment",
    "solver",
    "status",
    "metrics",
    "output_files",
    "selected_for_paper",
    "decision_reason",
    "notes",
]

MAX_INLINE_PARAMETERS_CHARS = 65536
LOCK_TIMEOUT_SECONDS = 300.0


def _json_cell(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _parameter_cell(config: dict[str, Any], *, config_file: str, run_directory: Path, config_hash: str) -> str:
    raw = _json_cell(config)
    if len(raw) <= MAX_INLINE_PARAMETERS_CHARS:
        return raw
    return _json_cell(
        {
            "_truncated": True,
            "config_file": config_file,
            "effective_config": f"experiments/runs/{run_directory.name}/effective-config.json",
            "config_sha256": config_hash,
            "inline_char_limit": MAX_INLINE_PARAMETERS_CHARS,
            "original_char_length": len(raw),
        }
    )


def _safe_question(question_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", question_id.upper())
    if not cleaned:
        raise ValueError("Question ID cannot be empty.")
    return cleaned


def _warning_messages(payload: dict[str, Any]) -> list[str]:
    """Collect existing domain warning text without interpreting its semantics."""
    messages: list[str] = []
    for item in payload.get("warnings", []):
        if isinstance(item, dict):
            value = item.get("message")
        else:
            value = item
        if isinstance(value, str) and value.strip():
            messages.append(value.strip())
    for result in payload.get("model_results", []):
        if not isinstance(result, dict):
            continue
        for value in result.get("warnings", []):
            if isinstance(value, str) and value.strip():
                messages.append(value.strip())
    selection = payload.get("selection")
    if isinstance(selection, dict):
        for value in selection.get("risks", []):
            if isinstance(value, str) and value.strip():
                messages.append(value.strip())
    return list(dict.fromkeys(messages))


class ExperimentRegistry:
    """Manage experiment IDs and update only the current run's row."""

    def __init__(self, registry_path: Path, runs_directory: Path) -> None:
        self.registry_path = registry_path
        self.runs_directory = runs_directory
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        self.runs_directory.mkdir(parents=True, exist_ok=True)
        with self._locked():
            if not self.registry_path.exists():
                self._write_rows([])

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Serialize the complete registry transaction across workers."""
        lock_path = self.registry_path.with_name(self.registry_path.name + ".lock")
        with lock_path.open("a+b") as handle:
            deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
            if os.name == "nt":
                import msvcrt

                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                while True:
                    try:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.05)
            else:
                import fcntl

                while True:
                    try:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.05)
            try:
                yield
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _read_rows(self) -> list[dict[str, str]]:
        previous_limit = csv.field_size_limit()
        csv.field_size_limit(max(previous_limit, 64 * 1024 * 1024))
        try:
            with self.registry_path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames != FIELDNAMES:
                    raise ValueError(
                        "Experiment registry header does not match the current contract."
                    )
                return [dict(row) for row in reader]
        finally:
            csv.field_size_limit(previous_limit)

    def _write_rows(self, rows: list[dict[str, str]]) -> None:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{self.registry_path.name}.",
            suffix=".tmp",
            dir=self.registry_path.parent,
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(
                descriptor,
                "w",
                encoding="utf-8",
                newline="",
            ) as handle:
                writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
                writer.writeheader()
                writer.writerows(rows)
            temporary.replace(self.registry_path)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def next_id(self, question_id: str) -> str:
        """Return the next non-colliding EXP-<question>-NNN identity."""
        safe = _safe_question(question_id)
        pattern = re.compile(rf"^EXP-{re.escape(safe)}-(\d+)$")
        numbers = {
            int(match.group(1))
            for row in self._read_rows()
            if (match := pattern.fullmatch(row.get("experiment_id", "")))
        }
        numbers.update(
            int(match.group(1))
            for path in self.runs_directory.iterdir()
            if path.is_dir() and (match := pattern.fullmatch(path.name))
        )
        return f"EXP-{safe}-{max(numbers, default=0) + 1:03d}"

    def create_pending(
        self,
        *,
        question_id: str,
        config: dict[str, Any],
        config_file: str,
        random_seed: int,
        model_name: str = "prediction_pipeline",
        code_entry: str = "python -m cumcm_lab.cli prediction run",
        code_version: str = __version__,
        baseline_or_candidate: str = "candidate",
        solver: str | None = None,
        decision_reason: str = "Pending pipeline execution.",
    ) -> tuple[str, Path]:
        """Create a unique pending record before any model execution."""
        with self._locked():
            experiment_id = self.next_id(question_id)
            rows = self._read_rows()
            if any(row["experiment_id"] == experiment_id for row in rows):
                raise FileExistsError(f"Experiment ID collision: {experiment_id}")
            run_directory = self.runs_directory / experiment_id
            run_directory.mkdir(parents=False, exist_ok=False)
            project = self.registry_path.resolve().parent.parent
            environment = runtime_environment_snapshot(project)
            timestamp = datetime.now(timezone.utc).isoformat()
            configured_path = Path(config_file)
            if not configured_path.is_absolute():
                configured_path = project / configured_path
            task = config.get("task", {})
            task_type = (
                str(task.get("type", model_name))
                if isinstance(task, dict)
                else model_name
            )
            workflow_context = WorkflowContext(
                project_path=project,
                question_id=question_id,
                experiment_id=experiment_id,
                task_type=task_type,
                config_path=configured_path,
                config_hash=canonical_json_hash(config),
                data_hashes={},
                package_version=__version__,
                git_commit=environment.get("git_commit"),
                git_dirty=environment.get("git_dirty"),
                started_at=timestamp,
            )
            row = {
                "experiment_id": experiment_id,
                "question_id": question_id,
                "timestamp": timestamp,
                "model_name": model_name,
                "baseline_or_candidate": baseline_or_candidate,
                "code_entry": code_entry,
                "code_version": code_version,
                "data_version": "",
                "parameters": _parameter_cell(
                    config,
                    config_file=config_file,
                    run_directory=run_directory,
                    config_hash=workflow_context.config_hash,
                ),
                "random_seed": str(random_seed),
                "runtime_environment": _json_cell(environment),
                "solver": solver or "",
                "status": "pending",
                "metrics": _json_cell({}),
                "output_files": _json_cell([]),
                "selected_for_paper": "false",
                "decision_reason": "",
                "notes": f"config={config_file}; run_directory={run_directory.name}",
            }
            rows.append(row)
            self._write_rows(rows)
        self.write_detail(
            run_directory,
            {
                "schema_version": 1,
                "experiment_id": experiment_id,
                "question_id": question_id,
                "timestamp": row["timestamp"],
                "model_name": model_name,
                "baseline_or_candidate": baseline_or_candidate,
                "code_entry": code_entry,
                "code_version": code_version,
                "data_version": "",
                "parameters": config,
                "random_seed": random_seed,
                "runtime_environment": environment,
                "solver": solver,
                "status": "pending",
                "metrics": {},
                "output_files": [],
                "selected_for_paper": False,
                "decision_reason": decision_reason,
                "notes": f"config={config_file}; run_directory={run_directory.name}",
                "config_file": config_file,
                "run_directory": run_directory.name,
                "error_type": None,
                "error_message": None,
                "model_results": [],
                "workflow_context": workflow_context.to_dict(project_relative=True),
            },
        )
        return experiment_id, run_directory

    def update(
        self,
        experiment_id: str,
        *,
        status: str,
        model_name: str,
        data_version: str,
        metrics: dict[str, Any],
        output_files: list[dict[str, str]],
        selected_for_paper: bool,
        decision_reason: str,
        notes: str,
        solver: str | None = None,
    ) -> None:
        """Update exactly one pending run without changing any historical identity."""
        if status not in {"pending", "running", "succeeded", "failed", "rejected"}:
            raise ValueError(f"Unsupported experiment status: {status}")
        with self._locked():
            rows = self._read_rows()
            matches = [index for index, row in enumerate(rows) if row["experiment_id"] == experiment_id]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one registry row for {experiment_id}.")
            row = rows[matches[0]]
            if status in {"succeeded", "failed", "rejected"}:
                project = self.registry_path.resolve().parent.parent
                index_path = (
                    self.runs_directory / experiment_id / "artifact-index.json"
                )
                if index_path.is_file():
                    index_record = output_record(project, index_path, "log")
                    if index_record not in output_files:
                        output_files = [*output_files, index_record]
            row.update(
                {
                    "model_name": model_name,
                    "data_version": data_version,
                    "status": status,
                    "metrics": _json_cell(metrics),
                    "output_files": _json_cell(output_files),
                    "selected_for_paper": str(selected_for_paper).lower(),
                    "decision_reason": decision_reason,
                    "notes": notes,
                }
            )
            if solver is not None:
                row["solver"] = solver
            self._write_rows(rows)

    @staticmethod
    def write_detail(run_directory: Path, payload: dict[str, Any]) -> None:
        """Persist detail while retaining the pending run's runtime snapshot."""
        path = run_directory / "experiment.json"
        merged: dict[str, Any] = {}
        retained_environment: dict[str, Any] | None = None
        if path.is_file():
            existing = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(existing, dict):
                raise ValueError("Existing experiment detail must be an object.")
            merged.update(existing)
            existing_environment = existing.get("runtime_environment", {})
            supplied_environment = payload.get("runtime_environment", {})
            if not isinstance(existing_environment, dict):
                raise ValueError("Existing runtime_environment must be an object.")
            if not isinstance(supplied_environment, dict):
                raise ValueError("Supplied runtime_environment must be an object.")
            retained_environment = {
                **existing_environment,
                **supplied_environment,
            }
        merged.update(payload)
        if retained_environment is not None:
            merged["runtime_environment"] = retained_environment
        merged["schema_version"] = 1
        workflow_context = merged.get("workflow_context")
        data_hash = merged.get("data_hash") or merged.get("data_version")
        if isinstance(workflow_context, dict) and data_hash:
            workflow_context = dict(workflow_context)
            workflow_context["data_hashes"] = {"combined": str(data_hash)}
            merged["workflow_context"] = workflow_context
        if merged.get("status") in {"succeeded", "failed", "rejected"}:
            project = run_directory.resolve().parents[2]
            snapshot_path = run_directory / "warnings-snapshot.json"
            if not snapshot_path.exists():
                warning_registry = WarningRegistry.for_project(project)
                messages = _warning_messages(merged)
                if merged.get("status") != "succeeded" and merged.get("error_message"):
                    messages.append(str(merged["error_message"]))
                for index, message in enumerate(dict.fromkeys(messages), start=1):
                    warning_registry.register(
                        experiment_id=str(
                            merged.get("experiment_id", run_directory.name)
                        ),
                        question_id=str(merged.get("question_id", "")),
                        stage=(
                            "failure"
                            if merged.get("status") != "succeeded"
                            else "workflow"
                        ),
                        category="domain_lifecycle",
                        code=(
                            "WORKFLOW_FAILED"
                            if merged.get("status") != "succeeded"
                            else f"DOMAIN_WARNING_{index}"
                        ),
                        message=message,
                        severity=(
                            "high"
                            if merged.get("status") != "succeeded"
                            else "warning"
                        ),
                        source_file="src/cumcm_lab/experiments/registry.py",
                        source_function="write_detail",
                    )
                warning_registry.write_experiment_snapshot(
                    project,
                    experiment_id=str(
                        merged.get("experiment_id", run_directory.name)
                    ),
                    question_id=str(merged.get("question_id", "")),
                )
            outputs = merged.get("output_files", [])
            if isinstance(outputs, list):
                snapshot_record = output_record(project, snapshot_path, "log")
                if snapshot_record not in outputs:
                    outputs = [*outputs, snapshot_record]
                    merged["output_files"] = outputs
            snapshot_document = json.loads(
                snapshot_path.read_text(encoding="utf-8")
            )
            records = snapshot_document.get("warnings", [])
            merged.setdefault(
                "unresolved_warning_count",
                sum(
                    isinstance(item, dict) and item.get("resolved") is not True
                    for item in records
                ),
            )
            merged.setdefault(
                "warning_snapshot_file",
                output_record(project, snapshot_path, "log")["path"],
            )
            outputs = merged.get("output_files", [])
            if isinstance(outputs, list):
                index_record = output_record(
                    project,
                    run_directory / "artifact-index.json",
                    "log",
                )
                if index_record not in outputs:
                    merged["output_files"] = [*outputs, index_record]
        atomic_write_json(path, merged)
        if merged.get("status") in {"succeeded", "failed", "rejected"}:
            outputs = merged.get("output_files", [])
            if isinstance(outputs, list):
                artifact_index = build_artifact_index(
                    project=project,
                    experiment_id=str(merged.get("experiment_id", run_directory.name)),
                    question_id=str(merged.get("question_id", "")),
                    outputs=[
                        item for item in outputs if isinstance(item, dict)
                    ],
                    destination=run_directory / "artifact-index.json",
                    status=str(merged.get("status", "failed")),
                )
                integrity_errors = verify_artifact_index(project, artifact_index)
                if integrity_errors:
                    raise ValueError(
                        "Artifact Index verification failed: "
                        + integrity_errors[0]
                    )
