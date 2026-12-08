"""Generate defense and author-understanding evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import atomic_write_text
from .model_choice import baseline_method, selected_method


DEFENSE_FILES = (
    "model-explanations.md",
    "formula-guide.md",
    "likely-questions.md",
    "evidence-map.md",
    "innovation-defense.md",
    "weak-points.md",
    "author-understanding-check.md",
)


def generate_defense(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    gates: dict[str, Any],
    innovation_metrics: dict[str, Any],
) -> tuple[tuple[Path, ...], int]:
    directory = project / "defense"
    directory.mkdir(parents=True, exist_ok=True)
    source = question["source_experiment"]
    selected = selected_method(question)
    baseline = baseline_method(question)
    missing = [gate for gate in ("H3", "H4", "H5", "H6") if not gates[gate].completed]
    contents = {
        "model-explanations.md": (
            f"# 模型三十秒解释\n\n{question_id} 使用 `{selected}` 处理当前任务；"
            f"与 `{baseline}` 对照，所有结论只引用 `{source}`。\n"
        ),
        "formula-guide.md": (
            "# 公式与符号导读\n\n变量、参数、单位和公式必须回到源实验配置与已登记论文技术稿复核。\n"
        ),
        "likely-questions.md": (
            "# 可能质疑\n\n- 为什么选择该模型而不是基线？\n- 最强假设是什么？\n"
            "- 关键数字如何复现？\n- 哪些结论对参数或样本敏感？\n"
        ),
        "evidence-map.md": (
            f"# 证据地图\n\n- 源实验：`{source}`\n- 结果清单：`outputs/results-manifest.json`\n"
            f"- Claim Ledger：`paper/strategy/{question_id}-claim-ledger.json`\n"
        ),
        "innovation-defense.md": (
            "# 创新答辩\n\n"
            f"候选 {innovation_metrics.get('candidate_count', 0)} 项；有证据并入选 "
            f"{innovation_metrics.get('supported_count', 0)} 项。没有对照的候选不得称为创新。\n"
        ),
        "weak-points.md": (
            "# 薄弱点\n\n最大缺点、最敏感参数、未建模因素和外推边界以H4/H5及限制记录为准。\n"
        ),
        "author-understanding-check.md": (
            "# 作者理解检查\n\n"
            + (
                "- 未发现未复核的核心理解门禁。\n"
                if not missing
                else "\n".join(f"- AUTHOR_UNDERSTANDING_GAP：{gate}" for gate in missing) + "\n"
            )
            + "\n复习记录：所有缺口均须在提交前由作者本人复核并记录。\n"
        ),
    }
    paths = []
    for name in DEFENSE_FILES:
        path = directory / name
        atomic_write_text(path, contents[name])
        paths.append(path)
    return tuple(paths), len(missing)
