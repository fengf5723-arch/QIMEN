"""Synthetic rendering fixture. Marked demo; never a formal evidence source."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .caption import build_caption
from .export import export_figure
from .style import PNG_DPI_PREVIEW, PNG_DPI_PRINT, register_local_fonts
from .templates import TEMPLATE_RENDERERS, render_template

SYNTHETIC = True

FIXTURES: dict[str, dict[str, Any]] = {
    "trend-uncertainty": {
        "x": [1, 2, 3, 4],
        "y": [0.3, 0.45, 0.62, 0.78],
        "lower": [0.22, 0.35, 0.51, 0.66],
        "upper": [0.39, 0.56, 0.72, 0.86],
        "threshold": 0.7,
        "xlabel": "t / h",
        "ylabel": "coverage",
    },
    "model-comparison": {
        "labels": ["Baseline", "Proposed"],
        "values": [0.82, 0.69],
        "selected_index": 1,
    },
    "bar-chart": {
        "labels": ["B0", "B1", "Ours"],
        "values": [12.0, 9.5, 8.1],
        "baseline_index": 0,
        "proposed_index": 2,
        "ylabel": "time / s",
        "annotate": True,
    },
    "boxplot": {
        "groups": [[1.1, 1.2, 1.0, 1.3], [0.8, 0.9, 0.85, 0.95]],
        "labels": ["baseline", "proposed"],
        "ylabel": "error",
    },
    "heatmap-ranking-stability": {
        "matrix": [[1.0, 0.9], [0.9, 1.0]],
        "row_labels": ["A", "B"],
        "column_labels": ["A", "B"],
    },
    "parameter-contour": {
        "x": [0.0, 1.0, 2.0],
        "y": [0.0, 1.0, 2.0],
        "z": [[1.0, 1.2, 1.8], [1.1, 0.9, 1.4], [1.6, 1.3, 1.0]],
    },
    "trajectory": {
        "x": [0.0, 1.0, 2.0, 2.5],
        "y": [0.0, 0.4, 0.2, 1.0],
        "xlabel": "x / m",
        "ylabel": "y / m",
        "equal_aspect": True,
    },
    "coverage-region": {
        "sites": [[0.0, 0.0], [1.0, 0.0], [0.5, 0.8]],
        "radius": 0.7,
        "domain_radius": 1.8,
        "xlabel": "x / m",
        "ylabel": "y / m",
    },
    "surface-3d": {
        "z": [[0.1, 0.2, 0.15], [0.2, 0.5, 0.3], [0.15, 0.3, 0.2]],
        "xlabel": "x",
        "ylabel": "y",
        "zlabel": "J",
    },
    "convergence": {
        "iteration": [1, 2, 3, 4, 5],
        "objective": [10.0, 6.0, 4.2, 3.8, 3.7],
        "baseline": [10.0, 8.5, 7.9, 7.6, 7.5],
        "xlabel": "iteration",
        "ylabel": "objective",
    },
    "scatter-fit": {
        "x": [0.0, 1.0, 2.0, 3.0],
        "y": [0.1, 1.05, 1.9, 3.1],
        "x_fit": [0.0, 1.0, 2.0, 3.0],
        "y_fit": [0.0, 1.0, 2.0, 3.0],
    },
}


def render_fixture_pack(output_dir: Path) -> dict[str, Any]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    register_local_fonts()
    index: list[dict[str, Any]] = []
    for template_id, data in FIXTURES.items():
        if template_id not in TEMPLATE_RENDERERS:
            continue
        figure = render_template(template_id, data, "competition_double_column")
        caption = build_caption(
            figure_id=f"FIG-{template_id}",
            purpose=f"演示{template_id}在统一论文主题下的版式与字体，不作为正式结果",
            xlabel=str(data.get("xlabel") or ""),
            ylabel=str(data.get("ylabel") or ""),
            limitations="synthetic/demo，禁止进入正式证据链",
        )
        base = output_dir / template_id.replace("-", "_")
        manifest = export_figure(
            figure,
            base,
            profile="competition_double_column",
            png_dpi=PNG_DPI_PREVIEW,
            provenance={"synthetic": True, "demo": True, "template": template_id},
        )
        figure.savefig(base.with_name(base.name + "_600.png"), dpi=PNG_DPI_PRINT)
        index.append(
            {
                "template": template_id,
                "caption": caption["text"],
                "synthetic": True,
                "outputs": manifest["outputs"],
            }
        )
        import matplotlib.pyplot as plt

        plt.close(figure)
    (output_dir / "INDEX.json").write_text(json.dumps({"synthetic": True, "figures": index}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"synthetic": True, "n": len(index), "dir": str(output_dir)}


def write_fixture_docx_pdf(output_dir: Path, markdown: str, figures: list[dict[str, Any]]) -> dict[str, Any]:
    from ..paper_agent.package import write_docx, write_pdf_matplotlib

    run_dir = Path(output_dir)
    (run_dir / "paper").mkdir(parents=True, exist_ok=True)
    sections = {
        "abstract": markdown,
        "problem": "渲染夹具，非赛题。",
        "model": "synthetic/demo",
        "results": markdown,
        "figure_notes": markdown,
        "conclusion": "仅用于字体与版式检查。",
        "original_insight": "",
        "assumptions": "- 演示数据",
    }
    docx = write_docx(run_dir, sections, run_dir / "paper" / "body.md", figures=figures)
    pdf = write_pdf_matplotlib(run_dir, sections)
    return {"docx": docx, "pdf": pdf}
