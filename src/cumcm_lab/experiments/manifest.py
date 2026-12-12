"""Safe result-manifest updates that preserve other questions and workflows."""

from __future__ import annotations

import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..io.tabular import atomic_write_json
from ..reasoning import evaluate_modeling_reasoning_gate
from ..schemas.versioning import DocumentKind, assert_supported_version


STATISTICS_VALIDATION_GATES = {
    "baseline_present",
    "interval_present",
    "effect_size_present",
    "diagnostics_present",
    "multicollinearity_checked",
    "sample_out_validation",
    "robustness_present",
    "multiple_testing_completed",
    "no_unresolved_high_warnings",
    "artifacts_registered",
}


def _relative(project: Path, path: Path) -> str:
    return path.resolve().relative_to(project.resolve()).as_posix()


def _ensure_file(project: Path, path: Path, label: str) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"{label} does not exist: {path}")
    return _relative(project, path)


def _assert_manifest_contract(
    manifest: dict[str, Any],
    *,
    question_id: str,
    result_type: str,
) -> None:
    """Reject unknown versions and cross-domain question replacement."""
    assert_supported_version(manifest, DocumentKind.RESULTS_MANIFEST)
    questions = manifest.get("questions")
    if not isinstance(questions, dict):
        raise ValueError("Result manifest has an invalid root contract.")
    existing = questions.get(question_id)
    if existing is None:
        return
    if not isinstance(existing, dict):
        raise ValueError(f"{question_id} has an invalid existing result.")
    existing_type = existing.get("result_type", "prediction")
    if existing_type != result_type:
        raise ValueError(
            f"{question_id} already contains a {existing_type} result; "
            f"refusing to overwrite it with {result_type} output."
        )


def _require_modeling_reasoning_authority(
    project: Path,
    question_id: str,
    experiment_id: str,
    *,
    selected_model: str | None = None,
) -> dict[str, Any]:
    """Consume the canonical publication decision before manifest mutation."""
    question: dict[str, Any] = {"source_experiment": experiment_id}
    if selected_model:
        question["selected_model"] = selected_model
    report = evaluate_modeling_reasoning_gate(
        project,
        question_id,
        question,
        require_independent_validation=True,
    )
    if not report["can_publish"]:
        codes = sorted({item["code"] for item in report.get("findings", [])})
        raise ValueError(
            f"Modeling Reasoning gate blocks manifest update for {question_id}: "
            + ", ".join(codes)
        )
    return report


def update_prediction_manifest(
    *,
    project: Path,
    question_id: str,
    experiment_id: str,
    selected_model: str,
    forecast_horizon: int,
    metrics: dict[str, float | None],
    selection: dict[str, Any],
    future_predictions: Path,
    backtest_predictions: Path,
    comparison_table: Path,
    figures: list[Path],
    validation_files: list[Path],
    future_values: list[float],
    feature_columns: list[str] | None = None,
) -> tuple[dict[str, Any], Path | None]:
    """Update one question from actual artifacts and write an immutable backup."""
    manifest_path = project / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Result manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("questions"), dict):
        raise ValueError("Result manifest has an invalid root contract.")
    _assert_manifest_contract(
        manifest,
        question_id=question_id,
        result_type="prediction",
    )
    reasoning_report = _require_modeling_reasoning_authority(
        project, question_id, experiment_id
    )
    timestamp = datetime.now(timezone.utc).isoformat()
    backup: Path | None = None
    if manifest["questions"] or manifest.get("change_log"):
        history = project / "outputs" / "history"
        history.mkdir(parents=True, exist_ok=True)
        safe_timestamp = timestamp.replace(":", "").replace("+", "_")
        backup = history / f"results-manifest-{safe_timestamp}-{experiment_id}.json"
        shutil.copy2(manifest_path, backup)

    future_relative = _ensure_file(project, future_predictions, "future predictions")
    backtest_relative = _ensure_file(project, backtest_predictions, "backtest predictions")
    comparison_relative = _ensure_file(project, comparison_table, "model comparison")
    figure_entries = [
        {
            "path": _ensure_file(project, path, "figure"),
            "generated_by": "src/cumcm_lab/reporting/figures.py",
            "experiment_id": experiment_id,
        }
        for path in figures
    ]
    table_entries = [
        {
            "path": backtest_relative,
            "data_source": "provenance/data-manifest.json",
            "experiment_id": experiment_id,
        },
        {
            "path": comparison_relative,
            "data_source": backtest_relative,
            "experiment_id": experiment_id,
        },
        {
            "path": future_relative,
            "data_source": "provenance/data-manifest.json",
            "experiment_id": experiment_id,
        },
    ]
    for validation in validation_files:
        _ensure_file(project, validation, "validation evidence")
    primary = selection["primary_metric"]
    relative_improvement = float(selection["relative_improvement"])
    limitations = list(selection.get("risks", []))
    limitations.extend(
        [
            "未来预测是模型估计，不是已经发生的事实",
            "第一版闭环输出点预测，未自动生成预测区间",
            "自动模型选择不能替代对现实机制和结构突变的人工判断",
        ]
    )
    safe_metrics = {
        key: value for key, value in metrics.items() if value is None or isinstance(value, float)
    }
    question = {
        "result_type": "prediction",
        "selected_model": selected_model,
        "source_experiment": experiment_id,
        "hard_constraint_ids": list(reasoning_report.get("hard_constraint_ids", [])),
        "forecast_horizon": forecast_horizon,
        "feature_columns": feature_columns or [],
        "metrics": safe_metrics,
        "key_results": {
            "future_prediction_count": len(future_values),
            "first_future_prediction": float(future_values[0]),
            "last_future_prediction": float(future_values[-1]),
        },
        "baseline_comparison": {
            "baseline_model": selection["baseline_model"],
            "primary_metric": primary,
            "baseline_metric": float(selection["baseline_metric"]),
            "selected_metric": float(selection["selected_metric"]),
            "relative_improvement": relative_improvement,
        },
        "future_predictions_file": future_relative,
        "backtest_predictions_file": backtest_relative,
        "figures": figure_entries,
        "tables": table_entries,
        "conclusions": [
            {
                "text": (
                    f"{selected_model} 在相同时间顺序回测中的 {primary} 为 "
                    f"{float(selection['selected_metric']):.6g}；相对 "
                    f"{selection['baseline_model']} 的变化为 {relative_improvement:.2%}。"
                ),
                "supports": [
                    f"metrics.{primary}",
                    "baseline_comparison.relative_improvement",
                ],
            }
        ],
        "validation": [_relative(project, item) for item in validation_files],
        "limitations": limitations,
        "status": "validated",
    }
    manifest["questions"][question_id] = question
    manifest["project"]["updated_at"] = timestamp
    manifest.setdefault("change_log", []).append(
        {
            "timestamp": timestamp,
            "action": f"updated prediction result for {question_id}",
            "source_experiment": experiment_id,
        }
    )
    atomic_write_json(manifest_path, manifest)
    return manifest, backup


def update_optimization_manifest(
    *,
    project: Path,
    question_id: str,
    experiment_id: str,
    selected_model: str,
    task_type: str,
    objective_sense: str,
    solve_result: dict[str, Any],
    baseline_comparison: dict[str, Any],
    formulation_summary: dict[str, Any],
    feasibility: dict[str, Any],
    decision_variables: Path,
    constraint_checks: Path,
    comparison_table: Path,
    figures: list[Path],
    validation_files: list[Path],
    sensitivity_files: list[Path] | None = None,
    scenario_files: list[Path] | None = None,
    key_decisions: list[dict[str, Any]] | None = None,
    binding_constraints: list[dict[str, Any]] | None = None,
    limitations: list[str] | None = None,
) -> tuple[dict[str, Any], Path | None]:
    """Persist a validated optimization result without masking its solver status."""
    manifest_path = project / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Result manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("questions"), dict):
        raise ValueError("Result manifest has an invalid root contract.")
    _assert_manifest_contract(
        manifest,
        question_id=question_id,
        result_type="optimization",
    )
    reasoning_report = _require_modeling_reasoning_authority(
        project, question_id, experiment_id
    )

    existing = manifest["questions"].get(question_id)
    if existing is not None:
        existing_type = existing.get("result_type", "prediction")
        if existing_type != "optimization":
            raise ValueError(
                f"{question_id} already contains a {existing_type} result; "
                "refusing to overwrite it with optimization output."
            )

    timestamp = datetime.now(timezone.utc).isoformat()
    backup: Path | None = None
    if manifest["questions"] or manifest.get("change_log"):
        history = project / "outputs" / "history"
        history.mkdir(parents=True, exist_ok=True)
        safe_timestamp = timestamp.replace(":", "").replace("+", "_")
        backup = history / f"results-manifest-{safe_timestamp}-{experiment_id}.json"
        shutil.copy2(manifest_path, backup)

    decision_relative = _ensure_file(project, decision_variables, "decision-variable table")
    constraint_relative = _ensure_file(project, constraint_checks, "constraint-check table")
    comparison_relative = _ensure_file(project, comparison_table, "baseline comparison")
    sensitivity_relative = [
        _ensure_file(project, path, "sensitivity evidence")
        for path in (sensitivity_files or [])
    ]
    scenario_relative = [
        _ensure_file(project, path, "scenario evidence")
        for path in (scenario_files or [])
    ]
    validation_relative = [
        _ensure_file(project, path, "validation evidence") for path in validation_files
    ]
    figure_entries = [
        {
            "path": _ensure_file(project, path, "figure"),
            "generated_by": "src/cumcm_lab/reporting/optimization_outputs.py",
            "experiment_id": experiment_id,
        }
        for path in figures
    ]
    table_entries = [
        {
            "path": decision_relative,
            "data_source": f"experiments/runs/{experiment_id}/solver-result.json",
            "experiment_id": experiment_id,
        },
        {
            "path": constraint_relative,
            "data_source": decision_relative,
            "experiment_id": experiment_id,
        },
        {
            "path": comparison_relative,
            "data_source": f"experiments/runs/{experiment_id}/baseline-result.json",
            "experiment_id": experiment_id,
        },
    ]
    table_entries.extend(
        {
            "path": path,
            "data_source": f"experiments/runs/{experiment_id}/effective-config.json",
            "experiment_id": experiment_id,
        }
        for path in sensitivity_relative
    )
    table_entries.extend(
        {
            "path": path,
            "data_source": f"experiments/runs/{experiment_id}/effective-config.json",
            "experiment_id": experiment_id,
        }
        for path in scenario_relative
    )

    objective_value = solve_result.get("objective_value")
    solution_status = str(solve_result.get("status", "unknown"))
    if objective_value is None:
        raise ValueError("A manifest-ready optimization result needs an objective value.")
    if not solve_result.get("has_feasible_solution"):
        raise ValueError("Only independently feasible optimization results may enter the manifest.")
    if feasibility.get("feasible") is not True:
        raise ValueError("Independent feasibility evidence must pass before manifest update.")
    recalculated = feasibility.get("objective_value_recalculated")
    if not isinstance(recalculated, (int, float)) or isinstance(recalculated, bool):
        raise ValueError("Independent objective recalculation is required.")
    if not math.isclose(
        float(objective_value),
        float(recalculated),
        rel_tol=1e-7,
        abs_tol=1e-7,
    ):
        raise ValueError("Reported objective does not match independent recalculation.")
    if solve_result.get("proven_optimal") and solution_status != "optimal":
        raise ValueError("proven_optimal is only valid for normalized optimal status.")
    if solution_status == "time_limit" and solve_result.get("relative_gap") is None:
        raise ValueError("A time-limit result must record relative_gap.")
    solver_name = str(solve_result.get("solver_name", "unknown"))
    question = {
        "result_type": "optimization",
        "selected_model": selected_model,
        "source_experiment": experiment_id,
        "hard_constraint_ids": list(reasoning_report.get("hard_constraint_ids", [])),
        "task_type": task_type,
        "objective_sense": objective_sense,
        "objective_value": float(objective_value),
        "solver": {
            "requested": solve_result.get("requested_solver", "auto"),
            "used": solver_name,
            "version": solve_result.get("solver_version"),
            "raw_status": str(solve_result.get("raw_status", "")),
        },
        "solution_status": solution_status,
        "proven_optimal": bool(solve_result.get("proven_optimal", False)),
        "best_bound": solve_result.get("best_bound"),
        "absolute_gap": solve_result.get("absolute_gap"),
        "relative_gap": solve_result.get("relative_gap"),
        "runtime_seconds": float(solve_result.get("runtime_seconds", 0.0)),
        "formulation_summary": formulation_summary,
        "feasibility": feasibility,
        "decision_variables_file": decision_relative,
        "constraint_check_file": constraint_relative,
        "baseline_comparison": baseline_comparison,
        "key_decisions": list(key_decisions or []),
        "binding_constraints": list(binding_constraints or []),
        "sensitivity": sensitivity_relative,
        "scenarios": scenario_relative,
        "figures": figure_entries,
        "tables": table_entries,
        "conclusions": [
            {
                "text": (
                    f"{selected_model} produced a solution with normalized status "
                    f"{solution_status} and "
                    f"objective value {float(objective_value):.8g} using {solver_name}."
                ),
                "supports": [
                    "objective_value",
                    "solution_status",
                    "solver.used",
                    "constraint_check_file",
                ],
            }
        ],
        "validation": validation_relative,
        "limitations": list(limitations or []),
        "status": "validated",
    }
    manifest["questions"][question_id] = question
    manifest["project"]["updated_at"] = timestamp
    manifest.setdefault("change_log", []).append(
        {
            "timestamp": timestamp,
            "action": f"updated optimization result for {question_id}",
            "source_experiment": experiment_id,
        }
    )
    atomic_write_json(manifest_path, manifest)
    return manifest, backup


def _load_evaluation_warning_snapshot(
    *,
    project: Path,
    snapshot_file: Path,
    experiment_id: str,
    question_id: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Validate one immutable, experiment-scoped warning snapshot."""
    expected = (
        project
        / "experiments"
        / "runs"
        / experiment_id
        / "warnings-snapshot.json"
    )
    if snapshot_file.resolve() != expected.resolve():
        raise ValueError(
            "Evaluation warning snapshot must use "
            f"experiments/runs/{experiment_id}/warnings-snapshot.json."
        )
    relative = _ensure_file(project, snapshot_file, "evaluation warning snapshot")
    try:
        payload = json.loads(snapshot_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Evaluation warning snapshot contains invalid JSON.") from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("warnings"), list)
    ):
        raise ValueError("Evaluation warning snapshot has an invalid root contract.")
    records: list[dict[str, Any]] = []
    warning_ids: set[str] = set()
    for index, item in enumerate(payload["warnings"]):
        if not isinstance(item, dict):
            raise ValueError(
                f"Evaluation warning snapshot warnings[{index}] must be an object."
            )
        warning_id = item.get("warning_id")
        if not isinstance(warning_id, str) or not warning_id:
            raise ValueError(
                f"Evaluation warning snapshot warnings[{index}] lacks warning_id."
            )
        if warning_id in warning_ids:
            raise ValueError(
                f"Evaluation warning snapshot repeats warning_id {warning_id}."
            )
        warning_ids.add(warning_id)
        if item.get("experiment_id") != experiment_id:
            raise ValueError(
                f"Warning {warning_id} does not match source experiment {experiment_id}."
            )
        if item.get("question_id") != question_id:
            raise ValueError(
                f"Warning {warning_id} does not match question {question_id}."
            )
        if item.get("severity") not in {"information", "warning", "high"}:
            raise ValueError(f"Warning {warning_id} has an invalid severity.")
        if not isinstance(item.get("resolved"), bool):
            raise ValueError(f"Warning {warning_id} lacks a boolean resolved field.")
        records.append(dict(item))
    unresolved = [item for item in records if item["resolved"] is not True]
    high = [item for item in unresolved if item["severity"] == "high"]
    if high:
        raise ValueError(
            "Unresolved high-severity warnings block evaluation manifest update: "
            + ", ".join(
                str(item.get("code", item["warning_id"])) for item in high
            )
        )
    return relative, unresolved


def _load_statistics_warning_snapshot(
    *,
    project: Path,
    snapshot_file: Path,
    experiment_id: str,
    question_id: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Validate one immutable statistics warning snapshot."""
    expected = (
        project
        / "experiments"
        / "runs"
        / experiment_id
        / "warnings-snapshot.json"
    )
    if snapshot_file.resolve() != expected.resolve():
        raise ValueError(
            "Statistics warning snapshot must use "
            f"experiments/runs/{experiment_id}/warnings-snapshot.json."
        )
    relative = _ensure_file(project, snapshot_file, "statistics warning snapshot")
    try:
        payload = json.loads(snapshot_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Statistics warning snapshot contains invalid JSON.") from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("warnings"), list)
    ):
        raise ValueError("Statistics warning snapshot has an invalid root contract.")
    records: list[dict[str, Any]] = []
    warning_ids: set[str] = set()
    for index, item in enumerate(payload["warnings"]):
        if not isinstance(item, dict):
            raise ValueError(
                f"Statistics warning snapshot warnings[{index}] must be an object."
            )
        warning_id = item.get("warning_id")
        if not isinstance(warning_id, str) or not warning_id:
            raise ValueError(
                f"Statistics warning snapshot warnings[{index}] lacks warning_id."
            )
        if warning_id in warning_ids:
            raise ValueError(
                f"Statistics warning snapshot repeats warning_id {warning_id}."
            )
        warning_ids.add(warning_id)
        if item.get("experiment_id") != experiment_id:
            raise ValueError(
                f"Warning {warning_id} does not match source experiment {experiment_id}."
            )
        if item.get("question_id") != question_id:
            raise ValueError(
                f"Warning {warning_id} does not match question {question_id}."
            )
        if item.get("severity") not in {"information", "warning", "high"}:
            raise ValueError(f"Warning {warning_id} has an invalid severity.")
        if not isinstance(item.get("resolved"), bool):
            raise ValueError(f"Warning {warning_id} lacks a boolean resolved field.")
        records.append(dict(item))
    unresolved = [item for item in records if item["resolved"] is not True]
    high = [item for item in unresolved if item["severity"] == "high"]
    if high:
        raise ValueError(
            "Unresolved high-severity warnings block statistics manifest update: "
            + ", ".join(
                str(item.get("code", item["warning_id"])) for item in high
            )
        )
    return relative, unresolved


def update_evaluation_manifest(
    *,
    project: Path,
    question_id: str,
    experiment_id: str,
    task_type: str,
    task_purpose: str,
    indicator_summary: list[dict[str, Any]],
    preprocessing_summary: dict[str, Any],
    selected_weight_method: str,
    selected_evaluation_method: str,
    normalization_method: str,
    ahp_consistency_ratio: float | None,
    object_count: int,
    indicator_count: int,
    ranking_file: Path,
    score_file: Path,
    weight_file: Path,
    stability_file: Path,
    top_objects: list[dict[str, Any]],
    weights: dict[str, float],
    baseline_comparison: dict[str, Any],
    rank_stability: dict[str, Any],
    figures: list[Path],
    tables: list[Path],
    validation_files: list[Path],
    warning_snapshot_file: Path,
    conclusions: list[str],
    limitations: list[str],
    unresolved_warnings: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], Path | None]:
    """Persist a validated evaluation result without replacing another workflow."""
    manifest_path = project / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Result manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("questions"), dict):
        raise ValueError("Result manifest has an invalid root contract.")
    _assert_manifest_contract(
        manifest,
        question_id=question_id,
        result_type="evaluation",
    )
    reasoning_report = _require_modeling_reasoning_authority(
        project, question_id, experiment_id
    )
    existing = manifest["questions"].get(question_id)
    if existing is not None:
        existing_type = existing.get("result_type", "prediction")
        if existing_type != "evaluation":
            raise ValueError(
                f"{question_id} already contains a {existing_type} result; "
                "refusing to overwrite it with evaluation output."
            )

    supplied_warnings = (
        None if unresolved_warnings is None else list(unresolved_warnings)
    )
    if supplied_warnings is not None:
        high = [
            item
            for item in supplied_warnings
            if isinstance(item, dict)
            and item.get("severity") == "high"
            and item.get("resolved") is not True
        ]
        if high:
            raise ValueError(
                "Unresolved high-severity warnings block evaluation manifest update: "
                + ", ".join(
                    str(item.get("code", item.get("warning_id"))) for item in high
                )
            )
    snapshot_relative, warnings = _load_evaluation_warning_snapshot(
        project=project,
        snapshot_file=warning_snapshot_file,
        experiment_id=experiment_id,
        question_id=question_id,
    )
    if supplied_warnings is not None:
        supplied_ids = {
            item.get("warning_id")
            for item in supplied_warnings
            if isinstance(item, dict)
        }
        snapshot_ids = {item["warning_id"] for item in warnings}
        if supplied_ids != snapshot_ids or len(supplied_ids) != len(supplied_warnings):
            raise ValueError(
                "Unresolved warning list does not match the immutable warning snapshot."
            )
    if object_count < 1 or indicator_count < 1:
        raise ValueError("Evaluation manifest requires positive object and indicator counts.")
    if not weights:
        raise ValueError("Evaluation manifest requires non-empty weights.")
    converted_weights: dict[str, float] = {}
    for key, value in weights.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"Weight {key!r} must be numeric.")
        converted = float(value)
        if not math.isfinite(converted) or converted < 0:
            raise ValueError(f"Weight {key!r} must be finite and non-negative.")
        converted_weights[str(key)] = converted
    weight_sum = sum(converted_weights.values())
    if not math.isclose(weight_sum, 1.0, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError(f"Evaluation weights must sum to one; got {weight_sum:.12g}.")
    if not isinstance(baseline_comparison, dict) or not baseline_comparison:
        raise ValueError("Evaluation manifest requires an equal-weight baseline comparison.")
    required_stability = {"spearman", "kendall", "top_k_consistency"}
    if not isinstance(rank_stability, dict) or not required_stability.issubset(
        rank_stability
    ):
        raise ValueError(
            "Evaluation manifest requires Spearman, Kendall, and Top-K stability."
        )
    stability_iterations: dict[str, int] = {}
    for key in ("perturbation_iterations", "bootstrap_iterations"):
        value = rank_stability.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise ValueError(
                f"Evaluation rank_stability.{key} must be a non-negative integer."
            )
        stability_iterations[key] = value
    if not any(stability_iterations.values()):
        raise ValueError(
            "Evaluation validation requires weight perturbation or Bootstrap iterations."
        )

    timestamp = datetime.now(timezone.utc).isoformat()
    backup: Path | None = None
    if manifest["questions"] or manifest.get("change_log"):
        history = project / "outputs" / "history"
        history.mkdir(parents=True, exist_ok=True)
        safe_timestamp = timestamp.replace(":", "").replace("+", "_")
        backup = history / f"results-manifest-{safe_timestamp}-{experiment_id}.json"
        shutil.copy2(manifest_path, backup)

    ranking_relative = _ensure_file(project, ranking_file, "evaluation ranking")
    score_relative = _ensure_file(project, score_file, "evaluation scores")
    weight_relative = _ensure_file(project, weight_file, "evaluation weights")
    stability_relative = _ensure_file(project, stability_file, "rank stability")
    validation_paths = [*validation_files, warning_snapshot_file]
    validation_relative = list(dict.fromkeys(
        _ensure_file(project, path, "evaluation validation evidence")
        for path in validation_paths
    ))
    figure_entries = [
        {
            "path": _ensure_file(project, path, "evaluation figure"),
            "generated_by": "src/cumcm_lab/reporting/evaluation_outputs.py",
            "experiment_id": experiment_id,
        }
        for path in figures
    ]
    table_paths: list[Path] = []
    seen: set[Path] = set()
    for path in [ranking_file, score_file, weight_file, stability_file, *tables]:
        resolved = path.resolve()
        if resolved not in seen:
            table_paths.append(path)
            seen.add(resolved)
    table_entries = [
        {
            "path": _ensure_file(project, path, "evaluation table"),
            "data_source": f"experiments/runs/{experiment_id}/effective-config.json",
            "experiment_id": experiment_id,
        }
        for path in table_paths
    ]
    conclusion_entries = [
        {
            "text": text,
            "supports": [
                "top_objects",
                "selected_weight_method",
                "selected_evaluation_method",
                "rank_stability",
            ],
        }
        for text in conclusions
    ]
    question = {
        "result_type": "evaluation",
        "selected_model": f"{selected_weight_method}+{selected_evaluation_method}",
        "task_type": task_type,
        "task_purpose": task_purpose,
        "indicator_summary": list(indicator_summary),
        "preprocessing_summary": dict(preprocessing_summary),
        "selected_weight_method": selected_weight_method,
        "selected_evaluation_method": selected_evaluation_method,
        "normalization_method": normalization_method,
        "ahp_consistency_ratio": ahp_consistency_ratio,
        "source_experiment": experiment_id,
        "hard_constraint_ids": list(reasoning_report.get("hard_constraint_ids", [])),
        "object_count": int(object_count),
        "indicator_count": int(indicator_count),
        "ranking_file": ranking_relative,
        "score_file": score_relative,
        "weight_file": weight_relative,
        "stability_file": stability_relative,
        "top_objects": list(top_objects),
        "weights": converted_weights,
        "weight_sum": weight_sum,
        "baseline_comparison": baseline_comparison,
        "rank_stability": rank_stability,
        "warning_snapshot_file": snapshot_relative,
        "unresolved_warnings": warnings,
        "figures": figure_entries,
        "tables": table_entries,
        "conclusions": conclusion_entries,
        "validation": validation_relative,
        "limitations": list(limitations),
        "status": "validated",
    }
    manifest["questions"][question_id] = question
    manifest["project"]["updated_at"] = timestamp
    manifest.setdefault("change_log", []).append(
        {
            "timestamp": timestamp,
            "action": f"updated evaluation result for {question_id}",
            "source_experiment": experiment_id,
        }
    )
    atomic_write_json(manifest_path, manifest)
    return manifest, backup


def update_statistics_manifest(
    *,
    project: Path,
    question_id: str,
    experiment_id: str,
    analysis_objective: str,
    model_type: str,
    sample_size: int,
    outcome: str,
    predictors: list[str],
    controls: list[str],
    coefficients_file: Path,
    diagnostics_file: Path,
    model_comparison_file: Path,
    hypothesis_results_file: Path,
    effect_sizes_file: Path,
    primary_results: dict[str, Any],
    validation: dict[str, Any],
    robustness: dict[str, Any],
    figures: list[Path],
    tables: list[Path],
    conclusions: list[str | dict[str, Any]],
    limitations: list[str],
    warning_snapshot_file: Path,
    unresolved_warnings: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], Path | None]:
    """Persist one validated statistical result with immutable warning evidence."""
    manifest_path = project / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Result manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("questions"), dict):
        raise ValueError("Result manifest has an invalid root contract.")
    _assert_manifest_contract(
        manifest,
        question_id=question_id,
        result_type="statistics",
    )
    reasoning_report = _require_modeling_reasoning_authority(
        project, question_id, experiment_id, selected_model=model_type
    )
    existing = manifest["questions"].get(question_id)
    if existing is not None:
        existing_type = existing.get("result_type", "prediction")
        if existing_type != "statistics":
            raise ValueError(
                f"{question_id} already contains a {existing_type} result; "
                "refusing to overwrite it with statistics output."
            )

    if not isinstance(analysis_objective, str) or not analysis_objective.strip():
        raise ValueError("Statistics analysis_objective must be a non-empty string.")
    if not isinstance(model_type, str) or not model_type.strip():
        raise ValueError("Statistics model_type must be a non-empty string.")
    if (
        not isinstance(sample_size, int)
        or isinstance(sample_size, bool)
        or sample_size < 1
    ):
        raise ValueError("Statistics sample_size must be a positive integer.")
    if not isinstance(outcome, str) or not outcome.strip():
        raise ValueError("Statistics outcome must be a non-empty string.")
    for label, values in (("predictors", predictors), ("controls", controls)):
        if not isinstance(values, list) or any(
            not isinstance(item, str) or not item.strip() for item in values
        ):
            raise ValueError(f"Statistics {label} must be an array of non-empty strings.")
    for label, values in (
        ("figures", figures),
        ("tables", tables),
        ("conclusions", conclusions),
        ("limitations", limitations),
    ):
        if not isinstance(values, list):
            raise ValueError(f"Statistics {label} must be an array.")
    for label, value in (
        ("primary_results", primary_results),
        ("validation", validation),
        ("robustness", robustness),
    ):
        if not isinstance(value, dict) or not value:
            raise ValueError(f"Statistics {label} must be a non-empty object.")
    for label, value in (
        ("primary_results", primary_results),
        ("validation", validation),
        ("robustness", robustness),
    ):
        try:
            json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Statistics {label} must contain finite JSON values.") from exc
    if validation.get("status") != "passed":
        raise ValueError(
            "Statistics validated result requires validation.status='passed'."
        )
    validation_gates = validation.get("gates")
    if not isinstance(validation_gates, dict):
        raise ValueError("Statistics validation.gates must be an object.")
    gate_names = set(validation_gates)
    if gate_names != STATISTICS_VALIDATION_GATES:
        missing = sorted(STATISTICS_VALIDATION_GATES - gate_names)
        unexpected = sorted(gate_names - STATISTICS_VALIDATION_GATES)
        raise ValueError(
            "Statistics validation.gates does not match the registered gate set; "
            f"missing={missing}, unexpected={unexpected}."
        )
    failed_gates = sorted(
        name for name, passed in validation_gates.items() if passed is not True
    )
    if failed_gates:
        raise ValueError(
            "Statistics validated result contains failed validation gate(s): "
            + ", ".join(failed_gates)
        )
    if not isinstance(validation.get("details"), dict):
        raise ValueError("Statistics validation.details must be an object.")

    supplied_warnings = (
        None if unresolved_warnings is None else list(unresolved_warnings)
    )
    if supplied_warnings is not None:
        high = [
            item
            for item in supplied_warnings
            if isinstance(item, dict)
            and item.get("severity") == "high"
            and item.get("resolved") is not True
        ]
        if high:
            raise ValueError(
                "Unresolved high-severity warnings block statistics manifest update: "
                + ", ".join(
                    str(item.get("code", item.get("warning_id"))) for item in high
                )
            )
    snapshot_relative, warnings = _load_statistics_warning_snapshot(
        project=project,
        snapshot_file=warning_snapshot_file,
        experiment_id=experiment_id,
        question_id=question_id,
    )
    if supplied_warnings is not None:
        supplied_ids = {
            item.get("warning_id")
            for item in supplied_warnings
            if isinstance(item, dict)
        }
        snapshot_ids = {item["warning_id"] for item in warnings}
        if supplied_ids != snapshot_ids or len(supplied_ids) != len(supplied_warnings):
            raise ValueError(
                "Unresolved warning list does not match the immutable warning snapshot."
            )

    coefficients_relative = _ensure_file(
        project,
        coefficients_file,
        "statistics coefficients",
    )
    diagnostics_relative = _ensure_file(
        project,
        diagnostics_file,
        "statistics diagnostics",
    )
    comparison_relative = _ensure_file(
        project,
        model_comparison_file,
        "statistics model comparison",
    )
    hypothesis_relative = _ensure_file(
        project,
        hypothesis_results_file,
        "statistics hypothesis results",
    )
    effects_relative = _ensure_file(
        project,
        effect_sizes_file,
        "statistics effect sizes",
    )
    provenance_relative = _ensure_file(
        project,
        project / "provenance" / "data-manifest.json",
        "statistics data manifest",
    )
    figure_entries = [
        {
            "path": _ensure_file(project, path, "statistics figure"),
            "generated_by": "src/cumcm_lab/reporting/statistics_outputs.py",
            "experiment_id": experiment_id,
        }
        for path in figures
    ]
    table_paths: list[Path] = []
    seen: set[Path] = set()
    for path in [
        coefficients_file,
        diagnostics_file,
        model_comparison_file,
        hypothesis_results_file,
        effect_sizes_file,
        *tables,
    ]:
        resolved = path.resolve()
        if resolved not in seen:
            _ensure_file(project, path, "statistics table")
            table_paths.append(path)
            seen.add(resolved)
    table_entries = [
        {
            "path": _relative(project, path),
            "data_source": provenance_relative,
            "experiment_id": experiment_id,
        }
        for path in table_paths
    ]
    conclusion_entries: list[dict[str, Any]] = []
    for index, item in enumerate(conclusions):
        if isinstance(item, str):
            if not item.strip():
                raise ValueError(
                    f"Statistics conclusions[{index}] must not be empty."
                )
            conclusion_entries.append(
                {
                    "text": item,
                    "supports": [
                        "primary_results",
                        "validation",
                        "robustness",
                    ],
                }
            )
            continue
        if not isinstance(item, dict):
            raise ValueError(
                f"Statistics conclusions[{index}] must be a string or object."
            )
        text = item.get("text")
        supports = item.get("supports")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(
                f"Statistics conclusions[{index}].text must be non-empty."
            )
        if not isinstance(supports, list) or not supports or any(
            not isinstance(support, str) or not support
            for support in supports
        ):
            raise ValueError(
                f"Statistics conclusions[{index}].supports must be non-empty strings."
            )
        conclusion_entries.append({"text": text, "supports": list(supports)})
    if not conclusion_entries:
        raise ValueError("Statistics manifest requires at least one conclusion.")
    if any(not isinstance(item, str) or not item.strip() for item in limitations):
        raise ValueError("Statistics limitations must contain non-empty strings.")

    question = {
        "result_type": "statistics",
        "selected_model": model_type,
        "source_experiment": experiment_id,
        "hard_constraint_ids": list(reasoning_report.get("hard_constraint_ids", [])),
        "analysis_objective": analysis_objective,
        "model_type": model_type,
        "sample_size": sample_size,
        "outcome": outcome,
        "predictors": list(predictors),
        "controls": list(controls),
        "coefficients_file": coefficients_relative,
        "diagnostics_file": diagnostics_relative,
        "model_comparison_file": comparison_relative,
        "hypothesis_results_file": hypothesis_relative,
        "effect_sizes_file": effects_relative,
        "primary_results": dict(primary_results),
        "validation": dict(validation),
        "robustness": dict(robustness),
        "warning_snapshot_file": snapshot_relative,
        "unresolved_warnings": warnings,
        "figures": figure_entries,
        "tables": table_entries,
        "conclusions": conclusion_entries,
        "limitations": list(limitations),
        "status": "validated",
    }
    for index, conclusion in enumerate(conclusion_entries):
        for support in conclusion["supports"]:
            current: Any = question
            for part in support.split("."):
                if not isinstance(current, dict) or part not in current:
                    raise ValueError(
                        f"Statistics conclusions[{index}] references missing "
                        f"support {support!r}."
                    )
                current = current[part]

    timestamp = datetime.now(timezone.utc).isoformat()
    backup: Path | None = None
    if manifest["questions"] or manifest.get("change_log"):
        history = project / "outputs" / "history"
        history.mkdir(parents=True, exist_ok=True)
        safe_timestamp = timestamp.replace(":", "").replace("+", "_")
        backup = history / f"results-manifest-{safe_timestamp}-{experiment_id}.json"
        shutil.copy2(manifest_path, backup)
    manifest["questions"][question_id] = question
    manifest["project"]["updated_at"] = timestamp
    manifest.setdefault("change_log", []).append(
        {
            "timestamp": timestamp,
            "action": f"updated statistics result for {question_id}",
            "source_experiment": experiment_id,
        }
    )
    atomic_write_json(manifest_path, manifest)
    return manifest, backup
