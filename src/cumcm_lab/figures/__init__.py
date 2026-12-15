"""Publication-grade scientific figures: 25 templates, 300-DPI export, and directory QA."""

from __future__ import annotations

import argparse, json, sys
from pathlib import Path
from typing import Sequence

from .audit import audit_figures_dir
from .composite_templates import COMPOSITE_TEMPLATE_RENDERERS, render_corr_split_violin, render_cv_roc_ci, render_paired_raincloud, render_prediction_marginal_grid, render_shap_summary_combo, render_taylor_diagram
from .export import QAFinding, QAReport, combined_qa, export_figure
from .style import PNG_DPI_PREVIEW, PNG_DPI_PRINT, PROFILES, SEMANTIC_COLORS, SERIES_COLORS, FigureProfile, add_panel_label, clean_axis, format_si, get_profile, infer_language, publication_style, rc_params, resolve_language
from .templates import TEMPLATE_RENDERERS, list_templates, render_bar_chart, render_boxplot, render_convergence, render_coverage_region, render_distribution, render_heatmap_ranking_stability, render_mechanism_strategy, render_model_comparison, render_parameter_contour, render_pareto_feasible_region, render_residual_diagnostic, render_scatter_fit, render_search_space_compression, render_sensitivity_robustness, render_structure_path_2d3d, render_surface_3d, render_template, render_threshold_phase, render_trajectory, render_trend_uncertainty


def _render_cli(argv: Sequence[str]) -> int:
    p = argparse.ArgumentParser(prog="qimen figure render", description="使用 25 套模板渲染 300 DPI 科研图")
    p.add_argument("--template", "-t", required=True, choices=sorted(TEMPLATE_RENDERERS))
    p.add_argument("--data", "-d", type=Path, required=True)
    p.add_argument("--out", "--output", "-o", dest="out", type=Path, required=True)
    p.add_argument("--profile", default=None, choices=sorted(PROFILES))
    p.add_argument("--dpi", type=int, default=PNG_DPI_PREVIEW)
    p.add_argument("--formats", nargs="+", default=None)
    p.add_argument("--language", default=None)
    p.add_argument("--grayscale-preview", action="store_true")
    args = p.parse_args(argv)
    payload = json.loads(args.data.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Template data JSON must be an object")
    if args.language:
        payload["language"] = args.language
    prof = args.profile or ("double_column" if args.template in set(COMPOSITE_TEMPLATE_RENDERERS) | {"residual-diagnostic"} else "single_column")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = render_template(args.template, payload, profile=prof)
    try:
        out_p, suf = args.out.resolve(), args.out.suffix.lower().lstrip(".")
        known = suf in {"png", "pdf", "svg", "tiff"}
        fmts = tuple(args.formats) if args.formats else ((suf,) if known else ("png", "pdf", "svg"))
        base = out_p.with_suffix("") if known else out_p
        man = export_figure(fig, base, profile=prof, formats=fmts, png_dpi=args.dpi, language=infer_language(payload),
                            provenance={"template": args.template, "data_file": args.data.name}, grayscale_preview=bool(args.grayscale_preview))
    finally:
        plt.close(fig)
    print(json.dumps({"status": "PASS", "template": args.template, "profile": prof, "outputs": man["outputs"], "manifest": man["manifest_path"]}, ensure_ascii=False, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Unified ``qimen figure`` CLI supporting ``audit``, ``list``, and ``render``."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("usage: qimen figure {audit,list,render} [options]\n"
              "  audit   审查图表目录的 300 DPI、空白页、灰度对比度与零中文规范\n"
              "  list    列出全部 25 套出版级科研图模板\n"
              "  render  按 JSON 数据渲染指定模板并导出 300 DPI 图件")
        return 0
    cmd, rest = args[0], args[1:]
    if cmd == "audit":
        from .audit import main as audit_main
        return audit_main(rest)
    if cmd == "list":
        p = argparse.ArgumentParser(prog="qimen figure list")
        p.add_argument("--json", action="store_true", dest="as_json")
        ns = p.parse_args(rest)
        items = list_templates()
        if ns.as_json:
            print(json.dumps({"count": len(items), "templates": items}, ensure_ascii=False, indent=2))
        else:
            print(f"Registered figure templates ({len(items)}):")
            for it in items:
                print(f"  {it['id']:28s} [{it['category']:9s}] default={it['default_profile']}")
        return 0
    if cmd == "render":
        try:
            return _render_cli(rest)
        except Exception as exc:
            print(f"图表渲染失败：{exc}", file=sys.stderr)
            return 1
    print(f"未知 figure 子命令：{cmd}（支持 audit / list / render）", file=sys.stderr)
    return 2
