"""Evidence-backed candidate matrices and model-selection prose."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from ..reasoning import reasoning_consumable
from .config import atomic_write_text


def validation_items(question: dict[str, Any]) -> list[str]:
    """Normalize list- and object-shaped validation evidence."""
    validation = question.get("validation", [])
    if isinstance(validation, list):
        return [str(item) for item in validation]
    if isinstance(validation, dict):
        items: list[str] = []
        if validation.get("status"):
            items.append(f"validation.status={validation['status']}")
        gates = validation.get("gates", {})
        if isinstance(gates, dict):
            items.extend(
                f"validation.gates.{key}={str(value).lower()}"
                for key, value in gates.items()
                if isinstance(value, bool)
            )
        return items
    return [str(validation)] if validation else []


def result_type(question: dict[str, Any]) -> str:
    return str(question.get("result_type") or "prediction")


def selected_method(question: dict[str, Any]) -> str:
    kind = result_type(question)
    if kind == "evaluation":
        return "+".join(
            filter(
                None,
                (
                    str(question.get("selected_weight_method") or ""),
                    str(question.get("selected_evaluation_method") or ""),
                ),
            )
        )
    return str(question.get("selected_model") or question.get("model_type") or "registered_method")


def baseline_method(question: dict[str, Any]) -> str:
    baseline = question.get("baseline_comparison")
    if isinstance(baseline, dict):
        for key in ("baseline_model", "method", "baseline_type"):
            value = baseline.get(key)
            if value:
                return str(value)
    for key in ("baseline_type", "baseline_method"):
        if question.get(key):
            return str(question[key])
    return {
        "prediction": "simple_registered_baseline",
        "optimization": "feasible_baseline",
        "evaluation": "equal_weight_baseline",
        "statistics": "task_matched_baseline",
    }.get(result_type(question), "simple_baseline")


def build_model_matrix(question: dict[str, Any]) -> list[dict[str, str]]:
    kind = result_type(question)
    selected = selected_method(question)
    baseline = baseline_method(question)
    validation = "; ".join(validation_items(question)[:3])
    common = {
        "适用数据结构": kind,
        "主要假设": "以源实验和结果清单登记的假设为准",
        "能解决的问题": f"当前{kind}任务",
        "可解释性": "需结合题意与作者确认",
        "验证方法": validation or "源实验验证记录",
    }
    return [
        {
            "候选模型": baseline,
            **common,
            "优点": "简单、透明、可复算",
            "缺点": "表达能力或目标质量可能有限",
            "计算成本": "低",
            "与题目匹配度": "基线对照",
        },
        {
            "候选模型": selected,
            **common,
            "优点": "由当前已验证实验选定",
            "缺点": "结论受数据、假设和验证范围约束",
            "计算成本": "以源实验记录为准",
            "与题目匹配度": "待作者H3确认",
        },
    ]


def write_model_choice(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    author_reason: str | None,
) -> tuple[Path, Path]:
    if not reasoning_consumable(project, question_id, question):
        raise ValueError("Modeling Reasoning gate not passed; cannot generate model choice")
    rows = build_model_matrix(question)
    table_path = project / "outputs" / "tables" / f"{question_id}-model-selection-matrix.csv"
    table_path.parent.mkdir(parents=True, exist_ok=True)
    with table_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    paper_path = project / "paper" / "strategy" / f"{question_id}-model-selection.md"
    lines = [
        f"# {question_id} 模型选择证据",
        "",
        f"当前源实验为 `{question['source_experiment']}`，主方法为 `{selected_method(question)}`，",
        f"并与 `{baseline_method(question)}` 基线在同一结果契约下比较。",
        "",
        "选择依据同时覆盖题目目标、数据结构、现实约束、基线表现、验证结果和作者确认。",
        f"作者确认：{author_reason}" if author_reason else "作者确认：AUTHOR_INPUT_REQUIRED",
        "",
        f"候选矩阵见 `{table_path.relative_to(project).as_posix()}`。",
    ]
    atomic_write_text(paper_path, "\n".join(lines) + "\n")
    return table_path, paper_path
