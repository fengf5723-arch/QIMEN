"""Figures, manifest, paper, state, experiment completion, and failure rollback."""

from __future__ import annotations

import json
import traceback
from typing import Any

import numpy as np

from ..experiments.manifest import update_evaluation_manifest
from ..experiments.state import advance_state
from ..io.tabular import atomic_write_json
from ..reporting.evaluation_outputs import generate_evaluation_figures
from ..reporting.paper_renderer import render_evaluation_fragments
from ..reasoning import (
    build_minimal_reasoning_contract,
    restore_reasoning_contract,
    write_reasoning_contract,
)
from ._workflow_context import (
    EvaluationPipelineError,
    EvaluationRunSummary,
    WorkflowContext,
    clean_json,
    experiment_detail,
    output_record,
    relative,
    write_markdown,
    write_warning_snapshot,
)
from ._workflow_inputs import PreparedData
from ._workflow_methods import MethodEvidence
from ._workflow_stability import StabilityEvidence
from ._workflow_weights import WeightEvidence
from .ahp import AHPConsistencyError
from .topsis import TOPSISResult


def finalize_success(
    context: WorkflowContext,
    data: PreparedData,
    weights: WeightEvidence,
    methods: MethodEvidence,
    stability: StabilityEvidence,
) -> EvaluationRunSummary:
    """Persist only fully validated evaluation evidence and finish the run."""
    project = context.project
    config = context.config
    selected_topsis = (
        methods.selected_result
        if isinstance(methods.selected_result, TOPSISResult)
        else None
    )
    fuzzy_membership = (
        np.vstack([item.membership for item in methods.fuzzy_results])
        if methods.fuzzy_results is not None
        else None
    )
    figure_paths = generate_evaluation_figures(
        output_directory=project / "outputs" / "figures",
        prefix=context.prefix,
        object_names=data.object_names,
        indicator_names=data.indicator_names,
        raw_matrix=data.raw_numeric,
        normalized_matrix=data.normalized.values,
        weights=weights.selected.weights,
        scores=methods.selected_scores,
        method_rankings=methods.method_rankings,
        stability_rows=stability.rank_stability_rows,
        topsis_closeness=(
            selected_topsis.closeness if selected_topsis is not None else None
        ),
        pca_details=(
            methods.pca_result.to_dict() if methods.pca_result is not None else None
        ),
        fuzzy_membership=fuzzy_membership,
        fuzzy_grades=(
            [str(item) for item in methods.fuzzy_config["grades"]]
            if methods.fuzzy_results is not None
            else None
        ),
    )
    context.artifacts.extend((path, "figure") for path in figure_paths)

    snapshot = json.loads(
        stability.warning_snapshot_path.read_text(encoding="utf-8")
    )
    warning_records = [
        dict(item)
        for item in snapshot.get("warnings", [])
        if isinstance(item, dict)
    ]
    unresolved_warnings = [
        item for item in warning_records if item.get("resolved") is not True
    ]
    top_indices = np.argsort(methods.selected_ranks, kind="stable")[: stability.top_k]
    top_objects = [
        {
            "object_id": data.object_ids[int(index)],
            "object_name": data.object_names[int(index)],
            "rank": float(methods.selected_ranks[int(index)]),
            "score": float(methods.selected_scores[int(index)]),
        }
        for index in top_indices
    ]
    preprocessing_summary = {
        "direction_transformations_file": relative(
            project,
            data.immutable_transformation_md,
        ),
        "raw_indicators_file": relative(project, data.raw_path),
        "transformed_indicators_file": relative(project, data.transformed_path),
        "normalized_indicators_file": relative(project, data.normalized_path),
        "normalization_method": data.normalization_method,
        "normalization_parameters_file": relative(
            project,
            data.normalization_parameters_path,
        ),
    }
    limitations = [
        "The ranking is conditional on the current sample, indicators, and data scope.",
        "Changing normalization or weights may change scores and ranks.",
        "Objective weights describe sample information, not automatic real-world importance.",
        "AHP, when used, represents the sourced judgment matrix rather than objective fact.",
        "TOPSIS, fuzzy evaluation, and PCA retain their method-specific interpretation limits.",
    ]
    limitations.extend(
        item["message"] for item in unresolved_warnings if item.get("message")
    )
    all_tables = [
        data.raw_path,
        data.transformed_path,
        data.normalized_path,
        methods.baseline_path,
        methods.baseline_comparison_path,
        methods.method_comparison_path,
        stability.normalization_comparison_path,
        *weights.all_table_paths,
        *methods.method_table_paths,
        *stability.additional_table_paths,
    ]
    selected_model_id = f"{weights.selected_method}+{methods.selected_method}"
    baseline_model_id = f"equal+{methods.selected_method}"
    reasoning_contract = build_minimal_reasoning_contract(
        question_id=context.question_id,
        source_experiment=context.experiment_id,
        problem_type="EVALUATION",
        required_capability="EVALUATION",
        objective_statement=(
            "rank the registered objects for the registered evaluation purpose "
            "under the registered indicator system"
        ),
        objective_source_ref=context.config_relative,
        objective_model_mapping="evaluation-scores-and-ranking",
        selected_model_id=selected_model_id,
        model_class="EVALUATION",
        candidate_model_ids=sorted(methods.method_rankings),
        baseline_model_id=baseline_model_id,
        selection_evidence_refs=[
            relative(project, data.selection_json),
            relative(project, methods.method_comparison_path),
        ],
        validation_methods=[
            "EQUAL_BASELINE_COMPARISON",
            "METHOD_COMPARISON",
            "RANKING_STABILITY",
        ],
        validation_evidence_refs=[
            relative(project, methods.baseline_comparison_path),
            relative(project, methods.method_comparison_path),
            relative(project, stability.stability_report_path),
            relative(project, stability.validation_path),
        ],
        interpretation_statement=(
            "the registered objects, purpose, indicators, directions, weights, and "
            "normalization define the evaluation task"
        ),
        interpretation_evidence_refs=[
            context.config_relative,
            relative(project, data.task_json),
        ],
        data_requirements=list(data.indicator_ids),
        assumptions=[
            {
                "assumption_id": "A-WEIGHTING-POLICY",
                "statement": (
                    f"the registered {weights.selected_method} weighting defines "
                    "the indicator trade-off used by the selected evaluation model"
                ),
                "kind": "WEIGHTING_POLICY",
                "scope": "all registered evaluation indicators",
                "material": True,
                "provenance": "REGISTERED_WORKFLOW",
                "evidence_refs": [relative(project, weights.selected_path)],
                "validation_status": "SUPPORTED",
                "sensitivity_status": "CHECKED",
            }
        ],
        selected_assumption_ids=["A-WEIGHTING-POLICY"],
    )
    reasoning_path = write_reasoning_contract(project, reasoning_contract)
    context.reasoning_changed = True
    context.artifacts.append((reasoning_path, "other"))
    update_evaluation_manifest(
        project=project,
        question_id=context.question_id,
        experiment_id=context.experiment_id,
        task_type=config["task"]["type"],
        task_purpose=config["task"]["purpose"],
        indicator_summary=data.task_payload["indicators"],
        preprocessing_summary=preprocessing_summary,
        selected_weight_method=weights.selected_method,
        selected_evaluation_method=methods.selected_method,
        normalization_method=data.normalization_method,
        ahp_consistency_ratio=(
            context.ahp_result.consistency_ratio
            if context.ahp_result is not None
            else None
        ),
        object_count=len(data.object_ids),
        indicator_count=len(data.indicator_ids),
        ranking_file=methods.selected_ranking_path,
        score_file=methods.selected_scores_path,
        weight_file=weights.selected_path,
        stability_file=stability.rank_stability_path,
        top_objects=top_objects,
        weights=context.weight_mapping or {},
        baseline_comparison=methods.baseline_comparison,
        rank_stability=stability.summary,
        figures=figure_paths,
        tables=all_tables,
        validation_files=[
            data.audit_json,
            data.immutable_correlation_path,
            data.immutable_transformation_md,
            stability.normalization_comparison_path,
            methods.baseline_comparison_path,
            methods.method_comparison_path,
            stability.stability_report_path,
            stability.validation_path,
        ],
        warning_snapshot_file=stability.warning_snapshot_path,
        conclusions=[
            (
                f"Under {weights.selected_method} weighting and "
                f"{methods.selected_method}, "
                f"{top_objects[0]['object_name']} ranks first in the current sample."
            )
        ],
        limitations=list(dict.fromkeys(limitations)),
        unresolved_warnings=unresolved_warnings,
    )
    context.manifest_changed = True

    if config["output"].get("render_paper", True):
        context.paper_paths = render_evaluation_fragments(
            manifest_path=context.manifest_path,
            question_id=context.question_id,
            output_directory=project / "paper" / "generated",
            review_directory=project / "review",
            warnings_path=stability.warning_snapshot_path,
            synthetic=context.synthetic,
        )
        context.artifacts.extend(
            (path, "log" if path.parent.name == "review" else "other")
            for path in context.paper_paths
        )

    evidence = {
        "PROBLEM_PARSED": [
            relative(project, data.task_json),
            relative(project, data.task_md),
            context.config_relative,
            relative(project, context.input_paths[2]),
        ],
        "DATA_AUDITED": [
            relative(project, data.audit_json),
            relative(project, data.audit_md),
            relative(project, data.immutable_correlation_path),
            relative(project, context.data_manifest_path),
        ],
        "BASELINE_READY": [relative(project, methods.baseline_path)],
        "MODEL_SELECTED": [
            relative(project, data.selection_json),
            relative(project, data.selection_md),
            relative(project, weights.selected_path),
        ],
        "IMPLEMENTED": [
            relative(project, context.run_directory / "effective-config.json"),
            relative(project, methods.selected_scores_path),
            relative(project, methods.selected_ranking_path),
            relative(project, context.run_directory / "experiment.json"),
            *[relative(project, path) for path in figure_paths],
        ],
        "VALIDATED": [
            relative(project, methods.baseline_comparison_path),
            relative(project, stability.normalization_comparison_path),
            relative(project, methods.method_comparison_path),
            relative(project, stability.rank_stability_path),
            relative(project, stability.stability_report_path),
            relative(project, stability.validation_path),
            relative(project, stability.warning_snapshot_path),
            relative(project, context.manifest_path),
            relative(project, reasoning_path),
            *[
                relative(project, path)
                for path in stability.additional_table_paths
            ],
        ],
    }
    project_state = (
        advance_state(
            project=project,
            target="VALIDATED",
            evidence=evidence,
            actor="cumcm_lab.evaluation.pipeline",
            reason=(
                "Evaluation pipeline completed equal-baseline, weight, "
                "normalization, ranking-stability, warning, provenance, and "
                "result-manifest checks."
            ),
        )
        if config["output"].get("update_state", True)
        else json.loads(context.state_path.read_text(encoding="utf-8"))["current_state"]
    )
    context.state_changed = context.state_path.read_bytes() != context.state_before

    run_summary_path = context.run_directory / "run-summary.json"
    atomic_write_json(
        run_summary_path,
        {
            "status": "succeeded",
            "experiment_id": context.experiment_id,
            "question_id": context.question_id,
            "selected_weight_method": weights.selected_method,
            "selected_evaluation_method": methods.selected_method,
            "normalization_method": data.normalization_method,
            "weight_sum": float(weights.selected.weights.sum()),
            "ahp_consistency_ratio": (
                context.ahp_result.consistency_ratio
                if context.ahp_result is not None
                else None
            ),
            "top_objects": top_objects,
            "rank_stability": stability.summary,
            "project_state": project_state,
            "manifest": relative(project, context.manifest_path),
            "paper_paths": [
                relative(project, path) for path in context.paper_paths
            ],
            "warning_snapshot_file": relative(
                project,
                stability.warning_snapshot_path,
            ),
            "unresolved_warnings": unresolved_warnings,
            "synthetic_engineering_validation": context.synthetic,
        },
    )
    context.artifacts.append((run_summary_path, "log"))
    output_files = [
        output_record(project, path, kind)
        for path, kind in context.artifacts
        if path.exists()
    ]
    registry_warnings = context.warning_registry.query(
        experiment_id=context.experiment_id
    )
    detail = experiment_detail(
        context,
        status="succeeded",
        output_files=output_files,
        decision_reason=(
            f"Selected {weights.selected_method}+{methods.selected_method}; "
            "equal baseline and stability gates passed."
        ),
        warning_records=registry_warnings,
        project_state=project_state,
    )
    context.registry.write_detail(context.run_directory, clean_json(detail))
    context.registry.update(
        context.experiment_id,
        status="succeeded",
        model_name=context.initial_detail["model_name"],
        data_version=context.data_hash,
        metrics=detail["metrics"],
        output_files=output_files,
        selected_for_paper=True,
        decision_reason=detail["decision_reason"],
        notes=f"configuration_hash={context.configuration_hash}; state={project_state}",
    )
    return EvaluationRunSummary(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
        selected_weight_method=weights.selected_method,
        selected_evaluation_method=methods.selected_method,
        normalization_method=data.normalization_method,
        project_state=project_state,
        manifest_path=context.manifest_path,
        paper_paths=tuple(context.paper_paths),
        warning_count=len(registry_warnings),
        unresolved_warning_count=len(unresolved_warnings),
        weight_sum=float(weights.selected.weights.sum()),
        ahp_consistency_ratio=(
            context.ahp_result.consistency_ratio
            if context.ahp_result is not None
            else None
        ),
        top_objects=tuple(top_objects),
        rank_stability=stability.summary,
    )


def finalize_failure(context: WorkflowContext, error: Exception) -> None:
    """Rollback manifest/state claims and preserve a complete failed experiment."""
    if context.manifest_changed:
        context.manifest_path.write_bytes(context.manifest_before)
    if context.state_changed:
        context.state_path.write_bytes(context.state_before)
    if context.reasoning_changed:
        restore_reasoning_contract(
            context.project,
            context.question_id,
            context.reasoning_before,
        )
    diagnostic: dict[str, Any] = {
        "diagnostic_type": "evaluation_pipeline_failure",
        "error_type": type(error).__name__,
        "error_message": str(error),
        "manifest_updated": False,
        "state_updated": False,
        "automatic_expert_matrix_repair": False,
        "next_action": "Correct the source data/configuration or obtain new expert judgment.",
    }
    if isinstance(error, AHPConsistencyError):
        diagnostic.update(
            {
                "diagnostic_type": "ahp_consistency_failure",
                "ahp_consistency_ratio": error.result.consistency_ratio,
                "ahp_consistency_threshold": error.result.consistency_threshold,
                "requires_expert_rejudgment": True,
            }
        )
    diagnostic_json = (
        context.project / "analysis" / f"{context.prefix}-diagnostic.json"
    )
    diagnostic_md = (
        context.project / "analysis" / f"{context.prefix}-diagnostic.md"
    )
    atomic_write_json(diagnostic_json, clean_json(diagnostic))
    write_markdown(
        diagnostic_md,
        "\n".join(
            [
                "# 综合评价失败诊断",
                "",
                f"- 实验：`{context.experiment_id}`",
                f"- 类型：`{diagnostic['diagnostic_type']}`",
                f"- 错误：{diagnostic['error_message']}",
                "- 结果清单更新：否",
                "- 状态推进：否",
                "- 自动修正专家判断矩阵：否",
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
    snapshot_path = write_warning_snapshot(context)
    failure_summary_path = context.run_directory / "run-summary.json"
    atomic_write_json(
        failure_summary_path,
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
            "automatic_expert_matrix_repair": False,
            "synthetic_engineering_validation": context.synthetic,
        },
    )
    context.artifacts.append((failure_summary_path, "log"))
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
            "Evaluation result was not registered because audit, weighting, "
            "method, stability, or warning validation failed."
        ),
        warning_records=warning_records,
        error=error,
    )
    context.registry.write_detail(context.run_directory, clean_json(detail))
    context.registry.update(
        context.experiment_id,
        status="failed",
        model_name=context.initial_detail["model_name"],
        data_version=context.data_hash,
        metrics=detail["metrics"],
        output_files=output_files,
        selected_for_paper=False,
        decision_reason=detail["decision_reason"],
        notes=f"{type(error).__name__}: {error}",
    )
    raise EvaluationPipelineError(context.experiment_id, str(error)) from error
