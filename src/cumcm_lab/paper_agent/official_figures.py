"""Official One-Click figures: data → purpose → template → audit → caption → export."""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

from ..figures.caption import build_caption
from ..figures.consistency import FigureConsistencyError, audit_formal_figure, check_claim_against_data
from ..figures.export import export_figure
from ..figures.spec import sha256_file
from ..figures.templates import render_template
from .io import evidence_ref, write_json

NOT_RUN = frozenset({"planned", "not_run", "NOT_RUN", "DESIGNED_NOT_RUN", "PLANNED"})
PROFILE = "competition_double_column"


def _dirs(run_dir: Path) -> dict[str, Path]:
    root = Path(run_dir) / "figures"
    paths = {
        "root": root,
        "svg": root / "svg",
        "pdf": root / "pdf",
        "png": root / "png",
        "specs": root / "figure-specs",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def _skeleton_sites(a: float) -> list[list[float]]:
    return [[0.0, 0.0]] + [
        [a * math.cos(k * math.pi / 3.0), a * math.sin(k * math.pi / 3.0)] for k in range(6)
    ]


def _publish(
    run_dir: Path,
    *,
    figure_id: str,
    template: str,
    data: dict[str, Any],
    purpose: str,
    claim_supported: str,
    data_source: str,
    experiment_status: str,
    values: list[float],
    extra_caption_numbers: dict[str, Any],
    units: str,
    xlabel: str = "",
    ylabel: str = "",
    series: list[str] | None = None,
    comparison: str = "",
    trend: str = "",
    limitations: str = "",
) -> dict[str, Any]:
    if experiment_status in NOT_RUN:
        raise FigureConsistencyError("NOT_RUN_EXPERIMENT_BLOCKED_FROM_FORMAL_FIGURE")
    dirs = _dirs(run_dir)
    caption = build_caption(
        figure_id=figure_id,
        purpose=purpose,
        xlabel=xlabel,
        ylabel=ylabel,
        series=series or [],
        comparison=comparison,
        trend=trend,
        units=units,
        claim=claim_supported,
        limitations=limitations or "仅在已登记实验范围内成立。",
        numbers=extra_caption_numbers,
    )
    audit_formal_figure(
        purpose=purpose,
        values=values,
        caption=caption["text"],
        source_status=experiment_status,
        extra=extra_caption_numbers,
    )
    figure = render_template(template, data, PROFILE)
    base = dirs["root"] / figure_id
    manifest = export_figure(
        figure,
        base,
        profile=PROFILE,
        png_dpi=300,
        provenance={
            "figure_id": figure_id,
            "data_source": data_source,
            "claim_supported": claim_supported,
            "experiment_status": experiment_status,
            "synthetic": False,
        },
    )
    import matplotlib.pyplot as plt

    plt.close(figure)
    outputs = {}
    for item in manifest["outputs"]:
        src = dirs["root"] / item["path"]
        kind = item["format"]
        dest = dirs[kind] / src.name
        if src.is_file():
            shutil.copy2(src, dest)
            outputs[kind] = dest.as_posix()
    png_path = dirs["png"] / f"{figure_id}.png"
    if not png_path.is_file():
        png_path = dirs["root"] / f"{figure_id}.png"
    spec = {
        "figure_id": figure_id,
        "purpose": purpose,
        "data_source": data_source,
        "claim_supported": claim_supported,
        "experiment_status": experiment_status,
        "template": template,
        "caption": caption["text"],
        "caption_parts": caption,
        "outputs": outputs,
        "output_hashes": {item["format"]: item["sha256"] for item in manifest["outputs"]},
        "source_hash": sha256_file(png_path) if png_path.is_file() else "",
        "paper_location": "图表解释",
        "pipeline": "official_figure_spec",
    }
    write_json(dirs["specs"] / f"{figure_id}.json", spec)
    rel = png_path if png_path.is_file() else Path(outputs.get("png") or outputs.get("pdf") or "")
    row = evidence_ref(Path(rel), run_dir, figure_id)
    rel_posix = Path(rel).resolve().relative_to(Path(run_dir).resolve()).as_posix()
    row.update(
        {
            "path": rel_posix,
            "caption": caption["text"],
            "binding": data_source,
            "purpose": purpose,
            "data_source": data_source,
            "claim_supported": claim_supported,
            "experiment_status": experiment_status,
            "source_hash": spec["source_hash"],
            "output_hashes": spec["output_hashes"],
            "paper_location": "图表解释",
            "tex_graphic": outputs.get("pdf") or outputs.get("png") or str(rel),
        }
    )
    return row


def render_official_figures(
    run_dir: Path,
    numbers: dict[str, Any],
    robustness: dict[str, Any] | None = None,
    *, only_figures: set[str] | None = None,
) -> list[dict[str, Any]]:
    if only_figures is not None and not only_figures <= {"fig_skeleton", "fig_q2_scenarios", "fig_q3_times", "fig_sensitivity", "fig_flow"}:
        raise FigureConsistencyError("UNKNOWN_FIGURE_SELECTION")
    if str(numbers.get("status") or "") in NOT_RUN:
        write_json(Path(run_dir) / "figures" / "figure-index.json", {"figures": [], "status": "NOT_RUN_BLOCKED"})
        write_json(Path(run_dir) / "FIGURE_CONSISTENCY.json", {"passed": True, "figures": [], "not_run_blocked": True})
        return []
    claim_conflict = numbers.get("conflict_claim_q3")
    q3 = numbers.get("q3_seed0_pooled_sec_per_source")
    if claim_conflict is not None and q3 is not None:
        check_claim_against_data(float(claim_conflict), float(q3))
    produced: list[dict[str, Any]] = []
    if only_figures is not None:
        import json
        index = Path(run_dir) / "figures" / "figure-index.json"
        if index.is_file():
            produced = [r for r in json.loads(index.read_text(encoding="utf-8")).get("figures", []) if r["id"] not in only_figures]
            for r in produced:
                path = Path(run_dir) / r["path"]
                if not path.is_file() or sha256_file(path) != r["sha256"]:
                    raise FigureConsistencyError("STALE_UNCHANGED_FIGURE:"+r["id"])
                for kind, expected in r.get("output_hashes", {}).items():
                    output = Path(run_dir) / "figures" / kind / (r["id"]+"."+kind)
                    if not output.is_file() or sha256_file(output) != expected:
                        raise FigureConsistencyError("STALE_UNCHANGED_FIGURE:"+r["id"]+":"+kind)
    notes: list[str] = []
    a = float(numbers.get("skeleton_a_m") or numbers.get("a_m") or 1123.0)
    sites = _skeleton_sites(a)
    if only_figures is None or 'fig_skeleton' in only_figures:
        produced.append(
            _publish(
                run_dir,
                figure_id="fig_skeleton",
                template="coverage-region",
                data={
                    "sites": sites,
                    "radius": 1000.0,
                    "domain_radius": 1800.0,
                    "xlabel": "x / m",
                    "ylabel": "y / m",
                    "domain_label": "Ω, R=1800 m",
                },
                purpose="展示七点骨架与 1000 m 接收圆如何承担发现覆盖义务，而不是全域遍历",
                claim_supported="U-C01",
                data_source="frozen H4 covering geometry a=1123 m",
                experiment_status="formal",
                values=[a, 1000.0, 1800.0],
                extra_caption_numbers={"a_m": a, "reception_m": 1000.0, "R_m": 1800.0},
                units="m",
                xlabel="x / m",
                ylabel="y / m",
                series=["skeleton", "reception disk", "workspace"],
                comparison="相对密集扫点",
                trend="骨架点决定覆盖边界",
            )
        )
    rows = list(numbers.get("q2_scenarios") or [])
    if rows and (only_figures is None or "fig_q2_scenarios" in only_figures):
        names = [str(item.get("scenario")) for item in rows]
        values = [float(item["area_ratio"]) for item in rows if item.get("area_ratio") is not None]
        produced.append(
            _publish(
                run_dir,
                figure_id="fig_q2_scenarios",
                template="bar-chart",
                data={"labels": names, "values": values, "ylabel": "area ratio", "label_rotation": 35},
                purpose="比较已登记 Q2 解析场景的保证域面积比，说明测点选择的面积代价",
                claim_supported="Q2",
                data_source="Q2_SCENARIO_RESULTS.csv",
                experiment_status="formal",
                values=values,
                extra_caption_numbers={"n_scenarios": float(len(values))},
                units="无量纲",
                ylabel="area ratio",
                series=names,
                comparison="八个已登记解析场景",
            )
        )
    elif not rows:
        notes.append("fig_q2_scenarios:NOT_APPLICABLE")
    if q3 is not None and (only_figures is None or "fig_q3_times" in only_figures):
        labels = ["offline seed0 pooled"]
        vals = [float(q3)]
        practice = numbers.get("q3_practice_pooled")
        if practice is not None:
            labels.append("practice pooled n=3")
            vals.append(float(practice))
        produced.append(
            _publish(
                run_dir,
                figure_id="fig_q3_times",
                template="bar-chart",
                data={
                    "labels": labels,
                    "values": vals,
                    "ylabel": "s / source",
                    "annotate": True,
                    "digits": 3,
                    "proposed_index": 0,
                    "baseline_index": 1 if len(vals) > 1 else -1,
                },
                purpose="对比认证离线口径与练习三局的单位源时间，不把练习写成总体期望",
                claim_supported="Q3-C-OFFLINE",
                data_source="freeze.json evidence + practice ledger",
                experiment_status="formal",
                values=vals,
                extra_caption_numbers={
                    "offline_s": float(q3),
                    **({"practice_s": float(practice), "n_practice": 3.0} if practice is not None else {}),
                },
                units="s/source",
                ylabel="s / source",
                series=labels,
                comparison="offline vs practice",
                limitations="练习/离线口径，非正式竞赛成绩。",
            )
        )
    rob_rows = list((robustness or {}).get("rows") or [])
    if rob_rows and (only_figures is None or "fig_sensitivity" in only_figures):
        a_vals = [float(item["a_m"]) for item in rob_rows]
        labels = [
            f"a={v:.0f}" if abs(v - round(v)) < 1e-6 else f"a={v:.3f}"
            for v in a_vals
        ]
        values = [float(item["worst_nearest_m"]) for item in rob_rows]
        extra_a = {f"a_{index}": value for index, value in enumerate(a_vals)}
        produced.append(
            _publish(
                run_dir,
                figure_id="fig_sensitivity",
                template="sensitivity-robustness",
                data={"labels": labels, "values": values, "baseline": 1000.0, "xlabel": "worst nearest / m"},
                purpose="展示骨架半径 a 扰动后最坏最近距离相对 1000 m 接收下界如何变化",
                claim_supported="U-C01",
                data_source="experiments/robustness.json",
                experiment_status="formal",
                values=values + [1000.0] + a_vals,
                extra_caption_numbers={"threshold_m": 1000.0, "n_a": float(len(values)), **extra_a},
                units="m",
                xlabel="worst nearest / m",
                series=labels,
                comparison="相对 1000 m 接收下界",
            )
        )
    elif not rob_rows:
        notes.append("fig_sensitivity:NOT_APPLICABLE")
    if only_figures is None or 'fig_flow' in only_figures:
        produced.append(
            _publish(
                run_dir,
                figure_id="fig_flow",
                template="mechanism-strategy",
                data={
                    "nodes": [
                        {"id": "insight", "x": 0.12, "y": 0.62, "label": "insight freeze", "role": "input"},
                        {"id": "cover", "x": 0.38, "y": 0.62, "label": "covering", "role": "assumption"},
                        {"id": "feasible", "x": 0.64, "y": 0.62, "label": "feasible set", "role": "calculation"},
                        {"id": "stop", "x": 0.88, "y": 0.62, "label": "C20 stop", "role": "evidence"},
                    ],
                    "edges": [
                        {"source": "insight", "target": "cover"},
                        {"source": "cover", "target": "feasible"},
                        {"source": "feasible", "target": "stop"},
                    ],
                },
                purpose="说明从冻结用户思想到覆盖、可行集、清除证书停止测向的论证顺序",
                claim_supported="U-C01",
                data_source="frozen user insight pipeline",
                experiment_status="formal",
                values=[20.0],
                extra_caption_numbers={"clear_m": 20.0},
                units="结构示意图，无量纲",
                series=["insight", "covering", "feasible set", "certificate"],
                limitations="结构示意图，不含新的实验结果。",
            )
        )
    order = ["fig_skeleton", "fig_q2_scenarios", "fig_q3_times", "fig_sensitivity", "fig_flow"]
    produced.sort(key=lambda row: order.index(row["id"]))
    report = {"passed": True, "figures": [item["id"] for item in produced], "notes": notes, "pipeline": "official"}
    write_json(Path(run_dir) / "figures" / "figure-index.json", {"figures": produced, "pipeline": "official"})
    write_json(Path(run_dir) / "FIGURE_CONSISTENCY.json", report)
    write_json(Path(run_dir) / "figures" / "FIGURE_CONSISTENCY.json", report)
    return produced
