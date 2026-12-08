"""Input loading, task evidence, audit, transformation, and normalization phase."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from ..io.tabular import atomic_write_json, read_csv_robust
from ..reporting.evaluation_outputs import (
    evaluation_audit_markdown,
    transformations_markdown,
    write_matrix_csv,
    write_rows_csv,
)
from ._workflow_context import (
    WorkflowContext,
    clean_json,
    output_record,
    register_warning,
    write_markdown,
)
from .audit import audit_indicator_data, require_audit_pass
from .config import resolve_project_file
from .indicators import included_indicators, parse_indicators
from .normalization import normalize_matrix
from .transforms import transform_indicators
from .types import IndicatorDirection, IndicatorSpec, MatrixResult


@dataclass
class PreparedData:
    """Audited matrices, identities, and immutable preprocessing evidence."""

    indicators: list[IndicatorSpec]
    indicator_ids: list[str]
    indicator_names: list[str]
    object_ids: list[str]
    object_names: list[str]
    raw: np.ndarray
    raw_numeric: np.ndarray
    transformed: MatrixResult
    normalized: MatrixResult
    normalization_method: str
    task_payload: dict[str, Any]
    audit_payload: dict[str, Any]
    task_json: Path
    task_md: Path
    audit_json: Path
    audit_md: Path
    immutable_correlation_path: Path
    raw_path: Path
    transformed_path: Path
    immutable_transformation_md: Path
    normalized_path: Path
    normalization_parameters_path: Path
    selection_json: Path
    selection_md: Path


def prepare_evaluation_data(context: WorkflowContext) -> PreparedData:
    """Load configured inputs and produce all audit/preprocessing evidence."""
    project = context.project
    config = context.config
    prefix = context.prefix
    run_directory = context.run_directory
    effective_config_path = run_directory / "effective-config.json"
    atomic_write_json(effective_config_path, config)
    context.artifacts.append((effective_config_path, "other"))
    context.registry.update(
        context.experiment_id,
        status="running",
        model_name=context.initial_detail["model_name"],
        data_version=context.data_hash,
        metrics={},
        output_files=[
            output_record(project, path, kind)
            for path, kind in context.artifacts
            if path.exists()
        ],
        selected_for_paper=False,
        decision_reason="Inputs registered; evaluation audit is running.",
        notes=f"configuration_hash={context.configuration_hash}",
    )

    data_path = resolve_project_file(project, config["data"]["file"])
    frame = read_csv_robust(data_path).frame
    metadata_path = resolve_project_file(
        project,
        config["indicators"]["metadata_file"],
    )
    indicators = _load_indicator_metadata(metadata_path)
    indicator_ids = [item.indicator_id for item in indicators]
    indicator_names = [item.name for item in indicators]
    required_columns = {
        config["data"]["object_id_column"],
        config["data"]["object_name_column"],
        *config["data"]["group_columns"],
        *indicator_ids,
    }
    missing_columns = required_columns - set(str(item) for item in frame.columns)
    if missing_columns:
        raise ValueError(f"Evaluation data lacks columns: {sorted(missing_columns)}")
    object_ids = [
        str(item) for item in frame[config["data"]["object_id_column"]].tolist()
    ]
    object_names = [
        str(item) for item in frame[config["data"]["object_name_column"]].tolist()
    ]
    raw = frame[indicator_ids].to_numpy(dtype=object)
    context.object_count = len(object_ids)
    context.indicator_count = len(indicators)

    task_payload = _task_payload(config, indicators, context.object_count)
    task_json = project / "analysis" / f"{prefix}-evaluation-task.json"
    task_md = project / "analysis" / f"{prefix}-evaluation-task.md"
    stable_task_json = project / "analysis" / "evaluation-task.json"
    stable_task_md = project / "analysis" / "evaluation-task.md"
    for path in (task_json, stable_task_json):
        atomic_write_json(path, task_payload)
    for path in (task_md, stable_task_md):
        write_markdown(path, _task_markdown(task_payload))
    context.artifacts.extend([(task_json, "log"), (task_md, "log")])

    audit = audit_indicator_data(
        raw,
        indicators,
        object_ids=object_ids,
        constant_strategy=config["preprocessing"]["constant_column_strategy"],
        pca_requested="pca" in config["evaluation"]["methods"],
    )
    audit_payload = clean_json(audit.to_dict())
    audit_json = project / "analysis" / f"{prefix}-evaluation-audit.json"
    audit_md = project / "analysis" / f"{prefix}-evaluation-audit.md"
    stable_audit_json = project / "analysis" / "evaluation-audit.json"
    stable_audit_md = project / "analysis" / "evaluation-audit.md"
    for path in (audit_json, stable_audit_json):
        atomic_write_json(path, audit_payload)
    audit_text = evaluation_audit_markdown(audit_payload, synthetic=context.synthetic)
    for path in (audit_md, stable_audit_md):
        write_markdown(path, audit_text)
    context.artifacts.extend([(audit_json, "log"), (audit_md, "log")])
    correlation_path = project / "outputs" / "tables" / "evaluation-correlation.csv"
    immutable_correlation_path = (
        project / "outputs" / "tables" / f"{prefix}-evaluation-correlation.csv"
    )
    correlation = (
        np.full((context.indicator_count, context.indicator_count), np.nan)
        if audit.correlation_matrix is None
        else audit.correlation_matrix
    )
    correlation_rows = [
        {
            "indicator_id": indicator_ids[index],
            **{
                indicator_ids[column]: (
                    ""
                    if not math.isfinite(float(correlation[index, column]))
                    else float(correlation[index, column])
                )
                for column in range(context.indicator_count)
            },
        }
        for index in range(context.indicator_count)
    ]
    for path in (correlation_path, immutable_correlation_path):
        write_rows_csv(path, correlation_rows, ["indicator_id", *indicator_ids])
    context.artifacts.append((immutable_correlation_path, "table"))
    for issue in audit.issues:
        register_warning(
            context,
            stage="data_audit",
            category="evaluation_data",
            code=issue.code.upper(),
            message=issue.message,
            severity=(
                "high" if issue.severity in {"fatal", "error"} else issue.severity
            ),
            source_function="run_evaluation_pipeline",
        )
    require_audit_pass(audit)

    transformed = transform_indicators(raw, indicators)
    raw_numeric = _raw_numeric_matrix(raw, indicators)
    transformed_path = (
        project / "outputs" / "tables" / f"{prefix}-transformed-indicators.csv"
    )
    stable_transformed_path = (
        project / "outputs" / "tables" / "transformed-indicators.csv"
    )
    raw_path = project / "outputs" / "tables" / f"{prefix}-raw-indicators.csv"
    write_matrix_csv(raw_path, raw_numeric, object_ids, indicator_ids)
    for path in (transformed_path, stable_transformed_path):
        write_matrix_csv(path, transformed.values, object_ids, indicator_ids)
    transformation_md = project / "analysis" / "indicator-transformations.md"
    immutable_transformation_md = (
        project / "analysis" / f"{prefix}-indicator-transformations.md"
    )
    transformation_text = transformations_markdown(
        transformed.parameters,
        synthetic=context.synthetic,
    )
    write_markdown(transformation_md, transformation_text)
    write_markdown(immutable_transformation_md, transformation_text)
    context.artifacts.extend(
        [
            (raw_path, "table"),
            (transformed_path, "table"),
            (immutable_transformation_md, "log"),
        ]
    )

    normalization_method = config["preprocessing"]["default_normalization"]
    normalized = normalize_matrix(
        transformed.values,
        normalization_method,
        indicator_ids=indicator_ids,
        constant_strategy=config["preprocessing"]["constant_column_strategy"],
    )
    normalized_path = (
        project / "outputs" / "tables" / f"{prefix}-normalized-indicators.csv"
    )
    write_matrix_csv(normalized_path, normalized.values, object_ids, indicator_ids)
    normalization_parameters_path = run_directory / "normalization-parameters.json"
    atomic_write_json(normalization_parameters_path, normalized.to_dict())
    context.artifacts.extend(
        [(normalized_path, "table"), (normalization_parameters_path, "log")]
    )

    selection_payload = _method_selection(config, audit_payload)
    selection_json = project / "analysis" / f"{prefix}-method-selection.json"
    selection_md = project / "analysis" / f"{prefix}-method-selection.md"
    atomic_write_json(selection_json, selection_payload)
    write_markdown(
        selection_md,
        _selection_markdown(selection_payload, synthetic=context.synthetic),
    )
    context.artifacts.extend([(selection_json, "log"), (selection_md, "log")])
    return PreparedData(
        indicators=indicators,
        indicator_ids=indicator_ids,
        indicator_names=indicator_names,
        object_ids=object_ids,
        object_names=object_names,
        raw=raw,
        raw_numeric=raw_numeric,
        transformed=transformed,
        normalized=normalized,
        normalization_method=normalization_method,
        task_payload=task_payload,
        audit_payload=audit_payload,
        task_json=task_json,
        task_md=task_md,
        audit_json=audit_json,
        audit_md=audit_md,
        immutable_correlation_path=immutable_correlation_path,
        raw_path=raw_path,
        transformed_path=transformed_path,
        immutable_transformation_md=immutable_transformation_md,
        normalized_path=normalized_path,
        normalization_parameters_path=normalization_parameters_path,
        selection_json=selection_json,
        selection_md=selection_md,
    )


def _load_indicator_metadata(path: Path) -> list[IndicatorSpec]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Indicator metadata must use JSON-compatible YAML 1.2; "
            f"invalid line {exc.lineno}, column {exc.colno}."
        ) from exc
    if isinstance(payload, dict):
        payload = payload.get("indicators")
    if not isinstance(payload, list):
        raise ValueError("Indicator metadata root must contain an indicators array.")
    return included_indicators(parse_indicators(payload))


def _raw_numeric_matrix(
    raw: np.ndarray,
    indicators: Sequence[IndicatorSpec],
) -> np.ndarray:
    output = np.empty(raw.shape, dtype=float)
    for column, spec in enumerate(indicators):
        if spec.direction is IndicatorDirection.QUALITATIVE:
            mapping = spec.qualitative_mapping or {}
            output[:, column] = [float(mapping[str(item)]) for item in raw[:, column]]
        else:
            output[:, column] = np.asarray(raw[:, column], dtype=float)
    return output


def _task_payload(
    config: dict[str, Any],
    indicators: Sequence[IndicatorSpec],
    object_count: int,
) -> dict[str, Any]:
    selected_weight = config["weighting"]["selected_method"]
    selected_evaluation = config["evaluation"]["selected_method"]
    return {
        "question_id": config["task"]["question_id"],
        "task_type": config["task"]["type"],
        "output_type": config["task"]["output"],
        "purpose": config["task"]["purpose"],
        "object_count": object_count,
        "indicator_count": len(indicators),
        "ranking_or_grading": config["task"]["output"],
        "indicator_source": config["indicators"]["metadata_file"],
        "data_source": config["data"].get("source"),
        "time_scope": config["data"].get("time_scope"),
        "subjective_judgment_required": selected_weight in {"ahp", "combination"},
        "selected_weight_method": selected_weight,
        "selected_evaluation_method": selected_evaluation,
        "equal_baseline_required": True,
        "contribution_required": "weighted_score" in config["evaluation"]["methods"],
        "ranking_stability_required": True,
        "indicators": [
            {
                "indicator_id": item.indicator_id,
                "name": item.name,
                "direction": item.direction.value,
                "unit": item.unit,
                "data_type": item.data_type,
                "data_source": item.data_source,
            }
            for item in indicators
        ],
        "synthetic_engineering_validation": bool(config["data"].get("synthetic", False)),
        "result_label": (
            "基于合成测试数据的工程验证结果。"
            if config["data"].get("synthetic", False)
            else None
        ),
    }


def _task_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# 综合评价任务识别",
        "",
        f"- 小问：`{payload['question_id']}`",
        f"- 任务类型：`{payload['task_type']}`",
        f"- 输出：`{payload['output_type']}`",
        f"- 评价目的：{payload['purpose']}",
        f"- 对象数：{payload['object_count']}",
        f"- 指标数：{payload['indicator_count']}",
        f"- 主权重：`{payload['selected_weight_method']}`",
        f"- 主评价方法：`{payload['selected_evaluation_method']}`",
        "- 等权基线：强制执行",
        "- 稳定性：标准化比较与权重扰动/Bootstrap",
        "",
        "## 指标清单",
        "",
    ]
    lines.extend(
        (
            f"- `{item['indicator_id']}` / {item['name']}："
            f"{item['direction']}，单位 `{item['unit'] or '无'}`，"
            f"来源：{item['data_source'] or '待人工核对'}"
        )
        for item in payload["indicators"]
    )
    if payload["synthetic_engineering_validation"]:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)


def _method_selection(
    config: dict[str, Any],
    audit_payload: Mapping[str, Any],
) -> dict[str, Any]:
    weight = config["weighting"]["selected_method"]
    evaluation = config["evaluation"]["selected_method"]
    weight_reason = {
        "equal": "No defensible non-equal source was selected; retain transparency.",
        "entropy": "Use observed-sample information dispersion, not real-world importance.",
        "critic": "Use variability and correlation conflict while retaining redundancy warnings.",
        "ahp": "Use the supplied, sourced, consistency-checked judgment matrix.",
        "combination": "Use the declared alpha to transparently combine validated sources.",
    }[weight]
    evaluation_reason = {
        "weighted_score": "Use an additive score because indicator contributions are required.",
        "topsis": "Use relative distance to current-sample ideal points for ranking.",
        "fuzzy": "Use explicit grades and memberships because boundaries are fuzzy.",
        "pca": "Use sample variation structure as an auxiliary composite score.",
    }[evaluation]
    high_correlation = any(
        item.get("code") == "high_indicator_correlation"
        for item in audit_payload.get("issues", [])
        if isinstance(item, Mapping)
    )
    return {
        "baseline_weight_method": "equal",
        "selected_weight_method": weight,
        "selected_evaluation_method": evaluation,
        "candidate_weight_methods": list(config["weighting"]["methods"]),
        "candidate_evaluation_methods": list(config["evaluation"]["methods"]),
        "reasons": [weight_reason, evaluation_reason],
        "high_indicator_correlation_detected": high_correlation,
        "method_stack_policy": (
            "One main weight method and one main evaluation method; other configured "
            "methods are controls only."
        ),
        "cautions": [
            "Rankings remain conditional on the sample, indicators, normalization, and weights.",
            "PCA, entropy, CRITIC, and AHP do not automatically encode policy truth.",
        ],
    }


def _selection_markdown(payload: Mapping[str, Any], *, synthetic: bool) -> str:
    lines = [
        "# 综合评价方法选择",
        "",
        f"- 等权基线：`{payload['baseline_weight_method']}`",
        f"- 主权重：`{payload['selected_weight_method']}`",
        f"- 主评价方法：`{payload['selected_evaluation_method']}`",
        f"- 候选权重：{', '.join(payload['candidate_weight_methods'])}",
        f"- 候选评价方法：{', '.join(payload['candidate_evaluation_methods'])}",
        "",
        "## 选择理由",
        "",
        *[f"- {item}" for item in payload["reasons"]],
        "",
        "## 边界",
        "",
        f"- {payload['method_stack_policy']}",
        *[f"- {item}" for item in payload["cautions"]],
    ]
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)
