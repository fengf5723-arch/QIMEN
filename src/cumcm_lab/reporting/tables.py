"""Stable CSV and Markdown prediction outputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import pandas as pd


def write_backtest_table(
    results: Sequence[dict[str, Any]],
    path: Path,
    *,
    experiment_id: str,
    question_id: str,
) -> pd.DataFrame:
    """Write every successful model's out-of-sample predictions."""
    rows: list[dict[str, Any]] = []
    for result in results:
        if result.get("status") != "succeeded":
            continue
        for prediction in result.get("predictions", []):
            rows.append(
                {
                    "experiment_id": experiment_id,
                    "question_id": question_id,
                    "model": result["model"],
                    **prediction,
                }
            )
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError("No successful backtest predictions are available.")
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8")
    return frame


def write_comparison_table(
    selection: dict[str, Any],
    path: Path,
) -> pd.DataFrame:
    """Write model ranking, metrics, stability, complexity, and baseline improvement."""
    rows: list[dict[str, Any]] = []
    for item in selection["ranking"]:
        row = {
            "rank": item["rank"],
            "model": item["model"],
            "complexity": item["complexity"],
            "parameter_count": item["parameter_count"],
            "requires_extra_dependency": item["requires_extra_dependency"],
            "relative_to_baseline": item["relative_to_baseline"],
            "instability_ratio": item["instability_ratio"],
            "residual_bias_ratio": item["residual_bias_ratio"],
            "selection_score": item["selection_score"],
            "warnings": " | ".join(item.get("warnings", [])),
        }
        row.update(item["metrics"])
        rows.append(row)
    frame = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8")
    return frame


def write_comparison_markdown(
    selection: dict[str, Any],
    path: Path,
) -> None:
    """Write a readable selection report without inventing interpretation."""
    lines = [
        "# 预测模型比较",
        "",
        f"- 主要指标：`{selection['primary_metric']}`",
        f"- 选择模型：`{selection['selected_model']}`",
        f"- 朴素基线：`{selection['baseline_model']}`",
        f"- 相对基线改善：{selection['relative_improvement']:.2%}",
        f"- 选择理由：{selection['selection_reason']}",
        "",
        "## 排名",
        "",
        "| 排名 | 模型 | RMSE | MAE | sMAPE | 复杂度 | 相对基线 |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for item in selection["ranking"]:
        metrics = item["metrics"]
        lines.append(
            f"| {item['rank']} | {item['model']} | "
            f"{metrics.get('rmse')} | {metrics.get('mae')} | {metrics.get('smape')} | "
            f"{item['complexity']} | {item['relative_to_baseline']:.2%} |"
        )
    lines.extend(["", "## 放弃或失败模型", ""])
    if selection["failed_models"]:
        for item in selection["failed_models"]:
            lines.append(f"- `{item['model']}`：{item['reason']}")
    else:
        lines.append("- 无运行失败模型；未选模型因主要指标、稳定性或复杂度处于劣势。")
    lines.extend(["", "## 当前风险", ""])
    if selection["risks"]:
        lines.extend(f"- {item}" for item in selection["risks"])
    else:
        lines.append("- 未发现自动规则可识别的高稳定性风险；仍需人工核对现实机制。")
    lines.extend(
        [
            "",
            "## 是否继续升级",
            "",
            (
                "- 建议在基线缺陷被进一步证实后再升级。"
                if selection["recommend_upgrade"]
                else "- 当前结果不足以支持无条件继续增加模型复杂度。"
            ),
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_future_table(
    times: Sequence[Any],
    predictions: Sequence[float],
    path: Path,
    *,
    experiment_id: str,
    question_id: str,
    model: str,
) -> pd.DataFrame:
    """Write future estimates, explicitly labelled as predictions."""
    frame = pd.DataFrame(
        {
            "experiment_id": experiment_id,
            "question_id": question_id,
            "model": model,
            "time": [str(item) for item in times],
            "prediction": [float(item) for item in predictions],
            "value_type": "future_prediction_not_observation",
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8")
    return frame
