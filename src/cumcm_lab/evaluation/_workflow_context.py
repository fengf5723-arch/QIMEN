"""Shared runtime state and traceability helpers for the evaluation workflow."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from .. import __version__
from ..experiments.registry import ExperimentRegistry
from ..experiments.warnings import WarningRegistry
from ..workflows.artifacts import (
    output_record as shared_output_record,
    relative_path as shared_relative_path,
)
from ..workflows.evidence import register_input_files
from .ahp import AHPResult
from .config import config_sha256, resolve_project_file


@dataclass(frozen=True)
class EvaluationRunSummary:
    """Identity and key evidence returned after a successful evaluation run."""

    experiment_id: str
    question_id: str
    selected_weight_method: str
    selected_evaluation_method: str
    normalization_method: str
    project_state: str
    manifest_path: Path
    paper_paths: tuple[Path, ...]
    warning_count: int
    unresolved_warning_count: int
    weight_sum: float
    ahp_consistency_ratio: float | None
    top_objects: tuple[dict[str, Any], ...]
    rank_stability: dict[str, Any]


class EvaluationPipelineError(RuntimeError):
    """A failed registered evaluation experiment."""

    def __init__(self, experiment_id: str, message: str) -> None:
        super().__init__(f"{experiment_id}: {message}")
        self.experiment_id = experiment_id


@dataclass
class WorkflowContext:
    """Mutable cross-phase state needed for success and failure registration."""

    project: Path
    config: dict[str, Any]
    config_path: Path
    config_relative: str
    question_id: str
    synthetic: bool
    configuration_hash: str
    data_hash: str
    data_manifest_path: Path
    input_paths: list[Path]
    registry: ExperimentRegistry
    experiment_id: str
    run_directory: Path
    prefix: str
    initial_detail: dict[str, Any]
    warning_registry: WarningRegistry
    warnings_path: Path
    manifest_path: Path
    state_path: Path
    manifest_before: bytes
    state_before: bytes
    reasoning_before: bytes | None
    artifacts: list[tuple[Path, str]]
    manifest_changed: bool = False
    state_changed: bool = False
    reasoning_changed: bool = False
    paper_paths: list[Path] = field(default_factory=list)
    object_count: int | None = None
    indicator_count: int | None = None
    weight_mapping: dict[str, float] | None = None
    ahp_result: AHPResult | None = None
    baseline_spearman: float | None = None
    baseline_top_k: float | None = None
    first_place_retention: float | None = None
    model_results: list[dict[str, Any]] = field(default_factory=list)
    warning_snapshot_path: Path | None = None


def relative(project: Path, path: Path) -> str:
    """Return a project-relative POSIX artifact path."""
    return shared_relative_path(project, path)


def output_record(project: Path, path: Path, kind: str) -> dict[str, str]:
    """Build one experiment output record."""
    return shared_output_record(project, path, kind)


def write_markdown(path: Path, text: str) -> Path:
    """Write normalized Markdown text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def clean_json(value: Any) -> Any:
    """Replace non-finite and NumPy values with JSON-safe primitives."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, np.generic):
        return clean_json(value.item())
    if isinstance(value, np.ndarray):
        return [clean_json(item) for item in value.tolist()]
    if isinstance(value, Mapping):
        return {str(key): clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(item) for item in value]
    return value


def register_warning(
    context: WorkflowContext,
    *,
    stage: str,
    category: str,
    code: str,
    message: str,
    severity: str,
    source_function: str,
) -> dict[str, Any]:
    """Register one scoped warning in the global append-only registry."""
    return context.warning_registry.register(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
        stage=stage,
        category=category,
        code=code,
        message=message,
        severity=severity,
        source_file="src/cumcm_lab/evaluation/pipeline.py",
        source_function=source_function,
    )


def write_warning_snapshot(context: WorkflowContext) -> Path:
    """Write the immutable experiment/question warning snapshot exactly once."""
    if context.warning_snapshot_path is not None:
        return context.warning_snapshot_path
    path = context.warning_registry.write_experiment_snapshot(
        context.project,
        experiment_id=context.experiment_id,
        question_id=context.question_id,
    )
    context.warning_snapshot_path = path
    if not any(existing.resolve() == path.resolve() for existing, _ in context.artifacts):
        context.artifacts.append((path, "log"))
    return path


def initialize_workflow(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> WorkflowContext:
    """Validate workspace placement, register inputs, and create a pending run."""
    project = project.resolve()
    config_path = config_path.resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"Project workspace does not exist: {project}")
    try:
        config_relative = relative(project, config_path)
    except ValueError as exc:
        raise ValueError(
            "Evaluation config must be stored inside the project workspace."
        ) from exc
    question_id = str(config["task"]["question_id"])
    configuration_hash = config_sha256(config)
    data_hash, data_manifest_path, input_paths = _register_inputs(
        project=project,
        config=config,
        config_path=config_path,
    )
    registry = ExperimentRegistry(
        project / "experiments" / "experiment-registry.csv",
        project / "experiments" / "runs",
    )
    experiment_id, run_directory = registry.create_pending(
        question_id=question_id,
        config=config,
        config_file=config_relative,
        random_seed=int(config["stability"]["random_seed"]),
        model_name=(
            f"{config['weighting']['selected_method']}+"
            f"{config['evaluation']['selected_method']}"
        ),
        code_entry="python -m cumcm_lab.cli evaluation run",
        code_version=__version__,
        decision_reason="Pending evaluation pipeline execution.",
    )
    initial_detail = json.loads(
        (run_directory / "experiment.json").read_text(encoding="utf-8")
    )
    warning_registry = WarningRegistry.for_project(project)
    warnings_path = warning_registry.path
    manifest_path = project / "outputs" / "results-manifest.json"
    state_path = project / "state" / "project-state.yaml"
    from ..reasoning import snapshot_reasoning_contract

    return WorkflowContext(
        project=project,
        config=config,
        config_path=config_path,
        config_relative=config_relative,
        question_id=question_id,
        synthetic=bool(config["data"].get("synthetic", False)),
        configuration_hash=configuration_hash,
        data_hash=data_hash,
        data_manifest_path=data_manifest_path,
        input_paths=input_paths,
        registry=registry,
        experiment_id=experiment_id,
        run_directory=run_directory,
        prefix=f"{experiment_id}-{question_id}",
        initial_detail=initial_detail,
        warning_registry=warning_registry,
        warnings_path=warnings_path,
        manifest_path=manifest_path,
        state_path=state_path,
        manifest_before=manifest_path.read_bytes(),
        state_before=state_path.read_bytes(),
        reasoning_before=snapshot_reasoning_contract(project, question_id),
        artifacts=[(data_manifest_path, "data"), (warnings_path, "log")],
    )


def experiment_detail(
    context: WorkflowContext,
    *,
    status: str,
    output_files: list[dict[str, str]],
    decision_reason: str,
    warning_records: list[dict[str, Any]],
    error: Exception | None = None,
    project_state: str | None = None,
) -> dict[str, Any]:
    """Build the backward-compatible detailed experiment record."""
    config = context.config
    unresolved = [item for item in warning_records if item.get("resolved") is not True]
    payload: dict[str, Any] = {
        "experiment_id": context.experiment_id,
        "question_id": context.question_id,
        "timestamp": context.initial_detail["timestamp"],
        "model_name": (
            f"{config['weighting']['selected_method']}+"
            f"{config['evaluation']['selected_method']}"
        ),
        "baseline_or_candidate": "candidate",
        "code_entry": "python -m cumcm_lab.cli evaluation run",
        "code_version": __version__,
        "data_version": context.data_hash,
        "parameters": config,
        "random_seed": config["stability"]["random_seed"],
        "runtime_environment": context.initial_detail["runtime_environment"],
        "solver": None,
        "status": status,
        "metrics": {
            "weight_sum": (
                None
                if context.weight_mapping is None
                else sum(context.weight_mapping.values())
            ),
            "rank_correlation_with_baseline": context.baseline_spearman,
            "top_k_consistency": context.baseline_top_k,
            "first_place_retention": context.first_place_retention,
        },
        "output_files": output_files,
        "selected_for_paper": status == "succeeded",
        "decision_reason": decision_reason,
        "notes": (
            "基于合成测试数据的工程验证结果。"
            if context.synthetic
            else "Evaluation workflow result."
        ),
        "config_file": context.config_relative,
        "data_hash": context.data_hash,
        "run_directory": context.experiment_id,
        "error_type": type(error).__name__ if error else None,
        "error_message": str(error) if error else None,
        "model_results": list(context.model_results),
        "selection": {
            "weight_method": config["weighting"]["selected_method"],
            "evaluation_method": config["evaluation"]["selected_method"],
        },
        "workflow": "evaluation",
        "task_type": config["task"]["type"],
        "configuration_hash": context.configuration_hash,
        "object_count": context.object_count,
        "indicator_count": context.indicator_count,
        "weight_method": config["weighting"]["selected_method"],
        "evaluation_method": config["evaluation"]["selected_method"],
        "normalization_method": config["preprocessing"]["default_normalization"],
        "weights": context.weight_mapping,
        "weight_sum": (
            None if context.weight_mapping is None else sum(context.weight_mapping.values())
        ),
        "ahp_consistency_ratio": (
            context.ahp_result.consistency_ratio
            if context.ahp_result is not None
            else None
        ),
        "baseline_method": "equal",
        "rank_correlation_with_baseline": context.baseline_spearman,
        "top_k_consistency": context.baseline_top_k,
        "bootstrap_iterations": (
            config["stability"]["bootstrap_iterations"]
            if config["stability"]["bootstrap"]
            else 0
        ),
        "first_place_retention": context.first_place_retention,
        "unresolved_warning_count": len(unresolved),
        "warning_records": warning_records,
    }
    if context.warning_snapshot_path is not None:
        payload["warning_snapshot_file"] = relative(
            context.project,
            context.warning_snapshot_path,
        )
    if project_state is not None:
        payload["project_state"] = project_state
    return payload


def _register_inputs(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> tuple[str, Path, list[Path]]:
    """Register each configured input and return a combined content hash."""
    configured: list[tuple[Path, str]] = [
        (config_path, "evaluation_config"),
        (resolve_project_file(project, config["data"]["file"]), "evaluation_data"),
        (
            resolve_project_file(project, config["indicators"]["metadata_file"]),
            "evaluation_indicator_metadata",
        ),
    ]
    ahp = config["weighting"].get("ahp")
    if isinstance(ahp, dict) and ahp.get("matrix_file"):
        configured.append(
            (
                resolve_project_file(project, str(ahp["matrix_file"])),
                "evaluation_ahp_matrix",
            )
        )
    fuzzy = config["evaluation"].get("fuzzy")
    if isinstance(fuzzy, dict) and fuzzy.get("membership_file"):
        configured.append(
            (
                resolve_project_file(project, str(fuzzy["membership_file"])),
                "evaluation_fuzzy_membership",
            )
        )
    unique: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for path, role in configured:
        resolved = path.resolve()
        if resolved not in seen:
            unique.append((resolved, role))
            seen.add(resolved)
    data_hash, manifest_path, paths, _ = register_input_files(
        project=project,
        inputs=unique,
        configuration_hash=config_sha256(config),
    )
    return data_hash, manifest_path, list(paths)
