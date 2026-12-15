"""25 publication-ready Matplotlib templates (19 base + 6 composite)."""

from __future__ import annotations

from contextvars import ContextVar
from statistics import NormalDist
from typing import Any, Callable, Mapping

import numpy as np

from .composite_templates import COMPOSITE_TEMPLATE_RENDERERS
from .style import (
    SEMANTIC_COLORS as C, FigureProfile, add_panel_label, clean_axis, format_si,
    get_profile, infer_language, publication_style, req_array, same_length,
)

_TARGET_AXIS: ContextVar[Any | None] = ContextVar("cumcm_figure_target_axis", default=None)


class _PanelView:
    def __init__(self, axis: Any) -> None:
        self.axes = [axis]

    def subplots_adjust(self, **_: Any) -> None:
        pass

    def colorbar(self, mappable: Any, **kw: Any) -> Any:
        kw.pop("ax", None)
        kw["use_gridspec"] = False
        return self.axes[0].figure.colorbar(mappable, ax=self.axes[0], **kw)


def _setup(data: Mapping[str, Any], profile: str | FigureProfile) -> tuple[Any, FigureProfile, str]:
    import matplotlib.pyplot as plt
    return plt, get_profile(profile), infer_language(data)


def _single_ax(plt: Any, sel: FigureProfile, *, projection: str | None = None) -> tuple[Any, Any]:
    target = _TARGET_AXIS.get()
    if target is not None:
        if str(getattr(target, "name", "rectilinear")) != ("3d" if projection == "3d" else "rectilinear"):
            raise ValueError("UNSUPPORTED_MULTIPANEL_COMPOSITION: target-axis projection mismatch")
        return _PanelView(target), target
    if projection is None:
        return plt.subplots(figsize=sel.figsize)
    fig = plt.figure(figsize=sel.figsize)
    return fig, fig.add_subplot(111, projection=projection)


def _finish(fig: Any, ax: Any, data: Mapping[str, Any], *, xlabel: str | None = None, ylabel: str | None = None,
            grid: str | None = None, legend: bool = False, adj: tuple[float, float, float, float] = (0.16, 0.97, 0.94, 0.20)) -> Any:
    if xlabel is not None:
        ax.set_xlabel(str(data.get("xlabel", xlabel)))
    if ylabel is not None:
        ax.set_ylabel(str(data.get("ylabel", ylabel)))
    if legend:
        ax.legend(loc=str(data.get("legend_location", "best")))
    clean_axis(ax, grid)
    fig.subplots_adjust(left=adj[0], right=adj[1], top=adj[2], bottom=adj[3])
    return fig


def render_trend_uncertainty(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y, lo, hi = req_array(data, "x", dtype=None), req_array(data, "y"), req_array(data, "lower"), req_array(data, "upper")
    same_length(x, y, lo, hi)
    if np.any(lo > y) or np.any(hi < y):
        raise ValueError("Registered interval must contain its estimate")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.fill_between(x, lo, hi, color=C["primary_light"], lw=0, label=str(data.get("interval_label", "Registered interval")))
        ax.plot(x, y, color=C["primary"], marker="o", label=str(data.get("estimate_label", "Estimate")))
        if data.get("threshold") is not None:
            th = float(data["threshold"])
            ax.axhline(th, color=C["threshold"], ls="--", lw=0.9, label=str(data.get("threshold_label", f"Threshold {th:g}")))
        return _finish(fig, ax, data, xlabel="x", ylabel="Estimate", legend=True, adj=(0.17, 0.97, 0.94, 0.20))


def render_model_comparison(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    labels, vals = [str(v) for v in data.get("labels", [])], req_array(data, "values")
    if not labels or len(labels) != len(vals):
        raise ValueError("labels and values must have the same non-zero length")
    has_iv = "lower" in data or "upper" in data
    if has_iv and not {"lower", "upper"}.issubset(data):
        raise ValueError("comparison intervals require both lower and upper")
    lo = np.asarray(data["lower"], dtype=float) if has_iv else None
    hi = np.asarray(data["upper"], dtype=float) if has_iv else None
    if has_iv and lo is not None and hi is not None:
        same_length(labels, vals, lo, hi)
        if np.any(lo > vals) or np.any(hi < vals):
            raise ValueError("Registered comparison intervals must contain their estimates")
    order, ypos = np.argsort(vals), np.arange(len(labels))
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        si = int(data["selected_index"]) if data.get("selected_index") is not None else None
        cols = [C["selected"] if (si is not None and int(o) == si) else C["neutral_mid"] for o in order]
        if has_iv and lo is not None and hi is not None:
            ax.hlines(ypos, lo[order], hi[order], color=cols, lw=1.2)
        ax.scatter(vals[order], ypos, color=cols, s=24, zorder=3)
        has_bl = data.get("baseline") is not None
        if has_bl:
            ax.axvline(float(data["baseline"]), color=C["threshold"], ls="--", lw=0.9, label=str(data.get("baseline_label", "Baseline")))
        ax.set_yticks(ypos, [labels[i] for i in order])
        return _finish(fig, ax, data, xlabel="Registered metric", grid="x", legend=has_bl, adj=(0.31, 0.96, 0.94, 0.20))


def render_threshold_phase(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y = req_array(data, "x"), req_array(data, "y")
    same_length(x, y)
    th = float(data["x_threshold"]) if data.get("x_threshold") is not None else None
    if th is not None and not (float(np.min(x)) <= th <= float(np.max(x))):
        raise ValueError("x_threshold must lie inside the registered x range")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.plot(x, y, color=C["primary"], marker="o", label=str(data["series_label"]) if data.get("series_label") else None)
        if th is not None:
            ax.axvline(th, color=C["threshold"], ls="--", lw=1.0, label=str(data.get("threshold_label", f"Threshold {th:g}")))
        pl = [str(v) for v in data.get("phase_labels", [])]
        if pl:
            if th is None or len(pl) != 2:
                raise ValueError("phase_labels require x_threshold and 2 labels")
            yt = float(np.max(y)) + 0.06 * max(float(np.max(y) - np.min(y)), 1.0)
            ax.text((float(np.min(x)) + th) / 2, yt, pl[0], ha="center")
            ax.text((th + float(np.max(x))) / 2, yt, pl[1], ha="center")
        return _finish(fig, ax, data, xlabel="Parameter", ylabel="Registered result",
                       legend=bool(th is not None or data.get("series_label")), adj=(0.17, 0.97, 0.90, 0.20))


def render_search_space_compression(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    stages, counts = [str(v) for v in data.get("stages", [])], req_array(data, "counts")
    if not stages or len(stages) != len(counts) or len(counts) < 2 or np.any(counts <= 0) or np.any(np.diff(counts) > 0):
        raise ValueError("search-space-compression requires >=2 matching positive non-increasing counts")
    pos = np.arange(len(stages))
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.plot(counts, pos, color=C["primary"], marker="o", lw=1.2)
        ax.set(xscale="log", xlim=(float(np.min(counts)) * 0.6, float(np.max(counts)) * 3.0))
        ax.set_yticks(pos, stages)
        ax.invert_yaxis()
        for i, c in enumerate(counts):
            ax.annotate(f"{int(c):,}" if float(c).is_integer() else f"{c:g}", (c, pos[i]), xytext=(5, 0), textcoords="offset points", va="center")
            if i:
                ax.annotate(f"{counts[i - 1] / c:.1f}× reduction", (np.sqrt(counts[i - 1] * c), pos[i] - 0.5), ha="center", color=C["neutral_mid"])
        return _finish(fig, ax, data, xlabel="Registered candidate count (log scale)", grid="x", adj=(0.34, 0.90, 0.94, 0.21))


def render_residual_diagnostic(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    fitted, res = req_array(data, "fitted"), req_array(data, "residuals")
    same_length(fitted, res)
    if len(res) < 3:
        raise ValueError("Residual diagnostics require at least three observations")
    ordered = np.sort(res)
    theo = np.asarray([NormalDist().inv_cdf(float(p)) for p in (np.arange(len(ordered)) + 0.5) / len(ordered)])
    with publication_style(sel, language=lang):
        fig, axes = plt.subplots(1, 2, figsize=sel.figsize)
        axes[0].scatter(fitted, res, s=16, color=C["primary"], alpha=0.8)
        axes[0].axhline(0, color=C["threshold"], ls="--", lw=0.8)
        axes[0].set(xlabel=str(data.get("fitted_label", "Fitted value")), ylabel=str(data.get("residual_label", "Residual")))
        sl, ic = np.polyfit(theo, ordered, 1)
        axes[1].scatter(theo, ordered, s=16, color=C["secondary"], alpha=0.8)
        axes[1].plot(theo, sl * theo + ic, color=C["neutral_mid"], ls="--", lw=0.8)
        axes[1].set(xlabel="Theoretical normal quantile", ylabel="Observed residual quantile")
        for ax, lbl in zip(axes, ("a", "b")):
            clean_axis(ax)
            add_panel_label(ax, lbl, sel)
        fig.subplots_adjust(left=0.10, right=0.98, top=0.93, bottom=0.18, wspace=0.33)
        return fig


def render_sensitivity_robustness(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    labels, base = [str(v) for v in data.get("labels", [])], float(data.get("baseline", 0.0))
    paired = "low_values" in data or "high_values" in data
    if paired:
        lo, hi = req_array(data, "low_values"), req_array(data, "high_values")
        same_length(labels, lo, hi)
        vals, imp = np.concatenate((lo, hi)), np.maximum(np.abs(lo - base), np.abs(hi - base))
    else:
        vals = req_array(data, "values")
        same_length(labels, vals)
        imp = np.abs(vals - base)
    if not labels or vals.ndim != 1 or not np.all(np.isfinite(vals)) or not np.isfinite(base):
        raise ValueError("Sensitivity outcomes require non-empty labels and finite 1D values")
    order, ypos = np.argsort(imp, kind="stable"), np.arange(len(labels))
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        if paired:
            ax.barh(ypos - 0.16, lo[order] - base, left=base, color=C["primary"], height=0.28, label=str(data.get("low_label", "Lower-input scenario")))
            ax.barh(ypos + 0.16, hi[order] - base, left=base, color=C["secondary"], height=0.28, label=str(data.get("high_label", "Higher-input scenario")))
        else:
            d = vals - base
            ax.barh(ypos, d[order], left=base, color=[C["primary"] if v >= 0 else C["secondary"] for v in d[order]], height=0.58)
        ax.axvline(base, color=C["neutral_dark"], lw=0.8)
        has_dt = data.get("decision_threshold") is not None
        if has_dt:
            ax.axvline(float(data["decision_threshold"]), color=C["threshold"], ls="--", lw=0.9, label=str(data.get("threshold_label", "Decision threshold")))
        ax.set_yticks(ypos, [labels[i] for i in order])
        return _finish(fig, ax, data, xlabel="Outcome under registered perturbation", grid="x", legend=paired or has_dt, adj=(0.33, 0.96, 0.94, 0.20))


def render_pareto_feasible_region(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y, feas, front = req_array(data, "x"), req_array(data, "y"), req_array(data, "feasible", dtype=bool), req_array(data, "frontier", dtype=bool)
    same_length(x, y, feas, front)
    if any(a.ndim != 1 for a in (x, y, feas, front)) or not np.all(np.isfinite([x, y])) or np.any(front & ~feas):
        raise ValueError("Invalid Pareto arrays or infeasible frontier point")
    idx = data.get("selected_index")
    if idx is not None:
        if isinstance(idx, bool) or int(idx) != idx or not 0 <= int(idx) < len(x) or not feas[int(idx)]:
            raise ValueError("selected_index must identify a feasible evaluated point")
        idx = int(idx)
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        if (~feas).any():
            ax.scatter(x[~feas], y[~feas], marker="x", s=20, alpha=0.55, color=C["infeasible"], label=str(data.get("infeasible_label", "Infeasible")))
        if feas.any():
            ax.scatter(x[feas], y[feas], marker="o", s=22, facecolor="white", edgecolor=C["feasible"], lw=0.8, label=str(data.get("feasible_label", "Feasible")))
        if front.any():
            ax.scatter(x[front], y[front], marker="D", s=24, color=C["primary"], zorder=3, label=str(data.get("frontier_label", "Evaluated nondominated")))
            if data.get("connect_frontier", False):
                o = np.argsort(x[front])
                ax.plot(x[front][o], y[front][o], ls="--", color=C["primary"], lw=0.7, label=str(data.get("frontier_guide_label", "Guide to evaluated points")))
        for coord in ("x", "y"):
            k = f"{coord}_threshold"
            if data.get(k) is not None:
                (ax.axvline if coord == "x" else ax.axhline)(float(data[k]), ls=":", lw=0.9, color=C["threshold"], label=str(data.get(f"{k}_label", f"{coord} constraint")))
        if idx is not None:
            ax.scatter([x[idx]], [y[idx]], marker="*", s=110, color=C["selected"], edgecolor="white", lw=0.7, zorder=5, label=str(data.get("selected_label", "Selected")))
        ax.legend(loc=str(data.get("legend_location", "best"))) if _TARGET_AXIS.get() is not None else ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=2)
        return _finish(fig, ax, data, xlabel="Objective 1", ylabel="Objective 2", adj=(0.18, 0.96, 0.76, 0.21))


def render_heatmap_ranking_stability(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    mat, rows, cols = req_array(data, "matrix"), [str(v) for v in data.get("row_labels", [])], [str(v) for v in data.get("column_labels", [])]
    if mat.ndim != 2 or len(rows) != mat.shape[0] or len(cols) != mat.shape[1]:
        raise ValueError("heatmap matrix and labels mismatch")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        im = ax.imshow(mat, cmap=str(data.get("cmap", "Blues")), aspect="auto", vmin=data.get("vmin"), vmax=data.get("vmax"))
        ax.set_xticks(np.arange(len(cols)), cols, rotation=30, ha="right")
        ax.set_yticks(np.arange(len(rows)), rows)
        ax.tick_params(length=0)
        for sp in ax.spines.values():
            sp.set_visible(False)
        if mat.size <= 64:
            fmt = str(data.get("format", "{:.2f}"))
            for r in range(mat.shape[0]):
                for c in range(mat.shape[1]):
                    v = float(mat[r, c])
                    rc, gc, bc, _ = im.cmap(im.norm(v))
                    ax.text(c, r, fmt.format(v), ha="center", va="center", color=C["neutral_dark"] if (0.2126 * rc + 0.7152 * gc + 0.0722 * bc) > 0.55 else "white")
        fig.colorbar(im, ax=ax, fraction=0.045, pad=0.03).set_label(str(data.get("colorbar_label", "Stability")))
        ax.set(xlabel=str(data.get("xlabel", "")), ylabel=str(data.get("ylabel", "")))
        fig.subplots_adjust(left=0.27, right=0.88, top=0.94, bottom=0.27)
        return fig


def render_structure_path_2d3d(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    nodes, edges = list(data.get("nodes", [])), list(data.get("edges", []))
    by_id = {str(n["id"]): n for n in nodes}
    if not nodes or not edges or len(by_id) != len(nodes):
        raise ValueError("structure/path template requires unique nodes and non-empty edges")
    use_3d, pe = bool(data.get("use_3d", False)), {(str(a), str(b)) for a, b in data.get("path_edges", [])}
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel, projection="3d" if use_3d else None)
        for s, t in ((str(e[0]), str(e[1])) for e in edges):
            if s not in by_id or t not in by_id:
                raise ValueError(f"unknown edge endpoint: {s}, {t}")
            l, r = by_id[s], by_id[t]
            col, lw = (C["selected"], 2.0) if ((s, t) in pe or (t, s) in pe) else (C["neutral_light"], 0.8)
            xy = ([float(l["x"]), float(r["x"])], [float(l["y"]), float(r["y"])])
            ax.plot(*xy, [float(l.get("z", 0)), float(r.get("z", 0))], color=col, lw=lw) if use_3d else ax.plot(*xy, color=col, lw=lw, zorder=1)
        for nid, n in by_id.items():
            col, nx, ny, nz = (C["primary"] if n.get("terminal") else C["neutral_mid"]), float(n["x"]), float(n["y"]), float(n.get("z", 0))
            lbl = str(n.get("label", nid)) if (n.get("label") or n.get("terminal")) else ""
            ax.scatter(nx, ny, nz, s=20, color=col) if use_3d else ax.scatter(nx, ny, s=22, color=col, zorder=3)
            if lbl:
                ax.text(nx, ny, nz, lbl) if use_3d else ax.text(nx, ny, lbl, va="bottom", ha="left")
        ax.set(xlabel=str(data.get("xlabel", "x")), ylabel=str(data.get("ylabel", "y")))
        if use_3d:
            ax.set_zlabel(str(data.get("zlabel", "z")))
            ax.set_box_aspect(tuple(data.get("box_aspect", (1, 1, 0.7))))
            ax.view_init(elev=float(data.get("elevation", 22)), azim=float(data.get("azimuth", -58)))
        else:
            clean_axis(ax)
            ax.set_aspect(str(data.get("aspect", "equal")), adjustable="datalim")
        fig.subplots_adjust(left=0.13, right=0.96, top=0.94, bottom=0.20)
        return fig


def render_mechanism_strategy(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    plt, sel, lang = _setup(data, profile)
    nodes, edges = list(data.get("nodes", [])), list(data.get("edges", []))
    if not nodes or not edges:
        raise ValueError("mechanism template requires nodes and edges")
    by_id = {str(n["id"]): n for n in nodes}
    rc = {"input": C["neutral_mid"], "assumption": C["secondary"], "calculation": C["primary"], "evidence": C["feasible"], "limitation": C["infeasible"]}
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
        for st in data.get("stages", []):
            sx, sy, sw, sh = float(st["x0"]), float(st["y0"]), float(st["width"]), float(st["height"])
            ax.add_patch(FancyBboxPatch((sx, sy), sw, sh, boxstyle="round,pad=0.012", facecolor="none", edgecolor=C["neutral_mid"], ls="--", lw=0.75, zorder=1))
            if st.get("label"):
                ax.text(sx + 0.015, sy + sh - 0.02, str(st["label"]), ha="left", va="top", fontweight="bold", color=C["neutral_mid"])
        for e in edges:
            s, t = by_id[str(e["source"])], by_id[str(e["target"])]
            a, b = (float(s["x"]), float(s["y"])), (float(t["x"]), float(t["y"]))
            ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=8, lw=0.9, color=C["neutral_mid"], shrinkA=18, shrinkB=18))
            if e.get("label"):
                ax.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.035, str(e["label"]), ha="center", va="bottom", color=C["neutral_mid"])
        boxes = bool(data.get("boxes", False))
        for nid, n in by_id.items():
            col, nx, ny = rc.get(str(n.get("role", "calculation")), C["primary"]), float(n["x"]), float(n["y"])
            fw = "bold" if n.get("role") == "evidence" else "normal"
            if boxes or n.get("box") or n.get("sublabel"):
                bw, bh = float(n.get("width", data.get("box_width", 0.22))), float(n.get("height", data.get("box_height", 0.12)))
                ax.add_patch(FancyBboxPatch((nx - bw / 2, ny - bh / 2), bw, bh, boxstyle="round,pad=0.012", facecolor="#FFFFFF", edgecolor=col, lw=1.15, zorder=3))
                sub = str(n.get("sublabel", "")).strip()
                ax.text(nx, ny + (0.018 if sub else 0.0), str(n.get("label", nid)), ha="center", va="center", fontweight=fw, color=C["neutral_dark"], zorder=4)
                if sub:
                    ax.text(nx, ny - 0.026, sub, ha="center", va="center", color=C["neutral_mid"], zorder=4)
            else:
                ax.scatter([nx], [ny], s=58, color=col, zorder=3)
                ax.text(nx, ny - 0.075, str(n.get("label", nid)), ha="center", va="top", fontweight=fw, color=C["neutral_dark"])
        fig.subplots_adjust(left=0.04, right=0.96, top=0.95, bottom=0.10)
        return fig


def render_distribution(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    vals, bins = req_array(data, "values"), int(data.get("bins", 20))
    if len(vals) < 5 or not 3 <= bins <= 200:
        raise ValueError("Distribution requires >=5 values and bins in 3..200")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.hist(vals, bins=bins, color=C["primary_light"], edgecolor=C["primary"], lw=0.6, label=str(data.get("label", "Registered observations")))
        has_m = data.get("mean") is not None
        if has_m:
            m = float(data["mean"])
            ax.axvline(m, color=C["threshold"], ls="--", lw=0.9, label=str(data.get("mean_label", f"Mean {m:g}")))
        return _finish(fig, ax, data, xlabel="Value", ylabel="Count", legend=has_m, adj=(0.15, 0.97, 0.94, 0.20))


def render_parameter_contour(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y, z = req_array(data, "x"), req_array(data, "y"), req_array(data, "z")
    if z.ndim != 2 or z.shape != (len(y), len(x)) or any(not np.all(np.isfinite(a)) for a in (x, y, z)):
        raise ValueError("Parameter contour requires finite 2D grid matching (len(y), len(x))")
    feas = np.asarray(data["feasible"], dtype=bool) if "feasible" in data else None
    if feas is not None and feas.shape != z.shape:
        raise ValueError("Feasibility mask must match objective grid")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        lvls = int(data.get("levels", 12))
        im = ax.contourf(x, y, z, levels=lvls, cmap=str(data.get("cmap", "Blues")), vmin=data.get("vmin"), vmax=data.get("vmax"))
        ax.contour(x, y, z, levels=lvls, colors=C["neutral_mid"], linewidths=0.4)
        fig.colorbar(im, ax=ax, fraction=0.05, pad=0.03).set_label(str(data.get("colorbar_label", "Registered objective")))
        if feas is not None and not feas.all():
            ax.contourf(x, y, feas.astype(float), levels=[-0.5, 0.5], colors="none", hatches=["////"])
        for c in data.get("constraints", []):
            g, lv = np.asarray(c["values"], dtype=float), float(c.get("level", 0.0))
            if g.shape != z.shape or not np.all(np.isfinite(g)) or not np.isfinite(lv):
                raise ValueError("Invalid constraint grid")
            if float(np.min(g)) < lv < float(np.max(g)):
                ct = ax.contour(x, y, g, levels=[lv], colors=C["threshold"], linewidths=1.05, linestyles="--")
                ax.clabel(ct, fmt={lv: str(c.get("label", f"Limit {lv:g}"))}, inline=True, fontsize=sel.font_size_pt - 0.4,
                          manual=([c["label_position"]] if "label_position" in c else False))
        has_opt = data.get("optimum") is not None
        if has_opt:
            pt = data["optimum"]
            ax.scatter([float(pt[0])], [float(pt[1])], marker="*", s=90, color=C["selected"], edgecolor="white", lw=0.7, zorder=5, label=str(data.get("optimum_label", "Selected evaluated point")))
        return _finish(fig, ax, data, xlabel="Parameter 1", ylabel="Parameter 2", legend=has_opt, adj=(0.16, 0.90, 0.94, 0.20))


def render_scatter_fit(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y = req_array(data, "x"), req_array(data, "y")
    same_length(x, y)
    if len(x) < 3 or (("x_fit" in data or "y_fit" in data) and not {"x_fit", "y_fit"}.issubset(data)):
        raise ValueError("Scatter-fit requires >=3 points and paired x_fit/y_fit")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        if "x_fit" in data:
            xf, yf = req_array(data, "x_fit"), req_array(data, "y_fit")
            same_length(xf, yf)
            ax.plot(xf, yf, color=C["secondary"], lw=1.1, label=str(data.get("fit_label", "Model fit")), zorder=2)
        ax.scatter(x, y, s=20, facecolor="white", edgecolor=C["primary"], lw=0.8, zorder=3, label=str(data.get("observation_label", "Observations")))
        if bool(data.get("identity_line", False)):
            lo, hi = float(min(np.min(x), np.min(y))), float(max(np.max(x), np.max(y)))
            ax.plot([lo, hi], [lo, hi], color=C["neutral_mid"], ls="--", lw=0.8, label=str(data.get("identity_label", "y = x")))
        return _finish(fig, ax, data, xlabel="x", ylabel="y", legend=True, adj=(0.17, 0.97, 0.94, 0.20))


def render_bar_chart(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    labels, vals = [str(v) for v in data["labels"]], req_array(data, "values")
    if len(labels) != len(vals):
        raise ValueError("bar labels and values must match")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        bi, pi = int(data.get("baseline_index", -1)), int(data.get("proposed_index", -1))
        bars = ax.bar(range(len(vals)), vals, color=[C["secondary"] if i == bi else C["primary"] for i in range(len(vals))],
                      hatch=["///" if i == pi else "" for i in range(len(vals))], edgecolor=C["neutral_dark"], lw=0.6)
        rot = float(data.get("label_rotation", 0))
        ax.set_xticks(range(len(labels)), labels, rotation=rot, ha="right" if rot else "center")
        if data.get("annotate"):
            dig = int(data.get("digits", 3))
            for b, v in zip(bars, vals):
                ax.text(b.get_x() + b.get_width() / 2, v, format_si(float(v), dig), ha="center", va="bottom")
        return _finish(fig, ax, data, xlabel="", ylabel="value", grid="y", adj=(0.16, 0.97, 0.94, 0.22))


def render_boxplot(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    groups = [np.asarray(g, dtype=float) for g in data["groups"]]
    labels = [str(v) for v in data.get("labels", range(1, len(groups) + 1))]
    if len(labels) != len(groups) or any(a.size == 0 for a in groups):
        raise ValueError("boxplot requires matching non-empty groups and labels")
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        try:
            ax.boxplot(groups, tick_labels=labels, medianprops={"color": C["primary"]})
        except TypeError:
            ax.boxplot(groups, labels=labels, medianprops={"color": C["primary"]})
        return _finish(fig, ax, data, ylabel="value", grid="y", adj=(0.16, 0.97, 0.94, 0.18))


def render_trajectory(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    x, y = req_array(data, "x"), req_array(data, "y")
    same_length(x, y)
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        ax.plot(x, y, color=C["primary"], marker="o", markevery=max(1, len(x) // 8), label=str(data.get("path_label", "path")))
        ax.scatter([x[0]], [y[0]], color=C["feasible"], marker="s", zorder=3, label=str(data.get("start_label", "start")))
        ax.scatter([x[-1]], [y[-1]], color=C["threshold"], marker="*", s=40, zorder=3, label=str(data.get("end_label", "end")))
        if data.get("equal_aspect"):
            ax.set_aspect("equal", adjustable="box")
        return _finish(fig, ax, data, xlabel="x", ylabel="y", legend=True, adj=(0.16, 0.97, 0.94, 0.18))


def render_coverage_region(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    from matplotlib.patches import Circle, FancyArrowPatch, Polygon
    plt, sel, lang = _setup(data, profile)
    polys, rays, notes = list(data.get("polygons", [])), list(data.get("rays", data.get("vectors", []))), list(data.get("annotations", []))
    sites = np.asarray(data["sites"], dtype=float) if data.get("sites") is not None else np.zeros((0, 2), dtype=float)
    if sites.ndim != 2 or sites.shape[1] != 2 or (sites.shape[0] == 0 and not polys and not rays):
        raise ValueError("coverage-region requires N×2 sites, polygons, or rays")
    rad = float(data.get("radius", 0.0))
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        if data.get("domain_radius") is not None:
            th, r = np.linspace(0, 2 * np.pi, 256), float(data["domain_radius"])
            ax.plot(r * np.cos(th), r * np.sin(th), color=C["neutral_dark"], lw=1.0, label=str(data.get("domain_label", "domain")))
        for x, y in sites:
            if rad > 0:
                ax.add_patch(Circle((x, y), rad, fill=False, ls="--", color=C["primary"], lw=0.8))
            ax.scatter([x], [y], color=C["secondary"], zorder=3)
        for p in polys:
            v = np.asarray(p["vertices"], dtype=float)
            if v.ndim != 2 or v.shape[1] != 2 or v.shape[0] < 3:
                raise ValueError("polygon vertices must be M×2 (M>=3)")
            ec, fill = C.get(str(p.get("role", "primary")), C["primary"]), bool(p.get("fill", True))
            ax.add_patch(Polygon(v, closed=True, facecolor=ec if fill else "none", edgecolor=ec, ls=str(p.get("linestyle", "-")), lw=1.0, alpha=float(p.get("alpha", 0.35 if fill else 1.0)), zorder=2))
            if p.get("label"):
                ax.text(float(np.mean(v[:, 0])), float(np.mean(v[:, 1])), str(p["label"]), ha="center", va="center", color=C["neutral_dark"])
        for r in rays:
            s, e = tuple(float(v) for v in r["start"]), tuple(float(v) for v in r["end"])
            rc = C.get(str(r.get("role", "secondary")), C["secondary"])
            ax.add_patch(FancyArrowPatch(s, e, arrowstyle="-|>", mutation_scale=8, lw=1.0, ls=str(r.get("linestyle", "-")), color=rc, zorder=4))
            if r.get("label"):
                ax.text((s[0] + e[0]) / 2, (s[1] + e[1]) / 2, str(r["label"]), ha="left", va="bottom", color=rc)
        for nt in notes:
            ax.text(float(nt["x"]), float(nt["y"]), str(nt["text"]), ha=str(nt.get("ha", "left")), va=str(nt.get("va", "bottom")), color=C["neutral_dark"])
        ax.set_aspect("equal", adjustable="box")
        return _finish(fig, ax, data, xlabel="x / m", ylabel="y / m", adj=(0.16, 0.97, 0.94, 0.16))


def render_surface_3d(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    z = req_array(data, "z")
    if z.ndim != 2:
        raise ValueError("z must be a 2-D grid")
    xx, yy = np.meshgrid(np.asarray(data.get("x", np.arange(z.shape[1])), dtype=float), np.asarray(data.get("y", np.arange(z.shape[0])), dtype=float))
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel, projection="3d")
        ax.plot_surface(xx, yy, z, cmap=str(data.get("cmap", "viridis")), lw=0, antialiased=True)
        ax.set(xlabel=str(data.get("xlabel", "x")), ylabel=str(data.get("ylabel", "y")), zlabel=str(data.get("zlabel", "z")))
        fig.subplots_adjust(left=0.04, right=0.96, top=0.96, bottom=0.04)
        return fig


def render_convergence(data: Mapping[str, Any], profile: str | FigureProfile = "single_column") -> Any:
    plt, sel, lang = _setup(data, profile)
    it, obj = req_array(data, "iteration"), req_array(data, "objective")
    same_length(it, obj)
    with publication_style(sel, language=lang):
        fig, ax = _single_ax(plt, sel)
        me = max(1, len(it) // 10)
        ax.plot(it, obj, color=C["primary"], marker="o", markevery=me, label=str(data.get("proposed_label", "proposed")))
        if "baseline" in data:
            bl = req_array(data, "baseline")
            same_length(it, bl)
            ax.plot(it, bl, color=C["secondary"], ls="--", marker="s", markevery=me, label=str(data.get("baseline_label", "baseline")))
        return _finish(fig, ax, data, xlabel="iteration", ylabel="objective", grid="y", legend=True, adj=(0.16, 0.97, 0.94, 0.18))


TEMPLATE_RENDERERS: dict[str, Callable[[Mapping[str, Any], str | FigureProfile], Any]] = {
    "trend-uncertainty": render_trend_uncertainty, "model-comparison": render_model_comparison,
    "residual-diagnostic": render_residual_diagnostic, "sensitivity-robustness": render_sensitivity_robustness,
    "pareto-feasible-region": render_pareto_feasible_region, "heatmap-ranking-stability": render_heatmap_ranking_stability,
    "structure-path-2d3d": render_structure_path_2d3d, "mechanism-strategy": render_mechanism_strategy,
    "threshold-phase": render_threshold_phase, "search-space-compression": render_search_space_compression,
    "distribution": render_distribution, "parameter-contour": render_parameter_contour,
    "scatter-fit": render_scatter_fit, "bar-chart": render_bar_chart, "boxplot": render_boxplot,
    "trajectory": render_trajectory, "coverage-region": render_coverage_region,
    "surface-3d": render_surface_3d, "convergence": render_convergence,
    **COMPOSITE_TEMPLATE_RENDERERS,
}


def list_templates() -> list[dict[str, str]]:
    comp = set(COMPOSITE_TEMPLATE_RENDERERS)
    dbl = comp | {"residual-diagnostic"}
    return [{"id": tid, "category": "composite" if tid in comp else "base",
             "default_profile": "double_column" if tid in dbl else "single_column", "renderer": fn.__name__}
            for tid, fn in TEMPLATE_RENDERERS.items()]


def render_template(template_id: str, data: Mapping[str, Any], profile: str | FigureProfile = "single_column", *, target_axis: Any | None = None) -> Any:
    if template_id not in TEMPLATE_RENDERERS:
        raise ValueError(f"Unknown figure template: {template_id}")
    fn = TEMPLATE_RENDERERS[template_id]
    if target_axis is None:
        return fn(data, profile)
    tok = _TARGET_AXIS.set(target_axis)
    try:
        return fn(data, profile)
    finally:
        _TARGET_AXIS.reset(tok)
