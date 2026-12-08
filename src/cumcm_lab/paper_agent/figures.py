"""Figures bound to certified numbers.  No invented intervals."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .io import evidence_ref, write_json


def _use_cjk() -> None:
    import matplotlib

    matplotlib.use("Agg")
    from ..figures.style import rc_params, register_local_fonts

    register_local_fonts()
    matplotlib.rcParams.update(rc_params("competition_double_column"))


def render_generic_figures(run_dir: Path, numbers: dict[str, Any]) -> list[dict[str, Any]]:
    if str(numbers.get("status") or "") in {"planned", "not_run", "NOT_RUN", "DESIGNED_NOT_RUN"}:
        return []
    _use_cjk()
    import matplotlib.pyplot as plt

    run_dir = Path(run_dir)
    out = run_dir / "figures"
    out.mkdir(parents=True, exist_ok=True)
    produced: list[dict[str, Any]] = []
    rows = list(numbers.get("q2_rows") or [])
    if rows:
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        xs = [str(item.get("体积分数_百分比")) for item in rows]
        ys = [float(item.get("导通概率") or 0) for item in rows]
        ax.bar(range(len(ys)), ys, color="#1f4e79")
        ax.set_xticks(range(len(ys)))
        ax.set_xticklabels(xs, fontsize=8)
        ax.set_ylabel("empirical p")
        ax.set_xlabel("fill fraction / %")
        ax.set_title("Certified Q2 empirical conduction probability")
        path = out / "fig_q2_probability.png"
        fig.tight_layout()
        fig.savefig(path, dpi=300)
        fig.savefig(path.with_suffix(".svg"))
        fig.savefig(path.with_suffix(".pdf"))
        plt.close(fig)
        produced.append({
            "id": "fig_q2_probability",
            "path": path,
            "binding": "certified q2 interface",
            "caption": "图 认证Q2经验导通概率（无量纲，来源冻结接口）",
        })
    if numbers.get("q3_n") is not None and numbers.get("q4_cost") is not None:
        fig, ax = plt.subplots(figsize=(6.0, 3.2))
        labels = [f"Q3 N_A={numbers.get('q3_n')}", f"Q4 ({numbers.get('q4_na')},{numbers.get('q4_nb')})"]
        vals = [float(numbers.get("q3_p") or 0), float(numbers.get("q4_p") or 0)]
        ax.bar(range(len(vals)), vals, color=["#8e1b13", "#2c3e50"])
        ax.set_xticks(range(len(vals)))
        ax.set_xticklabels(labels, fontsize=8)
        ax.set_ylabel("empirical p")
        ax.set_title("Certified Q3/Q4 empirical frequencies (not optimality)")
        path = out / "fig_q3q4_p.png"
        fig.tight_layout()
        fig.savefig(path, dpi=300)
        fig.savefig(path.with_suffix(".svg"))
        fig.savefig(path.with_suffix(".pdf"))
        plt.close(fig)
        produced.append({
            "id": "fig_q3q4_p",
            "path": path,
            "binding": "certified q3/q4 interfaces",
            "caption": "图 认证Q3/Q4经验频率（无量纲，非正式全局最优）",
        })
    fig, ax = plt.subplots(figsize=(7.4, 2.4))
    ax.axis("off")
    boxes = ["用户思想冻结", "对象分层", "接触图", "频率/首次导通", "经验前沿"]
    for i, name in enumerate(boxes):
        ax.add_patch(plt.Rectangle((i * 1.15, 0.35), 1.05, 0.4, fill=False, lw=1.2))
        ax.text(i * 1.15 + 0.52, 0.55, name, ha="center", va="center", fontsize=8)
    ax.set_xlim(-0.1, 6.0)
    ax.set_ylim(0, 1)
    path = out / "fig_flow.png"
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    fig.savefig(path.with_suffix(".svg"))
    fig.savefig(path.with_suffix(".pdf"))
    plt.close(fig)
    produced.append({
        "id": "fig_flow",
        "path": path,
        "binding": "frozen user insight pipeline",
        "caption": "图 方法流程（结构示意图，无量纲）",
    })

    index = []
    for item in produced:
        ref = evidence_ref(item["path"], run_dir, item["id"])
        index.append({**ref, "binding": item["binding"], "caption": item.get("caption", "")})
    write_json(out / "figure-index.json", {"figures": index})
    return index


def render_figures(
    run_dir: Path, numbers: dict[str, Any], robustness: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    if str(numbers.get("status") or "") in {"planned", "not_run", "NOT_RUN", "DESIGNED_NOT_RUN"}:
        from .official_figures import render_official_figures

        return render_official_figures(run_dir, numbers, robustness)
    if numbers.get("domain") and str(numbers.get("domain")) not in {"cumcm-2026-b", "b_task"}:
        return render_generic_figures(run_dir, numbers)
    from .official_figures import render_official_figures

    return render_official_figures(run_dir, numbers, robustness)
