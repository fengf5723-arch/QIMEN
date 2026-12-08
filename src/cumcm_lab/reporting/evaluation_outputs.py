"""Deterministic tables, audit prose, and verification figures for evaluation runs."""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np


def write_rows_csv(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
    fieldnames: Sequence[str] | None = None,
) -> Path:
    """Write a list of flat records while keeping column order deterministic."""
    materialized = [dict(row) for row in rows]
    if fieldnames is None:
        columns: list[str] = []
        for row in materialized:
            for key in row:
                if key not in columns:
                    columns.append(str(key))
    else:
        columns = [str(item) for item in fieldnames]
    if not columns:
        raise ValueError("CSV output requires at least one column.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(materialized)
    return path


def write_matrix_csv(
    path: Path,
    matrix: Sequence[Sequence[Any]],
    row_ids: Sequence[str],
    column_ids: Sequence[str],
    *,
    row_label: str = "object_id",
) -> Path:
    """Write a labelled two-dimensional matrix."""
    values = np.asarray(matrix)
    if values.ndim != 2:
        raise ValueError("Matrix output must be two-dimensional.")
    if values.shape != (len(row_ids), len(column_ids)):
        raise ValueError("Matrix shape does not match row and column labels.")
    rows = [
        {
            row_label: str(row_ids[index]),
            **{
                str(column): _scalar(values[index, column_index])
                for column_index, column in enumerate(column_ids)
            },
        }
        for index in range(values.shape[0])
    ]
    return write_rows_csv(path, rows, [row_label, *column_ids])


def evaluation_audit_markdown(
    audit: Mapping[str, Any],
    *,
    synthetic: bool = False,
) -> str:
    """Render an audit report without hiding blocking findings."""
    counts = audit.get("severity_counts", {})
    lines = [
        "# 综合评价指标数据审计",
        "",
        f"- 评价对象数：{audit.get('object_count', 0)}",
        f"- 纳入指标数：{audit.get('indicator_count', 0)}",
        f"- 是否阻断：`{bool(audit.get('blocking', False))}`",
        (
            "- 问题分级："
            f"fatal={counts.get('fatal', 0)}，error={counts.get('error', 0)}，"
            f"warning={counts.get('warning', 0)}，"
            f"information={counts.get('information', 0)}"
        ),
        "",
        "## 审计发现",
        "",
    ]
    issues = audit.get("issues", [])
    if not issues:
        lines.append("- 未发现自动审计问题；这不替代指标来源和题意的人工复核。")
    else:
        for issue in issues:
            if not isinstance(issue, Mapping):
                continue
            subject = issue.get("indicator_id") or issue.get("object_id") or "global"
            lines.append(
                f"- **{issue.get('severity', 'information')}** "
                f"`{issue.get('code', 'UNKNOWN')}` / `{subject}`："
                f"{issue.get('message', '')}"
            )
    lines.extend(
        [
            "",
            "## 审计边界",
            "",
            "- 原始数据不在审计过程中修改。",
            "- 高相关仅作为冗余提示，不构成自动删除指标的依据。",
            "- 指标方向、单位、来源、时间口径和结果变量泄漏仍需结合题意确认。",
        ]
    )
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"


def transformations_markdown(
    records: Sequence[Mapping[str, Any]],
    *,
    synthetic: bool = False,
) -> str:
    """Render explicit direction conversions and their parameters."""
    lines = [
        "# 指标方向转换记录",
        "",
        "原始值、方向转换值和标准化值分别保存；本记录不修改原始数据。",
        "",
    ]
    for item in records:
        lines.append(
            f"- `{item.get('indicator_id')}`：方向 `{item.get('direction')}`；"
            f"公式/规则：{item.get('formula', item.get('rule', 'recorded by runtime'))}；"
            f"参数：{item.get('parameters', {})}"
        )
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"


def stability_markdown(
    summary: Mapping[str, Any],
    *,
    unstable_objects: Sequence[str] = (),
    synthetic: bool = False,
) -> str:
    """Render rank-stability evidence and explicitly flag sensitivity."""
    spearman = float(summary.get("spearman", 0.0))
    kendall = float(summary.get("kendall", 0.0))
    top_k = float(summary.get("top_k_consistency", 0.0))
    retention = summary.get("first_place_retention")
    unstable = bool(unstable_objects) or min(spearman, kendall, top_k) < 0.8
    lines = [
        "# 综合评价排名稳定性",
        "",
        f"- 与等权基线的 Spearman 相关：{spearman:.6g}",
        f"- 与等权基线的 Kendall 相关：{kendall:.6g}",
        f"- Top-K 一致率：{top_k:.6g}",
        (
            "- 第一名保持率：未执行或不适用"
            if retention is None
            else f"- 第一名保持率：{float(retention):.6g}"
        ),
        f"- 排名敏感性结论：{'存在明显敏感性' if unstable else '本次扰动范围内较稳定'}",
    ]
    if unstable_objects:
        lines.extend(
            [
                "",
                "## 不稳定对象",
                "",
                *[f"- `{item}`" for item in unstable_objects],
                "",
                "建议将这些对象作为候选集或等级区间解释，而不是声称绝对名次。",
            ]
        )
    lines.extend(
        [
            "",
            "稳定性只描述已执行的标准化、权重扰动或重采样范围，"
            "不能证明样本外或现实政策环境下仍保持相同顺序。",
        ]
    )
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines) + "\n"


def generate_evaluation_figures(
    *,
    output_directory: Path,
    prefix: str,
    object_names: Sequence[str],
    indicator_names: Sequence[str],
    raw_matrix: Sequence[Sequence[float]],
    normalized_matrix: Sequence[Sequence[float]],
    weights: Sequence[float],
    scores: Sequence[float],
    method_rankings: Mapping[str, Sequence[float]],
    stability_rows: Sequence[Mapping[str, Any]],
    topsis_closeness: Sequence[float] | None = None,
    pca_details: Mapping[str, Any] | None = None,
    fuzzy_membership: Sequence[Sequence[float]] | None = None,
    fuzzy_grades: Sequence[str] | None = None,
) -> list[Path]:
    """Create only evidence-bearing figures relevant to the executed methods."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    for candidate in (
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "Arial Unicode MS",
    ):
        if candidate in available_fonts:
            plt.rcParams["font.sans-serif"] = [candidate, "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            break

    output_directory.mkdir(parents=True, exist_ok=True)
    names = [str(item) for item in object_names]
    indicators = [str(item) for item in indicator_names]
    raw = np.asarray(raw_matrix, dtype=float)
    normalized = np.asarray(normalized_matrix, dtype=float)
    weight_values = np.asarray(weights, dtype=float)
    score_values = np.asarray(scores, dtype=float)
    paths: list[Path] = []

    for matrix, suffix, title in (
        (raw, "raw-indicators-heatmap", "Raw indicator values"),
        (normalized, "normalized-indicators-heatmap", "Normalized indicator values"),
    ):
        path = output_directory / f"{prefix}-{suffix}.png"
        width = max(6.0, 0.7 * len(indicators) + 2.5)
        height = max(4.2, 0.42 * len(names) + 2.0)
        plt.figure(figsize=(width, height))
        image = plt.imshow(matrix, aspect="auto", cmap="viridis")
        plt.colorbar(image, label="Value")
        plt.xticks(range(len(indicators)), indicators, rotation=35, ha="right")
        plt.yticks(range(len(names)), names)
        plt.title(title)
        plt.tight_layout()
        plt.savefig(path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(path)

    weights_path = output_directory / f"{prefix}-weights.png"
    plt.figure(figsize=(max(6.0, 0.8 * len(indicators)), 4.6))
    plt.bar(indicators, weight_values, color="#4c78a8")
    plt.ylabel("Normalized weight")
    plt.title("Selected indicator weights")
    plt.xticks(rotation=35, ha="right")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(weights_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(weights_path)

    scores_path = output_directory / f"{prefix}-scores.png"
    order = np.argsort(-score_values)
    plt.figure(figsize=(max(6.5, 0.7 * len(names)), 4.8))
    plt.bar(
        [names[index] for index in order],
        score_values[order],
        color="#72b7b2",
    )
    plt.ylabel("Composite score")
    plt.title("Composite evaluation scores")
    plt.xticks(rotation=35, ha="right")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(scores_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(scores_path)

    if topsis_closeness is not None:
        closeness = np.asarray(topsis_closeness, dtype=float)
        topsis_path = output_directory / f"{prefix}-topsis-closeness.png"
        plt.figure(figsize=(max(6.5, 0.7 * len(names)), 4.8))
        plt.bar(names, closeness, color="#f58518")
        plt.ylabel("Relative closeness")
        plt.title("TOPSIS relative closeness")
        plt.xticks(rotation=35, ha="right")
        plt.ylim(0, max(1.0, float(np.nanmax(closeness)) * 1.1))
        plt.grid(axis="y", alpha=0.25)
        plt.tight_layout()
        plt.savefig(topsis_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(topsis_path)

    if method_rankings:
        comparison_path = output_directory / f"{prefix}-method-comparison.png"
        x = np.arange(len(names))
        plt.figure(figsize=(max(7.0, 0.8 * len(names)), 5.0))
        for method, ranks in method_rankings.items():
            values = np.asarray(ranks, dtype=float)
            if values.shape == (len(names),):
                plt.plot(x, values, marker="o", label=str(method))
        plt.xticks(x, names, rotation=35, ha="right")
        plt.ylabel("Rank (1 is best)")
        plt.gca().invert_yaxis()
        plt.title("Method rank comparison")
        plt.legend()
        plt.grid(alpha=0.25)
        plt.tight_layout()
        plt.savefig(comparison_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(comparison_path)

    if stability_rows:
        row_names = [
            str(item.get("object_name", item.get("object_id", "")))
            for item in stability_rows
        ]
        means = [float(item.get("mean_rank", math.nan)) for item in stability_rows]
        deviations = [float(item.get("rank_std", 0.0)) for item in stability_rows]
        stability_path = output_directory / f"{prefix}-rank-stability.png"
        plt.figure(figsize=(max(6.5, 0.75 * len(row_names)), 4.8))
        plt.errorbar(
            row_names,
            means,
            yerr=deviations,
            fmt="o",
            capsize=4,
            color="#e45756",
        )
        plt.ylabel("Rank mean ± standard deviation")
        plt.gca().invert_yaxis()
        plt.title("Rank stability under perturbation/resampling")
        plt.xticks(rotation=35, ha="right")
        plt.grid(alpha=0.25)
        plt.tight_layout()
        plt.savefig(stability_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(stability_path)

        retention = [
            float(item.get("first_place_rate", 0.0)) for item in stability_rows
        ]
        perturbation_path = output_directory / f"{prefix}-weight-perturbation.png"
        plt.figure(figsize=(max(6.5, 0.75 * len(row_names)), 4.8))
        plt.bar(row_names, retention, color="#b279a2")
        plt.ylabel("First-place retention")
        plt.ylim(0, 1)
        plt.title("Weight-perturbation first-place retention")
        plt.xticks(rotation=35, ha="right")
        plt.grid(axis="y", alpha=0.25)
        plt.tight_layout()
        plt.savefig(perturbation_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(perturbation_path)

    if pca_details:
        ratios = np.asarray(pca_details.get("explained_variance_ratio", []), dtype=float)
        loadings = np.asarray(pca_details.get("loadings", []), dtype=float)
        if ratios.size:
            scree_path = output_directory / f"{prefix}-pca-scree.png"
            components = np.arange(1, ratios.size + 1)
            plt.figure(figsize=(6.5, 4.6))
            plt.plot(components, ratios, marker="o", label="individual")
            plt.plot(components, np.cumsum(ratios), marker="s", label="cumulative")
            plt.xlabel("Principal component")
            plt.ylabel("Explained variance ratio")
            plt.ylim(0, 1.05)
            plt.title("PCA explained variance")
            plt.legend()
            plt.grid(alpha=0.25)
            plt.tight_layout()
            plt.savefig(scree_path, dpi=180, bbox_inches="tight")
            plt.close()
            paths.append(scree_path)
        if loadings.ndim == 2 and loadings.size:
            loadings_path = output_directory / f"{prefix}-pca-loadings.png"
            plt.figure(
                figsize=(
                    max(6.0, 0.7 * loadings.shape[1]),
                    max(4.2, 0.5 * len(indicators)),
                )
            )
            image = plt.imshow(loadings, aspect="auto", cmap="coolwarm")
            plt.colorbar(image, label="Loading")
            plt.yticks(
                range(min(len(indicators), loadings.shape[0])),
                indicators[: loadings.shape[0]],
            )
            plt.xticks(
                range(loadings.shape[1]),
                [f"PC{index + 1}" for index in range(loadings.shape[1])],
            )
            plt.title("PCA loadings")
            plt.tight_layout()
            plt.savefig(loadings_path, dpi=180, bbox_inches="tight")
            plt.close()
            paths.append(loadings_path)

    if fuzzy_membership is not None and fuzzy_grades is not None:
        relation = np.asarray(fuzzy_membership, dtype=float)
        if relation.ndim == 2 and relation.shape[0] == len(names):
            fuzzy_path = output_directory / f"{prefix}-fuzzy-grades.png"
            bottom = np.zeros(len(names), dtype=float)
            plt.figure(figsize=(max(7.0, 0.8 * len(names)), 5.0))
            for index, grade in enumerate(fuzzy_grades):
                values = relation[:, index]
                plt.bar(names, values, bottom=bottom, label=str(grade))
                bottom += values
            plt.ylabel("Membership")
            plt.ylim(0, 1.05)
            plt.title("Fuzzy grade membership")
            plt.xticks(rotation=35, ha="right")
            plt.legend()
            plt.tight_layout()
            plt.savefig(fuzzy_path, dpi=180, bbox_inches="tight")
            plt.close()
            paths.append(fuzzy_path)
    return paths


def _scalar(value: Any) -> Any:
    if isinstance(value, np.generic):
        return value.item()
    return value
