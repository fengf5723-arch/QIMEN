"""Coefficient-scale and dimensional audit helpers."""

from __future__ import annotations

import math
from typing import Any

from .problem import OptimizationProblem


def audit_optimization_problem(
    problem: OptimizationProblem,
    *,
    near_zero: float = 1e-10,
    large_ratio: float = 1e6,
    large_big_m: float = 1e6,
) -> dict[str, Any]:
    """Audit definition, units, coefficient scale, bounds, and common structure risks."""
    issues: list[dict[str, Any]] = []

    def add(severity: str, code: str, message: str, subject: str) -> None:
        issues.append(
            {
                "severity": severity,
                "code": code,
                "message": message,
                "subject": subject,
            }
        )

    coefficients: list[float] = []
    for variable in problem.variables:
        if variable.lower_bound is not None and variable.upper_bound is not None:
            if variable.lower_bound > variable.upper_bound:
                add("fatal", "bound_conflict", "变量下界大于上界", variable.name)
        if variable.unit is None:
            add("information", "missing_variable_unit", "变量未显式记录单位", variable.name)
    for objective in problem.objectives:
        nonzero = [abs(value) for value in objective.expression.coefficients.values() if value]
        coefficients.extend(nonzero)
        if objective.unit is None:
            add("warning", "missing_objective_unit", "目标函数未显式记录单位", objective.name)
        if not objective.source:
            add("error", "missing_objective_source", "目标系数缺少来源", objective.name)
    for constraint in problem.constraints:
        values = [abs(value) for value in constraint.expression.coefficients.values() if value]
        coefficients.extend(values)
        if constraint.unit is None:
            add("warning", "missing_constraint_unit", "约束未显式记录左右端单位", constraint.name)
        if not constraint.source:
            add("error", "missing_constraint_source", "约束参数缺少来源", constraint.name)
        if constraint.big_m is not None:
            if constraint.big_m_basis is None:
                add("warning", "big_m_without_basis", "Big-M 缺少推导依据", constraint.name)
            if abs(constraint.big_m) >= large_big_m:
                add("warning", "large_big_m", "Big-M 较大，可能造成数值风险", constraint.name)
    finite = [value for value in coefficients if math.isfinite(value) and value > 0]
    ratio = None
    if finite:
        ratio = max(finite) / min(finite)
        if ratio >= large_ratio:
            add("warning", "coefficient_scale", "非零系数量级差异过大", "model")
        if any(value <= near_zero for value in finite):
            add("warning", "near_zero_coefficient", "存在近似零系数", "model")
    parameters = problem.metadata.get("data_parameters", {})
    if isinstance(parameters, dict):
        supply = parameters.get("supply")
        demand = parameters.get("demand")
        if isinstance(supply, list) and isinstance(demand, list):
            try:
                supply_total = sum(float(item) for item in supply)
                demand_total = sum(float(item) for item in demand)
            except (TypeError, ValueError):
                add("error", "nonnumeric_supply_demand", "供需参数包含非数值", "data")
            else:
                if supply_total + 1e-9 < demand_total:
                    add("error", "demand_exceeds_supply", "总需求超过总供应", "data")
                elif abs(supply_total - demand_total) > 1e-9:
                    add(
                        "warning",
                        "supply_demand_imbalance",
                        "总供应与总需求不平衡，禁止静默加入虚拟点",
                        "data",
                    )
    severity_counts = {
        severity: sum(item["severity"] == severity for item in issues)
        for severity in ("fatal", "error", "warning", "information")
    }
    return {
        "audit_version": 1,
        "problem_name": problem.name,
        "question_id": problem.question_id,
        "task_type": problem.task_type,
        "variable_count": len(problem.variables),
        "integer_variable_count": problem.integer_variable_count,
        "binary_variable_count": problem.binary_variable_count,
        "constraint_count": len(problem.constraints),
        "nonzero_count": problem.nonzero_count,
        "coefficient_scale_ratio": ratio,
        "issues": issues,
        "severity_counts": severity_counts,
        "source_modified": False,
    }


def audit_markdown(audit: dict[str, Any]) -> str:
    """Render a compact human-readable optimization audit."""
    lines = [
        "# 优化模型与量纲审查",
        "",
        f"- 问题：`{audit['problem_name']}`（{audit['task_type']}）",
        f"- 变量：{audit['variable_count']}；整数：{audit['integer_variable_count']}；"
        f"二元：{audit['binary_variable_count']}",
        f"- 约束：{audit['constraint_count']}；非零系数：{audit['nonzero_count']}",
        f"- 非零系数量级比：{audit['coefficient_scale_ratio']}",
        "- 原始数据已修改：否",
        "",
        "## 问题分级",
        "",
    ]
    if not audit["issues"]:
        lines.append("- 未发现自动规则可识别的问题；仍需人工核对现实含义和单位。")
    else:
        for item in audit["issues"]:
            lines.append(
                f"- **{item['severity']}** `{item['code']}` / `{item['subject']}`："
                f"{item['message']}"
            )
    lines.extend(
        [
            "",
            "> 自动审查只能发现形式和尺度迹象，不能替代题意、参数来源及现实可行性复核。",
        ]
    )
    return "\n".join(lines) + "\n"
