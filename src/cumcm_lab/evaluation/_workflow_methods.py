"""Evaluation method execution, method-specific tables, and baseline comparison."""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from ..io.tabular import atomic_write_json, read_csv_robust
from ..reporting.evaluation_outputs import write_rows_csv
from ._workflow_context import WorkflowContext, clean_json, write_markdown
from ._workflow_inputs import PreparedData
from ._workflow_weights import WeightEvidence
from .audit import audit_indicator_data
from .comparison import RankingComparison, compare_rankings, compare_weight_vectors
from .config import resolve_project_file
from .fuzzy import FuzzyResult, fuzzy_evaluate
from .indicators import included_indicators, parse_indicators
from .pca_score import PCAResult, pca_composite_score
from .selection import MethodSelection, SelectionContext, select_evaluation_methods
from .topsis import TOPSISResult, topsis
from .validation import validate_ranking
from .weighted_score import WeightedScoreResult, rank_descending, weighted_score


@dataclass
class MethodEvidence:
    """Selected result, controls, comparisons, and method-specific artifacts."""

    selected_method: str
    baseline_scores: np.ndarray
    baseline_ranks: np.ndarray
    baseline_result: Any
    baseline_path: Path
    selected_scores: np.ndarray
    selected_ranks: np.ndarray
    selected_result: Any
    selected_scores_path: Path
    selected_ranking_path: Path
    method_outputs: dict[str, tuple[np.ndarray, np.ndarray, Any]]
    method_table_paths: list[Path]
    method_rankings: dict[str, np.ndarray]
    fuzzy_config: Mapping[str, Any] | None
    fuzzy_relations: np.ndarray | None
    fuzzy_results: list[FuzzyResult] | None
    pca_result: PCAResult | None
    baseline_comparison: dict[str, Any]
    baseline_comparison_path: Path
    method_comparison_path: Path
    selected_comparison: RankingComparison
    method_selection: MethodSelection | None = None
    selection_metadata: dict[str, Any] | None = None


def _is_auto_methods(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"", "auto"}
    if isinstance(value, (list, tuple)):
        if len(value) == 0:
            return True
        return any(str(item).strip().lower() == "auto" for item in value)
    return False


def _is_auto_selected(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() in {"", "auto"}


def build_selection_context(
    config: Mapping[str, Any],
    *,
    audit_payload: Mapping[str, Any] | None = None,
    object_count: int = 0,
    indicator_count: int = 0,
    high_indicator_correlation: bool | None = None,
) -> SelectionContext:
    """Build a structural SelectionContext from evaluation config and data audit evidence."""
    task = config.get("task") if isinstance(config.get("task"), Mapping) else {}
    weighting = config.get("weighting") if isinstance(config.get("weighting"), Mapping) else {}
    evaluation = config.get("evaluation") if isinstance(config.get("evaluation"), Mapping) else {}
    stability = config.get("stability") if isinstance(config.get("stability"), Mapping) else {}

    output_type = str(task.get("output") or "ranking")
    task_type = str(task.get("type") or "")
    purpose = str(task.get("purpose") or "").lower()

    ahp_cfg = weighting.get("ahp")
    has_expert_judgment = isinstance(ahp_cfg, Mapping)
    expert_source_recorded = bool(
        has_expert_judgment
        and str(ahp_cfg.get("source", "")).strip()
        and ahp_cfg.get("confirmed_by_human") is True
    )

    if high_indicator_correlation is None:
        issues = (audit_payload or {}).get("issues", [])
        high_corr = any(
            isinstance(item, Mapping)
            and item.get("code")
            in {"high_indicator_correlation", "duplicate_indicator_values", "linear_dependence"}
            for item in issues
        )
    else:
        high_corr = bool(high_indicator_correlation)

    w_selected = str(weighting.get("selected_method") or "").strip().lower()

    raw_e_methods = evaluation.get("methods")
    e_methods = (
        [str(item) for item in raw_e_methods if str(item).strip().lower() != "auto"]
        if isinstance(raw_e_methods, (list, tuple))
        else []
    )
    e_selected = str(evaluation.get("selected_method") or "").strip().lower()

    emphasize_correlation_conflict = (
        w_selected == "critic"
        or "critic" in purpose
        or "correlation" in purpose
        or "conflict" in purpose
        or "共线" in purpose
        or "冲突" in purpose
    )
    emphasize_sample_dispersion = (
        w_selected == "entropy"
        or "entropy" in purpose
        or "dispersion" in purpose
        or "信息熵" in purpose
        or "离散" in purpose
        or "差异" in purpose
    )
    needs_ideal_point_distance = (
        e_selected == "topsis"
        or task_type in {"scheme_selection", "competitiveness", "policy_comparison"}
        or "topsis" in purpose
        or "ideal" in purpose
        or "理想解" in purpose
    )
    needs_fuzzy_grades = (
        isinstance(evaluation.get("fuzzy"), Mapping)
        or output_type == "grading"
        or e_selected == "fuzzy"
    )
    needs_dimension_reduction = (
        isinstance(evaluation.get("pca"), Mapping)
        or e_selected == "pca"
        or task_type in {"indicator_screening", "indicator_system_design"}
    )
    needs_indicator_contributions = (
        "weighted_score" in e_methods
        or e_selected == "weighted_score"
        or output_type in {"ranking", "selection"}
    )
    ranking_stability_required = bool(
        stability.get("weight_perturbation", True) or stability.get("bootstrap", True)
    )
    return SelectionContext(
        output_type=output_type,
        has_expert_judgment=has_expert_judgment,
        expert_source_recorded=expert_source_recorded,
        emphasize_sample_dispersion=emphasize_sample_dispersion,
        emphasize_correlation_conflict=emphasize_correlation_conflict,
        needs_ideal_point_distance=needs_ideal_point_distance,
        needs_fuzzy_grades=needs_fuzzy_grades,
        high_indicator_correlation=high_corr,
        needs_dimension_reduction=needs_dimension_reduction,
        needs_indicator_contributions=needs_indicator_contributions,
        ranking_stability_required=ranking_stability_required,
        object_count=int(object_count),
        indicator_count=int(indicator_count),
    )


def _probe_dataset_selection_signals(
    project: Path,
    config: Mapping[str, Any],
) -> tuple[dict[str, Any], int, int]:
    """Read-only probe of dataset shape and correlation signals for auto-selection."""
    try:
        data_cfg = config.get("data") or {}
        ind_cfg = config.get("indicators") or {}
        pre_cfg = config.get("preprocessing") or {}
        data_path = resolve_project_file(project, str(data_cfg["file"]))
        metadata_path = resolve_project_file(project, str(ind_cfg["metadata_file"]))
        if not data_path.is_file() or not metadata_path.is_file():
            return {}, 0, 0
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        raw_inds = payload.get("indicators") if isinstance(payload, dict) else payload
        if not isinstance(raw_inds, list):
            return {}, 0, 0
        indicators = included_indicators(parse_indicators(raw_inds))
        indicator_ids = [item.indicator_id for item in indicators]
        frame = read_csv_robust(data_path).frame
        if not set(indicator_ids).issubset({str(col) for col in frame.columns}):
            return {}, len(frame), len(indicators)
        obj_col = str(data_cfg.get("object_id_column") or "object_id")
        object_ids = (
            [str(item) for item in frame[obj_col].tolist()]
            if obj_col in frame.columns
            else [str(idx) for idx in range(len(frame))]
        )
        raw = frame[indicator_ids].to_numpy(dtype=object)
        audit = audit_indicator_data(
            raw,
            indicators,
            object_ids=object_ids,
            constant_strategy=str(pre_cfg.get("constant_column_strategy") or "reject"),
            pca_requested=False,
        )
        return clean_json(audit.to_dict()), len(object_ids), len(indicators)
    except Exception:
        return {}, 0, 0


def resolve_evaluation_selection(
    *,
    project: Path,
    config: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve 'auto'/empty weighting or evaluation methods via select_evaluation_methods.

    Explicitly configured methods are preserved unchanged for 100% backward compatibility.
    """
    resolved = copy.deepcopy(dict(config))
    weighting = resolved.setdefault("weighting", {})
    evaluation = resolved.setdefault("evaluation", {})

    auto_w_methods = _is_auto_methods(weighting.get("methods"))
    auto_w_selected = _is_auto_selected(weighting.get("selected_method"))
    auto_e_methods = _is_auto_methods(evaluation.get("methods"))
    auto_e_selected = _is_auto_selected(evaluation.get("selected_method"))

    auto_fields: list[str] = []
    if auto_w_methods:
        auto_fields.append("weighting.methods")
    if auto_w_selected:
        auto_fields.append("weighting.selected_method")
    if auto_e_methods:
        auto_fields.append("evaluation.methods")
    if auto_e_selected:
        auto_fields.append("evaluation.selected_method")

    if not auto_fields:
        return resolved, {
            "mode": "explicit",
            "auto_resolved_fields": [],
        }

    audit_payload, object_count, indicator_count = _probe_dataset_selection_signals(
        project.resolve(),
        resolved,
    )
    selection_ctx = build_selection_context(
        resolved,
        audit_payload=audit_payload,
        object_count=object_count,
        indicator_count=indicator_count,
    )
    selection = select_evaluation_methods(selection_ctx)

    if auto_w_methods or auto_w_selected:
        selected_w = (
            selection.selected_weight_method
            if auto_w_selected
            else str(weighting["selected_method"])
        )
        if auto_w_methods:
            methods_w = ["equal"] if selected_w == "equal" else ["equal", selected_w]
        else:
            methods_w = [
                str(item)
                for item in weighting["methods"]
                if str(item).strip().lower() != "auto"
            ]
            if "equal" not in methods_w:
                methods_w.insert(0, "equal")
            if selected_w not in methods_w:
                methods_w.append(selected_w)
        weighting["methods"] = methods_w
        weighting["selected_method"] = selected_w

    if auto_e_methods or auto_e_selected:
        selected_e = (
            selection.selected_evaluation_method
            if auto_e_selected
            else str(evaluation["selected_method"])
        )
        if auto_e_methods:
            methods_e = [selected_e]
            if (
                "weighted_score" in selection.comparison_methods
                and "weighted_score" not in methods_e
            ):
                methods_e.append("weighted_score")
            for aux in selection.auxiliary_methods:
                if aux not in methods_e:
                    methods_e.append(aux)
        else:
            methods_e = [
                str(item)
                for item in evaluation["methods"]
                if str(item).strip().lower() != "auto"
            ]
            if selected_e not in methods_e:
                methods_e.append(selected_e)
        evaluation["methods"] = methods_e
        evaluation["selected_method"] = selected_e

    auto_both = (auto_w_methods or auto_w_selected) and (auto_e_methods or auto_e_selected)
    return resolved, {
        "mode": "auto" if auto_both else "partial_auto",
        "auto_resolved_fields": auto_fields,
        "selection_context": asdict(selection_ctx),
        "structural_selection": selection.to_dict(),
    }


def _record_selection_diagnostics(
    context: WorkflowContext,
    data: PreparedData,
    weights: WeightEvidence,
    *,
    selected_method: str,
    selection_ctx: SelectionContext,
    method_selection: MethodSelection,
    pre_selection_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Attach select_evaluation_methods diagnostics to the registered selection artifacts."""
    mode = str((pre_selection_metadata or {}).get("mode") or "explicit")
    auto_fields = list((pre_selection_metadata or {}).get("auto_resolved_fields") or [])
    metadata: dict[str, Any] = {
        "selection_mode": mode,
        "auto_resolved_fields": auto_fields,
        "selection_context": asdict(selection_ctx),
        "structural_selection": method_selection.to_dict(),
        "selection_rationale": list(method_selection.reasons),
        "selection_cautions": list(method_selection.cautions),
        "matches_structural_recommendation": (
            weights.selected_method == method_selection.selected_weight_method
            and selected_method == method_selection.selected_evaluation_method
        ),
    }
    if data.selection_json.is_file():
        try:
            existing = json.loads(data.selection_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
        if isinstance(existing, dict):
            existing.update(metadata)
            atomic_write_json(data.selection_json, clean_json(existing))

    if data.selection_md.is_file():
        try:
            current_md = data.selection_md.read_text(encoding="utf-8").rstrip()
        except OSError:
            current_md = ""
        lines = [
            current_md,
            "",
            "## 结构化方法选择诊断 (`select_evaluation_methods`)",
            "",
            f"- 选择模式：`{mode}`"
            + (f"（自动解析字段：{', '.join(auto_fields)}）" if auto_fields else ""),
            f"- 推荐主权重：`{method_selection.selected_weight_method}`；推荐主评价方法：`{method_selection.selected_evaluation_method}`",
            f"- 推荐对照方法：{', '.join(method_selection.comparison_methods) or '无'}",
            f"- 推荐辅助诊断：{', '.join(method_selection.auxiliary_methods) or '无'}",
            f"- 与实际配置一致：`{metadata['matches_structural_recommendation']}`",
            "",
            "### 结构化选择依据",
            "",
            *[f"- {reason}" for reason in method_selection.reasons],
        ]
        if method_selection.cautions:
            lines.extend(["", "### 结构化注意事项", "", *[f"- {item}" for item in method_selection.cautions]])
        write_markdown(data.selection_md, "\n".join(lines))
    return metadata


def execute_evaluation_methods(
    context: WorkflowContext,
    data: PreparedData,
    weights: WeightEvidence,
    *,
    pre_selection_metadata: Mapping[str, Any] | None = None,
) -> MethodEvidence:
    """Run the equal baseline, configured methods, and evidence-based comparisons."""
    config = context.config
    project = context.project
    prefix = context.prefix
    object_count = len(data.object_ids)
    indicator_count = len(data.indicator_ids)
    fuzzy_config = config["evaluation"].get("fuzzy")
    fuzzy_relations: np.ndarray | None = None
    if "fuzzy" in config["evaluation"]["methods"]:
        if not isinstance(fuzzy_config, dict):
            raise ValueError("Fuzzy evaluation lacks explicit configuration.")
        if fuzzy_config.get("membership_file"):
            fuzzy_relations = _load_fuzzy_relations(
                resolve_project_file(project, fuzzy_config["membership_file"]),
                data.object_ids,
                data.indicator_ids,
                [str(item) for item in fuzzy_config["grades"]],
            )
        else:
            supplied_relation = np.asarray(
                fuzzy_config.get("relation_matrix"),
                dtype=float,
            )
            if supplied_relation.ndim != 3:
                raise ValueError(
                    "Inline fuzzy relation_matrix must be object-by-indicator-by-grade."
                )
            fuzzy_relations = supplied_relation

    selected_method = config["evaluation"]["selected_method"]
    baseline_scores, baseline_ranks, baseline_result = evaluate_method(
        selected_method if selected_method != "pca" else "weighted_score",
        data.normalized.values,
        weights.results["equal"].weights,
        fuzzy_relations=fuzzy_relations,
        fuzzy_config=fuzzy_config,
        pca_config=config["evaluation"].get("pca"),
    )
    baseline_path = (
        project / "outputs" / "tables" / f"{prefix}-equal-baseline-ranking.csv"
    )
    write_rows_csv(
        baseline_path,
        [
            {
                "experiment_id": context.experiment_id,
                "question_id": context.question_id,
                "object_id": data.object_ids[index],
                "object_name": data.object_names[index],
                "score": float(baseline_scores[index]),
                "rank": float(baseline_ranks[index]),
                "weight_method": "equal",
                "evaluation_method": (
                    selected_method if selected_method != "pca" else "weighted_score"
                ),
            }
            for index in range(object_count)
        ],
    )
    context.artifacts.append((baseline_path, "table"))

    method_outputs = {
        method: evaluate_method(
            method,
            data.normalized.values,
            weights.selected.weights,
            fuzzy_relations=fuzzy_relations,
            fuzzy_config=fuzzy_config,
            pca_config=config["evaluation"].get("pca"),
        )
        for method in config["evaluation"]["methods"]
    }
    selected_scores, selected_ranks, selected_result = method_outputs[selected_method]
    validate_ranking(selected_scores, selected_ranks)
    selected_scores_path = project / "outputs" / "tables" / f"{prefix}-scores.csv"
    selected_ranking_path = project / "outputs" / "tables" / f"{prefix}-ranking.csv"
    selected_rows = [
        {
            "experiment_id": context.experiment_id,
            "question_id": context.question_id,
            "object_id": data.object_ids[index],
            "object_name": data.object_names[index],
            "score": float(selected_scores[index]),
            "rank": float(selected_ranks[index]),
            "weight_method": weights.selected_method,
            "evaluation_method": selected_method,
        }
        for index in range(object_count)
    ]
    write_rows_csv(selected_scores_path, selected_rows)
    write_rows_csv(
        selected_ranking_path,
        sorted(selected_rows, key=lambda item: (item["rank"], item["object_id"])),
    )
    context.artifacts.extend(
        [(selected_scores_path, "table"), (selected_ranking_path, "table")]
    )

    method_table_paths: list[Path] = []
    if "weighted_score" in method_outputs:
        result = method_outputs["weighted_score"][2]
        assert isinstance(result, WeightedScoreResult)
        weighted_path = (
            project / "outputs" / "tables" / f"{prefix}-weighted-scores.csv"
        )
        contribution_path = (
            project
            / "outputs"
            / "tables"
            / f"{prefix}-indicator-contributions.csv"
        )
        write_rows_csv(
            weighted_path,
            [
                {
                    "object_id": data.object_ids[index],
                    "object_name": data.object_names[index],
                    "score": float(result.scores[index]),
                    "rank": float(result.ranks[index]),
                }
                for index in range(object_count)
            ],
        )
        write_rows_csv(
            contribution_path,
            [
                {
                    "object_id": data.object_ids[row],
                    "object_name": data.object_names[row],
                    **{
                        data.indicator_ids[column]: float(
                            result.contributions[row, column]
                        )
                        for column in range(indicator_count)
                    },
                    "total_score": float(result.scores[row]),
                }
                for row in range(object_count)
            ],
        )
        method_table_paths.extend([weighted_path, contribution_path])
        context.artifacts.extend(
            [(weighted_path, "table"), (contribution_path, "table")]
        )
    if "topsis" in method_outputs:
        result = method_outputs["topsis"][2]
        assert isinstance(result, TOPSISResult)
        details_path = (
            project / "outputs" / "tables" / f"{prefix}-topsis-details.csv"
        )
        ranking_path = (
            project / "outputs" / "tables" / f"{prefix}-topsis-ranking.csv"
        )
        rows = [
            {
                "object_id": data.object_ids[index],
                "object_name": data.object_names[index],
                "distance_to_positive": float(result.distance_to_positive[index]),
                "distance_to_negative": float(result.distance_to_negative[index]),
                "relative_closeness": float(result.closeness[index]),
                "rank": float(result.ranks[index]),
            }
            for index in range(object_count)
        ]
        write_rows_csv(details_path, rows)
        write_rows_csv(
            ranking_path,
            sorted(rows, key=lambda item: (item["rank"], item["object_id"])),
        )
        method_table_paths.extend([details_path, ranking_path])
        context.artifacts.extend([(details_path, "table"), (ranking_path, "table")])

    fuzzy_results: list[FuzzyResult] | None = None
    if "fuzzy" in method_outputs:
        fuzzy_results = method_outputs["fuzzy"][2]
        relation_path = (
            project / "outputs" / "tables" / f"{prefix}-fuzzy-relation.csv"
        )
        result_path = (
            project / "outputs" / "tables" / f"{prefix}-fuzzy-result.csv"
        )
        assert fuzzy_config is not None and fuzzy_relations is not None
        grades = [str(item) for item in fuzzy_config["grades"]]
        write_rows_csv(
            relation_path,
            [
                {
                    "object_id": data.object_ids[obj],
                    "indicator_id": data.indicator_ids[indicator],
                    **{
                        grades[grade]: float(
                            fuzzy_relations[obj, indicator, grade]
                        )
                        for grade in range(len(grades))
                    },
                }
                for obj in range(object_count)
                for indicator in range(indicator_count)
            ],
        )
        fuzzy_scores, fuzzy_ranks, _ = method_outputs["fuzzy"]
        write_rows_csv(
            result_path,
            [
                {
                    "object_id": data.object_ids[index],
                    "object_name": data.object_names[index],
                    **{
                        grades[grade]: float(fuzzy_results[index].membership[grade])
                        for grade in range(len(grades))
                    },
                    "grade": fuzzy_results[index].grade,
                    "score": float(fuzzy_scores[index]),
                    "rank": float(fuzzy_ranks[index]),
                }
                for index in range(object_count)
            ],
        )
        method_table_paths.extend([relation_path, result_path])
        context.artifacts.extend([(relation_path, "table"), (result_path, "table")])

    pca_result: PCAResult | None = None
    if "pca" in method_outputs:
        pca_result = method_outputs["pca"][2]
        details_path = project / "outputs" / "tables" / f"{prefix}-pca-details.csv"
        ranking_path = project / "outputs" / "tables" / f"{prefix}-pca-ranking.csv"
        write_rows_csv(
            details_path,
            [
                {
                    "component": index + 1,
                    "eigenvalue": float(pca_result.eigenvalues[index]),
                    "explained_variance_ratio": float(
                        pca_result.explained_variance_ratio[index]
                    ),
                    "cumulative_variance_ratio": float(
                        pca_result.cumulative_variance_ratio[index]
                    ),
                    "selected": index < pca_result.selected_component_count,
                }
                for index in range(len(pca_result.eigenvalues))
            ],
        )
        write_rows_csv(
            ranking_path,
            [
                {
                    "object_id": data.object_ids[index],
                    "object_name": data.object_names[index],
                    "score": float(pca_result.composite_scores[index]),
                    "rank": float(pca_result.ranks[index]),
                }
                for index in range(object_count)
            ],
        )
        method_table_paths.extend([details_path, ranking_path])
        context.artifacts.extend([(details_path, "table"), (ranking_path, "table")])

    method_rankings: dict[str, np.ndarray] = {
        f"equal+{selected_method}": baseline_ranks
    }
    for method, result in weights.results.items():
        scores, ranks, _ = evaluate_method(
            selected_method if selected_method != "pca" else "weighted_score",
            data.normalized.values,
            result.weights,
            fuzzy_relations=fuzzy_relations,
            fuzzy_config=fuzzy_config,
            pca_config=config["evaluation"].get("pca"),
        )
        method_rankings[f"{method}+{selected_method}"] = ranks
        context.model_results.append(
            {
                "weight_method": method,
                "evaluation_method": (
                    selected_method if selected_method != "pca" else "weighted_score"
                ),
                "top_object": data.object_ids[int(np.argmin(ranks))],
                "top_score": float(scores[int(np.argmin(ranks))]),
            }
        )
    for method, (_, ranks, _) in method_outputs.items():
        method_rankings[f"{weights.selected_method}+{method}"] = ranks
    comparison_candidates = {
        key: value
        for key, value in method_rankings.items()
        if key != f"equal+{selected_method}"
    }
    if not comparison_candidates:
        comparison_candidates = {f"equal+{selected_method}": baseline_ranks}
    comparisons = compare_rankings(
        baseline_ranks,
        comparison_candidates,
        reference_method=f"equal+{selected_method}",
        top_k=min(config["stability"]["top_k"], object_count),
    )
    selected_comparison = next(
        (
            item
            for item in comparisons
            if item.candidate_method == f"{weights.selected_method}+{selected_method}"
        ),
        None,
    )
    if selected_comparison is None:
        selected_label = f"{weights.selected_method}+{selected_method}"
        selected_comparison = compare_rankings(
            baseline_ranks,
            {selected_label: selected_ranks},
            reference_method=f"equal+{selected_method}",
            top_k=min(config["stability"]["top_k"], object_count),
        )[0]
    context.baseline_spearman = selected_comparison.spearman
    context.baseline_top_k = selected_comparison.top_k_consistency
    baseline_comparison = selected_comparison.to_dict()
    baseline_comparison_path = (
        project
        / "outputs"
        / "tables"
        / f"{prefix}-equal-baseline-comparison.csv"
    )
    method_comparison_path = (
        project / "outputs" / "tables" / f"{prefix}-method-comparison.csv"
    )
    write_rows_csv(baseline_comparison_path, [baseline_comparison])
    comparison_rows = [item.to_dict() for item in comparisons]
    weight_differences = {
        item["candidate_method"]: item
        for item in compare_weight_vectors(
            weights.results["equal"].weights,
            {
                method: result.weights
                for method, result in weights.results.items()
                if method != "equal"
            }
            or {"equal": weights.results["equal"].weights},
        )
    }
    for row in comparison_rows:
        candidate_weight = row["candidate_method"].split("+", 1)[0]
        row["candidate_weight_method"] = candidate_weight
        difference = weight_differences.get(candidate_weight)
        if difference is not None:
            for field in (
                "l1_distance",
                "l2_distance",
                "maximum_absolute_difference",
            ):
                row[field] = difference[field]
    write_rows_csv(method_comparison_path, comparison_rows)
    context.artifacts.extend(
        [
            (baseline_comparison_path, "table"),
            (method_comparison_path, "table"),
        ]
    )
    selection_ctx = build_selection_context(
        config,
        audit_payload=data.audit_payload,
        object_count=object_count,
        indicator_count=indicator_count,
    )
    method_selection = select_evaluation_methods(selection_ctx)
    selection_metadata = _record_selection_diagnostics(
        context,
        data,
        weights,
        selected_method=selected_method,
        selection_ctx=selection_ctx,
        method_selection=method_selection,
        pre_selection_metadata=pre_selection_metadata,
    )
    return MethodEvidence(
        selected_method=selected_method,
        baseline_scores=baseline_scores,
        baseline_ranks=baseline_ranks,
        baseline_result=baseline_result,
        baseline_path=baseline_path,
        selected_scores=selected_scores,
        selected_ranks=selected_ranks,
        selected_result=selected_result,
        selected_scores_path=selected_scores_path,
        selected_ranking_path=selected_ranking_path,
        method_outputs=method_outputs,
        method_table_paths=method_table_paths,
        method_rankings=method_rankings,
        fuzzy_config=fuzzy_config,
        fuzzy_relations=fuzzy_relations,
        fuzzy_results=fuzzy_results,
        pca_result=pca_result,
        baseline_comparison=baseline_comparison,
        baseline_comparison_path=baseline_comparison_path,
        method_comparison_path=method_comparison_path,
        selected_comparison=selected_comparison,
        method_selection=method_selection,
        selection_metadata=selection_metadata,
    )


def evaluate_method(
    method: str,
    matrix: np.ndarray,
    weights: Sequence[float],
    *,
    fuzzy_relations: np.ndarray | None,
    fuzzy_config: Mapping[str, Any] | None,
    pca_config: Mapping[str, Any] | None,
) -> tuple[np.ndarray, np.ndarray, Any]:
    """Execute one declared evaluation method without method stacking."""
    if method == "weighted_score":
        result = weighted_score(matrix, weights)
        return result.scores, result.ranks, result
    if method == "topsis":
        result = topsis(matrix, weights, normalization="none")
        return result.closeness, result.ranks, result
    if method == "fuzzy":
        if fuzzy_relations is None or fuzzy_config is None:
            raise ValueError("Fuzzy evaluation lacks explicit membership evidence.")
        return _evaluate_fuzzy_objects(
            fuzzy_relations,
            weights,
            [str(item) for item in fuzzy_config["grades"]],
            fuzzy_config.get("grade_scores"),
            str(fuzzy_config.get("operator", "weighted_average")),
        )
    if method == "pca":
        options = dict(pca_config or {})
        result = pca_composite_score(
            matrix,
            matrix_kind=str(options.get("matrix", "correlation")),
            cumulative_threshold=float(options.get("variance_threshold", 0.85)),
            component_count=options.get("component_count"),
        )
        return result.composite_scores, result.ranks, result
    raise ValueError(f"Unsupported evaluation method: {method}")


def stability_evaluator(
    method: str,
    *,
    fuzzy_relations: np.ndarray | None,
    fuzzy_config: Mapping[str, Any] | None,
    reference_matrix: np.ndarray,
    pca_config: Mapping[str, Any] | None,
) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """Build a score callback for perturbation and Bootstrap."""
    if method == "weighted_score":
        return lambda matrix, weights: weighted_score(matrix, weights).scores
    if method == "topsis":
        return lambda matrix, weights: topsis(
            matrix,
            weights,
            normalization="none",
        ).closeness
    if method == "pca":
        return lambda matrix, weights: evaluate_method(
            "pca",
            matrix,
            weights,
            fuzzy_relations=None,
            fuzzy_config=None,
            pca_config=pca_config,
        )[0]
    if method == "fuzzy":
        if fuzzy_relations is None or fuzzy_config is None:
            raise ValueError("Fuzzy stability lacks memberships.")

        def evaluate(
            matrix: np.ndarray,
            weights: np.ndarray,
            *,
            object_indices: Sequence[int] | np.ndarray | None = None,
        ) -> np.ndarray:
            if object_indices is not None:
                indices = [int(item) for item in np.asarray(object_indices, dtype=int).tolist()]
            elif (
                matrix.shape == reference_matrix.shape
                and np.allclose(matrix, reference_matrix, rtol=0.0, atol=1e-12)
            ):
                indices = list(range(reference_matrix.shape[0]))
            else:
                indices = []
                match_counts: dict[tuple[int, ...], int] = {}
                for row in matrix:
                    matches = np.where(
                        np.all(
                            np.isclose(reference_matrix, row, rtol=0.0, atol=1e-12),
                            axis=1,
                        )
                    )[0]
                    if matches.size == 0:
                        raise ValueError(
                            "Fuzzy bootstrap could not map a sampled object to memberships."
                        )
                    key = tuple(int(item) for item in matches)
                    offset = match_counts.get(key, 0) % int(matches.size)
                    match_counts[key] = match_counts.get(key, 0) + 1
                    indices.append(int(matches[offset]))
            return _evaluate_fuzzy_objects(
                fuzzy_relations[indices],
                weights,
                [str(item) for item in fuzzy_config["grades"]],
                fuzzy_config.get("grade_scores"),
                str(fuzzy_config.get("operator", "weighted_average")),
            )[0]

        return evaluate
    raise ValueError(f"Unsupported stability evaluator: {method}")


def _load_fuzzy_relations(
    path: Path,
    object_ids: Sequence[str],
    indicator_ids: Sequence[str],
    grades: Sequence[str],
) -> np.ndarray:
    """Read CSV or explicit-axis JSON-compatible YAML membership evidence."""
    if path.suffix.lower() in {".json", ".yaml", ".yml"}:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Fuzzy YAML/JSON membership files must use JSON-compatible "
                f"YAML 1.2; invalid content at line {exc.lineno}, "
                f"column {exc.colno}."
            ) from exc
        if not isinstance(payload, dict):
            raise ValueError("Fuzzy YAML/JSON membership root must be an object.")
        declared_objects = [str(item) for item in payload.get("object_ids", [])]
        declared_indicators = [
            str(item) for item in payload.get("indicator_ids", [])
        ]
        declared_grades = [str(item) for item in payload.get("grades", [])]
        if declared_objects != [str(item) for item in object_ids]:
            raise ValueError(
                "Fuzzy membership object_ids must exactly match the evaluation data order."
            )
        if declared_indicators != [str(item) for item in indicator_ids]:
            raise ValueError(
                "Fuzzy membership indicator_ids must exactly match the included "
                "indicator order."
            )
        if declared_grades != [str(item) for item in grades]:
            raise ValueError(
                "Fuzzy membership grades must exactly match evaluation.fuzzy.grades."
            )
        try:
            relation = np.asarray(payload["relation_matrix"], dtype=float)
        except KeyError as exc:
            raise ValueError(
                "Fuzzy YAML/JSON membership requires relation_matrix."
            ) from exc
        expected_shape = (len(object_ids), len(indicator_ids), len(grades))
        if relation.shape != expected_shape:
            raise ValueError(
                "Fuzzy membership relation_matrix shape must be "
                f"{expected_shape}, got {relation.shape}."
            )
        return relation

    frame = read_csv_robust(path).frame
    required = {"object_id", "indicator_id", *grades}
    missing = required - set(str(item) for item in frame.columns)
    if missing:
        raise ValueError(f"Fuzzy membership file lacks columns: {sorted(missing)}")
    duplicate = frame.duplicated(subset=["object_id", "indicator_id"], keep=False)
    if bool(duplicate.any()):
        raise ValueError("Fuzzy membership contains duplicate object/indicator rows.")
    relation = np.empty(
        (len(object_ids), len(indicator_ids), len(grades)),
        dtype=float,
    )
    for object_index, object_id in enumerate(object_ids):
        for indicator_index, indicator_id in enumerate(indicator_ids):
            rows = frame[
                (frame["object_id"].astype(str) == str(object_id))
                & (frame["indicator_id"].astype(str) == str(indicator_id))
            ]
            if len(rows) != 1:
                raise ValueError(
                    "Fuzzy membership needs exactly one row for "
                    f"{object_id}/{indicator_id}."
                )
            relation[object_index, indicator_index] = rows.iloc[0][
                list(grades)
            ].to_numpy(dtype=float)
    return relation


def _evaluate_fuzzy_objects(
    relations: np.ndarray,
    weights: Sequence[float],
    grades: Sequence[str],
    grade_scores: Sequence[float] | None,
    operator: str,
) -> tuple[np.ndarray, np.ndarray, list[FuzzyResult]]:
    results = [
        fuzzy_evaluate(
            relation,
            weights,
            grades,
            grade_scores=grade_scores,
            operator=operator,
        )
        for relation in relations
    ]
    if grade_scores is None:
        ordered = np.arange(len(grades), 0, -1, dtype=float)
        scores = np.asarray(
            [float(result.membership @ ordered) for result in results],
            dtype=float,
        )
    else:
        scores = np.asarray([float(result.score) for result in results], dtype=float)
    ranks, _ = rank_descending(scores)
    return scores, ranks, results
