"""Input provenance, variable loading, audit, missingness, and descriptives."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from ..io.tabular import (
    atomic_write_json,
    read_csv_robust,
)
from ..workflows.evidence import register_input_files
from ._workflow_context import (
    WorkflowContext,
    clean_json,
    register_warning,
    write_text,
)
from .audit import StatisticsAuditReport, audit_markdown, audit_statistics_frame
from .config import load_hypothesis_specs, resolve_project_file
from .descriptive import describe_categorical, describe_continuous
from .types import HypothesisSpec, VariableType
from .variables import (
    MissingValueProcessor,
    VariableSpec,
    load_variable_specs,
    specs_by_name,
    variable_spec_to_dict,
)


@dataclass(frozen=True)
class PreparedStatisticsData:
    """Audited data and immutable evidence for method execution."""

    raw_frame: pd.DataFrame
    analysis_frame: pd.DataFrame
    specs: tuple[VariableSpec, ...]
    spec_map: dict[str, VariableSpec]
    hypotheses: tuple[HypothesisSpec, ...]
    audit: StatisticsAuditReport
    audit_json: Path
    audit_md: Path
    descriptive_path: Path
    missingness_path: Path
    processed_path: Path | None
    task_json: Path
    task_md: Path
    selection_json: Path
    selection_md: Path
    data_path: Path
    metadata_path: Path
    hypotheses_path: Path


def prepare_statistics_data(context: WorkflowContext) -> PreparedStatisticsData:
    """Register and audit every statistical input before estimation."""
    project = context.project
    config = context.config
    data_path = resolve_project_file(project, config["data"]["file"])
    metadata_path = resolve_project_file(
        project,
        config["variables"]["metadata_file"],
    )
    hypotheses_path = resolve_project_file(project, config["hypotheses"]["file"])
    input_paths = [context.config_path, data_path, metadata_path, hypotheses_path]
    context.data_hash, context.data_manifest_path = _register_inputs(
        project,
        input_paths,
        roles=[
            "statistics_config",
            "statistics_data",
            "statistics_variable_metadata",
            "statistics_hypotheses",
        ],
        configuration_hash=context.configuration_hash,
    )
    context.input_paths = input_paths
    context.artifacts.append((context.data_manifest_path, "data"))

    loaded = read_csv_robust(data_path)
    raw_frame = loaded.frame
    specs = load_variable_specs(metadata_path)
    hypothesis_specs = load_hypothesis_specs(
        hypotheses_path,
        family_config=config["hypotheses"],
    )
    configured_candidates = set(config["models"]["candidates"])
    for hypothesis in hypothesis_specs:
        if hypothesis.primary_test not in configured_candidates:
            raise ValueError(
                f"Hypothesis {hypothesis.hypothesis_id!r} primary test "
                f"{hypothesis.primary_test!r} is not a configured candidate."
            )
        if (
            hypothesis.fallback_test is not None
            and hypothesis.fallback_test not in configured_candidates
        ):
            raise ValueError(
                f"Hypothesis {hypothesis.hypothesis_id!r} fallback test "
                f"{hypothesis.fallback_test!r} is not a configured candidate."
            )
    spec_map = specs_by_name(specs)
    audit = audit_statistics_frame(raw_frame, specs=specs, config=config)
    context.sample_size = int(len(raw_frame))
    audit_json = project / "analysis" / "statistics-audit.json"
    audit_md = project / "analysis" / "statistics-audit.md"
    atomic_write_json(audit_json, clean_json(audit.to_dict()))
    write_text(audit_md, audit_markdown(audit, synthetic=context.synthetic))
    context.artifacts.extend([(audit_json, "log"), (audit_md, "log")])
    for issue in [*audit.warnings, *audit.blockers]:
        register_warning(
            context,
            stage="data_audit",
            category="sample_and_variables",
            code=issue["code"],
            message=issue["message"],
            severity=issue["severity"],
            source_function="prepare_statistics_data",
        )

    required_columns = _required_analysis_columns(config)
    categorical = [
        name
        for name in required_columns
        if name in spec_map
        and spec_map[name].variable_type
        in {VariableType.NOMINAL, VariableType.ORDINAL, VariableType.BINARY}
    ]
    processor = MissingValueProcessor(
        strategy=config["missing"]["strategy"],
        group_column=config["missing"].get("group_column"),
        user_values=config["missing"].get("user_values"),
    )
    analysis_frame, affected = processor.fit_transform(
        raw_frame,
        columns=[name for name in required_columns if name in raw_frame],
        categorical=categorical,
    )
    processed_path: Path | None = None
    if config["missing"]["strategy"] != "report":
        processed_path = (
            project
            / "data"
            / "processed"
            / f"{context.prefix}-statistics-processed.csv"
        )
        processed_path.parent.mkdir(parents=True, exist_ok=True)
        analysis_frame.to_csv(processed_path, index=False, encoding="utf-8")
        context.artifacts.append((processed_path, "data"))
        register_warning(
            context,
            stage="preprocessing",
            category="missingness",
            code="MISSING_VALUE_PROCESSING",
            message=(
                f"Missing strategy {config['missing']['strategy']} affected "
                f"{affected}; model validation refits imputation on training folds."
            ),
            severity="warning",
            source_function="prepare_statistics_data",
        )
    context.sample_size = int(len(analysis_frame))

    descriptive_rows = _descriptive_rows(analysis_frame, specs)
    descriptive_path = project / "outputs" / "tables" / "descriptive-statistics.csv"
    descriptive_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(descriptive_rows).to_csv(
        descriptive_path,
        index=False,
        encoding="utf-8",
    )
    missingness_path = project / "outputs" / "tables" / "missingness-summary.csv"
    pd.DataFrame(audit.missingness_rows).to_csv(
        missingness_path,
        index=False,
        encoding="utf-8",
    )
    context.artifacts.extend(
        [(descriptive_path, "table"), (missingness_path, "table")]
    )

    task_payload = _task_payload(config, specs, hypothesis_specs)
    task_json = project / "analysis" / "statistics-task.json"
    task_md = project / "analysis" / "statistics-task.md"
    atomic_write_json(task_json, clean_json(task_payload))
    write_text(task_md, _task_markdown(task_payload, synthetic=context.synthetic))
    selection_payload = {
        "question_id": context.question_id,
        "task_type": config["task"]["type"],
        "analysis_objective": config["task"]["objective"],
        "baseline": config["models"]["baseline"],
        "candidates": config["models"]["candidates"],
        "preselected": config["models"]["selected"],
        "selection_rule": (
            "Prediction objectives use training-fold/cross-validation performance; "
            "explanation objectives use mechanism fit, coefficient stability, "
            "diagnostics, parsimony, and validation. Test-set p-values never drive "
            "variable search."
        ),
        "validation": config["validation"],
        "multiple_testing": config["hypotheses"]["multiple_testing"],
        "causal_language_allowed": bool(config["task"]["causal_claim_supported"]),
    }
    selection_json = project / "analysis" / f"{context.prefix}-model-selection.json"
    selection_md = project / "analysis" / f"{context.prefix}-model-selection.md"
    atomic_write_json(selection_json, clean_json(selection_payload))
    write_text(
        selection_md,
        _selection_markdown(selection_payload, synthetic=context.synthetic),
    )
    context.artifacts.extend(
        [
            (task_json, "log"),
            (task_md, "log"),
            (selection_json, "log"),
            (selection_md, "log"),
        ]
    )
    if not audit.passed:
        codes = ", ".join(item["code"] for item in audit.blockers)
        raise ValueError(f"Statistics audit has blocking issue(s): {codes}")
    return PreparedStatisticsData(
        raw_frame=raw_frame,
        analysis_frame=analysis_frame,
        specs=tuple(specs),
        spec_map=spec_map,
        hypotheses=tuple(hypothesis_specs),
        audit=audit,
        audit_json=audit_json,
        audit_md=audit_md,
        descriptive_path=descriptive_path,
        missingness_path=missingness_path,
        processed_path=processed_path,
        task_json=task_json,
        task_md=task_md,
        selection_json=selection_json,
        selection_md=selection_md,
        data_path=data_path,
        metadata_path=metadata_path,
        hypotheses_path=hypotheses_path,
    )


def _register_inputs(
    project: Path,
    paths: list[Path],
    *,
    roles: list[str],
    configuration_hash: str,
) -> tuple[str, Path]:
    if len(paths) != len(roles):
        raise ValueError("Input paths and roles must align.")
    data_hash, manifest_path, _, _ = register_input_files(
        project=project,
        inputs=zip(paths, roles, strict=True),
        configuration_hash=configuration_hash,
    )
    return data_hash, manifest_path


def _required_analysis_columns(config: dict[str, Any]) -> list[str]:
    analysis = config["analysis"]
    data = config["data"]
    return list(
        dict.fromkeys(
            [
                *([analysis["outcome"]] if analysis.get("outcome") else []),
                *analysis.get("predictors", []),
                *analysis.get("controls", []),
                *([analysis["group"]] if analysis.get("group") else []),
                *analysis.get("paired_columns", []),
                *(
                    [data["pair_id_column"]]
                    if isinstance(data.get("pair_id_column"), str)
                    else []
                ),
            ]
        )
    )


def _descriptive_rows(
    frame: pd.DataFrame,
    specs: list[VariableSpec],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in specs:
        if spec.name not in frame:
            continue
        series = frame[spec.name]
        if spec.variable_type in {
            VariableType.CONTINUOUS,
            VariableType.COUNT,
        }:
            summary = describe_continuous(
                pd.to_numeric(series, errors="coerce").to_numpy()
            ).to_dict()
            rows.append(
                {
                    "variable": spec.name,
                    "display_name": spec.display_name,
                    "type": spec.variable_type.value,
                    "unit": spec.unit,
                    **summary,
                }
            )
        else:
            summary = describe_categorical(series.to_numpy()).to_dict()
            for item in summary["categories"]:
                rows.append(
                    {
                        "variable": spec.name,
                        "display_name": spec.display_name,
                        "type": spec.variable_type.value,
                        "unit": spec.unit,
                        "n": summary["n"],
                        "missing": summary["missing"],
                        "category": item["category"],
                        "count": item["count"],
                        "proportion": item["proportion"],
                    }
                )
    return clean_json(rows)


def _task_payload(
    config: dict[str, Any],
    specs: list[VariableSpec],
    hypotheses: list[HypothesisSpec],
) -> dict[str, Any]:
    return {
        "task": config["task"],
        "data": {
            "source": config["data"]["source"],
            "synthetic": config["data"]["synthetic"],
            "id_column": config["data"]["id_column"],
            "pair_id_column": config["data"]["pair_id_column"],
        },
        "analysis": config["analysis"],
        "variables": [variable_spec_to_dict(spec) for spec in specs],
        "hypothesis_family": {
            "family_id": config["hypotheses"]["family_id"],
            "alpha": float(config["hypotheses"]["alpha"]),
            "multiple_testing": config["hypotheses"]["multiple_testing"],
        },
        "hypotheses": [
            {
                "hypothesis_id": item.hypothesis_id,
                "null_hypothesis": item.null_hypothesis,
                "alternative_hypothesis": item.alternative_hypothesis,
                "alternative": item.alternative.value,
                "alpha": item.alpha,
                "primary_test": item.primary_test,
                "fallback_test": item.fallback_test,
                "effect_size": item.effect_size,
                "multiple_testing": item.multiple_testing,
                "prespecified": item.prespecified,
                "term": item.term,
                "variables": list(item.variables),
            }
            for item in hypotheses
        ],
        "conclusion_ceiling": (
            "causal_effect"
            if config["task"]["causal_claim_supported"]
            else "association_or_group_difference"
        ),
    }


def _task_markdown(payload: dict[str, Any], *, synthetic: bool) -> str:
    task = payload["task"]
    analysis = payload["analysis"]
    lines = [
        "# 统计任务定义",
        "",
        f"- 研究问题：{task['research_question']}",
        f"- 样本单位：{task['sample_unit']}",
        f"- 任务类型：`{task['type']}`",
        f"- 分析目标：`{task['objective']}`",
        f"- 因变量：`{analysis.get('outcome')}`",
        f"- 预测变量：{analysis.get('predictors', [])}",
        f"- 控制变量：{analysis.get('controls', [])}",
        f"- 分组变量：`{analysis.get('group')}`",
        f"- 配对列：{analysis.get('paired_columns', [])}",
        f"- 预先登记假设数：{len(payload['hypotheses'])}",
        f"- 允许因果表述：{'是' if task['causal_claim_supported'] else '否'}",
        "",
        "> 未经研究设计和额外证据支持，本流程只生成描述、关联、条件关联、"
        "预测或组间差异结论。",
    ]
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"


def _selection_markdown(payload: dict[str, Any], *, synthetic: bool) -> str:
    lines = [
        "# 统计方法选择",
        "",
        f"- 任务：`{payload['task_type']}`",
        f"- 目标：`{payload['analysis_objective']}`",
        f"- 基线：{payload['baseline']}",
        f"- 候选：{payload['candidates']}",
        f"- 预指定主方法：`{payload['preselected']}`",
        f"- 多重校正：`{payload['multiple_testing']}`",
        "",
        payload["selection_rule"],
        "",
        "> 模型选择过程不得根据测试集或反复试验后的显著性筛选变量。",
    ]
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"
