"""Candidate weight computation, AHP gating, and weight-table evidence."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ..io.tabular import read_csv_robust
from ..reporting.evaluation_outputs import write_rows_csv
from ._workflow_context import (
    WorkflowContext,
    register_warning,
    write_markdown,
)
from ._workflow_inputs import PreparedData
from .ahp import AHPConsistencyError, AHPResult, calculate_ahp
from .config import resolve_project_file
from .critic import critic_weights
from .entropy import entropy_weights
from .normalization import normalize_matrix
from .types import WeightResult
from .weights import combine_weights, equal_weights, weights_as_mapping


@dataclass
class WeightEvidence:
    """All computed weight candidates and selected-weight artifacts."""

    results: dict[str, WeightResult]
    selected_method: str
    selected: WeightResult
    selected_path: Path
    all_table_paths: list[Path]
    ahp_consistency_path: Path | None


def compute_candidate_weights(
    context: WorkflowContext,
    data: PreparedData,
) -> WeightEvidence:
    """Compute requested weights and stop on invalid AHP/combination evidence."""
    config = context.config
    project = context.project
    prefix = context.prefix
    indicator_ids = data.indicator_ids
    indicator_count = len(indicator_ids)
    results: dict[str, WeightResult] = {
        "equal": equal_weights(indicator_count, indicator_ids=indicator_ids)
    }
    entropy_input = normalize_matrix(
        data.transformed.values,
        "minmax",
        indicator_ids=indicator_ids,
        constant_strategy=config["preprocessing"]["constant_column_strategy"],
    ).values
    requested = list(config["weighting"]["methods"])
    combination = config["weighting"].get("combination")
    if "entropy" in requested or (
        combination and combination.get("objective_method") == "entropy"
    ):
        results["entropy"] = entropy_weights(
            entropy_input,
            indicator_ids=indicator_ids,
        )
    if "critic" in requested or (
        combination and combination.get("objective_method") == "critic"
    ):
        results["critic"] = critic_weights(
            data.normalized.values,
            indicator_ids=indicator_ids,
        )

    ahp_consistency_path: Path | None = None
    ahp_config = config["weighting"].get("ahp")
    if "ahp" in requested or (
        combination and combination.get("subjective_method") == "ahp"
    ):
        if not isinstance(ahp_config, dict):
            raise ValueError("AHP was requested without weighting.ahp.")
        matrix_path = resolve_project_file(project, ahp_config["matrix_file"])
        matrix = _read_ahp_matrix(matrix_path, indicator_ids)
        try:
            context.ahp_result = calculate_ahp(
                matrix,
                source=str(ahp_config["source"]),
                method=str(ahp_config.get("method", "eigenvector")),
                expected_size=indicator_count,
                consistency_threshold=float(
                    ahp_config.get("consistency_threshold", 0.1)
                ),
                human_confirmed=bool(ahp_config.get("confirmed_by_human", False)),
            )
        except AHPConsistencyError as exc:
            context.ahp_result = exc.result
            ahp_consistency_path = (
                project / "analysis" / f"{prefix}-ahp-consistency.md"
            )
            write_markdown(
                ahp_consistency_path,
                _ahp_markdown(context.ahp_result, synthetic=context.synthetic),
            )
            context.artifacts.append((ahp_consistency_path, "log"))
            register_warning(
                context,
                stage="weighting",
                category="ahp",
                code="AHP_INCONSISTENT",
                message=(
                    f"AHP CR {context.ahp_result.consistency_ratio:.8g} exceeds "
                    f"{context.ahp_result.consistency_threshold:.8g}; expert "
                    "re-judgment is required and the matrix was not automatically repaired."
                ),
                severity="high",
                source_function="run_evaluation_pipeline",
            )
            raise
        ahp_consistency_path = (
            project / "analysis" / f"{prefix}-ahp-consistency.md"
        )
        write_markdown(
            ahp_consistency_path,
            _ahp_markdown(context.ahp_result, synthetic=context.synthetic),
        )
        context.artifacts.append((ahp_consistency_path, "log"))
        results["ahp"] = context.ahp_result.to_weight_result()

    if "combination" in requested:
        if not isinstance(combination, dict):
            raise ValueError("Combination weighting lacks its transparent configuration.")
        subjective_method = str(combination["subjective_method"])
        objective_method = str(combination["objective_method"])
        if subjective_method not in results or objective_method not in results:
            raise ValueError("Combination source weights were not successfully validated.")
        results["combination"] = combine_weights(
            results[subjective_method].weights,
            results[objective_method].weights,
            float(combination["alpha"]),
            alpha_source=str(combination["alpha_source"]),
            subjective_source=results[subjective_method].source,
            objective_source=results[objective_method].source,
        )

    selected_method = config["weighting"]["selected_method"]
    if selected_method not in results:
        raise ValueError(
            f"Selected weight method {selected_method!r} was not computed."
        )
    selected = results[selected_method]
    context.weight_mapping = dict(
        weights_as_mapping(selected.weights, indicator_ids)
    )
    all_table_paths: list[Path] = []
    for method, result in results.items():
        path = project / "outputs" / "tables" / f"{prefix}-{method}-weights.csv"
        write_rows_csv(path, _weight_rows(indicator_ids, result))
        all_table_paths.append(path)
        context.artifacts.append((path, "table"))
        for index, message in enumerate(result.warnings, 1):
            severity = (
                "warning"
                if "highly" in message.lower() or "constant" in message.lower()
                else "information"
            )
            register_warning(
                context,
                stage="weighting",
                category=method,
                code=f"{method.upper()}_{index:03d}",
                message=message,
                severity=severity,
                source_function="run_evaluation_pipeline",
            )
    selected_path = project / "outputs" / "tables" / f"{prefix}-weights.csv"
    write_rows_csv(selected_path, _weight_rows(indicator_ids, selected))
    context.artifacts.append((selected_path, "table"))

    entropy_result = results.get("entropy")
    if entropy_result is not None:
        details = entropy_result.details
        path = (
            project / "outputs" / "tables" / f"{prefix}-entropy-details.csv"
        )
        write_rows_csv(
            path,
            [
                {
                    "indicator_id": indicator_ids[index],
                    "column_sum": float(details["column_sums"][index]),
                    "entropy": float(details["entropy"][index]),
                    "divergence": float(details["divergence"][index]),
                    "zero_value_count": int(details["zero_value_count"][index]),
                }
                for index in range(indicator_count)
            ],
        )
        context.artifacts.append((path, "table"))
        all_table_paths.append(path)
    critic_result = results.get("critic")
    if critic_result is not None:
        details = critic_result.details
        path = project / "outputs" / "tables" / f"{prefix}-critic-details.csv"
        write_rows_csv(
            path,
            [
                {
                    "indicator_id": indicator_ids[index],
                    "population_standard_deviation": float(
                        details["population_standard_deviation"][index]
                    ),
                    "conflict": float(details["conflict"][index]),
                    "information": float(details["information"][index]),
                }
                for index in range(indicator_count)
            ],
        )
        context.artifacts.append((path, "table"))
        all_table_paths.append(path)
    return WeightEvidence(
        results=results,
        selected_method=selected_method,
        selected=selected,
        selected_path=selected_path,
        all_table_paths=all_table_paths,
        ahp_consistency_path=ahp_consistency_path,
    )


def _read_ahp_matrix(path: Path, indicator_ids: Sequence[str]) -> np.ndarray:
    loaded = read_csv_robust(path).frame
    if loaded.shape != (len(indicator_ids), len(indicator_ids) + 1):
        raise ValueError(
            "AHP CSV must have one row-label column and one column per indicator."
        )
    row_ids = [str(item) for item in loaded.iloc[:, 0].tolist()]
    column_ids = [str(item) for item in loaded.columns[1:]]
    expected = [str(item) for item in indicator_ids]
    if row_ids != expected or column_ids != expected:
        raise ValueError(
            "AHP matrix row/column indicator order must exactly match metadata."
        )
    return loaded.iloc[:, 1:].to_numpy(dtype=float)


def _ahp_markdown(result: AHPResult, *, synthetic: bool) -> str:
    lines = [
        "# AHP 判断矩阵一致性",
        "",
        f"- 来源：{result.source}",
        f"- 人工确认：`{result.human_confirmed}`",
        f"- 方法：`{result.method}`",
        f"- 最大特征值：{result.lambda_max:.10g}",
        f"- CI：{result.consistency_index:.10g}",
        f"- RI：{result.random_index:.10g}",
        f"- CR：{result.consistency_ratio:.10g}",
        f"- 阈值：{result.consistency_threshold:.10g}",
        f"- 通过：`{result.consistent}`",
        f"- 最大正互反误差：{result.reciprocity_max_error:.10g}",
        "",
        "判断矩阵未被自动修改；一致性不通过时必须返回判断来源重新确认。",
    ]
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)


def _weight_rows(
    indicator_ids: Sequence[str],
    result: WeightResult,
) -> list[dict[str, Any]]:
    return [
        {
            "indicator_id": indicator_id,
            "method": result.method,
            "raw_weight": float(result.raw_weights[index]),
            "normalized_weight": float(result.weights[index]),
            "source": result.source,
            "human_confirmed": result.human_confirmed,
        }
        for index, indicator_id in enumerate(indicator_ids)
    ]
