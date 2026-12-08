"""Persist validated statistics evidence, paper fragments, state, and history."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from ..experiments.manifest import update_statistics_manifest
from ..experiments.state import advance_state
from ..io.tabular import atomic_write_json
from ..reporting.paper_renderer import render_statistics_fragments
from ..reporting.statistics_outputs import generate_statistics_figures
from ..reasoning import build_minimal_reasoning_contract, write_reasoning_contract
from ..workflows.failures import ValidationGateError
from ._workflow_context import (
    StatisticsRunSummary,
    WorkflowContext,
    clean_json,
    experiment_detail,
    output_record,
    register_warning,
    relative,
    write_text,
    write_warning_snapshot,
)
from ._workflow_inputs import PreparedStatisticsData
from .validation import StatisticsValidation, validate_statistics_evidence
from .workflows import StatisticsEvidence


def _write_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> Path:
    """Write strict JSON-safe evidence and reject empty placeholder outputs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_rows = clean_json(list(rows))
    if not safe_rows:
        raise ValueError(
            f"Refusing to create a placeholder statistics table: {path.name}"
        )
    pd.DataFrame(safe_rows).to_csv(path, index=False, encoding="utf-8")
    return path


def _append_artifact(
    context: WorkflowContext,
    path: Path,
    kind: str,
) -> None:
    resolved = path.resolve()
    if not any(existing.resolve() == resolved for existing, _ in context.artifacts):
        context.artifacts.append((path, kind))


def _deduplicated_artifacts(
    artifacts: Iterable[tuple[Path, str]],
) -> list[tuple[Path, str]]:
    result: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for path, kind in artifacts:
        resolved = path.resolve()
        if resolved not in seen and path.exists():
            seen.add(resolved)
            result.append((path, kind))
    return result


def _write_method_tables(
    context: WorkflowContext,
    evidence: StatisticsEvidence,
) -> tuple[dict[str, Path], list[Path]]:
    table_directory = context.project / "outputs" / "tables"
    prefix = context.prefix
    core = {
        "coefficients": _write_rows(
            table_directory / f"{prefix}-coefficients.csv",
            evidence.coefficient_rows,
        ),
        "diagnostics": _write_rows(
            table_directory / f"{prefix}-diagnostics.csv",
            evidence.diagnostic_rows,
        ),
        "model_comparison": _write_rows(
            table_directory / f"{prefix}-model-comparison.csv",
            evidence.model_comparison_rows,
        ),
        "hypothesis_results": _write_rows(
            table_directory / f"{prefix}-hypothesis-results.csv",
            evidence.hypothesis_rows,
        ),
        "effect_sizes": _write_rows(
            table_directory / f"{prefix}-effect-sizes.csv",
            evidence.effect_size_rows,
        ),
    }
    optional_rows = {
        "correlations": evidence.correlation_rows,
        "vif": evidence.vif_rows,
        "regularization-path": evidence.regularization_path_rows,
        "validation-predictions": evidence.prediction_rows,
        "bootstrap": evidence.bootstrap_rows,
    }
    additional: list[Path] = []
    for label, rows in optional_rows.items():
        if rows:
            additional.append(
                _write_rows(
                    table_directory / f"{prefix}-{label}.csv",
                    rows,
                )
            )
    for path in [*core.values(), *additional]:
        _append_artifact(context, path, "table")
    return core, additional


def _outcome_name(context: WorkflowContext) -> str:
    analysis = context.config["analysis"]
    if analysis.get("outcome"):
        return str(analysis["outcome"])
    paired = analysis.get("paired_columns", [])
    if len(paired) == 2:
        return f"{paired[0]}_vs_{paired[1]}"
    predictors = analysis.get("predictors", [])
    if predictors:
        return "_and_".join(str(item) for item in predictors[:2])
    return "descriptive_summary"


def _validation_report(
    context: WorkflowContext,
    validation: StatisticsValidation,
) -> tuple[Path, Path]:
    json_path = (
        context.project
        / "analysis"
        / f"{context.prefix}-statistics-validation.json"
    )
    markdown_path = (
        context.project
        / "analysis"
        / f"{context.prefix}-statistics-validation.md"
    )
    atomic_write_json(json_path, clean_json(validation.to_dict()))
    lines = [
        "# 统计建模验证",
        "",
        f"- 实验：`{context.experiment_id}`",
        f"- 任务：`{context.config['task']['type']}`",
        f"- 总体状态：`{'passed' if validation.passed else 'failed'}`",
        "",
        "## 证据门",
        "",
        *[
            f"- `{name}`：{'通过' if passed else '失败'}"
            for name, passed in validation.gates.items()
        ],
        "",
        "> 局部论文片段生成不会把项目推进到 PAPER_DRAFTED。",
    ]
    if context.synthetic:
        lines.extend(
            ["", "> 基于合成测试数据的工程验证结果，不代表真实赛题表现。"]
        )
    write_text(markdown_path, "\n".join(lines))
    _append_artifact(context, json_path, "log")
    _append_artifact(context, markdown_path, "log")
    return json_path, markdown_path


def _multicollinearity_report(
    context: WorkflowContext,
    evidence: StatisticsEvidence,
) -> Path | None:
    """Persist the required human-readable VIF and spectral diagnosis."""
    if not evidence.vif_rows:
        return None
    path = (
        context.project
        / "analysis"
        / f"{context.prefix}-multicollinearity.md"
    )
    condition_number = evidence.diagnostic_payload.get("condition_number")
    near_dependence = evidence.diagnostic_payload.get(
        "near_linear_dependence"
    )
    lines = [
        "# 多重共线性诊断",
        "",
        f"- 实验：`{context.experiment_id}`",
        f"- 问题：`{context.question_id}`",
        f"- 条件数：`{condition_number if condition_number is not None else '见诊断 JSON'}`",
        f"- 近线性依赖：`{near_dependence if near_dependence is not None else '见诊断 JSON'}`",
        "",
        "| 变量 | VIF | 容忍度 |",
        "| --- | ---: | ---: |",
        *[
            (
                f"| {row.get('feature', row.get('term', ''))} "
                f"| {row.get('vif', '')} | {row.get('tolerance', '')} |"
            )
            for row in evidence.vif_rows
        ],
        "",
        "高共线性会削弱单个系数的稳定性，但不必然同等程度损害整体预测。",
        "不得仅凭 VIF 自动删除变量；应结合题意、机制、稳健性结果与变量定义判断。",
        "Ridge 可作为稳定化方法，变量删除不是唯一处理方式。",
    ]
    if context.synthetic:
        lines.extend(
            [
                "",
                "> 基于合成测试数据的工程验证结果，不代表真实赛题表现。",
            ]
        )
    write_text(path, "\n".join(lines))
    _append_artifact(context, path, "log")
    return path


def _copy_run_evidence(
    context: WorkflowContext,
    paths: Sequence[Path],
) -> list[Path]:
    """Preserve mutable workspace evidence inside the immutable run directory."""
    destination = context.run_directory / "evidence"
    destination.mkdir(parents=True, exist_ok=True)
    snapshots: list[Path] = []
    for source in paths:
        if not source.is_file():
            continue
        target = destination / source.name
        if target.exists():
            if target.read_bytes() != source.read_bytes():
                raise FileExistsError(
                    f"Refusing to replace immutable run evidence: {target}"
                )
        else:
            shutil.copy2(source, target)
        snapshots.append(target)
        _append_artifact(context, target, "log")
    return snapshots


def _statistics_publication_targets(context: WorkflowContext) -> list[Path]:
    """Return every shared paper/review path that a statistics run publishes."""
    question_id = context.question_id
    generated = context.project / "paper" / "generated"
    targets = [
        generated / f"{question_id}-statistics-{section}.md"
        for section in (
            "data",
            "descriptive",
            "method",
            "results",
            "diagnostics",
            "robustness",
            "limitations",
        )
    ]
    targets.append(
        context.project / "review" / f"{question_id}-statistics-review.md"
    )
    return targets


def _snapshot_publication_targets(context: WorkflowContext) -> None:
    """Capture exact pre-run bytes before publishing shared paper artifacts."""
    if context.published_file_backups:
        raise RuntimeError("Statistics publication targets were already snapshotted.")
    context.published_file_backups = {
        path: path.read_bytes() if path.is_file() else None
        for path in _statistics_publication_targets(context)
    }


def finalize_statistics_success(
    context: WorkflowContext,
    data: PreparedStatisticsData,
    evidence: StatisticsEvidence,
) -> StatisticsRunSummary:
    """Persist only evidence that passes task-matched validation gates."""
    project = context.project
    config = context.config
    core, additional_tables = _write_method_tables(context, evidence)
    diagnostic_payload_path = (
        project / "analysis" / f"{context.prefix}-diagnostics.json"
    )
    atomic_write_json(
        diagnostic_payload_path,
        clean_json(evidence.diagnostic_payload),
    )
    _append_artifact(context, diagnostic_payload_path, "log")
    multicollinearity_path = _multicollinearity_report(context, evidence)

    outcome = config["analysis"].get("outcome")
    figure_coefficients = [
        row
        for row in evidence.coefficient_rows
        if all(
            row.get(field) is not None
            for field in ("estimate", "ci_lower", "ci_upper")
        )
    ]
    figure_paths = generate_statistics_figures(
        output_directory=project / "outputs" / "figures",
        prefix=context.prefix,
        frame=data.analysis_frame,
        outcome=str(outcome) if outcome else None,
        predictors=config["analysis"].get("predictors", []),
        group=config["analysis"].get("group"),
        coefficients=figure_coefficients,
        diagnostics=evidence.diagnostic_payload,
        regularization_path=evidence.regularization_path_rows,
        binary_truth=evidence.binary_truth,
        binary_probability=evidence.binary_probability,
        classification_threshold=float(
            config["models"]["classification_threshold"]
        ),
        bootstrap_values=evidence.bootstrap_values,
        model_comparison=evidence.model_comparison_rows,
    )
    for path in figure_paths:
        _append_artifact(context, path, "figure")

    registered_paths = [
        relative(project, path)
        for path in [
            *core.values(),
            *additional_tables,
            diagnostic_payload_path,
            *(
                [multicollinearity_path]
                if multicollinearity_path is not None
                else []
            ),
            *figure_paths,
        ]
        if path.is_file()
    ]
    unresolved_high = context.warning_registry.unresolved_high(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
    )
    flags = evidence.validation_flags
    validation = validate_statistics_evidence(
        task_type=evidence.task_type,
        baseline_present=bool(flags.get("baseline_present")),
        interval_present=bool(flags.get("interval_present")),
        effect_size_present=bool(flags.get("effect_size_present")),
        diagnostics_present=bool(flags.get("diagnostics_present")),
        multicollinearity_checked=bool(
            flags.get("multicollinearity_checked")
        ),
        sample_out_validation=bool(flags.get("sample_out_validation")),
        robustness_present=bool(flags.get("robustness_present")),
        multiple_testing_required=bool(
            flags.get("multiple_testing_required")
        ),
        multiple_testing_completed=bool(
            flags.get("multiple_testing_completed")
        ),
        unresolved_high_count=len(unresolved_high),
        artifact_paths=registered_paths,
    )
    validation_json, validation_md = _validation_report(context, validation)
    if not validation.passed:
        failed = [name for name, passed in validation.gates.items() if not passed]
        register_warning(
            context,
            stage="validation",
            category="evidence_gate",
            code="STATISTICS_VALIDATION_GATE_FAILED",
            message="Failed validation gate(s): " + ", ".join(failed),
            severity="high",
            source_function="finalize_statistics_success",
        )
        write_warning_snapshot(context)
        raise ValidationGateError(
            "Statistics validation failed: " + ", ".join(failed)
        )

    context.warning_registry.assert_no_unresolved_high(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
    )
    warning_snapshot = write_warning_snapshot(context)
    snapshot_document = json.loads(warning_snapshot.read_text(encoding="utf-8"))
    warning_records = [
        dict(item)
        for item in snapshot_document.get("warnings", [])
        if isinstance(item, dict)
    ]
    unresolved_warnings = [
        item for item in warning_records if item.get("resolved") is not True
    ]
    limitations = [
        "结论仅适用于当前样本、变量定义、预先指定模型和验证范围。",
        "观察性关联、调整后关联和预测关系均不自动构成因果效应。",
        "p 值需与效应量、置信区间、诊断和稳健性证据联合解释。",
    ]
    if context.synthetic:
        limitations.append(
            "本结果基于合成测试数据，仅用于验证工程闭环，不代表真实竞赛数据表现。"
        )
    limitations.extend(
        str(item["message"])
        for item in unresolved_warnings
        if item.get("message")
    )
    conclusions = [
        {
            "text": (
                f"实验 {context.experiment_id} 以 {evidence.selected_model} "
                "完成预先指定的统计分析；结论强度限定为关联、预测或组间差异。"
            ),
            "supports": ["primary_results", "validation", "robustness"],
        }
    ]
    run_evidence_paths = _copy_run_evidence(
        context,
        [
            data.audit_json,
            data.audit_md,
            data.descriptive_path,
            data.missingness_path,
            data.task_json,
            data.task_md,
            data.selection_json,
            data.selection_md,
            validation_json,
            validation_md,
            diagnostic_payload_path,
            *(
                [context.data_manifest_path]
                if context.data_manifest_path is not None
                else []
            ),
        ],
    )
    evidence_by_name = {path.name: path for path in run_evidence_paths}
    all_tables = [
        evidence_by_name[data.descriptive_path.name],
        evidence_by_name[data.missingness_path.name],
        *core.values(),
        *additional_tables,
        *(
            [multicollinearity_path]
            if multicollinearity_path is not None
            else []
        ),
    ]
    descriptive_task = evidence.task_type == "descriptive"
    model_class = "PARAMETER_ESTIMATION" if descriptive_task else "ASSOCIATIONAL"
    capability = "PARAMETER_ESTIMATION" if descriptive_task else "ASSOCIATION"
    configured_candidates = list(
        dict.fromkeys(
            str(item)
            for item in [
                *config["models"].get("baseline", []),
                *config["models"].get("candidates", []),
            ]
        )
    )
    baseline_model_id = (
        str(config["models"]["baseline"][0])
        if config["models"].get("baseline")
        else None
    )
    validation_methods = [
        name.upper()
        for name, passed in validation.gates.items()
        if passed
    ]
    reasoning_contract = build_minimal_reasoning_contract(
        question_id=context.question_id,
        source_experiment=context.experiment_id,
        problem_type="STATISTICS",
        required_capability=capability,
        objective_statement=str(config["task"]["objective"]),
        objective_source_ref=context.config_relative,
        objective_model_mapping="registered-statistical-results",
        selected_model_id=evidence.selected_model,
        model_class=model_class,
        candidate_model_ids=configured_candidates,
        baseline_model_id=baseline_model_id,
        selection_evidence_refs=[
            relative(project, data.selection_json),
            relative(project, core["model_comparison"]),
        ],
        validation_methods=validation_methods,
        validation_evidence_refs=[
            relative(project, validation_json),
            relative(project, core["diagnostics"]),
            relative(project, core["model_comparison"]),
            relative(project, core["hypothesis_results"]),
        ],
        interpretation_statement=(
            "the registered analysis objective, samples, variable roles, hypotheses, "
            "and model candidates define the statistical task"
        ),
        interpretation_evidence_refs=[
            context.config_relative,
            relative(project, data.task_json),
            relative(project, data.hypotheses_path),
        ],
        data_requirements=list(
            dict.fromkeys(
                [
                    _outcome_name(context),
                    *config["analysis"].get("predictors", []),
                    *config["analysis"].get("controls", []),
                ]
            )
        ),
    )
    reasoning_path = write_reasoning_contract(project, reasoning_contract)
    context.reasoning_changed = True
    _append_artifact(context, reasoning_path, "other")
    update_statistics_manifest(
        project=project,
        question_id=context.question_id,
        experiment_id=context.experiment_id,
        analysis_objective=config["task"]["objective"],
        model_type=evidence.selected_model,
        sample_size=int(context.sample_size or len(data.analysis_frame)),
        outcome=_outcome_name(context),
        predictors=list(config["analysis"].get("predictors", [])),
        controls=list(config["analysis"].get("controls", [])),
        coefficients_file=core["coefficients"],
        diagnostics_file=core["diagnostics"],
        model_comparison_file=core["model_comparison"],
        hypothesis_results_file=core["hypothesis_results"],
        effect_sizes_file=core["effect_sizes"],
        primary_results=clean_json(evidence.primary_results),
        validation=clean_json(validation.to_dict()),
        robustness=clean_json(evidence.robustness),
        figures=figure_paths,
        tables=all_tables,
        conclusions=conclusions,
        limitations=list(dict.fromkeys(limitations)),
        warning_snapshot_file=warning_snapshot,
        unresolved_warnings=unresolved_warnings,
    )
    context.manifest_changed = True

    paper_snapshot_paths: list[Path] = []
    if config["output"].get("render_paper", True):
        _snapshot_publication_targets(context)
        context.paper_paths = render_statistics_fragments(
            manifest_path=context.manifest_path,
            question_id=context.question_id,
            output_directory=project / "paper" / "generated",
            review_directory=project / "review",
            warnings_path=warning_snapshot,
            synthetic=context.synthetic,
        )
        for path in context.paper_paths:
            _append_artifact(
                context,
                path,
                "log" if path.parent.name == "review" else "other",
            )
        paper_snapshot_directory = context.run_directory / "paper-snapshot"
        paper_snapshot_directory.mkdir(parents=True, exist_ok=True)
        for source in context.paper_paths:
            target = paper_snapshot_directory / source.name
            shutil.copy2(source, target)
            paper_snapshot_paths.append(target)
            _append_artifact(context, target, "other")

    evidence_by_state = {
        "PROBLEM_PARSED": [
            relative(project, data.task_json),
            relative(project, data.task_md),
            context.config_relative,
            relative(project, data.hypotheses_path),
        ],
        "DATA_AUDITED": [
            relative(project, data.audit_json),
            relative(project, data.audit_md),
            relative(project, data.descriptive_path),
            relative(project, data.missingness_path),
            relative(project, context.data_manifest_path),
        ],
        "BASELINE_READY": [relative(project, core["model_comparison"])],
        "MODEL_SELECTED": [
            relative(project, data.selection_json),
            relative(project, data.selection_md),
            relative(project, core["hypothesis_results"]),
        ],
        "IMPLEMENTED": [
            relative(project, context.run_directory / "effective-config.json"),
            *[relative(project, path) for path in core.values()],
            *[relative(project, path) for path in figure_paths],
            relative(project, warning_snapshot),
            relative(project, reasoning_path),
        ],
        "VALIDATED": [
            relative(project, validation_json),
            relative(project, validation_md),
            relative(project, diagnostic_payload_path),
            *(
                [relative(project, multicollinearity_path)]
                if multicollinearity_path is not None
                else []
            ),
            relative(project, context.manifest_path),
            relative(project, warning_snapshot),
        ],
    }
    project_state = (
        advance_state(
            project=project,
            target="VALIDATED",
            evidence=evidence_by_state,
            actor="cumcm_lab.statistics.pipeline",
            reason=(
                "Statistics pipeline completed audit, baseline, inference, "
                "effect-size, interval, diagnostic, robustness, warning, "
                "provenance, and result-manifest gates."
            ),
        )
        if config["output"].get("update_state", True)
        else json.loads(context.state_path.read_text(encoding="utf-8"))[
            "current_state"
        ]
    )
    context.state_changed = context.state_path.read_bytes() != context.state_before

    run_summary_path = context.run_directory / "run-summary.json"
    atomic_write_json(
        run_summary_path,
        clean_json(
            {
                "status": "succeeded",
                "experiment_id": context.experiment_id,
                "question_id": context.question_id,
                "task_type": evidence.task_type,
                "selected_model": evidence.selected_model,
                "baseline_type": evidence.baseline_type,
                "estimation_method": evidence.estimation_method,
                "sample_size": int(
                    context.sample_size or len(data.analysis_frame)
                ),
                "primary_results": evidence.primary_results,
                "validation": validation.to_dict(),
                "robustness": evidence.robustness,
                "project_state": project_state,
                "manifest": relative(project, context.manifest_path),
                "paper_paths": [
                    relative(project, path)
                    for path in (
                        paper_snapshot_paths
                        if paper_snapshot_paths
                        else context.paper_paths
                    )
                ],
                "warning_snapshot_file": relative(project, warning_snapshot),
                "unresolved_warnings": unresolved_warnings,
                "synthetic_engineering_validation": context.synthetic,
            }
        ),
    )
    _append_artifact(context, run_summary_path, "log")
    _append_artifact(
        context,
        context.run_directory / "experiment.json",
        "log",
    )
    output_files = [
        output_record(project, path, kind)
        for path, kind in _deduplicated_artifacts(context.artifacts)
    ]
    detail = experiment_detail(
        context,
        status="succeeded",
        output_files=output_files,
        decision_reason=evidence.decision_reason,
        warning_records=warning_records,
        project_state=project_state,
    )
    context.registry.write_detail(context.run_directory, clean_json(detail))
    context.registry.update(
        context.experiment_id,
        status="succeeded",
        model_name=evidence.selected_model,
        data_version=context.data_hash,
        metrics=clean_json(context.metrics),
        output_files=output_files,
        selected_for_paper=True,
        decision_reason=evidence.decision_reason,
        notes=(
            f"configuration_hash={context.configuration_hash}; "
            f"state={project_state}; synthetic={context.synthetic}"
        ),
    )
    return StatisticsRunSummary(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
        task_type=evidence.task_type,
        selected_model=evidence.selected_model,
        sample_size=int(context.sample_size or len(data.analysis_frame)),
        project_state=project_state,
        manifest_path=context.manifest_path,
        paper_paths=tuple(context.paper_paths),
        warning_count=len(warning_records),
        unresolved_warning_count=len(unresolved_warnings),
        primary_results=clean_json(evidence.primary_results),
    )


__all__ = ["finalize_statistics_success"]
