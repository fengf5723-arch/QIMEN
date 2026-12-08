"""Initialize a private, traceable CUMCM project workspace."""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.init_project
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)
TEMPLATES = BUNDLE_ROOT / "templates"
MODES = (
    "learning",
    "competition",
    "analysis",
    "data",
    "coding",
    "paper",
    "review",
    "postmortem",
)

DIRECTORIES = (
    "state",
    "problem/original",
    "data/raw",
    "data/interim",
    "data/processed",
    "analysis",
    "analysis/source-facts",
    "analysis/modeling-reasoning",
    "src/config",
    "src/data",
    "src/models",
    "src/optimization",
    "src/evaluation",
    "src/statistics",
    "src/visualization",
    "src/utils",
    "notebooks",
    "tests",
    "experiments/runs",
    "outputs/figures",
    "outputs/tables",
    "outputs/models",
    "outputs/logs",
    "outputs/history",
    "paper",
    "paper/generated",
    "review",
    "provenance",
    "compliance",
    "human/problem-understanding",
    "human/assumptions",
    "human/model-choices",
    "human/result-interpretations",
    "human/innovations",
    "human/rejection-log",
    "human/personal-insights",
    "human/defense-notes",
    "paper/strategy",
    "paper/drafts",
    "paper/figures/contracts",
    "nature-handoffs",
    "defense",
)

COPY_MAP = {
    "project-state.yaml": "state/project-state.yaml",
    "problem-map.md": "analysis/problem-map.md",
    "assumptions.md": "analysis/assumptions.md",
    "model-candidates.md": "analysis/model-candidates.md",
    "experiment-registry.csv": "experiments/experiment-registry.csv",
    "decision-log.md": "experiments/decision-log.md",
    "results-manifest.json": "outputs/results-manifest.json",
    "paper-draft.md": "paper/paper-draft.md",
    "review-report.md": "review/review-report.md",
    "ai-interaction-log.md": "compliance/ai-interaction-log.md",
    "prediction-config.yaml": "project-prediction.yaml",
    "optimization-config.yaml": "project-optimization.yaml",
    "optimization-problem.yaml": "analysis/optimization-problem.yaml",
    "optimization-paper-template.md": "paper/optimization-paper-template.md",
    "evaluation-config.yaml": "project-evaluation.yaml",
    "evaluation-indicators.yaml": "evaluation-indicators.yaml",
    "statistics-config.yaml": "project-statistics.yaml",
    "statistics-variables.yaml": "statistics-variables.yaml",
    "hypotheses.yaml": "hypotheses.yaml",
    "ahp-pairwise-matrix.csv": "analysis/ahp-pairwise-matrix.csv",
    "fuzzy-membership.yaml": "analysis/fuzzy-membership.yaml",
    "warnings.json": "analysis/warnings.json",
    "author-profile.yaml": "human/author-profile.yaml",
    "claim-ledger.json": "paper/strategy/claim-ledger-template.json",
}

TEXT_FILES = {
    "problem/problem-notes.md": (
        "# 题目笔记\n\n记录原文事实、歧义、用户确认和待办；不要在此填入未运行结果。\n"
    ),
    "provenance/data-sources.md": (
        "# 数据来源\n\n| 数据 | 来源 | 获取时间 | 许可/限制 | 版本或哈希 | 核验状态 |\n"
        "|---|---|---|---|---|---|\n"
    ),
    "provenance/citation-ledger.md": (
        "# 引用台账\n\n| 引用键 | 文献 | 原始来源 | 核验字段 | 使用位置 | 状态 |\n"
        "|---|---|---|---|---|---|\n"
    ),
    "provenance/assumption-ledger.md": (
        "# 假设溯源\n\n主台账位于 `analysis/assumptions.md`；在此记录进入结果和论文的假设版本。\n"
    ),
    "provenance/result-provenance.md": (
        "# 结果溯源\n\n以 `outputs/results-manifest.json` 为单一事实来源；记录重要人工转录复核。\n"
    ),
    "requirements.txt": (
        "numpy>=1.24\n"
        "pandas>=2.0\n"
        "matplotlib>=3.7\n"
        "scikit-learn>=1.3\n"
        "scipy>=1.11\n"
        "statsmodels>=0.14\n"
    ),
    "provenance/data-manifest.json": (
        '{\n  "manifest_version": 1,\n  "updated_at": "",\n  "data_sources": []\n}\n'
    ),
    "run.py": (
        '"""Project entry point. Replace the placeholder only after defining the baseline."""\n\n'
        "from __future__ import annotations\n\n\n"
        "def main() -> None:\n"
        '    raise SystemExit("No model is implemented yet; define and register '
        'a baseline first.")\n\n\n'
        'if __name__ == "__main__":\n'
        "    main()\n"
    ),
    "compliance/ai-assistance-log.md": (
        "# AI辅助记录\n\n"
        "| 时间 | 工具 | 阶段 | 用途 | 原始输出 | 采纳内容 | 人工修改 | 人工确认 |\n"
        "|---|---|---|---|---|---|---|---|\n"
    ),
}


def safe_directory_name(name: str) -> str:
    """Return a conservative directory name while preserving Unicode letters."""
    cleaned = "".join(char if char.isalnum() or char in "-_" else "-" for char in name.strip())
    cleaned = cleaned.strip("-_")
    if not cleaned:
        raise ValueError("Project name must contain at least one letter or digit.")
    return cleaned


def project_yaml(
    name: str,
    mode: str,
    competition: str,
    year: int | None,
) -> str:
    """Build a small YAML document without requiring a YAML dependency."""
    privacy = "private" if mode == "competition" else "private"
    values = {
        "project_name": name,
        "competition": competition,
        "competition_year": year,
        "mode": mode,
        "problem_files": [],
        "data_files": [],
        "selected_questions": [],
        "deadline": None,
        "preferred_language": "python",
        "available_software": [],
        "available_solvers": [],
        "team_roles": [],
        "current_stage": "INTAKE",
        "privacy": privacy,
        "notes": "",
    }
    lines = []
    for key, value in values.items():
        rendered = json.dumps(value, ensure_ascii=False)
        lines.append(f"{key}: {rendered}")
    return "\n".join(lines) + "\n"


def workspace_readme(name: str) -> str:
    """Return the initialized workspace instructions."""
    return f"""# {name}

本目录由 QIMEN 初始化。

- 将 `problem/original/` 与 `data/raw/` 视为只读输入。
- 先完成问题图和基线，再实现代码。
- 每次真实运行追加实验登记，不覆盖历史记录。
- 论文数字只来自 `outputs/results-manifest.json`。
- 活跃赛题默认私密；如实维护 `compliance/ai-interaction-log.md`。
- 预测配置入口为 `project-prediction.yaml`；先填写数据、字段、步长和划分。
- 优化配置入口为 `project-optimization.yaml`；显式填写变量、目标、约束、单位和来源。
- 优化问题定义草稿位于 `analysis/optimization-problem.yaml`；它不替代可执行配置。
- 评价配置入口为 `project-evaluation.yaml`，指标元数据为 `evaluation-indicators.yaml`。
- 统计配置入口为 `project-statistics.yaml`，变量和预设假设分别位于
  `statistics-variables.yaml` 与 `hypotheses.yaml`。
- AHP 与模糊评价必须引用真实提供的判断矩阵或隶属关系；不得自动伪造专家意见。
- 结构化警告登记位于 `analysis/warnings.json`；未解决高风险警告会阻止验证。

运行入口为 `run.py`。初始入口会明确报错，避免把尚未实现的模型误报为成功。
"""


def create_workspace(
    target: Path,
    name: str,
    mode: str,
    competition: str,
    year: int | None,
) -> None:
    """Create a workspace atomically and refuse to overwrite an existing path."""
    target = target.resolve()
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing path: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}-init-", dir=target.parent))
    try:
        for relative in DIRECTORIES:
            (staging / relative).mkdir(parents=True, exist_ok=True)
        for source_name, destination in COPY_MAP.items():
            shutil.copy2(TEMPLATES / source_name, staging / destination)

        (staging / "project.yaml").write_text(
            project_yaml(name, mode, competition, year),
            encoding="utf-8",
        )

        state_path = staging / "state/project-state.yaml"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["project_name"] = name
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        manifest_path = staging / "outputs/results-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["project"]["name"] = name
        manifest["project"]["updated_at"] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        for relative, content in TEXT_FILES.items():
            (staging / relative).write_text(content, encoding="utf-8")
        (staging / "README.md").write_text(workspace_readme(name), encoding="utf-8")
        staging.replace(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True, help="Project name and default directory name.")
    parser.add_argument("--mode", choices=MODES, default="learning")
    parser.add_argument("--competition", default="", help="Competition name if known.")
    parser.add_argument("--year", type=int, default=None, help="Competition year if known.")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Exact output path; default: workspace/<sanitized-name>.",
    )
    return parser.parse_args()


def main() -> int:
    """Run workspace initialization."""
    args = parse_args()
    try:
        directory_name = safe_directory_name(args.name)
        target = args.output if args.output is not None else Path.cwd() / "workspace" / directory_name
        create_workspace(target, args.name, args.mode, args.competition, args.year)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}")
        return 1
    print(f"[OK] Created private project workspace: {target.resolve()}")
    print("[NEXT] Register problem/data files, then complete analysis/problem-map.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
