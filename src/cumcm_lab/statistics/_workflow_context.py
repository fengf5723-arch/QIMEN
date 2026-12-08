"""Shared runtime state, provenance, warnings, and experiment records."""

from __future__ import annotations

import json
import math
import shutil
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from .. import __version__
from ..experiments.registry import ExperimentRegistry
from ..experiments.warnings import WarningRegistry
from ..io.tabular import atomic_write_json
from .config import config_sha256


@dataclass(frozen=True)
class StatisticsRunSummary:
    """Key evidence returned after a successful statistical workflow."""

    experiment_id: str
    question_id: str
    task_type: str
    selected_model: str
    sample_size: int
    project_state: str
    manifest_path: Path
    paper_paths: tuple[Path, ...]
    warning_count: int
    unresolved_warning_count: int
    primary_results: dict[str, Any]


class StatisticsPipelineError(RuntimeError):
    """A registered statistics experiment that failed safely."""

    def __init__(self, experiment_id: str, message: str) -> None:
        super().__init__(f"{experiment_id}: {message}")
        self.experiment_id = experiment_id


@dataclass
class WorkflowContext:
    """Mutable evidence shared across statistical pipeline stages."""

    project: Path
    config: dict[str, Any]
    config_path: Path
    config_relative: str
    question_id: str
    synthetic: bool
    configuration_hash: str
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
    data_hash: str = ""
    data_manifest_path: Path | None = None
    input_paths: list[Path] = field(default_factory=list)
    manifest_changed: bool = False
    state_changed: bool = False
    reasoning_changed: bool = False
    warning_snapshot_path: Path | None = None
    paper_paths: list[Path] = field(default_factory=list)
    published_file_backups: dict[Path, bytes | None] = field(default_factory=dict)
    sample_size: int | None = None
    selected_model: str | None = None
    baseline_type: str | None = None
    estimation_method: str | None = None
    coefficient_count: int | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    maximum_vif: float | None = None
    diagnostic_status: str | None = None
    model_results: list[dict[str, Any]] = field(default_factory=list)


def initialize_workflow(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> WorkflowContext:
    """Create a pending experiment before opening configured data inputs."""
    project = project.resolve()
    config_path = config_path.resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"Project workspace does not exist: {project}")
    try:
        config_relative = relative(project, config_path)
    except ValueError as exc:
        raise ValueError(
            "Statistics config must be stored inside the project workspace."
        ) from exc
    if not config_path.is_file():
        raise FileNotFoundError(f"Statistics config does not exist: {config_path}")
    manifest_path = project / "outputs" / "results-manifest.json"
    state_path = project / "state" / "project-state.yaml"
    if not manifest_path.is_file() or not state_path.is_file():
        raise FileNotFoundError(
            "The project must contain outputs/results-manifest.json and "
            "state/project-state.yaml."
        )
    question_id = str(config["task"]["question_id"])
    candidates = config["models"]["candidates"]
    requested = config["models"].get("selected") or "+".join(candidates)
    registry = ExperimentRegistry(
        project / "experiments" / "experiment-registry.csv",
        project / "experiments" / "runs",
    )
    experiment_id, run_directory = registry.create_pending(
        question_id=question_id,
        config=config,
        config_file=config_relative,
        random_seed=int(config["validation"]["random_seed"]),
        model_name=str(requested),
        code_entry="python -m cumcm_lab.cli statistics run",
        code_version=__version__,
        decision_reason="Pending statistical workflow execution.",
    )
    effective_config = run_directory / "effective-config.json"
    atomic_write_json(effective_config, config)
    initial_detail = json.loads(
        (run_directory / "experiment.json").read_text(encoding="utf-8")
    )
    warning_registry = WarningRegistry.for_project(project)
    from ..reasoning import snapshot_reasoning_contract

    return WorkflowContext(
        project=project,
        config=config,
        config_path=config_path,
        config_relative=config_relative,
        question_id=question_id,
        synthetic=bool(config["data"].get("synthetic", False)),
        configuration_hash=config_sha256(config),
        registry=registry,
        experiment_id=experiment_id,
        run_directory=run_directory,
        prefix=f"{experiment_id}-{question_id}",
        initial_detail=initial_detail,
        warning_registry=warning_registry,
        warnings_path=warning_registry.path,
        manifest_path=manifest_path,
        state_path=state_path,
        manifest_before=manifest_path.read_bytes(),
        state_before=state_path.read_bytes(),
        reasoning_before=snapshot_reasoning_contract(project, question_id),
        artifacts=[
            (effective_config, "other"),
            (warning_registry.path, "log"),
        ],
    )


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
    """Register one warning scoped to this experiment and question."""
    return context.warning_registry.register(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
        stage=stage,
        category=category,
        code=code,
        message=message,
        severity=severity,
        source_file="src/cumcm_lab/statistics/pipeline.py",
        source_function=source_function,
    )


def write_warning_snapshot(context: WorkflowContext) -> Path:
    """Freeze the experiment warning set once all diagnostics are complete."""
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
    """Build a backward-compatible common record plus statistics fields."""
    config = context.config
    unresolved = [item for item in warning_records if item.get("resolved") is not True]
    outcome = config["analysis"].get("outcome")
    if outcome is None and config["analysis"].get("paired_columns"):
        outcome = "_vs_".join(config["analysis"]["paired_columns"])
    if outcome is None and config["analysis"].get("predictors"):
        outcome = config["analysis"]["predictors"][0]
    metrics = clean_json(context.metrics)
    payload: dict[str, Any] = {
        **context.initial_detail,
        "experiment_id": context.experiment_id,
        "question_id": context.question_id,
        "model_name": context.selected_model
        or str(context.initial_detail.get("model_name", "statistics_pipeline")),
        "code_entry": "python -m cumcm_lab.cli statistics run",
        "code_version": __version__,
        "data_version": context.data_hash,
        "parameters": config,
        "random_seed": int(config["validation"]["random_seed"]),
        "status": status,
        "metrics": metrics,
        "output_files": output_files,
        "selected_for_paper": status == "succeeded",
        "decision_reason": decision_reason,
        "notes": (
            "基于合成测试数据的工程验证结果。"
            if context.synthetic
            else "Statistical workflow result."
        ),
        "config_file": context.config_relative,
        "data_hash": context.data_hash,
        "run_directory": context.experiment_id,
        "error_type": type(error).__name__ if error else None,
        "error_message": str(error) if error else None,
        "model_results": list(context.model_results),
        "selection": {
            "model": context.selected_model,
            "objective": config["task"]["objective"],
        },
        "workflow": "statistics",
        "task_type": config["task"]["type"],
        "analysis_objective": config["task"]["objective"],
        "configuration_hash": context.configuration_hash,
        "sample_size": context.sample_size,
        "outcome": outcome,
        "predictors": list(config["analysis"].get("predictors", [])),
        "controls": list(config["analysis"].get("controls", [])),
        "model_type": context.selected_model or "statistics_pipeline",
        "baseline_type": context.baseline_type,
        "estimation_method": context.estimation_method,
        "standard_error_type": config["validation"]["robust_standard_errors"],
        "alpha": float(config["hypotheses"]["alpha"]),
        "multiple_testing_method": config["hypotheses"]["multiple_testing"],
        "coefficient_count": context.coefficient_count,
        "r_squared": metrics.get("r_squared"),
        "adjusted_r_squared": metrics.get("adjusted_r_squared"),
        "rmse": metrics.get("rmse"),
        "mae": metrics.get("mae"),
        "aic": metrics.get("aic"),
        "bic": metrics.get("bic"),
        "roc_auc": metrics.get("roc_auc"),
        "brier_score": metrics.get("brier_score"),
        "maximum_vif": context.maximum_vif,
        "diagnostic_status": context.diagnostic_status,
        "bootstrap_iterations": int(config["validation"]["bootstrap_iterations"]),
        "unresolved_warning_count": len(unresolved),
        "warning_records": warning_records,
    }
    if context.warning_snapshot_path is not None:
        payload["warning_snapshot_file"] = relative(
            context.project,
            context.warning_snapshot_path,
        )
    else:
        payload["warning_snapshot_file"] = (
            f"experiments/runs/{context.experiment_id}/warnings-snapshot.json"
        )
    if project_state is not None:
        payload["project_state"] = project_state
    return clean_json(payload)


def finalize_failure(context: WorkflowContext, error: Exception) -> None:
    """Rollback current claims and preserve diagnostics, warnings, and history."""
    if context.manifest_changed:
        context.manifest_path.write_bytes(context.manifest_before)
    if context.state_changed:
        context.state_path.write_bytes(context.state_before)
    if context.reasoning_changed:
        from ..reasoning import restore_reasoning_contract

        restore_reasoning_contract(
            context.project,
            context.question_id,
            context.reasoning_before,
        )
    for path, previous in context.published_file_backups.items():
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(previous)
    restored_publications = {
        path.resolve() for path in context.published_file_backups
    }
    context.artifacts = [
        (path, kind)
        for path, kind in context.artifacts
        if path.resolve() not in restored_publications
    ]
    try:
        high = context.warning_registry.unresolved_high(
            experiment_id=context.experiment_id,
            question_id=context.question_id,
        )
    except Exception:
        high = []
    if not high:
        register_warning(
            context,
            stage="failure",
            category="pipeline",
            code="STATISTICS_PIPELINE_FAILED",
            message=f"{type(error).__name__}: {error}",
            severity="high",
            source_function="finalize_failure",
        )
    diagnostic = {
        "diagnostic_type": "statistics_pipeline_failure",
        "experiment_id": context.experiment_id,
        "question_id": context.question_id,
        "error_type": type(error).__name__,
        "error_message": str(error),
        "manifest_updated": False,
        "state_updated": False,
        "coefficients_fabricated": False,
        "automatic_outlier_deletion": False,
        "automatic_significance_search": False,
        "next_action": "Correct the recorded data/configuration issue and run a new experiment.",
    }
    diagnostic_json = context.project / "analysis" / f"{context.prefix}-diagnostic.json"
    diagnostic_md = context.project / "analysis" / f"{context.prefix}-diagnostic.md"
    atomic_write_json(diagnostic_json, diagnostic)
    write_text(
        diagnostic_md,
        "\n".join(
            [
                "# 统计流程失败诊断",
                "",
                f"- 实验：`{context.experiment_id}`",
                f"- 错误类型：`{type(error).__name__}`",
                f"- 错误：{error}",
                "- 结果清单更新：否",
                "- 状态推进：否",
                "- 伪造系数：否",
                "- 自动删除异常点：否",
                "- 自动显著性搜索：否",
                f"- 下一步：{diagnostic['next_action']}",
                *(
                    ["", "> 基于合成测试数据的工程验证结果。"]
                    if context.synthetic
                    else []
                ),
            ]
        ),
    )
    context.artifacts.extend([(diagnostic_json, "log"), (diagnostic_md, "log")])
    error_path = context.run_directory / "error.log"
    error_path.write_text(traceback.format_exc(), encoding="utf-8")
    context.artifacts.append((error_path, "log"))
    if context.warning_snapshot_path is None:
        snapshot_path = write_warning_snapshot(context)
    else:
        snapshot_path = context.warning_registry.write_snapshot(
            context.run_directory / "failure-warnings-snapshot.json",
            experiment_id=context.experiment_id,
            question_id=context.question_id,
        )
        context.warning_snapshot_path = snapshot_path
        if not any(
            existing.resolve() == snapshot_path.resolve()
            for existing, _ in context.artifacts
        ):
            context.artifacts.append((snapshot_path, "log"))
    failure_summary = context.run_directory / "run-summary.json"
    atomic_write_json(
        failure_summary,
        {
            "status": "failed",
            "experiment_id": context.experiment_id,
            "question_id": context.question_id,
            "manifest_updated": False,
            "state_updated": False,
            "error_type": type(error).__name__,
            "error_message": str(error),
            "diagnostic": relative(context.project, diagnostic_json),
            "warning_snapshot_file": relative(context.project, snapshot_path),
            "coefficients_fabricated": False,
            "synthetic_engineering_validation": context.synthetic,
        },
    )
    context.artifacts.append((failure_summary, "log"))
    frozen_artifacts: list[tuple[Path, str]] = []
    frozen_directory = context.run_directory / "failure-evidence"
    for path, kind in context.artifacts:
        if not path.exists():
            continue
        if path.resolve() == context.warning_registry.path.resolve():
            continue
        try:
            path.resolve().relative_to(context.run_directory.resolve())
        except ValueError:
            if not path.name.startswith(context.prefix):
                frozen_directory.mkdir(parents=True, exist_ok=True)
                target = frozen_directory / path.name
                if not target.exists():
                    shutil.copy2(path, target)
                frozen_artifacts.append((target, kind))
                continue
        frozen_artifacts.append((path, kind))
    context.artifacts = frozen_artifacts
    output_files = [
        output_record(context.project, path, kind)
        for path, kind in context.artifacts
        if path.exists()
    ]
    warning_records = context.warning_registry.query(
        experiment_id=context.experiment_id
    )
    detail = experiment_detail(
        context,
        status="failed",
        output_files=output_files,
        decision_reason=(
            "Statistical result was not registered because audit, estimation, "
            "diagnostic, validation, or warning gates failed."
        ),
        warning_records=warning_records,
        error=error,
    )
    context.registry.write_detail(context.run_directory, detail)
    context.registry.update(
        context.experiment_id,
        status="failed",
        model_name=detail["model_name"],
        data_version=context.data_hash,
        metrics=detail["metrics"],
        output_files=output_files,
        selected_for_paper=False,
        decision_reason=detail["decision_reason"],
        notes=f"{type(error).__name__}: {error}",
    )
    raise StatisticsPipelineError(context.experiment_id, str(error)) from error


def relative(project: Path, path: Path) -> str:
    """Return a project-relative POSIX path."""
    return path.resolve().relative_to(project.resolve()).as_posix()


def output_record(project: Path, path: Path, kind: str) -> dict[str, str]:
    return {"path": relative(project, path), "kind": kind}


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def clean_json(value: Any) -> Any:
    """Convert NumPy values and non-finite floats into strict JSON primitives."""
    if isinstance(value, np.generic):
        return clean_json(value.item())
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, np.ndarray):
        return [clean_json(item) for item in value.tolist()]
    if isinstance(value, Mapping):
        return {str(key): clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(item) for item in value]
    return value
