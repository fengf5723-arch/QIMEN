"""Data model for unseen benchmark cases, runs and failure records.

Pure stdlib, deterministic serialization. The JSON schema files under
``benchmarks/schema/`` mirror the validation rules implemented here; this
module is the runtime source of truth.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

CASE_CATEGORIES = (
    "PHYSICS_MECHANISM",
    "DATA_PREDICTION",
    "OPTIMIZATION",
    "EVALUATION_DECISION",
    "STATISTICS",
    "GRAPH_NETWORK",
    "MIXED",
)

CASE_STATUSES = ("DRAFT", "READY", "RUNNING", "COMPLETED", "RETIRED")
BENCHMARK_KINDS = ("UNSEEN_EVALUATION", "FAILURE_DRIVEN_REGRESSION")

STAGE_NAMES = (
    "problem_understanding_status",
    "data_audit_status",
    "decomposition_status",
    "model_selection_status",
    "baseline_status",
    "formal_model_status",
    "solver_status",
    "validation_status",
    "paper_status",
)

STAGE_STATUSES = ("PENDING", "IN_PROGRESS", "PASSED", "FAILED", "SKIPPED", "NOT_APPLICABLE")

FAILURE_TYPES = (
    "DATA_FAILURE",
    "PARSING_FAILURE",
    "PROBLEM_UNDERSTANDING_FAILURE",
    "DECOMPOSITION_FAILURE",
    "MODEL_SELECTION_FAILURE",
    "MODEL_ASSUMPTION_FAILURE",
    "FORMULATION_FAILURE",
    "SOLVER_FAILURE",
    "CONSTRAINT_FAILURE",
    "NUMERICAL_INSTABILITY",
    "VALIDATION_FAILURE",
    "EVIDENCE_FAILURE",
    "SEMANTIC_IDENTITY_FAILURE",
    "DEPENDENCY_INVALIDATION_FAILURE",
    "CLAIM_STRENGTH_FAILURE",
    "BANK_LEAKAGE_FAILURE",
    "PAPER_GENERATION_FAILURE",
    "RESOURCE_LIMIT",
    "HUMAN_GATE_REQUIRED",
    "UNKNOWN",
)

FAILURE_STAGES = (
    "INTAKE",
    "PROBLEM_UNDERSTANDING",
    "DATA_AUDIT",
    "DECOMPOSITION",
    "MODEL_SELECTION",
    "BASELINE",
    "FORMAL_MODEL",
    "SOLVER",
    "VALIDATION",
    "PAPER",
    "EVIDENCE",
    "SEMANTICS",
    "DEPENDENCY",
    "RESOURCE",
    "HUMAN_GATE",
)

FAILURE_DISPOSITIONS = (
    "BLOCKING",
    "NON_BLOCKING_REPO_EXISTING",
    "ENVIRONMENT",
    "POST_COMPETITION_DEBT",
)

FINAL_STATUSES = (
    "NOT_STARTED",
    "INTAKE_FAILED",
    "MODEL_ROUTE_FAILED",
    "BASELINE_FAILED",
    "SOLVER_FAILED",
    "VALIDATION_FAILED",
    "PARTIAL_SUCCESS",
    "FULL_PIPELINE_SUCCESS",
)

_CASE_ID_RE = re.compile(r"^CASE-[A-Z0-9][A-Z0-9_-]*$")
_RUN_ID_RE = re.compile(r"^RUN-[A-Z0-9][A-Z0-9_-]*$")


class BenchmarkValidationError(ValueError):
    """Raised when a benchmark case/run/failure record is invalid."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise BenchmarkValidationError(message)


def dumps_deterministic(payload: dict[str, Any]) -> str:
    """Serialize a JSON payload deterministically (sorted keys, stable layout)."""
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


@dataclass(frozen=True)
class BenchmarkCase:
    """A single unseen benchmark case definition."""

    case_id: str
    problem_name: str
    problem_source: str
    problem_year: int
    problem_category: str
    is_unseen: bool
    input_artifacts: tuple[str, ...]
    expected_outputs: tuple[str, ...]
    human_intervention_allowed: bool
    time_budget: int | None
    compute_budget: int | None
    model_budget: int | None
    status: str = "DRAFT"
    notes: str = ""
    benchmark_kind: str = "UNSEEN_EVALUATION"
    artifact_manifest: str | None = None

    def validate(self) -> None:
        _require(bool(_CASE_ID_RE.match(self.case_id)), f"invalid case_id: {self.case_id!r}")
        _require(bool(self.problem_name), "problem_name must be non-empty")
        _require(bool(self.problem_source), "problem_source must be non-empty")
        _require(
            isinstance(self.problem_year, int)
            and not isinstance(self.problem_year, bool)
            and self.problem_year >= 1992,
            "problem_year must be an integer >= 1992",
        )
        _require(self.problem_category in CASE_CATEGORIES,
                 f"problem_category must be one of {CASE_CATEGORIES}")
        _require(self.status in CASE_STATUSES, f"status must be one of {CASE_STATUSES}")
        _require(self.benchmark_kind in BENCHMARK_KINDS,
                 f"benchmark_kind must be one of {BENCHMARK_KINDS}")
        _require(isinstance(self.is_unseen, bool), "is_unseen must be boolean")
        _require(isinstance(self.human_intervention_allowed, bool),
                 "human_intervention_allowed must be boolean")
        _require(self.artifact_manifest is None or (
            isinstance(self.artifact_manifest, str) and bool(self.artifact_manifest)
        ), "artifact_manifest must be a non-empty string or null")
        for name, value in (("time_budget", self.time_budget),
                            ("compute_budget", self.compute_budget),
                            ("model_budget", self.model_budget)):
            _require(
                value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 0),
                f"{name} must be a non-negative integer or null",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "case_id": self.case_id,
            "problem_name": self.problem_name,
            "problem_source": self.problem_source,
            "problem_year": self.problem_year,
            "problem_category": self.problem_category,
            "is_unseen": self.is_unseen,
            "input_artifacts": list(self.input_artifacts),
            "expected_outputs": list(self.expected_outputs),
            "human_intervention_allowed": self.human_intervention_allowed,
            "time_budget": self.time_budget,
            "compute_budget": self.compute_budget,
            "model_budget": self.model_budget,
            "status": self.status,
            "notes": self.notes,
            "benchmark_kind": self.benchmark_kind,
            "artifact_manifest": self.artifact_manifest,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BenchmarkCase":
        _require(isinstance(payload, dict), "case payload must be an object")
        _require(payload.get("schema_version") == SCHEMA_VERSION,
                 f"unsupported case schema_version: {payload.get('schema_version')!r}")
        allowed = {
            "schema_version", "case_id", "problem_name", "problem_source", "problem_year",
            "problem_category", "is_unseen", "input_artifacts", "expected_outputs",
            "human_intervention_allowed", "time_budget", "compute_budget", "model_budget",
            "status", "notes", "benchmark_kind", "artifact_manifest",
        }
        _require(set(payload) <= allowed,
                 f"unknown case fields: {sorted(set(payload) - allowed)}")
        _require(isinstance(payload.get("is_unseen"), bool), "is_unseen must be boolean")
        _require(isinstance(payload.get("human_intervention_allowed"), bool),
                 "human_intervention_allowed must be boolean")
        try:
            case = cls(
                case_id=payload["case_id"],
                problem_name=payload["problem_name"],
                problem_source=payload["problem_source"],
                problem_year=payload["problem_year"],
                problem_category=payload["problem_category"],
                is_unseen=payload["is_unseen"],
                input_artifacts=tuple(payload["input_artifacts"]),
                expected_outputs=tuple(payload["expected_outputs"]),
                human_intervention_allowed=payload["human_intervention_allowed"],
                time_budget=payload.get("time_budget"),
                compute_budget=payload.get("compute_budget"),
                model_budget=payload.get("model_budget"),
                status=payload.get("status", "DRAFT"),
                notes=payload.get("notes", ""),
                benchmark_kind=payload.get("benchmark_kind", "UNSEEN_EVALUATION"),
                artifact_manifest=payload.get("artifact_manifest"),
            )
        except KeyError as exc:
            raise BenchmarkValidationError(f"missing required case field: {exc}") from exc
        case.validate()
        return case

    @classmethod
    def load(cls, path: Path) -> "BenchmarkCase":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


@dataclass(frozen=True)
class FailureRecord:
    """A single structured failure observation inside a benchmark run."""

    failure_type: str
    stage: str
    message: str
    recoverable: bool
    fallback_used: str | None = None
    human_required: bool = False
    resolution: str | None = None
    regression_test_added: bool = False
    disposition: str = "BLOCKING"
    reason_code: str = "UNCLASSIFIED"
    required_for_current_decision: bool = False
    targets_current_scope: bool = True
    preexisting_baseline_evidence: str | None = None

    def validate(self) -> None:
        _require(self.failure_type in FAILURE_TYPES,
                 f"failure_type must be one of {FAILURE_TYPES}")
        _require(self.stage in FAILURE_STAGES,
                 f"stage must be one of {FAILURE_STAGES}")
        _require(bool(self.message), "message must be non-empty")
        _require(self.disposition in FAILURE_DISPOSITIONS,
                 f"disposition must be one of {FAILURE_DISPOSITIONS}")
        _require(bool(self.reason_code), "reason_code must be non-empty")
        if self.disposition == "NON_BLOCKING_REPO_EXISTING":
            _require(bool(self.preexisting_baseline_evidence),
                     "repo-existing disposition requires baseline evidence")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "failure_type": self.failure_type,
            "stage": self.stage,
            "message": self.message,
            "recoverable": self.recoverable,
            "fallback_used": self.fallback_used,
            "human_required": self.human_required,
            "resolution": self.resolution,
            "regression_test_added": self.regression_test_added,
            "disposition": self.disposition,
            "reason_code": self.reason_code,
            "required_for_current_decision": self.required_for_current_decision,
            "targets_current_scope": self.targets_current_scope,
            "preexisting_baseline_evidence": self.preexisting_baseline_evidence,
        }


@dataclass
class BenchmarkRun:
    """Mutable state of one benchmark run, persisted as run.json."""

    run_id: str
    case_id: str
    start_time: str | None = None
    end_time: str | None = None
    elapsed_time: float | None = None
    candidate_models: list[str] = field(default_factory=list)
    selected_model: str | None = None
    route_switch_count: int = 0
    solver_failures: int = 0
    validation_failures: int = 0
    fallback_count: int = 0
    human_intervention_count: int = 0
    human_intervention_reasons: list[str] = field(default_factory=list)
    experiment_count: int = 0
    successful_experiments: int = 0
    failed_experiments: int = 0
    rejected_experiments: int = 0
    final_status: str = "NOT_STARTED"
    notes: str = ""
    stages: dict[str, str] = field(default_factory=lambda: {name: "PENDING" for name in STAGE_NAMES})

    def validate(self) -> None:
        _require(bool(_RUN_ID_RE.match(self.run_id)), f"invalid run_id: {self.run_id!r}")
        _require(bool(_CASE_ID_RE.match(self.case_id)), f"invalid case_id: {self.case_id!r}")
        _require(self.final_status in FINAL_STATUSES,
                 f"final_status must be one of {FINAL_STATUSES}")
        _require(set(self.stages) == set(STAGE_NAMES),
                 f"stages must cover exactly {STAGE_NAMES}")
        for name, status in self.stages.items():
            _require(status in STAGE_STATUSES, f"stage {name} has invalid status {status!r}")
        for name in ("route_switch_count", "solver_failures", "validation_failures",
                     "fallback_count", "human_intervention_count", "experiment_count",
                     "successful_experiments", "failed_experiments", "rejected_experiments"):
            val = getattr(self, name)
            _require(
                isinstance(val, int) and not isinstance(val, bool) and val >= 0,
                f"{name} must be a non-negative integer",
            )

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "case_id": self.case_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "elapsed_time": self.elapsed_time,
            "candidate_models": list(self.candidate_models),
            "selected_model": self.selected_model,
            "route_switch_count": self.route_switch_count,
            "solver_failures": self.solver_failures,
            "validation_failures": self.validation_failures,
            "fallback_count": self.fallback_count,
            "human_intervention_count": self.human_intervention_count,
            "human_intervention_reasons": list(self.human_intervention_reasons),
            "experiment_count": self.experiment_count,
            "successful_experiments": self.successful_experiments,
            "failed_experiments": self.failed_experiments,
            "rejected_experiments": self.rejected_experiments,
            "final_status": self.final_status,
            "notes": self.notes,
        }
        for name in STAGE_NAMES:
            payload[name] = self.stages[name]
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BenchmarkRun":
        _require(isinstance(payload, dict), "run payload must be an object")
        _require(payload.get("schema_version") == SCHEMA_VERSION,
                 f"unsupported run schema_version: {payload.get('schema_version')!r}")
        allowed = {
            "schema_version", "run_id", "case_id", "start_time", "end_time",
            "elapsed_time", "candidate_models", "selected_model", "route_switch_count",
            "solver_failures", "validation_failures", "fallback_count",
            "human_intervention_count", "human_intervention_reasons", "experiment_count",
            "successful_experiments", "failed_experiments", "rejected_experiments",
            "final_status", "notes", *STAGE_NAMES,
        }
        _require(set(payload) <= allowed,
                 f"unknown run fields: {sorted(set(payload) - allowed)}")
        run = cls(
            run_id=payload["run_id"],
            case_id=payload["case_id"],
            start_time=payload.get("start_time"),
            end_time=payload.get("end_time"),
            elapsed_time=payload.get("elapsed_time"),
            candidate_models=list(payload.get("candidate_models", [])),
            selected_model=payload.get("selected_model"),
            route_switch_count=payload.get("route_switch_count", 0),
            solver_failures=payload.get("solver_failures", 0),
            validation_failures=payload.get("validation_failures", 0),
            fallback_count=payload.get("fallback_count", 0),
            human_intervention_count=payload.get("human_intervention_count", 0),
            human_intervention_reasons=list(payload.get("human_intervention_reasons", [])),
            experiment_count=payload.get("experiment_count", 0),
            successful_experiments=payload.get("successful_experiments", 0),
            failed_experiments=payload.get("failed_experiments", 0),
            rejected_experiments=payload.get("rejected_experiments", 0),
            final_status=payload.get("final_status", "NOT_STARTED"),
            notes=payload.get("notes", ""),
            stages={name: payload.get(name, "PENDING") for name in STAGE_NAMES},
        )
        run.validate()
        return run
