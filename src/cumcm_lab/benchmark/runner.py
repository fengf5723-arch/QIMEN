"""Lightweight benchmark runner.

Scope (v0.8.0 preparation): initialize a benchmark run directory, write
metadata, update stage statuses, record failures and human interventions,
and finalize a deterministic summary. It never invokes solvers, never calls
network resources, never touches Nature skills or human gates, and never
modifies existing experiment logic.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .model import (
    FINAL_STATUSES,
    STAGE_NAMES,
    STAGE_STATUSES,
    _RUN_ID_RE,
    BenchmarkCase,
    BenchmarkRun,
    BenchmarkValidationError,
    FailureRecord,
    dumps_deterministic,
)


class BenchmarkRunnerError(RuntimeError):
    """Raised on illegal runner operations (bad transitions, missing runs)."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BenchmarkRunner:
    """Manages benchmark runs under ``<benchmarks_root>/runs/<run_id>/``."""

    def __init__(
        self,
        benchmarks_root: Path | str,
        clock: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self.root = Path(benchmarks_root)
        self.runs_dir = self.root / "runs"
        self._clock = clock

    # -- lifecycle ---------------------------------------------------------

    def init_run(self, case: BenchmarkCase, run_id: str) -> BenchmarkRun:
        """Create a new run directory with initial metadata.

        Refuses to overwrite an existing run directory (runs are immutable
        history, same rule as experiments).
        """
        case.validate()
        run = BenchmarkRun(run_id=run_id, case_id=case.case_id, start_time=self._clock())
        run.validate()
        run_dir = self._run_dir(run.run_id)
        if run_dir.exists():
            raise BenchmarkRunnerError(f"run directory already exists: {run_dir}")
        run_dir.mkdir(parents=True)
        (run_dir / "failures.jsonl").write_text("", encoding="utf-8")
        (run_dir / "interventions.jsonl").write_text("", encoding="utf-8")
        self._write_run(run)
        return run

    def _run_dir(self, run_id: str) -> Path:
        if not isinstance(run_id, str) or not _RUN_ID_RE.match(run_id):
            raise BenchmarkRunnerError(f"invalid run_id: {run_id!r}")
        runs_root = self.runs_dir.resolve()
        candidate = (self.runs_dir / run_id).resolve()
        if not candidate.is_relative_to(runs_root) or candidate == runs_root:
            raise BenchmarkRunnerError(f"run_id escapes runs directory: {run_id!r}")
        return candidate

    def load_run(self, run_id: str) -> BenchmarkRun:
        run_dir = self._run_dir(run_id)
        path = run_dir / "run.json"
        if not path.exists():
            raise BenchmarkRunnerError(f"run not found: {run_id}")
        loaded = BenchmarkRun.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if loaded.run_id != run_id:
            raise BenchmarkRunnerError(f"run_id mismatch in {path}: expected {run_id!r}, got {loaded.run_id!r}")
        return loaded

    # -- recording ---------------------------------------------------------

    def set_stage(self, run_id: str, stage: str, status: str) -> BenchmarkRun:
        if stage not in STAGE_NAMES:
            raise BenchmarkRunnerError(f"unknown stage: {stage!r}")
        if status not in STAGE_STATUSES:
            raise BenchmarkRunnerError(f"unknown stage status: {status!r}")
        run = self.load_run(run_id)
        self._require_open(run)
        run.stages[stage] = status
        self._write_run(run)
        return run

    def select_model(self, run_id: str, candidates: list[str], selected: str) -> BenchmarkRun:
        run = self.load_run(run_id)
        self._require_open(run)
        if not candidates:
            raise BenchmarkRunnerError("candidates must be non-empty")
        if selected not in candidates:
            raise BenchmarkRunnerError("selected model must be one of the candidates")
        run.candidate_models = list(candidates)
        if run.selected_model is not None and run.selected_model != selected:
            run.route_switch_count += 1
        run.selected_model = selected
        self._write_run(run)
        return run

    def record_failure(self, run_id: str, record: FailureRecord) -> BenchmarkRun:
        record.validate()
        run = self.load_run(run_id)
        self._require_open(run)
        if record.fallback_used:
            run.fallback_count += 1
        if record.failure_type in ("SOLVER_FAILURE", "CONSTRAINT_FAILURE", "NUMERICAL_INSTABILITY"):
            run.solver_failures += 1
        if record.failure_type == "VALIDATION_FAILURE":
            run.validation_failures += 1
        self._append_jsonl(self._run_dir(run_id) / "failures.jsonl", record.to_dict())
        self._write_run(run)
        return run

    def record_human_intervention(self, run_id: str, reason: str) -> BenchmarkRun:
        if not reason:
            raise BenchmarkRunnerError("human intervention reason must be non-empty")
        run = self.load_run(run_id)
        self._require_open(run)
        run.human_intervention_count += 1
        run.human_intervention_reasons.append(reason)
        entry = {"timestamp": self._clock(), "reason": reason}
        self._append_jsonl(self._run_dir(run_id) / "interventions.jsonl", entry)
        self._write_run(run)
        return run

    def record_experiments(
        self,
        run_id: str,
        successful: int = 0,
        failed: int = 0,
        rejected: int = 0,
    ) -> BenchmarkRun:
        run = self.load_run(run_id)
        self._require_open(run)
        for name, value in (("successful", successful), ("failed", failed),
                            ("rejected", rejected)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise BenchmarkRunnerError(f"{name} experiment count must be >= 0")
        run.successful_experiments += successful
        run.failed_experiments += failed
        run.rejected_experiments += rejected
        run.experiment_count += successful + failed + rejected
        self._write_run(run)
        return run

    # -- finalize ----------------------------------------------------------

    def finalize(self, run_id: str, final_status: str, notes: str = "") -> BenchmarkRun:
        if final_status not in FINAL_STATUSES:
            raise BenchmarkRunnerError(f"unknown final_status: {final_status!r}")
        if final_status == "NOT_STARTED":
            raise BenchmarkRunnerError("cannot finalize a run as NOT_STARTED")
        run = self.load_run(run_id)
        self._require_open(run)
        if final_status == "FULL_PIPELINE_SUCCESS":
            bad = {
                key: value
                for key, value in run.stages.items()
                if value not in {"PASSED", "NOT_APPLICABLE"}
            }
            if bad:
                raise BenchmarkRunnerError(
                    "FULL_PIPELINE_SUCCESS requires PASSED/NOT_APPLICABLE stages, "
                    f"got {bad}"
                )
            failures_path = self._run_dir(run_id) / "failures.jsonl"
            blocking = []
            for line in failures_path.read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                unresolved = not item.get("resolution")
                if item.get("required_for_current_decision") is True or (
                    item.get("disposition", "BLOCKING") == "BLOCKING" and unresolved
                ) or (item.get("recoverable") is False and unresolved):
                    blocking.append(item.get("reason_code", item.get("failure_type")))
            if blocking:
                raise BenchmarkRunnerError(
                    f"FULL_PIPELINE_SUCCESS retains blocking failures: {blocking}"
                )
        run.final_status = final_status
        run.end_time = self._clock()
        run.elapsed_time = self._elapsed(run.start_time, run.end_time)
        if notes:
            run.notes = notes
        self._write_run(run)
        self._write_summary(run)
        return run

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _require_open(run: BenchmarkRun) -> None:
        if run.final_status != "NOT_STARTED":
            raise BenchmarkRunnerError(
                f"run {run.run_id} already finalized with status {run.final_status}"
            )

    @staticmethod
    def _elapsed(start: str | None, end: str | None) -> float | None:
        if not start or not end:
            return None
        try:
            t0 = datetime.fromisoformat(start)
            t1 = datetime.fromisoformat(end)
        except ValueError:
            return None
        return round((t1 - t0).total_seconds(), 3)

    @staticmethod
    def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def _write_run(self, run: BenchmarkRun) -> None:
        path = self._run_dir(run.run_id) / "run.json"
        path.write_text(dumps_deterministic(run.to_dict()), encoding="utf-8")

    def _write_summary(self, run: BenchmarkRun) -> None:
        summary = {
            "run_id": run.run_id,
            "case_id": run.case_id,
            "final_status": run.final_status,
            "elapsed_time": run.elapsed_time,
            "stages": dict(sorted(run.stages.items())),
            "route_switch_count": run.route_switch_count,
            "solver_failures": run.solver_failures,
            "validation_failures": run.validation_failures,
            "fallback_count": run.fallback_count,
            "human_intervention_count": run.human_intervention_count,
            "experiment_count": run.experiment_count,
            "successful_experiments": run.successful_experiments,
            "failed_experiments": run.failed_experiments,
            "rejected_experiments": run.rejected_experiments,
        }
        path = self._run_dir(run.run_id) / "summary.json"
        path.write_text(dumps_deterministic(summary), encoding="utf-8")


def main() -> None:  # pragma: no cover - CLI smoke entry
    """Minimal CLI: validate all case files under benchmarks/cases/."""
    import sys

    root = Path(__file__).resolve().parents[3] / "benchmarks"
    cases_dir = root / "cases"
    case_files = sorted(cases_dir.glob("*.json"))
    if not case_files:
        print("no benchmark cases found")
        return
    for case_file in case_files:
        try:
            BenchmarkCase.load(case_file)
        except (BenchmarkValidationError, json.JSONDecodeError) as exc:
            print(f"INVALID {case_file.name}: {exc}")
            sys.exit(1)
        print(f"OK {case_file.name}")


if __name__ == "__main__":  # pragma: no cover
    main()
