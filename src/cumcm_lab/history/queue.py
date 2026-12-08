from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .storage import read_json, utc_now, verified_outputs, write_json, write_text


@dataclass
class HistoryTask:
    task_id: str
    task_type: str
    year: str = ""
    problem_code: str = ""
    source_path: str = ""
    input_sha256: str = ""
    status: str = "pending"
    started_at: str = ""
    finished_at: str = ""
    output_paths: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    retry_count: int = 0


class TaskLedger:
    """Crash-tolerant, output-verifying task ledger."""

    def __init__(self, progress_dir: Path, output_root: Path) -> None:
        self.progress_dir = progress_dir
        self.output_root = output_root
        progress_dir.mkdir(parents=True, exist_ok=True)
        self.tasks: dict[str, dict[str, Any]] = {}
        for name in ("completed", "failed", "skipped", "task-queue"):
            rows = read_json(progress_dir / f"{name}.json", []) or []
            for row in rows:
                current = self.tasks.get(row["task_id"])
                if current is None or row.get("finished_at", "") >= current.get("finished_at", ""):
                    self.tasks[row["task_id"]] = row

    def can_skip(self, task: HistoryTask) -> bool:
        previous = self.tasks.get(task.task_id)
        return bool(
            previous
            and previous.get("status") == "completed"
            and previous.get("input_sha256", "") == task.input_sha256
            and verified_outputs(self.output_root, previous.get("output_paths", []))
        )

    def run(
        self,
        task: HistoryTask,
        operation: Callable[[], Sequence[str] | tuple[Sequence[str], Sequence[str]]],
    ) -> dict[str, Any]:
        if self.can_skip(task):
            return self.tasks[task.task_id]
        previous = self.tasks.get(task.task_id, {})
        task.retry_count = int(previous.get("retry_count", 0)) + bool(previous)
        task.status = "running"
        task.started_at = utc_now()
        self.tasks[task.task_id] = asdict(task)
        self.flush()
        try:
            result = operation()
            if isinstance(result, tuple):
                outputs, warnings = result
                task.warnings.extend(str(item) for item in warnings)
            else:
                outputs = result
            task.output_paths = [str(item).replace("\\", "/") for item in outputs]
            if not verified_outputs(self.output_root, task.output_paths):
                raise RuntimeError("task declared outputs that were not saved")
            task.status = "completed"
        except Exception as exc:  # individual task failure must not stop the corpus
            task.status = "failed"
            task.error = f"{type(exc).__name__}: {exc}"
        task.finished_at = utc_now()
        self.tasks[task.task_id] = asdict(task)
        self.flush()
        self.append_log(task)
        return self.tasks[task.task_id]

    def skip(self, task: HistoryTask, reason: str) -> None:
        task.status = "skipped"
        task.error = reason
        task.finished_at = utc_now()
        self.tasks[task.task_id] = asdict(task)
        self.flush()
        self.append_log(task)

    def checkpoint(self, payload: Mapping[str, Any]) -> None:
        write_json(self.progress_dir / "current-checkpoint.json", dict(payload))

    def flush(self) -> None:
        values = sorted(self.tasks.values(), key=lambda row: row["task_id"])
        write_json(
            self.progress_dir / "task-queue.json",
            [row for row in values if row.get("status") in {"pending", "running"}],
        )
        for status in ("completed", "failed", "skipped"):
            write_json(
                self.progress_dir / f"{status}.json",
                [row for row in values if row.get("status") == status],
            )

    def append_log(self, task: HistoryTask) -> None:
        path = self.progress_dir / "run-log.md"
        prior = path.read_text(encoding="utf-8") if path.exists() else "# 历史语料运行日志\n\n"
        line = (
            f"- {task.finished_at} `{task.task_id}` **{task.status}**"
            f" year={task.year or '-'} problem={task.problem_code or '-'}"
        )
        if task.error:
            line += f" error={task.error}"
        write_text(path, prior + line + "\n")
