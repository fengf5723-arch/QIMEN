from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence


DIMENSIONS = (
    "problem_analysis",
    "data_audit",
    "baseline",
    "model_selection",
    "implementation",
    "validation",
    "paper_generation",
    "nature_collaboration",
    "defense_preparation",
)


BASE_EVIDENCE: dict[str, dict[str, Any]] = {
    "problem_analysis": {
        "supporting_module": "src/cumcm_lab/history/analysis.py",
        "supporting_schema": "schemas/history-problem.schema.json",
        "supporting_test": "tests/test_problem_routing_from_history.py",
        "supporting_cli": "scripts/search_cumcm_history.py",
        "failure_path": "knowledge/cumcm-history/progress/failed.json",
    },
    "data_audit": {
        "supporting_module": "src/cumcm_lab/history/attachments.py",
        "supporting_schema": "schemas/history-attachment.schema.json",
        "supporting_test": "tests/test_history_attachment_profiles.py",
        "supporting_cli": "scripts/build_cumcm_history.py",
        "failure_path": "knowledge/cumcm-history/unreadable-files.json",
    },
    "baseline": {
        "supporting_module": "src/cumcm_lab/prediction/baselines.py; src/cumcm_lab/optimization/baselines.py",
        "supporting_schema": "schemas/prediction-config.schema.json; schemas/optimization-config.schema.json",
        "supporting_test": "tests/test_baselines.py; tests/test_optimization_model.py",
        "supporting_cli": "cumcm-lab prediction run; cumcm-lab optimization run",
        "failure_path": "src/cumcm_lab/workflows/failures.py",
    },
    "model_selection": {
        "supporting_module": "src/cumcm_lab/prediction/selection.py; src/cumcm_lab/evaluation/selection.py; src/cumcm_lab/statistics/selection.py",
        "supporting_schema": "schemas/prediction-config.schema.json; schemas/evaluation-config.schema.json; schemas/statistics-config.schema.json",
        "supporting_test": "tests/test_prediction_pipeline.py; tests/test_evaluation_config_selection.py; tests/test_statistics_config_contract.py",
        "supporting_cli": "cumcm-lab prediction run; cumcm-lab evaluation run; cumcm-lab statistics run",
        "failure_path": "src/cumcm_lab/workflows/failures.py",
    },
    "implementation": {
        "supporting_module": "src/cumcm_lab/prediction/pipeline.py; src/cumcm_lab/optimization/pipeline.py; src/cumcm_lab/evaluation/pipeline.py; src/cumcm_lab/statistics/pipeline.py",
        "supporting_schema": "schemas/prediction-config.schema.json; schemas/optimization-config.schema.json; schemas/evaluation-config.schema.json; schemas/statistics-config.schema.json",
        "supporting_test": "tests/test_prediction_pipeline.py; tests/test_optimization_solvers.py; tests/test_evaluation_integration.py; tests/test_statistics_workflow.py",
        "supporting_cli": "cumcm-lab <domain> run",
        "failure_path": "src/cumcm_lab/workflows/failures.py",
    },
    "validation": {
        "supporting_module": "src/cumcm_lab/prediction/backtesting.py; src/cumcm_lab/optimization/validation.py; src/cumcm_lab/evaluation/validation.py; src/cumcm_lab/statistics/validation.py",
        "supporting_schema": "schemas/result-manifest.schema.json",
        "supporting_test": "tests/test_backtesting.py; tests/test_optimization_model.py; tests/test_evaluation_stability.py; tests/test_statistics_inference_math.py",
        "supporting_cli": "scripts/validate_results.py",
        "failure_path": "src/cumcm_lab/workflows/gates.py",
    },
    "paper_generation": {
        "supporting_module": "src/cumcm_lab/reporting/paper_renderer.py; src/cumcm_lab/paper_strategy/pipeline.py",
        "supporting_schema": "schemas/claim-ledger.schema.json",
        "supporting_test": "tests/test_paper_renderer.py; tests/test_paper_strategy_pipeline.py",
        "supporting_cli": "cumcm-lab paper prepare/enhance/audit",
        "failure_path": "src/cumcm_lab/paper_strategy/validation.py",
    },
    "nature_collaboration": {
        "supporting_module": "src/cumcm_lab/paper_strategy/nature_adapter.py",
        "supporting_schema": "schemas/claim-ledger.schema.json",
        "supporting_test": "tests/test_nature_handoff.py; tests/test_nature_discovery.py",
        "supporting_cli": "cumcm-lab paper handoff/import-result",
        "failure_path": "src/cumcm_lab/paper_strategy/nature_adapter.py",
    },
    "defense_preparation": {
        "supporting_module": "src/cumcm_lab/paper_strategy/defense.py",
        "supporting_schema": "schemas/claim-ledger.schema.json",
        "supporting_test": "tests/test_defense_generation.py",
        "supporting_cli": "cumcm-lab paper defense",
        "failure_path": "src/cumcm_lab/paper_strategy/validation.py",
    },
}


STABLE_TAGS = {
    "descriptive_statistics",
    "statistical_inference",
    "regression",
    "parameter_estimation",
    "forecasting",
    "time_series",
    "comprehensive_evaluation",
    "decision",
    "linear_programming",
    "integer_programming",
    "mixed_integer_programming",
    "multiobjective_optimization",
    "optimization",
    "routing",
    "scheduling",
    "facility_location",
    "network_flow",
    "graph_theory",
}
PARTIAL_TAGS = {
    "classification",
    "clustering",
    "dimension_reduction",
    "queueing",
    "difference_equation",
    "mechanistic_model",
    "numerical_simulation",
    "stochastic_process",
    "monte_carlo",
    "reliability",
    "physical_modeling",
    "multi_stage_hybrid",
}
PLUGIN_TAGS = {"image_processing", "signal_processing", "text_analysis", "spatial_analysis"}
EXPERT_TAGS = {"inverse_problem", "differential_equation", "dynamic_system", "control", "game_theory", "mechanistic_model", "physical_modeling"}


def capability_evidence(repo_root: Path, result_roots: Sequence[Path] = ()) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for dimension, evidence in BASE_EVIDENCE.items():
        checked = dict(evidence)
        referenced = []
        for key in ("supporting_module", "supporting_schema", "supporting_test"):
            paths = [item.strip() for item in checked[key].split(";")]
            referenced.extend(paths)
        missing = [path for path in referenced if not (repo_root / path).is_file()]
        checked["evidence_files_present"] = not missing
        checked["missing_evidence_files"] = missing
        checked["result_evidence"] = [
            path.name for path in result_roots if path.exists() and path.is_dir()
        ]
        checked["fully_supported_claim_allowed"] = bool(
            not missing and checked["supporting_cli"] and checked["failure_path"] and checked["result_evidence"]
        )
        result[dimension] = checked
    return result


def coverage_for(tags: Sequence[str], evidence: Mapping[str, Any]) -> dict[str, Any]:
    tag_set = set(tags)
    core_status = _technical_status(tag_set)
    coverage: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        if dimension == "problem_analysis":
            status = "partially_supported"
            reason = "结构化拆题有代码、Schema、CLI和测试，但语义判断仍需逐题证据复核"
        elif dimension == "data_audit":
            status = "partially_supported" if tag_set & (PLUGIN_TAGS | {"signal_processing"}) else "fully_supported"
            reason = "表格、文本、文档和图像元数据可审计；图像/视频语义不以OCR或文件名替代"
        elif dimension in {"baseline", "model_selection", "implementation", "validation"}:
            status = core_status
            reason = _technical_reason(tag_set, status)
        elif dimension == "nature_collaboration":
            status = "partially_supported"
            reason = "本地具备证据门控的handoff/import闭环，外部Nature Skill仍是独立协作能力"
        else:
            status = "fully_supported"
            reason = "当前v0.6.0代码、Schema、CLI、测试、失败路径和历史烟雾证据齐备"
        item = dict(evidence.get(dimension, {}))
        if status == "fully_supported" and not item.get("fully_supported_claim_allowed"):
            status = "partially_supported"
            reason += "；但当前证据集合未同时满足结果证据门槛"
        item.update(
            {
                "dimension": dimension,
                "status": status,
                "missing_component": _missing_component(tag_set, status),
                "reason": reason,
            }
        )
        coverage[dimension] = item
    return coverage


def _technical_status(tags: set[str]) -> str:
    if tags & PLUGIN_TAGS:
        return "requires_new_plugin"
    if tags & EXPERT_TAGS:
        return "requires_domain_expert"
    if tags - STABLE_TAGS and tags & PARTIAL_TAGS:
        return "partially_supported"
    if tags and tags <= STABLE_TAGS:
        return "fully_supported"
    return "partially_supported"


def _technical_reason(tags: set[str], status: str) -> str:
    if status == "fully_supported":
        return "需求落在预测、优化、综合评价或统计推断的现有可执行闭环内"
    if status == "requires_new_plugin":
        return f"缺少可执行的专项感知/空间处理闭环：{sorted(tags & PLUGIN_TAGS)}"
    if status == "requires_domain_expert":
        return f"核心机理、边界或反演需要领域专家审定：{sorted(tags & EXPERT_TAGS)}"
    return "已知方法或局部组件存在，但缺少针对该任务的完整Schema、执行入口、验证或失败路径"


def _missing_component(tags: set[str], status: str) -> str:
    if status == "fully_supported":
        return ""
    if status == "requires_new_plugin":
        return "image/signal/text/spatial executable plugin with fixtures and validation"
    if status == "requires_domain_expert":
        return "domain equations, boundary conditions, identifiability review and validated fixtures"
    return "end-to-end executable workflow and task-specific validation evidence"
