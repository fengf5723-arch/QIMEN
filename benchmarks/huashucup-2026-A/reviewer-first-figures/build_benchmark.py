from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

from cumcm_lab.figures.academic_svg import render_academic_svg
from cumcm_lab.figures.export import export_figure
from cumcm_lab.figures.spec import (
    require_valid_figure_spec,
    sha256_file,
    write_figure_spec,
)
from cumcm_lab.figures.style import (
    SEMANTIC_COLORS,
    FigureProfile,
    add_panel_label,
    clean_axis,
    publication_style,
)


HERE = Path(__file__).resolve().parent
MANIFEST_PATH = HERE / "source-manifest.json"
PLAN_PATH = HERE / "figure-plan.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the HuashuCup 2026 A reviewer-first figure benchmark"
    )
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, value: Any) -> Path:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite benchmark artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def stage_sources(source_root: Path, workspace: Path) -> dict[str, dict[str, Any]]:
    manifest = load_json(MANIFEST_PATH)
    records: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for item in manifest["files"]:
        source = source_root.joinpath(*str(item["source"]).split("/"))
        if not source.is_file():
            raise FileNotFoundError(f"Missing allowlisted source: {item['source']}")
        actual_hash = sha256_file(source)
        if actual_hash.lower() != str(item["sha256"]).lower():
            raise ValueError(f"Source hash mismatch: {item['id']}")
        if source.stat().st_size != int(item["bytes"]):
            raise ValueError(f"Source byte-size mismatch: {item['id']}")
        staged = workspace.joinpath(*str(item["staged"]).split("/"))
        if staged.exists():
            raise FileExistsError(f"Refusing to overwrite staged source: {staged}")
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, staged)
        staged_hash = sha256_file(staged)
        if staged_hash.lower() != actual_hash.lower():
            raise ValueError(f"Staged snapshot differs from source: {item['id']}")
        record = {
            "id": item["id"],
            "source_relative": item["source"],
            "staged": item["staged"],
            "sha256": staged_hash,
            "bytes": staged.stat().st_size,
            "source_read_only": True,
        }
        records.append(record)
        by_id[str(item["id"])] = record
    plan_target = workspace / "figure-plan.json"
    shutil.copy2(PLAN_PATH, plan_target)
    snapshot = {
        "schema_version": 1,
        "source_archive_role": manifest["source_archive_role"],
        "source_files_unchanged": True,
        "model_runner_invoked": False,
        "monte_carlo_invoked": False,
        "search_or_optimization_invoked": False,
        "files": records,
        "figure_plan": {
            "path": "figure-plan.json",
            "sha256": sha256_file(plan_target),
        },
    }
    write_json(workspace / "source-snapshot-manifest.json", snapshot)
    return by_id


def prepare_panel_data(workspace: Path) -> dict[str, Path]:
    q1 = load_json(workspace / "source/interfaces/q1.json")
    q2_rows = read_csv(workspace / "source/data/q2_probability.csv")
    q3 = load_json(workspace / "source/interfaces/q3.json")
    q3_curve = read_csv(workspace / "source/data/q3_curve.csv")
    q3_quantiles = read_csv(workspace / "source/data/q3_quantiles.csv")
    q3_first = read_csv(workspace / "source/data/q3_first_passage.csv")
    q4 = load_json(workspace / "source/interfaces/q4.json")
    q4_local = read_csv(workspace / "source/data/q4_local.csv")
    q4_strict = read_csv(workspace / "source/data/q4_strict.csv")

    q1_data = {
        "results": q1["正式结果"],
        "paths": q1["代表性严格路径"],
        "disconnection": q1["组1断开证据"],
        "threshold_nm": q1["统一模型语义"]["导通阈值_nm"],
    }
    q2_data = {
        "volume_percent": [float(row["体积分数_百分比"]) for row in q2_rows],
        "count_a": [int(row["介质A数量"]) for row in q2_rows],
        "successes": [int(row["导通次数"]) for row in q2_rows],
        "trials": [int(row["模拟次数"]) for row in q2_rows],
        "probability": [float(row["导通概率"]) for row in q2_rows],
        "lower": [float(row["Wilson95下限"]) for row in q2_rows],
        "upper": [float(row["Wilson95上限"]) for row in q2_rows],
    }
    q3_data = {
        "candidate": q3["正式结果"],
        "previous": q3["临界前一点"],
        "curve": [
            {
                "volume_percent": float(row["体积分数_百分比"]),
                "count_a": int(row["介质A数量"]),
                "successes": int(row["导通次数"]),
                "trials": int(row["模拟次数"]),
                "probability": float(row["导通概率"]),
                "lower": float(row["Wilson95下限"]),
                "upper": float(row["Wilson95上限"]),
            }
            for row in q3_curve
        ],
        "quantiles": [
            {
                "quantile": row["分位点"],
                "count_a": int(row["临界介质数量"]),
                "right_censored": int(row["右删失样本数"]),
            }
            for row in q3_quantiles
        ],
        "first_passage": [
            None if row["是否右删失"].lower() == "true" else int(row["首次导通介质数量"])
            for row in q3_first
        ],
    }
    q4_data = {
        "candidate": q4["经验候选"],
        "cheaper_neighbor": q4["临界更便宜邻点"],
        "coverage": q4["搜索覆盖"],
        "allowed_claim": q4["允许结论"],
        "forbidden_claim": q4["禁止结论"],
        "strict": [
            {
                "count_a": int(row["N_A"]),
                "count_b": int(row["N_B"]),
                "successes": int(row["successes"]),
                "probability": float(row["p_hat"]),
                "lower": float(row["Wilson95_lower"]),
                "upper": float(row["Wilson95_upper"]),
                "status": row["status"],
                "cost": float(row["actual_cost"]),
                "role": row["candidate_role"],
            }
            for row in q4_strict
        ],
        "local": [
            {
                "count_a": int(row["N_A"]),
                "count_b": int(row["N_B"]),
                "successes": int(row["successes"]),
                "probability": float(row["p_hat"]),
                "lower": float(row["Wilson95_lower"]),
                "upper": float(row["Wilson95_upper"]),
                "status": row["status"],
                "cost": float(row["actual_cost"]),
            }
            for row in q4_local
        ],
    }
    values = {"q1": q1_data, "q2": q2_data, "q3": q3_data, "q4": q4_data}
    paths: dict[str, Path] = {}
    for question, value in values.items():
        path = workspace / "panel-data" / f"{question}.json"
        write_json(path, value)
        paths[question] = path
    return paths


def _source_evidence(
    workspace: Path,
    source_records: Mapping[str, Mapping[str, Any]],
    source_ids: Iterable[str],
    panel_path: Path,
) -> list[dict[str, Any]]:
    result = [
        {
            "source_id": str(source_id),
            "path": str(source_records[source_id]["staged"]),
            "sha256": str(source_records[source_id]["sha256"]),
            "evidence_type": "frozen_or_registered_source",
            "source_experiment": "HUASHU-2026A-FROZEN",
        }
        for source_id in source_ids
    ]
    result.append(
        {
            "source_id": "panel-data",
            "path": panel_path.relative_to(workspace).as_posix(),
            "sha256": sha256_file(panel_path),
            "evidence_type": "deterministic_panel_projection",
            "source_experiment": "HUASHU-2026A-FROZEN",
        }
    )
    return result


def make_spec(
    *,
    workspace: Path,
    source_records: Mapping[str, Mapping[str, Any]],
    panel_path: Path,
    figure_id: str,
    question_id: str,
    conclusion: str,
    reviewer_question: str,
    why_figure: str,
    evidence_role: str,
    modality: str,
    source_ids: tuple[str, ...],
    panels: list[dict[str, Any]],
    profile: FigureProfile,
    caption: dict[str, str],
    allowed: list[str],
    qualifiers: list[str],
    forbidden: list[str],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "figure_id": figure_id,
        "question_id": question_id,
        "core_conclusion": conclusion,
        "reviewer_question": reviewer_question,
        "why_figure": why_figure,
        "evidence_role": evidence_role,
        "modality": modality,
        "backend": "matplotlib",
        "claim_ids": [f"HUASHU-{question_id}-FROZEN"],
        "source_evidence": _source_evidence(
            workspace, source_records, source_ids, panel_path
        ),
        "epistemic_boundary": {
            "allowed_claims": allowed,
            "required_qualifiers": qualifiers,
            "forbidden_claims": forbidden,
        },
        "panels": panels,
        "statistics": {"source": "frozen interfaces and registered CSV/JSON only"},
        "layout": {
            "profile": profile.name,
            "width_mm": profile.width_mm,
            "height_mm": profile.height_mm,
            "minimum_text_pt": profile.minimum_text_pt,
            "reading_order": [panel["panel_id"] for panel in panels],
        },
        "caption": caption,
        "qa": {
            "required_checks": [
                "source_hash",
                "editable_svg_text",
                "final_size_text",
                "clipping",
                "annotation_overlap",
                "caption_consistency",
                "paper_pdf",
            ],
            "reviewer_checks": [reviewer_question],
        },
        "status": "planned",
    }


def profile(name: str, height_mm: float) -> FigureProfile:
    width = 89.0 if name == "single_column" else 183.0
    return FigureProfile(name, width, height_mm, 7.2, 5.5, 8.0, 0.9, 3.5)


def render_q1(data: Mapping[str, Any], selected: FigureProfile) -> Any:
    with publication_style(selected):
        figure = plt.figure(figsize=selected.figsize)
        grid = figure.add_gridspec(1, 2, width_ratios=[1.6, 0.85], wspace=0.28)
        left = figure.add_subplot(grid[0, 0])
        right = figure.add_subplot(grid[0, 1])
        left.set_xlim(0, 1)
        left.set_ylim(0.25, 3.55)
        left.axis("off")
        paths = {
            "组1": ["S", "断开", "T"],
            "组2": ["S", "4", "14", "26", "41", "T"],
            "组3": ["S", "65", "266", "218", "353", "T"],
        }
        statuses = {str(item["组别"]): bool(item["是否导通"]) for item in data["results"]}
        for row, group in enumerate(("组1", "组2", "组3")):
            y = 3.0 - row
            labels = paths[group]
            xs = np.linspace(0.15, 0.92, len(labels))
            connected = statuses[group]
            color = SEMANTIC_COLORS["feasible"] if connected else SEMANTIC_COLORS["infeasible"]
            left.text(0.00, y, group, va="center", fontweight="bold")
            left.plot(xs, [y] * len(xs), color=SEMANTIC_COLORS["neutral_light"], linewidth=1.4)
            for x, label in zip(xs, labels):
                if label == "断开":
                    left.plot([x - 0.03, x + 0.03], [y - 0.05, y + 0.05], color=color, linewidth=1.5)
                    left.plot([x - 0.03, x + 0.03], [y + 0.05, y - 0.05], color=color, linewidth=1.5)
                else:
                    left.scatter([x], [y], s=34, color=color if label in {"S", "T"} else SEMANTIC_COLORS["primary"], zorder=3)
                    left.text(x, y - 0.18, label, ha="center", va="top")
            left.text(
                0.99,
                y,
                "导通" if connected else "不导通",
                ha="right",
                va="center",
                color=color,
                fontweight="bold",
            )
        left.text(
            0.02,
            0.30,
            "组2、组3：严格接触路径证书\n组1：全局最小跨分量距离证伪",
            color=SEMANTIC_COLORS["neutral_mid"],
            va="top",
        )
        add_panel_label(left, "a", selected)

        threshold = float(data["threshold_nm"])
        distance = float(data["disconnection"]["两侧最近实体距离_nm"])
        right.set_xscale("log")
        right.hlines([0, 1], 1.0, [threshold, distance], color=[SEMANTIC_COLORS["threshold"], SEMANTIC_COLORS["infeasible"]], linewidth=3)
        right.scatter([threshold, distance], [0, 1], color=[SEMANTIC_COLORS["threshold"], SEMANTIC_COLORS["infeasible"]], s=30, zorder=3)
        right.set_yticks([0, 1], ["接触阈值", "组1最近实体"])
        right.set_xlim(1, 500)
        right.set_ylim(-0.55, 1.55)
        right.set_xlabel("距离 / nm（对数坐标）")
        right.annotate(f"{threshold:.1f} nm", (threshold, 0), xytext=(6, 8), textcoords="offset points")
        right.annotate(f"{distance:.4f} nm", (distance, 1), xytext=(-3, 8), textcoords="offset points", ha="right")
        clean_axis(right, "x")
        add_panel_label(right, "b", selected)
        figure.subplots_adjust(left=0.05, right=0.97, top=0.93, bottom=0.18)
        return figure


def render_q2(data: Mapping[str, Any], selected: FigureProfile) -> Any:
    x = np.asarray(data["volume_percent"], dtype=float)
    y = np.asarray(data["probability"], dtype=float)
    low = np.asarray(data["lower"], dtype=float)
    high = np.asarray(data["upper"], dtype=float)
    with publication_style(selected):
        figure, axis = plt.subplots(figsize=selected.figsize)
        axis.errorbar(
            x,
            y,
            yerr=np.vstack([y - low, high - y]),
            fmt="o",
            color=SEMANTIC_COLORS["primary"],
            ecolor=SEMANTIC_COLORS["primary"],
            capsize=3,
            linewidth=1.0,
            markersize=4.5,
        )
        for index, (xi, yi, successes, trials, count_a) in enumerate(zip(
            x, y, data["successes"], data["trials"], data["count_a"]
        )):
            x_offset = 17 if index == 0 else 0
            alignment = "left" if index == 0 else "center"
            y_offset = 8 if yi < 0.9 else -27
            axis.annotate(
                f"{successes}/{trials}\nN={count_a}",
                (xi, yi),
                xytext=(x_offset, y_offset),
                textcoords="offset points",
                ha=alignment,
                va="bottom",
            )
        axis.set_xlabel("A介质体积分数")
        axis.set_ylabel("经验导通频率")
        axis.set_xticks(x)
        axis.set_xticklabels([f"{value:.2f}%" for value in x])
        axis.set_ylim(0, 1.04)
        clean_axis(axis, "y")
        axis.text(
            0.02,
            0.96,
            "点：固定样本中的经验频率\n线段：Wilson 95%区间",
            transform=axis.transAxes,
            va="top",
            color=SEMANTIC_COLORS["neutral_mid"],
        )
        axis.text(
            0.98,
            0.055,
            "经验频率 ≠ 真实概率；登记点间不插值",
            transform=axis.transAxes,
            ha="right",
            color=SEMANTIC_COLORS["infeasible"],
        )
        figure.subplots_adjust(left=0.19, right=0.96, top=0.94, bottom=0.21)
        return figure


def render_q3(data: Mapping[str, Any], selected: FigureProfile) -> Any:
    curve = [item for item in data["curve"] if 570 <= int(item["count_a"]) <= 660]
    counts = np.asarray([item["count_a"] for item in curve], dtype=float)
    probability = np.asarray([item["probability"] for item in curve], dtype=float)
    lower = np.asarray([item["lower"] for item in curve], dtype=float)
    upper = np.asarray([item["upper"] for item in curve], dtype=float)
    finite = np.asarray([item for item in data["first_passage"] if item is not None], dtype=float)
    quantiles = {item["quantile"]: item["count_a"] for item in data["quantiles"]}
    with publication_style(selected):
        figure, axes = plt.subplots(1, 2, figsize=selected.figsize)
        left, right = axes
        left.fill_between(counts, lower, upper, color=SEMANTIC_COLORS["primary_light"], linewidth=0)
        left.plot(counts, probability, color=SEMANTIC_COLORS["primary"], marker="o", markersize=3.2)
        left.axhline(0.90, color=SEMANTIC_COLORS["threshold"], linestyle="--", linewidth=0.9)
        previous = data["previous"]
        candidate = data["candidate"]
        left.scatter([previous["最低介质A数量"] if "最低介质A数量" in previous else 614], [previous["经验导通概率"]], marker="x", s=38, color=SEMANTIC_COLORS["infeasible"], zorder=4)
        left.scatter([candidate["最低介质A数量"]], [candidate["经验导通概率"]], marker="*", s=85, color=SEMANTIC_COLORS["selected"], zorder=5)
        left.annotate("614: 4493/5000", (614, previous["经验导通概率"]), xytext=(-68, -26), textcoords="offset points", color=SEMANTIC_COLORS["infeasible"], arrowprops={"arrowstyle": "->", "lw": 0.7, "color": SEMANTIC_COLORS["infeasible"]})
        left.annotate("点估计首次达标", (615, candidate["经验导通概率"]), xytext=(12, 20), textcoords="offset points", color=SEMANTIC_COLORS["selected"], fontweight="bold", arrowprops={"arrowstyle": "->", "lw": 0.7, "color": SEMANTIC_COLORS["selected"]})
        left.text(
            0.02,
            0.96,
            "N=615：4507/5000\nWilson 95% [0.8928, 0.9094]\n区间仍跨越 0.90",
            transform=left.transAxes,
            va="top",
            color=SEMANTIC_COLORS["neutral_mid"],
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88, "pad": 1.5},
        )
        left.set_xlabel("A介质数量 N")
        left.set_ylabel("经验导通频率")
        left.set_xlim(570, 660)
        left.set_ylim(0.76, 0.98)
        clean_axis(left, "y")
        add_panel_label(left, "a", selected)

        bins = np.arange(250, 726, 20)
        right.hist(finite, bins=bins, color=SEMANTIC_COLORS["primary_light"], edgecolor="white")
        for label, color in (("P50", SEMANTIC_COLORS["primary"]), ("P90", SEMANTIC_COLORS["selected"]), ("P95", SEMANTIC_COLORS["secondary"])):
            value = float(quantiles[label])
            right.axvline(value, color=color, linestyle="--", linewidth=1.0)
            right.text(value, 0.91, f"K-{label}={value:.0f}", transform=right.get_xaxis_transform(), rotation=90, va="top", ha="right", color=color)
        censored = len(data["first_passage"]) - len(finite)
        right.text(
            0.03,
            0.95,
            f"有限首达 {len(finite)}/5000\n右删失 {censored}/5000（N=707）",
            transform=right.transAxes,
            ha="left",
            va="top",
            color=SEMANTIC_COLORS["neutral_mid"],
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.82, "pad": 1.5},
        )
        right.set_xlabel("首次导通A数量 K")
        right.set_ylabel("world数")
        clean_axis(right, "y")
        add_panel_label(right, "b", selected)
        figure.subplots_adjust(left=0.08, right=0.98, top=0.93, bottom=0.19, wspace=0.31)
        return figure


def render_q4(data: Mapping[str, Any], selected: FigureProfile) -> Any:
    strict = list(data["strict"])
    local = list(data["local"])
    with publication_style(selected):
        figure, axes = plt.subplots(1, 2, figsize=selected.figsize, gridspec_kw={"width_ratios": [1.05, 1.25]})
        left, right = axes
        strict_sorted = sorted(strict, key=lambda item: item["cost"])
        labels = [f"({item['count_a']},{item['count_b']})" for item in strict_sorted]
        ypos = np.arange(len(strict_sorted))
        for index, item in enumerate(strict_sorted):
            feasible = item["status"] == "EMPIRICAL_FEASIBLE"
            is_selected = (item["count_a"], item["count_b"]) == (610, 17)
            color = SEMANTIC_COLORS["selected"] if is_selected else (SEMANTIC_COLORS["feasible"] if feasible else SEMANTIC_COLORS["infeasible"])
            left.plot([item["lower"], item["upper"]], [index, index], color=color, linewidth=1.1)
            left.scatter([item["probability"]], [index], marker="*" if is_selected else ("o" if feasible else "x"), s=65 if is_selected else 24, color=color, zorder=3)
        left.axvline(0.90, color=SEMANTIC_COLORS["threshold"], linestyle="--", linewidth=0.9)
        left.set_yticks(ypos, labels)
        left.invert_yaxis()
        left.set_xlim(0.889, 0.910)
        left.set_xlabel("经验频率与 Wilson 95%区间")
        clean_axis(left, "x")
        add_panel_label(left, "a", selected)

        x = np.asarray([item["count_a"] for item in local], dtype=float)
        y = np.asarray([item["count_b"] for item in local], dtype=float)
        delta = np.asarray([item["successes"] - 4500 for item in local], dtype=float)
        norm = TwoSlopeNorm(vmin=min(-110.0, float(delta.min())), vcenter=0, vmax=max(5.0, float(delta.max())))
        cmap = LinearSegmentedColormap.from_list("evaluated", ["#D7E5EF", "#F7F7F4", SEMANTIC_COLORS["feasible"]])
        scatter = right.scatter(x, y, c=delta, cmap=cmap, norm=norm, marker="s", s=15, edgecolors="none")
        right.scatter([610], [17], marker="*", s=100, color=SEMANTIC_COLORS["selected"], edgecolor="white", linewidth=0.7, zorder=4)
        right.scatter([610], [16], marker="x", s=38, color=SEMANTIC_COLORS["infeasible"], zorder=4)
        right.annotate("(610,17)\n9.0833元", (610, 17), xytext=(-47, 20), textcoords="offset points", color=SEMANTIC_COLORS["selected"], fontweight="bold", arrowprops={"arrowstyle": "->", "lw": 0.7, "color": SEMANTIC_COLORS["selected"]})
        right.set_xlabel("A介质数量")
        right.set_ylabel("B介质数量")
        right.set_xlim(603.5, 613.5)
        right.set_ylim(-2, 81)
        clean_axis(right)
        colorbar = figure.colorbar(scatter, ax=right, fraction=0.045, pad=0.025)
        colorbar.set_label("已评估点：导通次数 − 4500")
        right.text(0.02, 0.98, "仅显示已评估候选\n最大已评估 B=79", transform=right.transAxes, va="top", color=SEMANTIC_COLORS["neutral_mid"])
        add_panel_label(right, "b", selected)
        figure.text(0.5, 0.025, "固定 SEARCH BANK｜严格低成本域未全覆盖｜FINAL HOLDOUT 未启动", ha="center", color=SEMANTIC_COLORS["infeasible"])
        figure.subplots_adjust(left=0.09, right=0.93, top=0.93, bottom=0.19, wspace=0.34)
        return figure


def render_and_record(
    workspace: Path,
    spec: dict[str, Any],
    selected: FigureProfile,
    figure: Any,
) -> dict[str, Any]:
    specs = workspace / "specs"
    planned_path = specs / f"{spec['figure_id']}.planned.json"
    require_valid_figure_spec(spec, project=workspace, verify_hashes=True)
    write_figure_spec(planned_path, spec)
    output_base = workspace / "figures" / str(spec["figure_id"])
    try:
        manifest = export_figure(
            figure,
            output_base,
            profile=selected,
            provenance={
                "figure_spec": planned_path.relative_to(workspace).as_posix(),
                "benchmark": "huashucup-2026-A-reviewer-first",
                "model_or_simulation_rerun": False,
            },
        )
    finally:
        plt.close(figure)
    rendered = dict(spec)
    rendered["status"] = "rendered"
    rendered["render"] = {
        "backend": "matplotlib",
        "entrypoint": "benchmarks/huashucup-2026-A/reviewer-first-figures/build_benchmark.py",
        "outputs": [
            {
                "path": f"figures/{item['path']}",
                "sha256": item["sha256"],
                "format": item["format"],
            }
            for item in manifest["outputs"]
        ],
    }
    require_valid_figure_spec(rendered, project=workspace, verify_hashes=True)
    rendered_path = specs / f"{spec['figure_id']}.rendered.json"
    write_figure_spec(rendered_path, rendered)
    return {
        "figure_id": spec["figure_id"],
        "planned_spec": planned_path.relative_to(workspace).as_posix(),
        "rendered_spec": rendered_path.relative_to(workspace).as_posix(),
        "manifest": output_base.with_suffix(".manifest.json").relative_to(workspace).as_posix(),
        "automated_qa_passed": bool(manifest["object_qa"]["passed"] and manifest["bundle_qa"]["passed"]),
        "findings": manifest["object_qa"]["findings"] + manifest["bundle_qa"]["findings"],
    }


def build_specs_and_figures(
    workspace: Path,
    source_records: Mapping[str, Mapping[str, Any]],
    panel_paths: Mapping[str, Path],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = {key: load_json(path) for key, path in panel_paths.items()}
    q1_profile = profile("double_column", 82)
    q2_profile = profile("single_column", 74)
    q3_profile = profile("double_column", 88)
    q4_profile = profile("double_column", 96)

    captions = {
        "RF-FIG-01-Q1-CERTIFICATES": {
            "lead": "第一问三组结论由路径证书与断开距离证书直接支撑。",
            "methods": "组2和组3显示正式模型A下的严格SOURCE—SINK路径；组1比较全局最小跨分量实体距离304.4011 nm与接触阈值1.8 nm。",
            "limitations": "二维拓扑示意不替代三维距离计算；数值证书来自冻结Q1接口与验证输出。",
        },
        "RF-FIG-02-Q2-WILSON": {
            "lead": "四个登记填充率上的经验导通频率随A介质数量增加而上升。",
            "methods": "每个点使用同一批M=1000随机世界，竖线为登记的Wilson 95%区间；不对四点之间作连续插值。",
            "uncertainty": "区间表达有限重复抽样条件下二项频率的不确定性。",
            "limitations": "经验频率不等于真实导通概率。",
        },
        "RF-FIG-03-Q3-FIRST-PASSAGE": {
            "lead": "N=615是5000个固定随机世界中经验频率首次达到0.90的点估计阈值。",
            "methods": "左图叠加登记概率曲线、Wilson 95%区间以及N=614与615的冻结计数；右图显示4977个有限首次导通数量，另有23个样本在N=707处右删失。",
            "uncertainty": "N=615的Wilson区间[0.8928,0.9094]仍跨越0.90。",
            "limitations": "该图不证明真实概率以95%置信水平超过0.90。",
        },
        "RF-FIG-04-Q4-BOUNDARY": {
            "lead": "(610,17)是固定SEARCH BANK及当前分层搜索范围内成本最低的经验可行混合候选。",
            "methods": "左图比较登记临界候选的经验频率及Wilson 95%区间；右图只绘制Gate7实际评估的局部候选，并以导通次数相对4500着色。候选成本为9.0833元，便宜邻点(610,16)为4499/5000。",
            "uncertainty": "(610,17)为4500/5000，Wilson 95%区间[0.8914,0.9080]。",
            "limitations": "严格低成本域未全覆盖且FINAL HOLDOUT未启动，故不作全局最优或真实概率已达0.90的声明。",
        },
    }

    specs = [
        make_spec(
            workspace=workspace,
            source_records=source_records,
            panel_path=panel_paths["q1"],
            figure_id="RF-FIG-01-Q1-CERTIFICATES",
            question_id="Q1",
            conclusion="Groups 2 and 3 have strict paths; group 1 is disconnected by a certified distance gap.",
            reviewer_question="Can each Q1 verdict be checked without relying on 3D perspective?",
            why_figure="Path topology and the distance-threshold certificate must be read together.",
            evidence_role="conclusion",
            modality="structure_path_2d3d",
            source_ids=("q1-interface", "q1-input", "q1-paths", "q1-disconnection"),
            panels=[
                {"panel_id": "a", "question": "Which strict path or break supports each verdict?", "visual": "Compact path certificates", "source_ids": ["panel-data", "q1-paths"]},
                {"panel_id": "b", "question": "How far is group 1 from the contact threshold?", "visual": "Log-scale distance certificate", "source_ids": ["panel-data", "q1-disconnection"]},
            ],
            profile=q1_profile,
            caption=captions["RF-FIG-01-Q1-CERTIFICATES"],
            allowed=["Q1 formal result is [disconnected, connected, connected] under Model A."],
            qualifiers=["The 2D topology is paired with the frozen 3D distance certificate."],
            forbidden=["Do not infer exact distance from apparent drawing geometry."],
        ),
        make_spec(
            workspace=workspace,
            source_records=source_records,
            panel_path=panel_paths["q2"],
            figure_id="RF-FIG-02-Q2-WILSON",
            question_id="Q2",
            conclusion="Registered empirical conduction frequency rises across the four evaluated fill fractions.",
            reviewer_question="How different are the four empirical frequencies and their registered uncertainty?",
            why_figure="Intervals and the nonuniform change across four points are harder to compare in a table alone.",
            evidence_role="conclusion",
            modality="trend_uncertainty",
            source_ids=("q2-interface", "q2-probability"),
            panels=[{"panel_id": "a", "question": "What was observed at each evaluated fill fraction?", "visual": "Unconnected point estimates with Wilson intervals", "source_ids": ["panel-data", "q2-probability"]}],
            profile=q2_profile,
            caption=captions["RF-FIG-02-Q2-WILSON"],
            allowed=["The four registered empirical frequencies are 0.070, 0.209, 0.481, and 0.995."],
            qualifiers=["Each point uses M=1000 and displays its Wilson interval."],
            forbidden=["Do not call empirical frequency the true conduction probability or interpolate unobserved fill fractions."],
        ),
        make_spec(
            workspace=workspace,
            source_records=source_records,
            panel_path=panel_paths["q3"],
            figure_id="RF-FIG-03-Q3-FIRST-PASSAGE",
            question_id="Q3",
            conclusion="N=615 is the first point-estimate crossing, while first-passage counts vary substantially across fixed worlds.",
            reviewer_question="Why is N=615 selected and how heterogeneous are the fixed worlds?",
            why_figure="Threshold adjacency, interval overlap, distribution, and censoring require a joint visual.",
            evidence_role="conclusion",
            modality="trend_uncertainty",
            source_ids=("q3-interface", "q3-freeze", "q3-curve", "q3-quantiles", "q3-first-passage"),
            panels=[
                {"panel_id": "a", "question": "Where does the empirical curve cross 0.90?", "visual": "Local curve, interval, and 614/615 counts", "source_ids": ["panel-data", "q3-interface", "q3-curve"]},
                {"panel_id": "b", "question": "How variable are world-level first-passage counts?", "visual": "First-passage distribution, quantiles, and censoring", "source_ids": ["panel-data", "q3-first-passage", "q3-quantiles"]},
            ],
            profile=q3_profile,
            caption=captions["RF-FIG-03-Q3-FIRST-PASSAGE"],
            allowed=["N=615 is the first frozen point-estimate crossing at 4507/5000."],
            qualifiers=["The Wilson interval crosses 0.90 and 23 worlds are right-censored at N=707."],
            forbidden=["Do not claim a 95% proof that the true probability exceeds 0.90."],
        ),
        make_spec(
            workspace=workspace,
            source_records=source_records,
            panel_path=panel_paths["q4"],
            figure_id="RF-FIG-04-Q4-BOUNDARY",
            question_id="Q4",
            conclusion="The reported candidate is empirically feasible on the fixed SEARCH BANK but remains statistically and computationally boundary-limited.",
            reviewer_question="Why report (610,17), and what prevents a global or true-probability claim?",
            why_figure="The critical intervals and actual search coverage must be visible together.",
            evidence_role="robustness",
            modality="pareto_feasible_region",
            source_ids=("q4-interface", "q4-staircase", "q4-local", "q4-strict"),
            panels=[
                {"panel_id": "a", "question": "Are the critical candidates statistically separated from 0.90?", "visual": "Registered Wilson interval forest", "source_ids": ["panel-data", "q4-strict"]},
                {"panel_id": "b", "question": "Which local candidates were actually evaluated?", "visual": "Evaluated-point coverage map", "source_ids": ["panel-data", "q4-local"]},
            ],
            profile=q4_profile,
            caption=captions["RF-FIG-04-Q4-BOUNDARY"],
            allowed=["(610,17) is the lowest-cost empirical feasible candidate within the registered search scope."],
            qualifiers=["Fixed SEARCH BANK; strict cheaper domain incomplete; FINAL HOLDOUT absent."],
            forbidden=["Do not claim global optimality or certify the true probability at 0.90."],
        ),
    ]
    figures = [
        render_q1(data["q1"], q1_profile),
        render_q2(data["q2"], q2_profile),
        render_q3(data["q3"], q3_profile),
        render_q4(data["q4"], q4_profile),
    ]
    reports = [
        render_and_record(workspace, spec, selected, figure)
        for spec, selected, figure in zip(
            specs, (q1_profile, q2_profile, q3_profile, q4_profile), figures
        )
    ]

    scene = {
        "nodes": [
            {"id": "entity", "x": 0.08, "y": 0.62, "label": "三维实体", "role": "input"},
            {"id": "judge", "x": 0.30, "y": 0.62, "label": "接触判定", "role": "calculation"},
            {"id": "graph", "x": 0.52, "y": 0.62, "label": "SOURCE—SINK", "role": "calculation"},
            {"id": "bank", "x": 0.74, "y": 0.62, "label": "固定随机银行", "role": "assumption"},
            {"id": "claim", "x": 0.92, "y": 0.62, "label": "分级结论", "role": "evidence"},
        ],
        "edges": [
            {"source": "entity", "target": "judge", "label": "真实距离"},
            {"source": "judge", "target": "graph", "label": "写入边"},
            {"source": "graph", "target": "bank", "label": "逐world"},
            {"source": "bank", "target": "claim", "label": "频率/区间"},
        ],
        "limitation": "启发式只缩小候选；可行性仍由同一判定器给出，未完成证据不得升级。",
    }
    supplement_path = workspace / "figures" / "RF-SUP-01-EVIDENCE-PIPELINE.svg"
    supplement_manifest = render_academic_svg(
        scene, supplement_path, width_mm=183, height_mm=62
    )
    supplement_manifest_path = workspace / "figures" / "RF-SUP-01-EVIDENCE-PIPELINE.manifest.json"
    write_json(supplement_manifest_path, supplement_manifest)
    write_json(workspace / "captions.json", captions)
    return reports, {
        "path": supplement_path.relative_to(workspace).as_posix(),
        "manifest": supplement_manifest_path.relative_to(workspace).as_posix(),
        "backend": "academic_svg",
    }


def main() -> int:
    args = parse_args()
    source_root = args.source_root.resolve()
    workspace = args.workspace.resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f"Source root not found: {source_root}")
    if workspace.exists() and any(workspace.iterdir()):
        raise FileExistsError(f"Workspace must be new or empty: {workspace}")
    workspace.mkdir(parents=True, exist_ok=True)
    source_records = stage_sources(source_root, workspace)
    panel_paths = prepare_panel_data(workspace)
    reports, supplement = build_specs_and_figures(workspace, source_records, panel_paths)
    passed = all(item["automated_qa_passed"] for item in reports)
    summary = {
        "schema_version": 1,
        "benchmark": "huashucup-2026-A-reviewer-first-figures",
        "source_snapshot": "source-snapshot-manifest.json",
        "figure_plan": "figure-plan.json",
        "figures": reports,
        "supplement": supplement,
        "automated_figure_qa_passed": passed,
        "model_runner_invoked": False,
        "monte_carlo_invoked": False,
        "search_or_optimization_invoked": False,
        "paper_pdf_pending": True,
        "blind_review_pending": True,
    }
    write_json(workspace / "benchmark-build-summary.json", summary)
    print(f"WORKSPACE={workspace}")
    print(f"AUTOMATED_FIGURE_QA_PASSED={str(passed).lower()}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
