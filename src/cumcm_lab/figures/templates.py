"""Matplotlib templates driven only by validated panel data."""

from __future__ import annotations

from contextvars import ContextVar
from statistics import NormalDist
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .composite_templates import COMPOSITE_TEMPLATE_RENDERERS
from .style import (
    SEMANTIC_COLORS,
    FigureProfile,
    add_panel_label,
    clean_axis,
    format_si,
    get_profile,
    publication_style,
)


_TARGET_AXIS: ContextVar[Any | None] = ContextVar("cumcm_figure_target_axis", default=None)


class _PanelFigureView:
    """Minimal figure facade for drawing a template into a composite axis."""

    def __init__(self, axis: Any) -> None:
        self.axes = [axis]

    def subplots_adjust(self, **_: Any) -> None:
        """Keep the parent compositor in control of panel geometry."""

    def colorbar(self, mappable: Any, **kwargs: Any) -> Any:
        # Reserve space inside this panel's allocated box. Rebuilding its GridSpec
        # would discard the compositor's margins and collide with adjacent panels.
        axis = self.axes[0]
        kwargs.pop("ax", None)
        kwargs["use_gridspec"] = False
        return axis.figure.colorbar(mappable, ax=axis, **kwargs)


def _single_axis_figure(
    plt: Any,
    selected: FigureProfile,
    *,
    projection: str | None = None,
) -> tuple[Any, Any]:
    """Create a standalone axis or reuse the compositor-provided target axis."""

    target = _TARGET_AXIS.get()
    if target is not None:
        expected_name = "3d" if projection == "3d" else "rectilinear"
        if str(getattr(target, "name", "rectilinear")) != expected_name:
            raise ValueError(
                "UNSUPPORTED_MULTIPANEL_COMPOSITION: target-axis projection mismatch"
            )
        return _PanelFigureView(target), target
    if projection is None:
        return plt.subplots(figsize=selected.figsize)
    figure = plt.figure(figsize=selected.figsize)
    return figure, figure.add_subplot(111, projection=projection)


def _array(data: Mapping[str, Any], key: str, *, dtype: Any = float) -> np.ndarray:
    if key not in data:
        raise ValueError(f"Template data lacks {key}")
    value = np.asarray(data[key], dtype=dtype)
    if value.size == 0:
        raise ValueError(f"Template data {key} is empty")
    return value


def _same_length(*arrays: Sequence[Any]) -> None:
    lengths = {len(item) for item in arrays}
    if len(lengths) > 1:
        raise ValueError(f"Template arrays have inconsistent lengths: {sorted(lengths)}")


def render_trend_uncertainty(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x", dtype=None)
    y = _array(data, "y")
    lower = _array(data, "lower")
    upper = _array(data, "upper")
    _same_length(x, y, lower, upper)
    if np.any(lower > y) or np.any(upper < y):
        raise ValueError("Registered interval must contain its estimate")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.fill_between(
            x,
            lower,
            upper,
            color=SEMANTIC_COLORS["primary_light"],
            linewidth=0,
            label=str(data.get("interval_label", "Registered interval")),
        )
        axis.plot(
            x,
            y,
            color=SEMANTIC_COLORS["primary"],
            marker="o",
            label=str(data.get("estimate_label", "Estimate")),
        )
        if data.get("threshold") is not None:
            threshold = float(data["threshold"])
            axis.axhline(
                threshold,
                color=SEMANTIC_COLORS["threshold"],
                linestyle="--",
                linewidth=0.9,
                label=str(data.get("threshold_label", f"Threshold {threshold:g}")),
            )
        axis.set_xlabel(str(data.get("xlabel", "x")))
        axis.set_ylabel(str(data.get("ylabel", "Estimate")))
        axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.17, right=0.97, top=0.94, bottom=0.20)
        return figure


def render_model_comparison(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    labels = [str(item) for item in data.get("labels", [])]
    values = _array(data, "values")
    if not labels or len(labels) != len(values):
        raise ValueError("labels and values must have the same non-zero length")
    has_interval = "lower" in data or "upper" in data
    if has_interval and not {"lower", "upper"}.issubset(data):
        raise ValueError("comparison intervals require both lower and upper")
    lower = np.asarray(data["lower"], dtype=float) if has_interval else None
    upper = np.asarray(data["upper"], dtype=float) if has_interval else None
    if has_interval:
        assert lower is not None and upper is not None
        _same_length(labels, values, lower, upper)
        if np.any(lower > values) or np.any(upper < values):
            raise ValueError("Registered comparison intervals must contain their estimates")
    order = np.argsort(values)
    y_positions = np.arange(len(labels))
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        ordered_values = values[order]
        colors = [SEMANTIC_COLORS["neutral_mid"]] * len(order)
        selected_index = data.get("selected_index")
        if selected_index is not None:
            selected_original = int(selected_index)
            for idx, original in enumerate(order):
                if int(original) == selected_original:
                    colors[idx] = SEMANTIC_COLORS["selected"]
        if has_interval:
            assert lower is not None and upper is not None
            axis.hlines(
                y_positions,
                lower[order],
                upper[order],
                color=colors,
                linewidth=1.2,
            )
        axis.scatter(ordered_values, y_positions, color=colors, s=24, zorder=3)
        if data.get("baseline") is not None:
            axis.axvline(
                float(data["baseline"]),
                color=SEMANTIC_COLORS["threshold"],
                linestyle="--",
                linewidth=0.9,
                label=str(data.get("baseline_label", "Baseline")),
            )
            axis.legend(loc="best")
        axis.set_yticks(y_positions, [labels[index] for index in order])
        axis.set_xlabel(str(data.get("xlabel", "Registered metric")))
        clean_axis(axis, "x")
        figure.subplots_adjust(left=0.31, right=0.96, top=0.94, bottom=0.20)
        return figure


def render_threshold_phase(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Render a registered threshold without implying statistical uncertainty."""

    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x")
    y = _array(data, "y")
    _same_length(x, y)
    threshold = (
        float(data["x_threshold"]) if data.get("x_threshold") is not None else None
    )
    if threshold is not None and (
        threshold < float(np.min(x)) or threshold > float(np.max(x))
    ):
        raise ValueError("x_threshold must lie inside the registered x range")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.plot(x, y, color=SEMANTIC_COLORS["primary"], marker="o")
        if threshold is not None:
            axis.axvline(
                threshold,
                color=SEMANTIC_COLORS["threshold"],
                linestyle="--",
                linewidth=1.0,
                label=str(data.get("threshold_label", f"Threshold {threshold:g}")),
            )
        phase_labels = [str(item) for item in data.get("phase_labels", [])]
        if phase_labels:
            if threshold is None:
                raise ValueError("phase_labels require x_threshold")
            if len(phase_labels) != 2:
                raise ValueError("phase_labels must contain left and right labels")
            y_top = float(np.max(y))
            y_bottom = float(np.min(y))
            y_text = y_top + 0.06 * max(y_top - y_bottom, 1.0)
            axis.text((float(np.min(x)) + threshold) / 2, y_text, phase_labels[0], ha="center")
            axis.text((threshold + float(np.max(x))) / 2, y_text, phase_labels[1], ha="center")
        axis.set_xlabel(str(data.get("xlabel", "Parameter")))
        axis.set_ylabel(str(data.get("ylabel", "Registered result")))
        if threshold is not None or data.get("series_label"):
            if data.get("series_label"):
                axis.lines[0].set_label(str(data["series_label"]))
            axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.17, right=0.97, top=0.90, bottom=0.20)
        return figure


def render_search_space_compression(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Show the evidence-backed candidate reduction chain on a log count axis."""

    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    stages = [str(item) for item in data.get("stages", [])]
    counts = _array(data, "counts")
    if not stages or len(stages) != len(counts):
        raise ValueError("stages and counts must have the same non-zero length")
    if len(counts) < 2 or np.any(counts <= 0):
        raise ValueError("search-space compression requires at least two positive counts")
    if np.any(np.diff(counts) > 0):
        raise ValueError("compression-stage counts must be non-increasing")
    positions = np.arange(len(stages))
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.plot(
            counts,
            positions,
            color=SEMANTIC_COLORS["primary"],
            marker="o",
            linewidth=1.2,
        )
        axis.set_xscale("log")
        axis.set_xlim(float(np.min(counts)) * 0.6, float(np.max(counts)) * 3.0)
        axis.set_yticks(positions, stages)
        axis.invert_yaxis()
        for index, count in enumerate(counts):
            label = f"{int(count):,}" if float(count).is_integer() else f"{count:g}"
            axis.annotate(label, (count, positions[index]), xytext=(5, 0), textcoords="offset points", va="center")
            if index:
                reduction = counts[index - 1] / count
                axis.annotate(
                    f"{reduction:.1f}× reduction",
                    (np.sqrt(counts[index - 1] * count), positions[index] - 0.5),
                    ha="center",
                    color=SEMANTIC_COLORS["neutral_mid"],
                )
        axis.set_xlabel(str(data.get("xlabel", "Registered candidate count (log scale)")))
        clean_axis(axis, "x")
        figure.subplots_adjust(left=0.34, right=0.90, top=0.94, bottom=0.21)
        return figure


def render_residual_diagnostic(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    fitted = _array(data, "fitted")
    residuals = _array(data, "residuals")
    _same_length(fitted, residuals)
    if len(residuals) < 3:
        raise ValueError("Residual diagnostics require at least three observations")
    ordered = np.sort(residuals)
    probabilities = (np.arange(len(ordered)) + 0.5) / len(ordered)
    normal = NormalDist()
    theoretical = np.asarray([normal.inv_cdf(float(item)) for item in probabilities])
    with publication_style(selected):
        figure, axes = plt.subplots(1, 2, figsize=selected.figsize)
        axes[0].scatter(fitted, residuals, s=16, color=SEMANTIC_COLORS["primary"], alpha=0.8)
        axes[0].axhline(0, color=SEMANTIC_COLORS["threshold"], linestyle="--", linewidth=0.8)
        axes[0].set_xlabel(str(data.get("fitted_label", "Fitted value")))
        axes[0].set_ylabel(str(data.get("residual_label", "Residual")))
        clean_axis(axes[0])
        add_panel_label(axes[0], "a", selected)

        axes[1].scatter(theoretical, ordered, s=16, color=SEMANTIC_COLORS["secondary"], alpha=0.8)
        slope, intercept = np.polyfit(theoretical, ordered, 1)
        axes[1].plot(
            theoretical,
            slope * theoretical + intercept,
            color=SEMANTIC_COLORS["neutral_mid"],
            linestyle="--",
            linewidth=0.8,
        )
        axes[1].set_xlabel("Theoretical normal quantile")
        axes[1].set_ylabel("Observed residual quantile")
        clean_axis(axes[1])
        add_panel_label(axes[1], "b", selected)
        figure.subplots_adjust(left=0.10, right=0.98, top=0.93, bottom=0.18, wspace=0.33)
        return figure


def render_sensitivity_robustness(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Show registered scenario outcomes; two-sided perturbations are not CIs."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    labels = [str(item) for item in data.get("labels", [])]
    baseline = float(data.get("baseline", 0.0))
    paired = "low_values" in data or "high_values" in data
    if paired:
        low = _array(data, "low_values")
        high = _array(data, "high_values")
        _same_length(labels, low, high)
        values = np.concatenate((low, high))
        importance = np.maximum(np.abs(low - baseline), np.abs(high - baseline))
    else:
        values = _array(data, "values")
        _same_length(labels, values)
        importance = np.abs(values - baseline)
    if not labels or values.ndim != 1 or not np.all(np.isfinite(values)) or not np.isfinite(baseline):
        raise ValueError("Sensitivity outcomes require non-empty labels and finite one-dimensional values")
    order = np.argsort(importance, kind="stable")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        y_positions = np.arange(len(labels))
        if paired:
            axis.barh(y_positions - 0.16, low[order] - baseline, left=baseline,
                      color=SEMANTIC_COLORS["primary"], height=0.28,
                      label=str(data.get("low_label", "Lower-input scenario")))
            axis.barh(y_positions + 0.16, high[order] - baseline, left=baseline,
                      color=SEMANTIC_COLORS["secondary"], height=0.28,
                      label=str(data.get("high_label", "Higher-input scenario")))
        else:
            delta = values - baseline
            colors = [SEMANTIC_COLORS["primary"] if value >= 0 else SEMANTIC_COLORS["secondary"]
                      for value in delta[order]]
            axis.barh(y_positions, delta[order], left=baseline, color=colors, height=0.58)
        axis.axvline(baseline, color=SEMANTIC_COLORS["neutral_dark"], linewidth=0.8)
        if data.get("decision_threshold") is not None:
            axis.axvline(float(data["decision_threshold"]), color=SEMANTIC_COLORS["threshold"],
                         linestyle="--", linewidth=0.9,
                         label=str(data.get("threshold_label", "Decision threshold")))
        axis.set_yticks(y_positions, [labels[index] for index in order])
        axis.set_xlabel(str(data.get("xlabel", "Outcome under registered perturbation")))
        if paired or data.get("decision_threshold") is not None:
            axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis, "x")
        figure.subplots_adjust(left=0.33, right=0.96, top=0.94, bottom=0.20)
        return figure


def render_pareto_feasible_region(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Preserve the distinction between evaluated points and a continuous frontier."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x")
    y = _array(data, "y")
    feasible = _array(data, "feasible", dtype=bool)
    frontier = _array(data, "frontier", dtype=bool)
    _same_length(x, y, feasible, frontier)
    if any(a.ndim != 1 for a in (x, y, feasible, frontier)) or not np.all(np.isfinite([x, y])):
        raise ValueError("Pareto points must be finite one-dimensional arrays")
    if np.any(frontier & ~feasible):
        raise ValueError("A registered frontier point cannot be infeasible")
    index = data.get("selected_index")
    if index is not None:
        if isinstance(index, bool) or int(index) != index or not 0 <= int(index) < len(x):
            raise ValueError("selected_index must identify an evaluated point")
        index = int(index)
        if not feasible[index]:
            raise ValueError("The selected decision must be feasible")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        if (~feasible).any():
            axis.scatter(x[~feasible], y[~feasible], marker="x", s=20, alpha=0.55,
                         color=SEMANTIC_COLORS["infeasible"],
                         label=str(data.get("infeasible_label", "Infeasible")))
        if feasible.any():
            axis.scatter(x[feasible], y[feasible], marker="o", s=22, facecolor="white",
                         edgecolor=SEMANTIC_COLORS["feasible"], linewidth=0.8,
                         label=str(data.get("feasible_label", "Feasible")))
        if frontier.any():
            axis.scatter(x[frontier], y[frontier], marker="D", s=24,
                         color=SEMANTIC_COLORS["primary"], zorder=3,
                         label=str(data.get("frontier_label", "Evaluated nondominated")))
            if data.get("connect_frontier", False):
                order = np.argsort(x[frontier])
                axis.plot(x[frontier][order], y[frontier][order], linestyle="--",
                          color=SEMANTIC_COLORS["primary"], linewidth=0.7,
                          label=str(data.get("frontier_guide_label", "Guide to evaluated points")))
        for coordinate in ("x", "y"):
            key = f"{coordinate}_threshold"
            if data.get(key) is not None:
                draw = axis.axvline if coordinate == "x" else axis.axhline
                draw(float(data[key]), linestyle=":", linewidth=0.9,
                     color=SEMANTIC_COLORS["threshold"],
                     label=str(data.get(f"{key}_label", f"{coordinate} constraint")))
        if index is not None:
            axis.scatter([x[index]], [y[index]], marker="*", s=110,
                         color=SEMANTIC_COLORS["selected"], edgecolor="white",
                         linewidth=0.7, zorder=5,
                         label=str(data.get("selected_label", "Selected")))
        axis.set_xlabel(str(data.get("xlabel", "Objective 1")))
        axis.set_ylabel(str(data.get("ylabel", "Objective 2")))
        if _TARGET_AXIS.get() is not None:
            axis.legend(loc=str(data.get("legend_location", "best")))
        else:
            axis.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=2)
        clean_axis(axis)
        figure.subplots_adjust(left=0.18, right=0.96, top=0.76, bottom=0.21)
        return figure


def render_heatmap_ranking_stability(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    matrix = _array(data, "matrix")
    if matrix.ndim != 2:
        raise ValueError("matrix must be two-dimensional")
    rows = [str(item) for item in data.get("row_labels", [])]
    columns = [str(item) for item in data.get("column_labels", [])]
    if len(rows) != matrix.shape[0] or len(columns) != matrix.shape[1]:
        raise ValueError("heatmap labels must match matrix dimensions")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        image = axis.imshow(matrix, cmap=str(data.get("cmap", "Blues")), aspect="auto",
                            vmin=data.get("vmin"), vmax=data.get("vmax"))
        axis.set_xticks(np.arange(len(columns)), columns, rotation=30, ha="right")
        axis.set_yticks(np.arange(len(rows)), rows)
        axis.tick_params(length=0)
        for spine in axis.spines.values():
            spine.set_visible(False)
        if matrix.size <= 64:
            for row in range(matrix.shape[0]):
                for column in range(matrix.shape[1]):
                    value = float(matrix[row, column])
                    red, green, blue, _ = image.cmap(image.norm(value))
                    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
                    axis.text(
                        column,
                        row,
                        str(data.get("format", "{:.2f}")).format(value),
                        ha="center",
                        va="center",
                        color=SEMANTIC_COLORS["neutral_dark"] if luminance > 0.55 else "white",
                    )
        colorbar = figure.colorbar(image, ax=axis, fraction=0.045, pad=0.03)
        colorbar.set_label(str(data.get("colorbar_label", "Stability")))
        axis.set_xlabel(str(data.get("xlabel", "")))
        axis.set_ylabel(str(data.get("ylabel", "")))
        figure.subplots_adjust(left=0.27, right=0.88, top=0.94, bottom=0.27)
        return figure


def render_structure_path_2d3d(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    nodes = list(data.get("nodes", []))
    edges = list(data.get("edges", []))
    if not nodes or not edges:
        raise ValueError("structure/path template requires nodes and edges")
    by_id = {str(item["id"]): item for item in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("node IDs must be unique")
    use_3d = bool(data.get("use_3d", False))
    path_edges = {
        (str(left), str(right)) for left, right in data.get("path_edges", [])
    }
    with publication_style(selected):
        figure, axis = _single_axis_figure(
            plt,
            selected,
            projection="3d" if use_3d else None,
        )
        for edge in edges:
            source, target = str(edge[0]), str(edge[1])
            if source not in by_id or target not in by_id:
                raise ValueError(f"unknown edge endpoint: {source}, {target}")
            left, right = by_id[source], by_id[target]
            selected_edge = (source, target) in path_edges or (target, source) in path_edges
            color = SEMANTIC_COLORS["selected"] if selected_edge else SEMANTIC_COLORS["neutral_light"]
            width = 2.0 if selected_edge else 0.8
            if use_3d:
                axis.plot(
                    [float(left["x"]), float(right["x"])],
                    [float(left["y"]), float(right["y"])],
                    [float(left.get("z", 0)), float(right.get("z", 0))],
                    color=color,
                    linewidth=width,
                )
            else:
                axis.plot(
                    [float(left["x"]), float(right["x"])],
                    [float(left["y"]), float(right["y"])],
                    color=color,
                    linewidth=width,
                    zorder=1,
                )
        for node_id, node in by_id.items():
            color = SEMANTIC_COLORS["primary"] if bool(node.get("terminal")) else SEMANTIC_COLORS["neutral_mid"]
            if use_3d:
                axis.scatter(float(node["x"]), float(node["y"]), float(node.get("z", 0)), s=20, color=color)
                if node.get("label") or bool(node.get("terminal")):
                    axis.text(float(node["x"]), float(node["y"]), float(node.get("z", 0)), str(node.get("label", node_id)))
            else:
                axis.scatter(float(node["x"]), float(node["y"]), s=22, color=color, zorder=3)
                if node.get("label") or bool(node.get("terminal")):
                    axis.text(float(node["x"]), float(node["y"]), str(node.get("label", node_id)), va="bottom", ha="left")
        axis.set_xlabel(str(data.get("xlabel", "x")))
        axis.set_ylabel(str(data.get("ylabel", "y")))
        if use_3d:
            axis.set_zlabel(str(data.get("zlabel", "z")))
            axis.set_box_aspect(tuple(data.get("box_aspect", (1, 1, 0.7))))
            axis.view_init(elev=float(data.get("elevation", 22)), azim=float(data.get("azimuth", -58)))
        else:
            clean_axis(axis)
            axis.set_aspect(str(data.get("aspect", "equal")), adjustable="datalim")
        figure.subplots_adjust(left=0.13, right=0.96, top=0.94, bottom=0.20)
        return figure


def render_mechanism_strategy(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    selected = get_profile(profile)
    nodes = list(data.get("nodes", []))
    edges = list(data.get("edges", []))
    if not nodes or not edges:
        raise ValueError("mechanism template requires nodes and edges")
    by_id = {str(item["id"]): item for item in nodes}
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.set_xlim(0, 1)
        axis.set_ylim(0, 1)
        axis.axis("off")
        for stage in data.get("stages", []):
            sx, sy = float(stage["x0"]), float(stage["y0"])
            sw, sh = float(stage["width"]), float(stage["height"])
            axis.add_patch(
                FancyBboxPatch(
                    (sx, sy),
                    sw,
                    sh,
                    boxstyle="round,pad=0.012",
                    facecolor="none",
                    edgecolor=SEMANTIC_COLORS["neutral_mid"],
                    linestyle="--",
                    linewidth=0.75,
                    zorder=1,
                )
            )
            if stage.get("label"):
                axis.text(
                    sx + 0.015,
                    sy + sh - 0.02,
                    str(stage["label"]),
                    ha="left",
                    va="top",
                    fontweight="bold",
                    color=SEMANTIC_COLORS["neutral_mid"],
                )
        for edge in edges:
            source, target = by_id[str(edge["source"])], by_id[str(edge["target"])]
            start = (float(source["x"]), float(source["y"]))
            end = (float(target["x"]), float(target["y"]))
            arrow = FancyArrowPatch(
                start,
                end,
                arrowstyle="-|>",
                mutation_scale=8,
                linewidth=0.9,
                color=SEMANTIC_COLORS["neutral_mid"],
                shrinkA=18,
                shrinkB=18,
            )
            axis.add_patch(arrow)
            if edge.get("label"):
                axis.text(
                    (start[0] + end[0]) / 2,
                    (start[1] + end[1]) / 2 + 0.035,
                    str(edge["label"]),
                    ha="center",
                    va="bottom",
                    color=SEMANTIC_COLORS["neutral_mid"],
                )
        role_colors = {
            "input": SEMANTIC_COLORS["neutral_mid"],
            "assumption": SEMANTIC_COLORS["secondary"],
            "calculation": SEMANTIC_COLORS["primary"],
            "evidence": SEMANTIC_COLORS["feasible"],
            "limitation": SEMANTIC_COLORS["infeasible"],
        }
        use_boxes = bool(data.get("boxes", False))
        for node_id, node in by_id.items():
            color = role_colors.get(str(node.get("role", "calculation")), SEMANTIC_COLORS["primary"])
            nx, ny = float(node["x"]), float(node["y"])
            if use_boxes or node.get("box") or node.get("sublabel"):
                bw = float(node.get("width", data.get("box_width", 0.22)))
                bh = float(node.get("height", data.get("box_height", 0.12)))
                axis.add_patch(
                    FancyBboxPatch(
                        (nx - bw / 2, ny - bh / 2),
                        bw,
                        bh,
                        boxstyle="round,pad=0.012",
                        facecolor="#FFFFFF",
                        edgecolor=color,
                        linewidth=1.15,
                        zorder=3,
                    )
                )
                sublabel = str(node.get("sublabel", "")).strip()
                axis.text(
                    nx,
                    ny + (0.018 if sublabel else 0.0),
                    str(node.get("label", node_id)),
                    ha="center",
                    va="center",
                    fontweight="bold" if node.get("role") == "evidence" else "normal",
                    color=SEMANTIC_COLORS["neutral_dark"],
                    zorder=4,
                )
                if sublabel:
                    axis.text(
                        nx,
                        ny - 0.026,
                        sublabel,
                        ha="center",
                        va="center",
                        color=SEMANTIC_COLORS["neutral_mid"],
                        zorder=4,
                    )
            else:
                axis.scatter([nx], [ny], s=58, color=color, zorder=3)
                axis.text(
                    nx,
                    ny - 0.075,
                    str(node.get("label", node_id)),
                    ha="center",
                    va="top",
                    fontweight="bold" if node.get("role") == "evidence" else "normal",
                    color=SEMANTIC_COLORS["neutral_dark"],
                )
        figure.subplots_adjust(left=0.04, right=0.96, top=0.95, bottom=0.10)
        return figure


def render_distribution(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Histogram of registered observations; no unregistered interval is drawn."""

    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    values = _array(data, "values")
    if len(values) < 5:
        raise ValueError("Distribution figures need at least five registered observations")
    bins = int(data.get("bins", 20))
    if bins < 3 or bins > 200:
        raise ValueError("bins must be within 3..200")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.hist(
            values,
            bins=bins,
            color=SEMANTIC_COLORS["primary_light"],
            edgecolor=SEMANTIC_COLORS["primary"],
            linewidth=0.6,
            label=str(data.get("label", "Registered observations")),
        )
        if data.get("mean") is not None:
            mean = float(data["mean"])
            axis.axvline(
                mean,
                color=SEMANTIC_COLORS["threshold"],
                linestyle="--",
                linewidth=0.9,
                label=str(data.get("mean_label", f"Mean {mean:g}")),
            )
            axis.legend(loc="best")
        axis.set_xlabel(str(data.get("xlabel", "Value")))
        axis.set_ylabel(str(data.get("ylabel", "Count")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.15, right=0.97, top=0.94, bottom=0.20)
        return figure


def render_parameter_contour(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Contour of a registered 2D parameter scan with an optional optimum."""

    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x")
    y = _array(data, "y")
    z = _array(data, "z")
    if z.ndim != 2 or z.shape != (len(y), len(x)):
        raise ValueError("z must be a 2D grid shaped (len(y), len(x))")
    if any(not np.all(np.isfinite(a)) for a in (x, y, z)):
        raise ValueError("Parameter grids must be finite; do not interpolate missing results")
    constraints = data.get("constraints", [])
    for constraint in constraints:
        grid = np.asarray(constraint["values"], dtype=float)
        if grid.shape != z.shape or not np.all(np.isfinite(grid)):
            raise ValueError("Constraint grids must be finite and match the objective grid")
        if not np.isfinite(float(constraint.get("level", 0.0))):
            raise ValueError("Constraint level must be finite")
    feasible = None
    if "feasible" in data:
        feasible = np.asarray(data["feasible"], dtype=bool)
        if feasible.shape != z.shape:
            raise ValueError("Feasibility mask must match the objective grid")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        levels = int(data.get("levels", 12))
        image = axis.contourf(x, y, z, levels=levels, cmap=str(data.get("cmap", "Blues")),
                              vmin=data.get("vmin"), vmax=data.get("vmax"))
        axis.contour(
            x,
            y,
            z,
            levels=levels,
            colors=SEMANTIC_COLORS["neutral_mid"],
            linewidths=0.4,
        )
        colorbar = figure.colorbar(image, ax=axis, fraction=0.05, pad=0.03)
        colorbar.set_label(str(data.get("colorbar_label", "Registered objective")))
        if feasible is not None and not feasible.all():
            axis.contourf(x, y, feasible.astype(float), levels=[-0.5, 0.5],
                          colors="none", hatches=["////"])
        for constraint in constraints:
            grid = np.asarray(constraint["values"], dtype=float)
            level = float(constraint.get("level", 0.0))
            if float(np.min(grid)) < level < float(np.max(grid)):
                contour = axis.contour(x, y, grid, levels=[level],
                                       colors=SEMANTIC_COLORS["threshold"],
                                       linewidths=1.05, linestyles="--")
                axis.clabel(contour, fmt={level: str(constraint.get("label", f"Limit {level:g}"))},
                            inline=True, fontsize=selected.font_size_pt - 0.4,
                            manual=([constraint["label_position"]] if "label_position" in constraint else False))
        if data.get("optimum") is not None:
            point = data["optimum"]
            axis.scatter(
                [float(point[0])],
                [float(point[1])],
                marker="*",
                s=90,
                color=SEMANTIC_COLORS["selected"],
                edgecolor="white",
                linewidth=0.7,
                zorder=5,
                label=str(data.get("optimum_label", "Selected evaluated point")),
            )
            axis.legend(loc="best")
        axis.set_xlabel(str(data.get("xlabel", "Parameter 1")))
        axis.set_ylabel(str(data.get("ylabel", "Parameter 2")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.16, right=0.90, top=0.94, bottom=0.20)
        return figure


def render_scatter_fit(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    """Registered observations with an explicit fitted or predicted curve."""

    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x")
    y = _array(data, "y")
    _same_length(x, y)
    if len(x) < 3:
        raise ValueError("Scatter-fit needs at least three registered observations")
    has_fit = "x_fit" in data or "y_fit" in data
    if has_fit and not {"x_fit", "y_fit"}.issubset(data):
        raise ValueError("Fitted curves require both x_fit and y_fit")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        if has_fit:
            x_fit = _array(data, "x_fit")
            y_fit = _array(data, "y_fit")
            _same_length(x_fit, y_fit)
            axis.plot(
                x_fit,
                y_fit,
                color=SEMANTIC_COLORS["secondary"],
                linewidth=1.1,
                label=str(data.get("fit_label", "Model fit")),
                zorder=2,
            )
        axis.scatter(
            x,
            y,
            s=20,
            facecolor="white",
            edgecolor=SEMANTIC_COLORS["primary"],
            linewidth=0.8,
            zorder=3,
            label=str(data.get("observation_label", "Observations")),
        )
        if bool(data.get("identity_line", False)):
            low = float(min(np.min(x), np.min(y)))
            high = float(max(np.max(x), np.max(y)))
            axis.plot(
                [low, high],
                [low, high],
                color=SEMANTIC_COLORS["neutral_mid"],
                linestyle="--",
                linewidth=0.8,
                label=str(data.get("identity_label", "y = x")),
            )
        axis.set_xlabel(str(data.get("xlabel", "x")))
        axis.set_ylabel(str(data.get("ylabel", "y")))
        axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.17, right=0.97, top=0.94, bottom=0.20)
        return figure


def render_bar_chart(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    labels = [str(item) for item in data["labels"]]
    values = _array(data, "values")
    if len(labels) != len(values):
        raise ValueError("bar labels and values must match")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        colors = [
            SEMANTIC_COLORS["secondary"] if i == int(data.get("baseline_index", -1)) else SEMANTIC_COLORS["primary"]
            for i in range(len(values))
        ]
        hatches = ["" if i != int(data.get("proposed_index", -1)) else "///" for i in range(len(values))]
        bars = axis.bar(range(len(values)), values, color=colors, hatch=hatches, edgecolor=SEMANTIC_COLORS["neutral_dark"], linewidth=0.6)
        axis.set_xticks(range(len(labels)), labels, rotation=float(data.get("label_rotation", 0)), ha="right" if data.get("label_rotation") else "center")
        axis.set_ylabel(str(data.get("ylabel", "value")))
        axis.set_xlabel(str(data.get("xlabel", "")))
        if data.get("annotate"):
            for bar, value in zip(bars, values):
                axis.text(bar.get_x() + bar.get_width() / 2, value, format_si(float(value), int(data.get("digits", 3))), ha="center", va="bottom")
        clean_axis(axis, grid_axis="y")
        figure.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.22)
        return figure


def render_boxplot(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    groups = list(data["groups"])
    labels = [str(item) for item in data.get("labels", range(1, len(groups) + 1))]
    if len(labels) != len(groups):
        raise ValueError("boxplot labels must match groups")
    arrays = [np.asarray(group, dtype=float) for group in groups]
    if any(item.size == 0 for item in arrays):
        raise ValueError("boxplot groups must be non-empty")
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        try:
            axis.boxplot(arrays, tick_labels=labels, medianprops={"color": SEMANTIC_COLORS["primary"]})
        except TypeError:
            axis.boxplot(arrays, labels=labels, medianprops={"color": SEMANTIC_COLORS["primary"]})
        axis.set_ylabel(str(data.get("ylabel", "value")))
        clean_axis(axis, grid_axis="y")
        figure.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.18)
        return figure


def render_trajectory(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    x = _array(data, "x")
    y = _array(data, "y")
    _same_length(x, y)
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.plot(x, y, color=SEMANTIC_COLORS["primary"], marker="o", markevery=max(1, len(x) // 8), label=str(data.get("path_label", "path")))
        axis.scatter([x[0]], [y[0]], color=SEMANTIC_COLORS["feasible"], marker="s", zorder=3, label=str(data.get("start_label", "start")))
        axis.scatter([x[-1]], [y[-1]], color=SEMANTIC_COLORS["threshold"], marker="*", s=40, zorder=3, label=str(data.get("end_label", "end")))
        axis.set_xlabel(str(data.get("xlabel", "x")))
        axis.set_ylabel(str(data.get("ylabel", "y")))
        if data.get("equal_aspect"):
            axis.set_aspect("equal", adjustable="box")
        axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.18)
        return figure


def render_coverage_region(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyArrowPatch, Polygon

    selected = get_profile(profile)
    has_sites = "sites" in data and data["sites"] is not None
    polygons = list(data.get("polygons", []))
    rays = list(data.get("rays", data.get("vectors", [])))
    annotations = list(data.get("annotations", []))
    if has_sites:
        sites = np.asarray(data["sites"], dtype=float)
        if sites.ndim != 2 or sites.shape[1] != 2:
            raise ValueError("sites must be an N×2 array")
    else:
        sites = np.zeros((0, 2), dtype=float)
        if not polygons and not rays:
            raise ValueError("coverage-region requires sites, polygons, or rays")
    radius = float(data.get("radius", 0.0))
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        domain = data.get("domain_radius")
        if domain is not None:
            theta = np.linspace(0, 2 * np.pi, 256)
            r = float(domain)
            axis.plot(r * np.cos(theta), r * np.sin(theta), color=SEMANTIC_COLORS["neutral_dark"], lw=1.0, label=str(data.get("domain_label", "domain")))
        for index, (x, y) in enumerate(sites):
            if radius > 0:
                axis.add_patch(Circle((x, y), radius, fill=False, ls="--", color=SEMANTIC_COLORS["primary"], lw=0.8))
            axis.scatter([x], [y], color=SEMANTIC_COLORS["secondary"], zorder=3)
        for poly in polygons:
            verts = np.asarray(poly["vertices"], dtype=float)
            if verts.ndim != 2 or verts.shape[1] != 2 or verts.shape[0] < 3:
                raise ValueError("polygon vertices must be an M×2 array (M >= 3)")
            fill = bool(poly.get("fill", True))
            ls = str(poly.get("linestyle", "-"))
            edge_color = SEMANTIC_COLORS.get(str(poly.get("role", "primary")), SEMANTIC_COLORS["primary"])
            axis.add_patch(
                Polygon(
                    verts,
                    closed=True,
                    facecolor=edge_color if fill else "none",
                    edgecolor=edge_color,
                    linestyle=ls,
                    linewidth=1.0,
                    alpha=float(poly.get("alpha", 0.35 if fill else 1.0)),
                    label=str(poly.get("label", "")) or None,
                    zorder=2,
                )
            )
            if poly.get("label"):
                cx, cy = float(np.mean(verts[:, 0])), float(np.mean(verts[:, 1]))
                axis.text(cx, cy, str(poly["label"]), ha="center", va="center", color=SEMANTIC_COLORS["neutral_dark"])
        for ray in rays:
            start = tuple(float(v) for v in ray["start"])
            end = tuple(float(v) for v in ray["end"])
            ray_color = SEMANTIC_COLORS.get(str(ray.get("role", "secondary")), SEMANTIC_COLORS["secondary"])
            axis.add_patch(
                FancyArrowPatch(
                    start,
                    end,
                    arrowstyle="-|>",
                    mutation_scale=8,
                    linewidth=1.0,
                    linestyle=str(ray.get("linestyle", "-")),
                    color=ray_color,
                    zorder=4,
                )
            )
            if ray.get("label"):
                mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
                axis.text(mx, my, str(ray["label"]), ha="left", va="bottom", color=ray_color)
        for note in annotations:
            axis.text(
                float(note["x"]),
                float(note["y"]),
                str(note["text"]),
                ha=str(note.get("ha", "left")),
                va=str(note.get("va", "bottom")),
                color=SEMANTIC_COLORS["neutral_dark"],
            )
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel(str(data.get("xlabel", "x / m")))
        axis.set_ylabel(str(data.get("ylabel", "y / m")))
        clean_axis(axis)
        figure.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.16)
        return figure


def render_surface_3d(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    z = _array(data, "z")
    if z.ndim != 2:
        raise ValueError("z must be a 2-D grid")
    x = np.asarray(data.get("x", np.arange(z.shape[1])), dtype=float)
    y = np.asarray(data.get("y", np.arange(z.shape[0])), dtype=float)
    xx, yy = np.meshgrid(x, y)
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected, projection="3d")
        axis.plot_surface(xx, yy, z, cmap=str(data.get("cmap", "viridis")), linewidth=0, antialiased=True)
        axis.set_xlabel(str(data.get("xlabel", "x")))
        axis.set_ylabel(str(data.get("ylabel", "y")))
        axis.set_zlabel(str(data.get("zlabel", "z")))
        figure.subplots_adjust(left=0.04, right=0.96, top=0.96, bottom=0.04)
        return figure


def render_convergence(
    data: Mapping[str, Any], profile: str | FigureProfile = "single_column"
) -> Any:
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    iteration = _array(data, "iteration")
    objective = _array(data, "objective")
    _same_length(iteration, objective)
    with publication_style(selected):
        figure, axis = _single_axis_figure(plt, selected)
        axis.plot(iteration, objective, color=SEMANTIC_COLORS["primary"], marker="o", markevery=max(1, len(iteration) // 10), label=str(data.get("proposed_label", "proposed")))
        if "baseline" in data:
            baseline = _array(data, "baseline")
            _same_length(iteration, baseline)
            axis.plot(iteration, baseline, color=SEMANTIC_COLORS["secondary"], linestyle="--", marker="s", markevery=max(1, len(iteration) // 10), label=str(data.get("baseline_label", "baseline")))
        axis.set_xlabel(str(data.get("xlabel", "iteration")))
        axis.set_ylabel(str(data.get("ylabel", "objective")))
        axis.legend(loc=str(data.get("legend_location", "best")))
        clean_axis(axis, grid_axis="y")
        figure.subplots_adjust(left=0.16, right=0.97, top=0.94, bottom=0.18)
        return figure


TEMPLATE_RENDERERS: dict[str, Callable[[Mapping[str, Any], str | FigureProfile], Any]] = {
    "trend-uncertainty": render_trend_uncertainty,
    "model-comparison": render_model_comparison,
    "residual-diagnostic": render_residual_diagnostic,
    "sensitivity-robustness": render_sensitivity_robustness,
    "pareto-feasible-region": render_pareto_feasible_region,
    "heatmap-ranking-stability": render_heatmap_ranking_stability,
    "structure-path-2d3d": render_structure_path_2d3d,
    "mechanism-strategy": render_mechanism_strategy,
    "threshold-phase": render_threshold_phase,
    "search-space-compression": render_search_space_compression,
    "distribution": render_distribution,
    "parameter-contour": render_parameter_contour,
    "scatter-fit": render_scatter_fit,
    "bar-chart": render_bar_chart,
    "boxplot": render_boxplot,
    "trajectory": render_trajectory,
    "coverage-region": render_coverage_region,
    "surface-3d": render_surface_3d,
    "convergence": render_convergence,
    **COMPOSITE_TEMPLATE_RENDERERS,
}


def render_template(
    template_id: str,
    data: Mapping[str, Any],
    profile: str | FigureProfile = "single_column",
    *,
    target_axis: Any | None = None,
) -> Any:
    try:
        renderer = TEMPLATE_RENDERERS[template_id]
    except KeyError as exc:
        raise ValueError(f"Unknown figure template: {template_id}") from exc
    if target_axis is None:
        return renderer(data, profile)
    token = _TARGET_AXIS.set(target_axis)
    try:
        return renderer(data, profile)
    finally:
        _TARGET_AXIS.reset(token)
