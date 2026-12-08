"""Representative visual-evidence cases A/B/C for CUMCM_EXEMPLAR_VISUAL_V1.

Each case runs the full paper-level pipeline on deterministic, seeded fixture
data (clearly marked as such -- these are capability demonstrations, not
competition results): figure plan -> claim -> type selection -> pattern match
-> render -> deterministic visual critic -> capped repair loop -> export.

Run: python benchmarks/visual-evidence/run_visual_evidence_cases.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import numpy as np

from cumcm_lab.figures.export import export_figure
from cumcm_lab.figures.style import PROFILES
from cumcm_lab.figures.templates import render_template
from cumcm_lab.visual_evidence import (
    FigureCritique,
    FigurePlan,
    FigurePlanRequestItem,
    VisualCriticRequest,
    build_figure_plan,
    run_repair_loop,
)

CASE_ROOT = Path(__file__).resolve().parent
PROFILE = "competition_single_column"
CASES: dict[str, dict[str, Any]] = {}

CASES["case-a-threshold-trend"] = {
    "figure_id": "FIG-02",
    "claim": "当 N 超过约 610 后，成功概率的边际增益进入饱和区",
    "figure_type": "temporal_evolution",
    "paper_context": "优化章节：参数 N 的扫描结果支撑压缩区间与最终方案选择。",
    "mathematical_object": "threshold",
    "required_data": "N-scan (seeded fixture)",
    "evidence_source": "benchmarks/visual-evidence fixture (synthetic, seed=7)",
    "draft": lambda: FigurePlanRequestItem(
        section="model_results",
        purpose="展示成功概率随参数 N 的变化并定位饱和区",
        figure_type="temporal_evolution",
        claim="当 N 超过约 610 后，成功概率的边际增益进入饱和区",
        mathematical_object="threshold",
        required_data=["N-scan (seeded fixture)"],
        evidence_source=["benchmarks/visual-evidence fixture (synthetic, seed=7)"],
        importance="high",
        target_claim="支持参数压缩和最终优化区间选择",
    ),
    "panel_data_v1": lambda: _case_a_data(with_threshold=False),
    "panel_data_v2": lambda: _case_a_data(with_threshold=True),
    "template_id": "threshold-phase",
}


def _case_a_data(*, with_threshold: bool) -> dict[str, Any]:
    n = np.linspace(100, 1000, 19)
    p = 0.92 * (1.0 - np.exp(-((n / 420.0) ** 1.6)))
    data: dict[str, Any] = {
        "x": [round(float(v), 1) for v in n],
        "y": [round(float(v), 4) for v in p],
        "xlabel": "材料数量 N",
        "ylabel": "成功概率 p",
        "series_label": "登记扫描结果",
    }
    if with_threshold:
        data["x_threshold"] = 610.0
        data["threshold_label"] = "饱和区起点 N≈610"
        data["phase_labels"] = ["边际增益显著", "饱和区"]
    return data


CASES["case-b-pareto-constraint"] = {
    "figure_id": "FIG-03",
    "claim": "推荐方案位于成本约束边界顶住的前沿位置，权衡结构清楚",
    "figure_type": "pareto_frontier",
    "paper_context": "优化章节：双目标权衡与约束边界上的推荐解。",
    "mathematical_object": "pareto",
    "required_data": "pareto-eval (seeded fixture)",
    "evidence_source": "benchmarks/visual-evidence fixture (synthetic, seed=11)",
    "draft": lambda: FigurePlanRequestItem(
        section="model_results",
        purpose="展示成本-可靠性权衡前沿与约束边界上的推荐方案",
        figure_type="pareto_frontier",
        claim="推荐方案位于成本约束边界顶住的前沿位置，权衡结构清楚",
        mathematical_object="pareto",
        required_data=["pareto-eval (seeded fixture)"],
        evidence_source=["benchmarks/visual-evidence fixture (synthetic, seed=11)"],
        importance="high",
    ),
    "panel_data_v2": lambda: _case_b_data(),
    "template_id": "pareto-feasible-region",
}


def _case_b_data() -> dict[str, Any]:
    rng = np.random.default_rng(11)
    x = rng.uniform(2, 10, 40)
    y = 12.0 / x + rng.normal(0, 0.25, 40)
    cost_limit = 8.0
    feasible = (x <= cost_limit) & (y > 0)
    points = np.column_stack([x, y])
    order = np.argsort(x)
    frontier = np.zeros(len(x), dtype=bool)
    best = np.inf
    for index in order:
        if feasible[index] and y[index] < best:
            frontier[index] = True
            best = float(y[index])
    selected = int(np.argmax(frontier & (x >= 7.0))) if (frontier & (x >= 7.0)).any() else int(np.flatnonzero(frontier)[-1])
    return {
        "x": [round(float(v), 3) for v in points[:, 0]],
        "y": [round(float(v), 3) for v in points[:, 1]],
        "feasible": [bool(v) for v in feasible],
        "frontier": [bool(v) for v in frontier],
        "selected_index": selected,
        "xlabel": "成本",
        "ylabel": "期望损失",
    }


CASES["case-c-mechanism"] = {
    "figure_id": "FIG-01",
    "claim": "利用单调性将连续时间搜索降维为首次事件求解",
    "figure_type": "mechanism",
    "paper_context": "模型建立章节：方法为什么有效的机制图，节点按角色着色。",
    "mathematical_object": "mechanism",
    "required_data": "mechanism-structure (fixture)",
    "evidence_source": "benchmarks/visual-evidence fixture (mechanism structure)",
    "draft": lambda: FigurePlanRequestItem(
        section="model_building",
        purpose="说明单调性如何把连续时间搜索降维为首次事件求解",
        figure_type="mechanism",
        claim="利用单调性将连续时间搜索降维为首次事件求解",
        mathematical_object="mechanism",
        required_data=["mechanism-structure (fixture)"],
        evidence_source=["benchmarks/visual-evidence fixture (mechanism structure)"],
        importance="high",
    ),
    "panel_data_v2": lambda: _case_c_data(),
    "template_id": "mechanism-strategy",
}


def _case_c_data() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "continuous", "x": 0.12, "y": 0.72, "role": "input", "label": "连续时间搜索"},
            {"id": "monotone", "x": 0.40, "y": 0.72, "role": "assumption", "label": "单调性假设"},
            {"id": "first_event", "x": 0.68, "y": 0.72, "role": "calculation", "label": "首次事件求解"},
            {"id": "solution", "x": 0.90, "y": 0.40, "role": "evidence", "label": "登记最优解"},
            {"id": "limit", "x": 0.40, "y": 0.30, "role": "limitation", "label": "单峰前提"},
        ],
        "edges": [
            {"source": "continuous", "target": "monotone", "label": "降维"},
            {"source": "monotone", "target": "first_event", "label": "等价转化"},
            {"source": "first_event", "target": "solution"},
            {"source": "limit", "target": "monotone"},
        ],
    }


class FeatureCritic:
    """Deterministic mock critic checking rendered figure objects.

    It inspects the actually rendered Matplotlib figure for the evidence
    features the plan requires (threshold annotation, selected point, evidence
    node).  Verdicts are mock heuristics and are labelled ``mock=True``.
    """

    def __init__(self, case: dict[str, Any], figure_getter: Any) -> None:
        self._case = case
        self._figure_getter = figure_getter

    def critique(self, request: VisualCriticRequest) -> FigureCritique:
        figure = self._figure_getter()
        axes = figure.axes
        features: list[str] = []
        if request.figure_type == "temporal_evolution":
            has_marker = any(
                getattr(line, "get_linestyle", lambda: "-")() in {"--", ":"}
                for axis in axes
                for line in axis.lines
            )
            features = ["阈值/相位标注"] if has_marker else []
            missing = [] if features else ["阈值线与相位标注（critical_region_zoom 未落实）"]
        elif request.figure_type == "pareto_frontier":
            legend_texts = {
                text.get_text()
                for axis in axes
                if axis.get_legend() is not None
                for text in axis.get_legend().get_texts()
            }
            selected_present = any("Selected" in text or "已选" in text for text in legend_texts)
            features = ["已选方案高亮与前沿标签"] if selected_present else []
            missing = [] if features else ["推荐方案的高亮标记（constraint_overlay 未落实）"]
        else:
            evidence_present = any(
                "登记最优解" in str(text.get_text())
                for axis in axes
                for text in axis.texts
            )
            features = ["证据节点标注"] if evidence_present else []
            missing = [] if features else ["证据节点未按角色标注（机制图缺少可核对的证据元素）"]
        if missing:
            paper_value, clarity = "MEDIUM", 62
        else:
            paper_value, clarity = "HIGH", 88
        benchmark = {
            "claim_clarity": 8.0 if not missing else 5.0,
            "mathematical_relevance": 9.0,
            "information_density": 7.0,
            "figure_type_suitability": 8.0,
            "annotation_quality": 8.0 if not missing else 5.0,
            "academic_consistency": 8.0,
            "paper_integration": 7.0,
            "ai_style_risk_inverse": 9.0,
            "reproducibility": 8.0,
            "exemplar_similarity": 7.5,
        }
        return FigureCritique(
            figure_id=request.figure_id,
            round_index=request.round_index,
            claim=request.claim,
            keep=("数学结论以单一主视觉承载", *features),
            remove=(),
            change=(),
            missing=tuple(missing),
            why="Mock 判定：对渲染图形对象做确定性检查，仅验证修复循环与验收要点。",
            paper_value=paper_value,
            ai_style_risk="LOW",
            evidence_clarity=clarity,
            exemplar_level="CLOSE" if not missing else "BELOW",
            benchmark=benchmark,
            mock=True,
            source="mock_feature_critic",
        )


def run_case(name: str, case: dict[str, Any]) -> dict[str, Any]:
    directory = CASE_ROOT / name
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise FileExistsError(f"Case directory is not empty: {directory}")

    plan: FigurePlan = build_figure_plan(
        problem_type="optimization",
        core_innovations=(case["claim"],),
        drafts=[case["draft"]()],
    )
    (directory / "figure-plan.json").write_text(
        json.dumps(plan.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    latest_figure: list[Any] = []

    def render(panel_key: str) -> dict[str, Any]:
        data = case[f"panel_data_{panel_key}"]()
        figure = render_template(case["template_id"], data, PROFILES[PROFILE])
        latest_figure.clear()
        latest_figure.append(figure)
        manifest = export_figure(
            figure,
            directory / f"{case['figure_id']}.{panel_key}",
            profile=PROFILES[PROFILE],
            backend="matplotlib",
            provenance={
                "case": name,
                "template_id": case["template_id"],
                "panel_data": case["required_data"],
                "evidence_source": case["evidence_source"],
                "fixture": "synthetic seeded demo data, not competition results",
            },
        )
        import matplotlib.pyplot as plt

        plt.close(figure)
        return manifest

    render_v1 = render("v1") if "panel_data_v1" in case else None
    request = VisualCriticRequest(
        figure_id=case["figure_id"],
        claim=case["claim"],
        figure_type=case["figure_type"],
        paper_context=case["paper_context"],
        round_index=1,
        image_path=str((directory / f"{case['figure_id']}.v1.png").resolve())
        if render_v1
        else str((directory / f"{case['figure_id']}.v2.png").resolve()),
    )
    critic = FeatureCritic(case, lambda: latest_figure[0])
    if render_v1 is not None:
        first = critic.critique(request)
        if first.missing:
            # Repair round: re-render with the missing evidence features.
            render("v2")
    else:
        render("v2")
    result = run_repair_loop(request, critic, max_rounds=3)
    transcript = {
        "case": name,
        "fixture_notice": "合成演示数据（固定种子），非竞赛真实结果",
        "rounds": [
            {
                "round_index": item.round_index,
                "critique": item.critique.to_dict(),
                "repair_instructions": list(item.repair_instructions),
            }
            for item in result.rounds
        ],
        "stopped_because": result.stopped_because,
    }
    (directory / "repair-transcript.json").write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    audit = {finding["check_id"]: finding["passed"] for finding in plan.to_dict()["architecture_audit"]}
    return {
        "case": name,
        "plan_audit_all_passed": all(audit.values()),
        "repair_rounds": len(result.rounds),
        "stopped_because": result.stopped_because,
        "final_paper_value": result.final_critique.paper_value,
        "final_exemplar_level": result.final_critique.exemplar_level,
    }


def main() -> int:
    summaries = [run_case(name, case) for name, case in CASES.items()]
    (CASE_ROOT / "cases-summary.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
