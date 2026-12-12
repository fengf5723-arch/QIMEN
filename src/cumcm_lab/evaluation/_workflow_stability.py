"""Normalization, alpha, perturbation, Bootstrap, warning, and validation gates."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ..io.tabular import atomic_write_json
from ..reporting.evaluation_outputs import stability_markdown, write_rows_csv
from ._workflow_context import (
    WorkflowContext,
    clean_json,
    register_warning,
    relative,
    write_markdown,
    write_warning_snapshot,
)
from ._workflow_inputs import PreparedData
from ._workflow_methods import (
    MethodEvidence,
    evaluate_method,
    stability_evaluator,
)
from ._workflow_weights import WeightEvidence
from .comparison import compare_rankings
from .normalization import normalize_matrix
from .stability import (
    RankStabilityResult,
    bootstrap_rank_stability,
    normalization_rank_stability,
    weight_perturbation_stability,
)
from .validation import validate_closed_loop_evidence
from .weights import alpha_weight_path


@dataclass
class StabilityEvidence:
    """Executed sensitivity evidence and immutable warning/validation artifacts."""

    normalization_rankings: dict[str, np.ndarray]
    normalization_comparison_path: Path
    perturbation: RankStabilityResult | None
    bootstrap: RankStabilityResult | None
    primary: RankStabilityResult
    top_k: int
    rank_stability_rows: list[dict[str, Any]]
    rank_stability_path: Path
    summary: dict[str, Any]
    stability_report_path: Path
    validation_path: Path
    warning_snapshot_path: Path
    additional_table_paths: list[Path]


def analyze_ranking_stability(
    context: WorkflowContext,
    data: PreparedData,
    weights: WeightEvidence,
    methods: MethodEvidence,
) -> StabilityEvidence:
    """Execute every required comparison before allowing manifest/state updates."""
    config = context.config
    project = context.project
    prefix = context.prefix
    object_count = len(data.object_ids)
    normalization_methods = list(
        dict.fromkeys(
            [
                data.normalization_method,
                "minmax",
                "vector",
                "zscore",
            ]
        )
    )
    normalization_rankings: dict[str, np.ndarray] = {}
    for method in normalization_methods:
        current = normalize_matrix(
            data.transformed.values,
            method,
            indicator_ids=data.indicator_ids,
            constant_strategy=config["preprocessing"]["constant_column_strategy"],
        )
        comparison_method = (
            methods.selected_method
            if methods.selected_method in {"weighted_score", "topsis"}
            else "weighted_score"
        )
        _, ranks, _ = evaluate_method(
            comparison_method,
            current.values,
            weights.selected.weights,
            fuzzy_relations=methods.fuzzy_relations,
            fuzzy_config=methods.fuzzy_config,
            pca_config=config["evaluation"].get("pca"),
        )
        normalization_rankings[method] = ranks
    top_k = min(config["stability"]["top_k"], object_count)
    normalization_comparisons = normalization_rank_stability(
        normalization_rankings,
        reference_method=data.normalization_method,
        top_k=top_k,
    )
    normalization_rows = [
        {
            "reference_normalization": data.normalization_method,
            "candidate_normalization": method,
            **values,
            "comparison_evaluation_method": (
                methods.selected_method
                if methods.selected_method in {"weighted_score", "topsis"}
                else "weighted_score_proxy"
            ),
        }
        for method, values in normalization_comparisons.items()
    ]
    normalization_comparison_path = (
        project
        / "outputs"
        / "tables"
        / f"{prefix}-normalization-comparison.csv"
    )
    write_rows_csv(normalization_comparison_path, normalization_rows)
    context.artifacts.append((normalization_comparison_path, "table"))

    evaluator = stability_evaluator(
        methods.selected_method,
        fuzzy_relations=methods.fuzzy_relations,
        fuzzy_config=methods.fuzzy_config,
        reference_matrix=data.normalized.values,
        pca_config=config["evaluation"].get("pca"),
    )
    perturbation: RankStabilityResult | None = None
    bootstrap: RankStabilityResult | None = None
    if config["stability"]["weight_perturbation"]:
        perturbation = weight_perturbation_stability(
            data.normalized.values,
            weights.selected.weights,
            evaluator=evaluator,
            iterations=config["stability"]["perturbation_iterations"],
            perturbation_scale=config["stability"]["perturbation_scale"],
            top_k=top_k,
            random_seed=config["stability"]["random_seed"],
        )
    if config["stability"]["bootstrap"]:
        bootstrap = bootstrap_rank_stability(
            data.normalized.values,
            weights.selected.weights,
            evaluator=evaluator,
            iterations=config["stability"]["bootstrap_iterations"],
            top_k=top_k,
            random_seed=config["stability"]["random_seed"],
            resample_unit="objects",
        )
    primary = perturbation or bootstrap
    if primary is None:
        raise ValueError("Weight perturbation or Bootstrap must actually execute.")
    for result in [item for item in (perturbation, bootstrap) if item is not None]:
        for index, message in enumerate(result.warnings, 1):
            register_warning(
                context,
                stage="stability",
                category=result.analysis,
                code=f"{result.analysis.upper()}_{index:03d}",
                message=message,
                severity="warning",
                source_function="run_evaluation_pipeline",
            )
    context.first_place_retention = primary.first_place_retention
    rank_stability_rows = _stability_rows(
        primary,
        data.object_ids,
        data.object_names,
    )
    rank_stability_path = (
        project / "outputs" / "tables" / f"{prefix}-rank-stability.csv"
    )
    write_rows_csv(rank_stability_path, rank_stability_rows)
    context.artifacts.append((rank_stability_path, "table"))
    if perturbation is not None:
        path = context.run_directory / "weight-perturbation.json"
        atomic_write_json(path, clean_json(perturbation.to_dict()))
        context.artifacts.append((path, "log"))
    if bootstrap is not None:
        path = context.run_directory / "bootstrap-stability.json"
        atomic_write_json(path, clean_json(bootstrap.to_dict()))
        context.artifacts.append((path, "log"))

    additional_table_paths: list[Path] = []
    alpha_path = _combination_alpha_sensitivity(
        context,
        data,
        weights,
        methods,
        top_k=top_k,
    )
    if alpha_path is not None:
        additional_table_paths.append(alpha_path)
    summary = {
        "spearman": float(context.baseline_spearman),
        "kendall": float(methods.selected_comparison.kendall),
        "top_k_consistency": float(context.baseline_top_k),
        "first_place_retention": float(context.first_place_retention),
        "perturbation_iterations": (
            0 if perturbation is None else int(perturbation.simulated_ranks.shape[0])
        ),
        "bootstrap_iterations": (
            0 if bootstrap is None else int(bootstrap.simulated_ranks.shape[0])
        ),
        "mean_stability_spearman": float(primary.mean_spearman),
        "mean_stability_kendall": float(primary.mean_kendall),
        "mean_stability_top_k": float(primary.mean_top_k_consistency),
    }
    if alpha_path is not None:
        summary["combination_alpha_sensitivity_file"] = relative(project, alpha_path)
    stability_report_path = (
        project / "analysis" / f"{prefix}-stability-report.md"
    )
    write_markdown(
        stability_report_path,
        stability_markdown(
            summary,
            unstable_objects=[
                data.object_names[index] for index in primary.unstable_objects
            ],
            synthetic=context.synthetic,
        ),
    )
    context.artifacts.append((stability_report_path, "log"))

    # This immutable, double-scoped snapshot is the warning evidence used by
    # validation, manifest, paper, and state. The mutable global registry is
    # retained only as the append-only operational index.
    warning_snapshot_path = write_warning_snapshot(context)
    context.warning_registry.assert_no_unresolved_high(
        experiment_id=context.experiment_id,
        question_id=context.question_id,
    )
    validation = validate_closed_loop_evidence(
        weights=weights.selected.weights,
        baseline_ranks=methods.baseline_ranks,
        selected_ranks=methods.selected_ranks,
        normalization_rankings=normalization_rankings,
        stability=primary,
        ahp_result=context.ahp_result,
        unresolved_high_warnings=len(
            context.warning_registry.unresolved_high(
                experiment_id=context.experiment_id,
                question_id=context.question_id,
            )
        ),
        top_k=top_k,
    )
    validation.require_valid()
    validation_path = context.run_directory / "evaluation-validation.json"
    atomic_write_json(validation_path, clean_json(validation.to_dict()))
    context.artifacts.append((validation_path, "log"))
    return StabilityEvidence(
        normalization_rankings=normalization_rankings,
        normalization_comparison_path=normalization_comparison_path,
        perturbation=perturbation,
        bootstrap=bootstrap,
        primary=primary,
        top_k=top_k,
        rank_stability_rows=rank_stability_rows,
        rank_stability_path=rank_stability_path,
        summary=summary,
        stability_report_path=stability_report_path,
        validation_path=validation_path,
        warning_snapshot_path=warning_snapshot_path,
        additional_table_paths=additional_table_paths,
    )


def _combination_alpha_sensitivity(
    context: WorkflowContext,
    data: PreparedData,
    weights: WeightEvidence,
    methods: MethodEvidence,
    *,
    top_k: int,
) -> Path | None:
    if weights.selected_method != "combination":
        return None
    combination = context.config["weighting"].get("combination")
    if not isinstance(combination, dict):
        raise ValueError("Selected combination weighting lacks configuration.")
    subjective_method = str(combination["subjective_method"])
    objective_method = str(combination["objective_method"])
    configured = combination.get("alpha_grid")
    alpha_values = (
        [float(item) for item in configured]
        if isinstance(configured, list) and configured
        else [0.0, 0.25, 0.5, 0.75, 1.0]
    )
    alpha_values.append(float(combination["alpha"]))
    alpha_values = sorted(set(alpha_values))
    path_weights = alpha_weight_path(
        weights.results[subjective_method].weights,
        weights.results[objective_method].weights,
        alpha_values,
    )
    comparison_method = (
        methods.selected_method
        if methods.selected_method != "pca"
        else "weighted_score"
    )
    rows: list[dict[str, Any]] = []
    for alpha, current_weights in path_weights.items():
        scores, ranks, _ = evaluate_method(
            comparison_method,
            data.normalized.values,
            current_weights,
            fuzzy_relations=methods.fuzzy_relations,
            fuzzy_config=methods.fuzzy_config,
            pca_config=context.config["evaluation"].get("pca"),
        )
        comparison = compare_rankings(
            methods.selected_ranks,
            {f"alpha={alpha:.12g}": ranks},
            reference_method="configured_combination_alpha",
            top_k=top_k,
        )[0]
        rows.append(
            {
                "experiment_id": context.experiment_id,
                "question_id": context.question_id,
                "alpha": alpha,
                "alpha_source": combination["alpha_source"],
                "subjective_method": subjective_method,
                "objective_method": objective_method,
                "top_object_id": data.object_ids[int(np.argmin(ranks))],
                "top_score": float(scores[int(np.argmin(ranks))]),
                "spearman_vs_configured_alpha": comparison.spearman,
                "kendall_vs_configured_alpha": comparison.kendall,
                "top_k_consistency_vs_configured_alpha": (
                    comparison.top_k_consistency
                ),
                "first_place_same": comparison.first_place_same,
                "weights": json_weights(current_weights, data.indicator_ids),
            }
        )
    path = (
        context.project
        / "outputs"
        / "tables"
        / f"{context.prefix}-combination-alpha-sensitivity.csv"
    )
    write_rows_csv(path, rows)
    context.artifacts.append((path, "table"))
    if any(
        float(row["spearman_vs_configured_alpha"]) < 0.9
        or float(row["top_k_consistency_vs_configured_alpha"]) < 1.0
        for row in rows
    ):
        register_warning(
            context,
            stage="stability",
            category="combination_alpha",
            code="COMBINATION_ALPHA_SENSITIVE",
            message=(
                "Ranking changes across the declared combination alpha grid; "
                "the configured alpha is not claimed to be automatically optimal."
            ),
            severity="warning",
            source_function="run_evaluation_pipeline",
        )
    return path


def json_weights(
    weights: Sequence[float],
    indicator_ids: Sequence[str],
) -> str:
    """Render a stable compact mapping for the alpha-sensitivity CSV."""
    import json

    return json.dumps(
        {
            str(indicator): float(value)
            for indicator, value in zip(indicator_ids, weights)
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _stability_rows(
    result: RankStabilityResult,
    object_ids: Sequence[str],
    object_names: Sequence[str],
) -> list[dict[str, Any]]:
    reference_first = np.min(result.reference_ranks)
    stored_rates = result.metadata.get("first_place_rates")
    use_stored_rates = (
        isinstance(stored_rates, list) and len(stored_rates) == len(object_ids)
    )
    return [
        {
            "object_id": object_ids[index],
            "object_name": object_names[index],
            "reference_rank": float(result.reference_ranks[index]),
            "mean_rank": float(result.mean_rank[index]),
            "rank_std": float(result.rank_std[index]),
            "best_rank": float(result.best_rank[index]),
            "worst_rank": float(result.worst_rank[index]),
            "first_place_rate": (
                float(stored_rates[index])
                if use_stored_rates
                else float(
                    np.mean(
                        np.isclose(
                            result.simulated_ranks[:, index],
                            np.min(result.simulated_ranks, axis=1),
                            rtol=0.0,
                            atol=1e-12,
                        )
                    )
                )
            ),
            "reference_first": bool(abs(result.reference_ranks[index] - reference_first) <= 1e-12),
            "stable": index in result.stable_objects,
        }
        for index in range(len(object_ids))
    ]
