"""Publication-grade composite Matplotlib templates driven by validated numeric data."""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .style import (
    LINESTYLES,
    MARKERS,
    SEMANTIC_COLORS,
    FigureProfile,
    add_panel_label,
    clean_axis,
    get_profile,
    publication_style,
    resolve_language,
)

_SERIES_COLORS: tuple[str, ...] = (
    SEMANTIC_COLORS["primary"],
    SEMANTIC_COLORS["secondary"],
    SEMANTIC_COLORS["feasible"],
    SEMANTIC_COLORS["selected"],
    SEMANTIC_COLORS["infeasible"],
    SEMANTIC_COLORS["neutral_mid"],
)


def _trapezoid(y: np.ndarray, x: np.ndarray) -> float:
    fn = getattr(np, "trapezoid", None)
    if fn is not None:
        return float(fn(y, x))
    return float(np.trapz(y, x))  # pragma: no cover - NumPy 1.x fallback


def _safe_fontsize(selected: FigureProfile, delta: float = 0.0) -> float:
    return max(selected.minimum_text_pt + 0.2, selected.font_size_pt + delta)


def _finite_1d(data: Mapping[str, Any], key: str, *, min_len: int = 1) -> np.ndarray:
    if key not in data:
        raise ValueError(f"Template data lacks {key}")
    arr = np.asarray(data[key], dtype=float)
    if arr.ndim != 1 or arr.size < min_len:
        raise ValueError(f"Template data {key} must be a 1D array with at least {min_len} element(s)")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"Template data {key} must contain only finite numbers")
    return arr


def _finite_2d(data: Mapping[str, Any], key: str) -> np.ndarray:
    if key not in data:
        raise ValueError(f"Template data lacks {key}")
    arr = np.asarray(data[key], dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"Template data {key} must be a non-empty 2D array")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"Template data {key} must contain only finite numbers")
    return arr


def _same_length(*arrays: Sequence[Any]) -> None:
    lengths = {len(item) for item in arrays}
    if len(lengths) > 1:
        raise ValueError(f"Template arrays have inconsistent lengths: {sorted(lengths)}")


def _silverman_bandwidth(values: np.ndarray, *, fallback_span: float = 1.0) -> float:
    n = values.size
    std = float(np.std(values, ddof=1)) if n > 1 else 0.0
    q25, q75 = np.percentile(values, [25.0, 75.0])
    iqr_sigma = float((q75 - q25) / 1.34)
    scale = min(std, iqr_sigma) if (std > 0 and iqr_sigma > 0) else max(std, iqr_sigma)
    if scale <= 1e-12:
        return max(fallback_span * 0.08, 1e-3)
    return max(1.06 * scale * (n ** (-0.2)), 1e-6)


def _gaussian_kde_1d(
    values: np.ndarray, grid: np.ndarray, *, bw: float | None = None
) -> np.ndarray:
    """Clean-room Silverman Gaussian KDE in pure NumPy."""
    if bw is None:
        span = float(grid[-1] - grid[0]) if grid.size > 1 else 1.0
        bw = _silverman_bandwidth(values, fallback_span=span)
    diff = (grid[:, None] - values[None, :]) / bw
    density = np.mean(np.exp(-0.5 * diff * diff), axis=1) / (bw * np.sqrt(2.0 * np.pi))
    return density


def _tapered_kde_curve(
    values: np.ndarray,
    *,
    bw_extend: float = 0.35,
    n_grid: int = 180,
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate Gaussian KDE on [min - 0.35*bw, max + 0.35*bw] with smooth C1 edge taper."""
    v_min, v_max = float(np.min(values)), float(np.max(values))
    span = max(v_max - v_min, 1e-3)
    bw = _silverman_bandwidth(values, fallback_span=span)
    ext = max(bw_extend * bw, 1e-3)
    lo, hi = v_min - ext, v_max + ext
    grid = np.linspace(lo, hi, n_grid)
    density = _gaussian_kde_1d(values, grid, bw=bw)
    taper = np.ones_like(grid)
    low_mask = grid < v_min
    if np.any(low_mask):
        u_lo = np.clip((grid[low_mask] - lo) / ext, 0.0, 1.0)
        taper[low_mask] = 0.5 * (1.0 - np.cos(np.pi * u_lo))
    high_mask = grid > v_max
    if np.any(high_mask):
        u_hi = np.clip((hi - grid[high_mask]) / ext, 0.0, 1.0)
        taper[high_mask] = 0.5 * (1.0 - np.cos(np.pi * u_hi))
    tapered = density * taper
    tapered[0] = 0.0
    tapered[-1] = 0.0
    return grid, tapered


def _paired_two_group_stats(
    first: np.ndarray, second: np.ndarray, *, test: str = "wilcoxon"
) -> tuple[float, float, str]:
    """Compute paired mean difference (second - first) and two-sided paired test p-value."""
    diff = second - first
    mean_diff = float(np.mean(diff))
    method = str(test).strip().lower()
    if method not in {"wilcoxon", "ttest", "ttest_rel"}:
        raise ValueError("paired-raincloud paired_test must be 'wilcoxon' or 'ttest_rel'")

    if np.allclose(diff, 0.0, atol=1e-12):
        return mean_diff, 1.0, ("Wilcoxon" if method == "wilcoxon" else "t-test")

    if method == "wilcoxon":
        try:
            from scipy.stats import wilcoxon

            res = wilcoxon(diff, zero_method="wilcox", alternative="two-sided")
            p_val = float(res.pvalue)
            if np.isfinite(p_val):
                return mean_diff, p_val, "Wilcoxon"
        except Exception:
            pass

    try:
        from scipy.stats import ttest_rel

        if float(np.std(diff, ddof=1)) <= 1e-12:
            return mean_diff, 0.0, "t-test"
        res = ttest_rel(second, first)
        p_val = float(res.pvalue)
        return mean_diff, (p_val if np.isfinite(p_val) else 1.0), "t-test"
    except Exception:  # pragma: no cover - fallback without scipy
        return mean_diff, float("nan"), "t-test"


def _contains_cjk(obj: Any) -> bool:
    if isinstance(obj, str):
        return any("\u4e00" <= ch <= "\u9fff" for ch in obj)
    if isinstance(obj, Mapping):
        return any(_contains_cjk(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(_contains_cjk(v) for v in obj)
    return False


def _resolve_lang(data: Mapping[str, Any]) -> str:
    explicit = data.get("language")
    if explicit is not None and str(explicit).strip():
        return resolve_language(explicit, context=data)
    if _contains_cjk(data):
        return "zh"
    return "en"


def render_paired_raincloud(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """Half-violin density, jittered scatter, paired lines, and median/IQR box."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    raw_groups = data.get("groups")
    if raw_groups is None:
        raise ValueError("paired-raincloud requires 'groups'")
    groups = [np.asarray(group, dtype=float) for group in raw_groups]
    if len(groups) < 2:
        raise ValueError("paired-raincloud requires at least two condition groups")
    for idx, arr in enumerate(groups):
        if arr.ndim != 1 or arr.size < 3 or not np.all(np.isfinite(arr)):
            raise ValueError(
                f"paired-raincloud group {idx} must be a finite 1D array with at least 3 samples"
            )
    labels = [str(item) for item in data.get("labels", [f"Condition {i + 1}" for i in range(len(groups))])]
    if len(labels) != len(groups):
        raise ValueError("paired-raincloud labels must match number of groups")
    equal_len = len({arr.size for arr in groups}) == 1
    paired = bool(data.get("paired", equal_len))
    if paired and not equal_len:
        raise ValueError("Paired raincloud requires equal group lengths")
    show_stats = bool(data.get("show_stats", True))
    paired_test = str(data.get("paired_test", "wilcoxon"))
    if paired and len(groups) == 2 and show_stats:
        paired_mean_diff, paired_p_val, paired_test_name = _paired_two_group_stats(
            groups[0], groups[1], test=paired_test
        )
    else:
        paired_mean_diff = paired_p_val = float("nan")
        paired_test_name = ""

    rng = np.random.default_rng(int(data.get("seed", 42)))
    n_groups = len(groups)
    mirrored = n_groups == 2
    stacked_flank = paired and n_groups > 2
    title = str(data.get("title", "")).strip()
    highlight = data.get("highlight_index")

    with publication_style(selected, language=lang):
        figure, axis = plt.subplots(figsize=selected.figsize)
        scatter_xs: list[np.ndarray] = []
        y_lows: list[float] = []
        y_highs: list[float] = []

        for idx, values in enumerate(groups):
            if highlight is not None and int(highlight) == idx:
                color = SEMANTIC_COLORS["selected"]
            else:
                color = _SERIES_COLORS[idx % len(_SERIES_COLORS)]

            grid, density = _tapered_kde_curve(values, bw_extend=0.35, n_grid=180)
            y_lows.append(float(np.min(grid)))
            y_highs.append(float(np.max(grid)))
            peak = float(np.max(density))
            violin_scale = 0.34 if stacked_flank else 0.28
            scaled = (density / peak) * violin_scale if peak > 0 else np.zeros_like(density)

            if mirrored:
                direction = -1.0 if idx == 0 else 1.0
                base_v = idx + direction * 0.14
                box_x = idx + direction * 0.06
                pts_x = idx - direction * 0.12 + rng.uniform(-0.035, 0.035, size=values.size)
            elif stacked_flank:
                # Repeated-measures 1xN layout: place paired scatter/boxes cleanly along
                # 0..n_groups-1 and stack color-coded half-violins on the right flank so
                # paired lines connect adjacent scatter offsets without crossing any violin.
                direction = 1.0
                base_v = float(n_groups - 1) + 0.24
                if idx == 0:
                    box_x = -0.10
                    pts_x = 0.04 + rng.uniform(-0.025, 0.025, size=values.size)
                elif idx == n_groups - 1:
                    box_x = float(idx) + 0.10
                    pts_x = float(idx) - 0.04 + rng.uniform(-0.025, 0.025, size=values.size)
                else:
                    box_x = float(idx)
                    pts_x = float(idx) + rng.uniform(-0.025, 0.025, size=values.size)
            else:
                direction = 1.0
                base_v = idx + 0.10
                box_x = idx
                pts_x = idx - 0.13 + rng.uniform(-0.04, 0.04, size=values.size)

            axis.fill_betweenx(
                grid,
                base_v,
                base_v + direction * scaled,
                facecolor=color,
                edgecolor=color,
                alpha=0.26 if stacked_flank else 0.32,
                linewidth=0.95 if stacked_flank else 0.9,
                label=labels[idx] if stacked_flank else None,
                zorder=2,
            )

            q25, median, q75 = [float(v) for v in np.percentile(values, [25.0, 50.0, 75.0])]
            iqr = q75 - q25
            lo_w = float(np.min(values[values >= q25 - 1.5 * iqr]))
            hi_w = float(np.max(values[values <= q75 + 1.5 * iqr]))
            box_w = 0.065
            axis.plot([box_x, box_x], [lo_w, q25], color=SEMANTIC_COLORS["neutral_dark"], linestyle="-", marker="None", linewidth=0.9, zorder=3)
            axis.plot([box_x, box_x], [q75, hi_w], color=SEMANTIC_COLORS["neutral_dark"], linestyle="-", marker="None", linewidth=0.9, zorder=3)
            axis.add_patch(
                Rectangle(
                    (box_x - box_w / 2.0, q25),
                    box_w,
                    max(iqr, 1e-9),
                    facecolor="white",
                    edgecolor=color,
                    linewidth=1.1,
                    zorder=4,
                )
            )
            axis.plot(
                [box_x - box_w / 2.0, box_x + box_w / 2.0],
                [median, median],
                color=SEMANTIC_COLORS["neutral_dark"],
                linestyle="-",
                marker="None",
                linewidth=1.6,
                zorder=5,
            )
            axis.scatter(
                pts_x,
                values,
                s=18,
                color=color,
                edgecolors="white",
                linewidths=0.45,
                alpha=0.85,
                zorder=4,
            )
            scatter_xs.append(pts_x)

        if paired:
            for idx in range(n_groups - 1):
                left_x, right_x = scatter_xs[idx], scatter_xs[idx + 1]
                left_y, right_y = groups[idx], groups[idx + 1]
                for k in range(left_y.size):
                    axis.plot(
                        [left_x[k], right_x[k]],
                        [left_y[k], right_y[k]],
                        color=SEMANTIC_COLORS["neutral_mid"],
                        linestyle="-",
                        marker="None",
                        alpha=0.32,
                        linewidth=0.7,
                        zorder=1,
                    )

        y_min_all = min(y_lows)
        y_max_all = max(y_highs)
        y_span = max(y_max_all - y_min_all, 1e-3)
        needs_top_room = (paired and n_groups == 2 and show_stats) or stacked_flank
        axis.set_ylim(
            y_min_all - 0.05 * y_span,
            y_max_all + (0.22 * y_span if needs_top_room else 0.07 * y_span),
        )

        if paired and n_groups == 2 and show_stats and np.isfinite(paired_p_val):
            diff_str = (
                f"{paired_mean_diff:+.3g}"
                if (0.0 < abs(paired_mean_diff) < 0.1)
                else f"{paired_mean_diff:+.2f}"
            )
            p_str = "p < 0.001" if paired_p_val < 1e-3 else f"p = {paired_p_val:.3f}"
            stat_text = (
                f"配对均值差 Δ = {diff_str}\n{paired_test_name} {p_str}"
                if lang == "zh"
                else f"Paired Δ = {diff_str}\n{paired_test_name} {p_str}"
            )
            axis.text(
                0.98,
                0.96,
                stat_text,
                transform=axis.transAxes,
                ha="right",
                va="top",
                fontsize=_safe_fontsize(selected, -0.7),
                color=SEMANTIC_COLORS["neutral_dark"],
                bbox={
                    "boxstyle": "round,pad=0.28",
                    "facecolor": "white",
                    "edgecolor": SEMANTIC_COLORS["neutral_light"],
                    "alpha": 0.92,
                },
                zorder=6,
            )

        if stacked_flank:
            axis.legend(
                loc="upper center",
                ncol=min(n_groups, 4),
                fontsize=_safe_fontsize(selected, -0.7),
                frameon=False,
            )

        axis.set_xticks(np.arange(n_groups), labels)
        if stacked_flank:
            axis.set_xlim(-0.36, float(n_groups - 1) + 0.68)
        else:
            axis.set_xlim(-0.56, n_groups - 0.44)
        axis.set_xlabel(str(data.get("xlabel", "")))
        axis.set_ylabel(str(data.get("ylabel", "Metric value")))
        if title:
            axis.set_title(title)
        clean_axis(axis, "y")
        figure.subplots_adjust(left=0.14, right=0.96, top=0.88 if title else 0.94, bottom=0.19)
        return figure


def _parse_roc_models(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    if "models" in data:
        raw_models = list(data["models"])
        if not raw_models:
            raise ValueError("cv-roc-ci 'models' must be non-empty")
        parsed: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_models):
            if not isinstance(item, Mapping):
                raise ValueError(f"cv-roc-ci model {idx} must be a mapping")
            folds = list(item.get("folds", []))
            if not folds:
                raise ValueError(f"cv-roc-ci model {idx} requires non-empty 'folds'")
            parsed.append(
                {
                    "name": str(item.get("name", item.get("label", f"Model {idx + 1}"))),
                    "folds": folds,
                    "fold_aucs": item.get("fold_aucs"),
                }
            )
        return parsed
    if "folds" in data:
        folds = list(data["folds"])
        if not folds:
            raise ValueError("cv-roc-ci 'folds' must be non-empty")
        return [
            {
                "name": str(data.get("model_name", data.get("label", "Model"))),
                "folds": folds,
                "fold_aucs": data.get("fold_aucs"),
            }
        ]
    raise ValueError("cv-roc-ci requires 'folds' or 'models'")


_T_CRIT_95_TABLE: dict[int, float] = {
    1: 12.706204736432095,
    2: 4.302652729911275,
    3: 3.182446305284263,
    4: 2.7764451051977987,
    5: 2.5705818366147395,
    6: 2.4469118487916806,
    7: 2.3646242510102993,
    8: 2.3060041350333704,
    9: 2.2621571627409915,
    10: 2.2281388519649385,
    11: 2.200985160082949,
    12: 2.1788128296634177,
    13: 2.1603686564610127,
    14: 2.1447866879169273,
    15: 2.131449545559323,
    16: 2.1199052992210112,
    17: 2.1098155778331806,
    18: 2.10092204024096,
    19: 2.093024054408263,
    20: 2.0859634472658364,
    25: 2.059538552753294,
    30: 2.0422724563012373,
    40: 2.0210753829953374,
    60: 2.0002978210582616,
    120: 1.9799304050527766,
}


def _t_critical_95(df: int) -> float:
    """Two-sided 95% Student-t critical value t_{0.975, df} with exact lookup fallback."""
    if df < 1:
        raise ValueError("Degrees of freedom must be >= 1")
    try:
        from scipy.stats import t as student_t

        return float(student_t.ppf(0.975, df))
    except Exception:  # pragma: no cover - fallback when scipy unavailable
        if df in _T_CRIT_95_TABLE:
            return _T_CRIT_95_TABLE[df]
        if df > 120:
            return 1.959963984540054
        keys = sorted(_T_CRIT_95_TABLE)
        for lo_k, hi_k in zip(keys[:-1], keys[1:]):
            if lo_k < df < hi_k:
                frac = (df - lo_k) / (hi_k - lo_k)
                return _T_CRIT_95_TABLE[lo_k] * (1.0 - frac) + _T_CRIT_95_TABLE[hi_k] * frac
        return 1.959963984540054


def _prepare_roc_fold(
    fpr: np.ndarray, tpr: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (plot_fpr, plot_tpr, env_fpr, env_tpr) anchored at (0, 0) and (1, 1)."""
    clipped_fpr = np.clip(fpr, 0.0, 1.0)
    clipped_tpr = np.clip(tpr, 0.0, 1.0)
    order = np.lexsort((clipped_tpr, clipped_fpr))
    s_fpr = clipped_fpr[order]
    s_tpr = clipped_tpr[order]

    plot_fpr, plot_tpr = s_fpr, s_tpr
    if plot_fpr[0] > 0.0 or plot_tpr[0] > 0.0:
        plot_fpr = np.concatenate(([0.0], plot_fpr))
        plot_tpr = np.concatenate(([0.0], plot_tpr))
    if plot_fpr[-1] < 1.0 or plot_tpr[-1] < 1.0:
        plot_fpr = np.concatenate((plot_fpr, [1.0]))
        plot_tpr = np.concatenate((plot_tpr, [1.0]))

    # Strict ROC upper envelope: take max(tpr) at each duplicate fpr for stable interpolation
    unique_fpr, inv = np.unique(s_fpr, return_inverse=True)
    upper_tpr = np.full(unique_fpr.shape, -np.inf, dtype=float)
    np.maximum.at(upper_tpr, inv, s_tpr)

    if unique_fpr[0] > 0.0:
        unique_fpr = np.concatenate(([0.0], unique_fpr))
        upper_tpr = np.concatenate(([0.0], upper_tpr))
    if unique_fpr[-1] < 1.0:
        unique_fpr = np.concatenate((unique_fpr, [1.0]))
        upper_tpr = np.concatenate((upper_tpr, [1.0]))
    else:
        upper_tpr[-1] = 1.0

    return plot_fpr, plot_tpr, unique_fpr, upper_tpr


def render_cv_roc_ci(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """Multi-fold ROC curves, mean ROC, shaded 95% t-CI or SD band, and AUC summary."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    models = _parse_roc_models(data)
    grid_points = int(data.get("grid_points", 200))
    if grid_points < 20:
        raise ValueError("cv-roc-ci grid_points must be at least 20")
    band_mode = str(data.get("band_mode", "ci95")).strip().lower()
    if band_mode not in {"ci95", "sd"}:
        raise ValueError("cv-roc-ci band_mode must be 'ci95' or 'sd'")
    band_mult = float(data.get("band_multiplier", 1.0))
    if not np.isfinite(band_mult) or band_mult <= 0:
        raise ValueError("cv-roc-ci band_multiplier must be positive")
    show_folds = bool(data.get("show_folds", len(models) <= 2))
    fpr_grid = np.linspace(0.0, 1.0, grid_points)
    title = str(data.get("title", "")).strip()
    any_multifold = any(len(model["folds"]) > 1 for model in models)

    with publication_style(selected, language=lang):
        figure, axis = plt.subplots(figsize=selected.figsize)
        axis.plot(
            [0.0, 1.0],
            [0.0, 1.0],
            linestyle="--",
            marker="None",
            linewidth=0.9,
            color=SEMANTIC_COLORS["neutral_mid"],
            label=str(data.get("chance_label", "Chance (AUC = 0.500)")),
            zorder=1,
        )

        for m_idx, model in enumerate(models):
            color = _SERIES_COLORS[m_idx % len(_SERIES_COLORS)]
            ls = LINESTYLES[m_idx % len(LINESTYLES)]
            interp_tprs: list[np.ndarray] = []
            computed_aucs: list[float] = []
            for f_idx, fold in enumerate(model["folds"]):
                if isinstance(fold, Mapping):
                    fpr = _finite_1d(fold, "fpr", min_len=2)
                    tpr = _finite_1d(fold, "tpr", min_len=2)
                else:
                    if len(fold) != 2:
                        raise ValueError(f"Fold {f_idx} must provide (fpr, tpr)")
                    fpr = np.asarray(fold[0], dtype=float)
                    tpr = np.asarray(fold[1], dtype=float)
                    if fpr.ndim != 1 or tpr.ndim != 1 or fpr.size < 2:
                        raise ValueError(f"Fold {f_idx} fpr/tpr must be 1D arrays with length >= 2")
                _same_length(fpr, tpr)
                if not (np.all(np.isfinite(fpr)) and np.all(np.isfinite(tpr))):
                    raise ValueError(f"Fold {f_idx} contains non-finite ROC coordinates")
                if np.any(fpr < -1e-9) or np.any(fpr > 1.0 + 1e-9) or np.any(tpr < -1e-9) or np.any(tpr > 1.0 + 1e-9):
                    raise ValueError(f"Fold {f_idx} ROC coordinates must lie within [0, 1]")

                plot_fpr, plot_tpr, env_fpr, env_tpr = _prepare_roc_fold(fpr, tpr)
                if show_folds:
                    axis.plot(plot_fpr, plot_tpr, color=color, linestyle="-", marker="None", alpha=0.20, linewidth=0.7, zorder=2)
                interp_tpr = np.interp(fpr_grid, env_fpr, env_tpr)
                interp_tpr[0] = 0.0
                interp_tpr[-1] = 1.0
                interp_tprs.append(interp_tpr)
                computed_aucs.append(_trapezoid(plot_tpr, plot_fpr))

            if model["fold_aucs"] is not None:
                aucs = np.asarray(model["fold_aucs"], dtype=float)
                if aucs.ndim != 1 or aucs.size != len(model["folds"]) or not np.all(np.isfinite(aucs)):
                    raise ValueError("fold_aucs must match the number of folds and be finite")
            else:
                aucs = np.asarray(computed_aucs, dtype=float)

            tpr_stack = np.vstack(interp_tprs)
            k_folds = tpr_stack.shape[0]
            mean_tpr = np.mean(tpr_stack, axis=0)
            mean_tpr[0] = 0.0
            mean_tpr[-1] = 1.0
            if k_folds > 1:
                std_tpr = np.std(tpr_stack, axis=0, ddof=1)
                if band_mode == "ci95":
                    half_width = _t_critical_95(k_folds - 1) * std_tpr / np.sqrt(k_folds)
                else:
                    half_width = band_mult * std_tpr
            else:
                half_width = np.zeros_like(mean_tpr)
            lower = np.clip(mean_tpr - half_width, 0.0, 1.0)
            upper = np.clip(mean_tpr + half_width, 0.0, 1.0)

            mean_auc = float(np.mean(aucs))
            std_auc = float(np.std(aucs, ddof=1)) if aucs.size > 1 else 0.0
            axis.fill_between(fpr_grid, lower, upper, color=color, alpha=0.18, linewidth=0, zorder=3)
            axis.plot(
                fpr_grid,
                mean_tpr,
                color=color,
                linestyle=ls,
                marker="None",
                linewidth=1.6,
                label=f"{model['name']} (AUC = {mean_auc:.3f} ± {std_auc:.3f})",
                zorder=4,
            )

        handles, labels = axis.get_legend_handles_labels()
        if any_multifold:
            if band_mode == "ci95":
                band_desc = "阴影带：95% CI" if lang == "zh" else "Shaded band: 95% CI"
            else:
                band_desc = (
                    f"阴影带：±{band_mult:g} SD"
                    if lang == "zh"
                    else f"Shaded band: ±{band_mult:g} SD"
                )
            swatch_color = _SERIES_COLORS[0] if len(models) == 1 else SEMANTIC_COLORS["neutral_mid"]
            handles.append(Patch(facecolor=swatch_color, edgecolor="none", alpha=0.26, label=band_desc))
            labels.append(band_desc)

        axis.set_xlim(-0.02, 1.02)
        axis.set_ylim(-0.02, 1.02)
        axis.set_xlabel(str(data.get("xlabel", "False Positive Rate")))
        axis.set_ylabel(str(data.get("ylabel", "True Positive Rate")))
        if title:
            axis.set_title(title)
        axis.legend(
            handles,
            labels,
            loc=str(data.get("legend_location", "lower right")),
            fontsize=_safe_fontsize(selected, -0.6),
        )
        clean_axis(axis, "both")
        figure.subplots_adjust(left=0.14, right=0.96, top=0.88 if title else 0.94, bottom=0.19)
        return figure


def _select_taylor_rmsd_label_index(
    cx: np.ndarray,
    cy: np.ndarray,
    rr: np.ndarray,
    valid_idx: np.ndarray,
    *,
    r_max: float,
    model_xy: np.ndarray,
    ref_xy: tuple[float, float],
    placed_xy: Sequence[tuple[float, float]],
) -> int | None:
    """Pick an interior point on an RMSD arc maximally clear of model markers and boundaries."""
    cands = valid_idx[rr[valid_idx] < r_max * 0.88]
    if cands.size == 0:
        return None

    x_c = cx[cands]
    y_c = cy[cands]
    r_c = rr[cands]
    d_outer = (r_max - r_c) / r_max
    d_bottom = y_c / r_max
    d_y_axis = np.abs(x_c) / r_max
    d_origin = r_c / r_max

    pool_idx = cands
    for min_outer, min_bottom, min_y_axis, min_origin in (
        (0.12, 0.09, 0.09, 0.10),
        (0.08, 0.06, 0.06, 0.07),
    ):
        interior = (
            (d_outer >= min_outer)
            & (d_bottom >= min_bottom)
            & (d_y_axis >= min_y_axis)
            & (d_origin >= min_origin)
        )
        if np.any(interior):
            pool_idx = cands[interior]
            break

    px = cx[pool_idx]
    py = cy[pool_idx]
    pr = rr[pool_idx]

    if model_xy.size > 0:
        d_models = (
            np.min(
                np.hypot(px[:, None] - model_xy[None, :, 0], py[:, None] - model_xy[None, :, 1]),
                axis=1,
            )
            / r_max
        )
    else:
        d_models = np.full(pool_idx.shape, np.inf, dtype=float)
    d_ref = np.hypot(px - ref_xy[0], py - ref_xy[1]) / r_max
    if placed_xy:
        placed_arr = np.asarray(placed_xy, dtype=float)
        d_placed = (
            np.min(
                np.hypot(
                    px[:, None] - placed_arr[None, :, 0], py[:, None] - placed_arr[None, :, 1]
                ),
                axis=1,
            )
            / r_max
        )
    else:
        d_placed = np.full(pool_idx.shape, np.inf, dtype=float)

    d_non_ref = np.minimum(d_models, d_placed)
    d_nearest_all = np.minimum(d_non_ref, d_ref)
    d_edge = np.minimum(
        np.minimum((r_max - pr) / r_max, py / r_max),
        np.minimum(np.abs(px) / r_max, pr / r_max),
    )

    score = (
        1.20 * np.minimum(d_non_ref, 0.28)
        + 0.45 * np.minimum(d_nearest_all, 0.25)
        + 0.20 * d_non_ref
        + 0.50 * np.minimum(d_edge, 0.20)
    )
    best_pos = int(np.argmax(score))
    return int(pool_idx[best_pos])


def render_taylor_diagram(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """Polar Taylor diagram with std radius, correlation angle, and centered RMSD arcs."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    ref_array: np.ndarray | None = None
    if "reference" in data and data["reference"] is not None:
        ref_array = _finite_1d(data, "reference", min_len=2)
        ref_std = float(np.std(ref_array, ddof=0))
    elif "reference_std" in data:
        ref_std = float(data["reference_std"])
    else:
        raise ValueError("taylor-diagram requires 'reference_std' or 'reference'")
    if not np.isfinite(ref_std) or ref_std <= 0:
        raise ValueError("taylor-diagram reference standard deviation must be positive and finite")

    raw_models = list(data.get("models", []))
    if not raw_models:
        raise ValueError("taylor-diagram requires a non-empty 'models' list")
    normalize = bool(data.get("normalize", False))
    parsed_models: list[tuple[str, float, float]] = []
    for idx, item in enumerate(raw_models):
        if not isinstance(item, Mapping):
            raise ValueError(f"taylor-diagram model {idx} must be a mapping")
        name = str(item.get("name", item.get("label", f"Model {idx + 1}")))
        if "predictions" in item and item["predictions"] is not None:
            if ref_array is None:
                raise ValueError("Model 'predictions' requires top-level 'reference' array")
            pred = _finite_1d(item, "predictions", min_len=2)
            _same_length(ref_array, pred)
            m_std = float(np.std(pred, ddof=0))
            if m_std <= 0:
                raise ValueError(f"taylor-diagram model '{name}' has zero variance")
            corr = float(np.corrcoef(ref_array, pred)[0, 1])
        else:
            if "std" not in item or "corr" not in item:
                raise ValueError(f"taylor-diagram model '{name}' requires 'std' and 'corr'")
            m_std = float(item["std"])
            corr = float(item["corr"])
        if not np.isfinite(m_std) or m_std < 0:
            raise ValueError(f"taylor-diagram model '{name}' std must be non-negative and finite")
        if not np.isfinite(corr) or corr < -1.0 - 1e-9 or corr > 1.0 + 1e-9:
            raise ValueError(f"taylor-diagram model '{name}' corr must lie within [-1, 1]")
        corr = float(np.clip(corr, -1.0, 1.0))
        scale = ref_std if normalize else 1.0
        parsed_models.append((name, m_std / scale, corr))

    ref_r = 1.0 if normalize else ref_std
    has_negative = any(corr < 0.0 for _, _, corr in parsed_models)
    max_theta_deg = 180.0 if has_negative else 90.0
    max_theta_rad = np.deg2rad(max_theta_deg)
    max_model_r = max(r for _, r, _ in parsed_models)
    r_max = float(data.get("max_std", max(ref_r, max_model_r) * 1.30))
    if not np.isfinite(r_max) or r_max <= max(ref_r, max_model_r):
        raise ValueError("taylor-diagram max_std must exceed reference and model std")
    title = str(data.get("title", "")).strip()

    corr_ticks = (
        [-1.0, -0.9, -0.7, -0.4, 0.0, 0.4, 0.7, 0.9, 1.0]
        if has_negative
        else [0.0, 0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0]
    )
    tick_deg = [float(np.degrees(np.arccos(c))) for c in corr_ticks]
    tick_labels = [f"{c:g}" for c in corr_ticks]
    tick_fs = _safe_fontsize(selected, -0.6)

    rmsd_label = str(
        data.get("rmsd_label", "中心化 RMSD" if lang == "zh" else "Centered RMSD")
    )

    with publication_style(selected, language=lang):
        from matplotlib.lines import Line2D

        figure = plt.figure(figsize=selected.figsize, layout="none")
        axis = figure.add_subplot(111, projection="polar")
        axis.set_anchor("W")
        axis.set_theta_zero_location("E")
        axis.set_theta_direction(1)
        axis.set_thetamin(0.0)
        axis.set_thetamax(max_theta_deg)
        axis.set_rlim(0.0, r_max)
        axis.set_thetagrids(tick_deg, labels=tick_labels, fontsize=tick_fs)
        axis.tick_params(axis="x", pad=4, labelsize=tick_fs)
        axis.tick_params(axis="y", labelsize=tick_fs)
        axis.set_rlabel_position(90.0)
        axis.grid(color=SEMANTIC_COLORS["neutral_light"], linewidth=0.6, alpha=0.8)

        theta_arc = np.linspace(0.0, max_theta_rad, 200)
        axis.plot(
            theta_arc,
            np.full_like(theta_arc, ref_r),
            color=SEMANTIC_COLORS["neutral_dark"],
            linestyle=":",
            marker="None",
            linewidth=1.0,
            zorder=2,
        )

        phi = np.linspace(0.0, 2.0 * np.pi, 360)
        rmsd_levels = [ref_r * factor for factor in (0.25, 0.5, 0.75, 1.0)]
        model_xy = np.asarray(
            [
                (m_r * corr, m_r * float(np.sqrt(max(0.0, 1.0 - corr * corr))))
                for _, m_r, corr in parsed_models
            ],
            dtype=float,
        )
        placed_rmsd_xy: list[tuple[float, float]] = []
        rmsd_plotted = False
        for level in rmsd_levels:
            cx = ref_r + level * np.cos(phi)
            cy = level * np.sin(phi)
            rr = np.hypot(cx, cy)
            tt = np.arctan2(cy, cx)
            valid = (tt >= 0.0) & (tt <= max_theta_rad) & (rr <= r_max * 0.995)
            if np.count_nonzero(valid) < 4:
                continue
            r_seg = np.where(valid, rr, np.nan)
            t_seg = np.where(valid, tt, np.nan)
            axis.plot(
                t_seg,
                r_seg,
                color=SEMANTIC_COLORS["feasible"],
                linestyle="--",
                marker="None",
                linewidth=0.85,
                alpha=0.78,
                zorder=2,
            )
            rmsd_plotted = True
            valid_idx = np.flatnonzero(valid)
            pick = _select_taylor_rmsd_label_index(
                cx,
                cy,
                rr,
                valid_idx,
                r_max=r_max,
                model_xy=model_xy,
                ref_xy=(ref_r, 0.0),
                placed_xy=placed_rmsd_xy,
            )
            if pick is not None:
                axis.text(
                    tt[pick],
                    rr[pick],
                    f"{level:.3g}",
                    color=SEMANTIC_COLORS["feasible"],
                    fontsize=_safe_fontsize(selected, -1.0),
                    ha="center",
                    va="center",
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.6, "alpha": 0.85},
                    zorder=3,
                )
                placed_rmsd_xy.append((float(cx[pick]), float(cy[pick])))

        axis.scatter(
            [0.0],
            [ref_r],
            marker="*",
            s=125,
            color=SEMANTIC_COLORS["threshold"],
            edgecolors="white",
            linewidths=0.6,
            clip_on=False,
            zorder=6,
            label=str(data.get("reference_label", "Reference")),
        )
        for idx, (name, m_r, corr) in enumerate(parsed_models):
            color = _SERIES_COLORS[idx % len(_SERIES_COLORS)]
            marker = MARKERS[idx % len(MARKERS)]
            axis.scatter(
                [float(np.arccos(corr))],
                [m_r],
                marker=marker,
                s=44,
                color=color,
                edgecolors="white",
                linewidths=0.5,
                zorder=5,
                label=name,
            )

        handles, labels = axis.get_legend_handles_labels()
        if rmsd_plotted:
            handles.append(
                Line2D(
                    [0.0],
                    [0.0],
                    color=SEMANTIC_COLORS["feasible"],
                    linestyle="--",
                    linewidth=1.0,
                    label=rmsd_label,
                )
            )
            labels.append(rmsd_label)

        fig_w_in, fig_h_in = selected.figsize
        wide_canvas = (fig_w_in / max(fig_h_in, 1e-6)) >= 1.55
        if not has_negative:
            figure.subplots_adjust(
                left=0.11 if wide_canvas else 0.09,
                right=0.68 if wide_canvas else 0.60,
                top=(0.86 if title else 0.89) if wide_canvas else (0.79 if title else 0.84),
                bottom=0.15 if wide_canvas else 0.21,
            )
        else:
            figure.subplots_adjust(
                left=0.07,
                right=0.77 if wide_canvas else 0.72,
                top=0.83 if title else 0.89,
                bottom=0.14,
            )
        axis.apply_aspect()
        pos = axis.get_position()

        std_label = str(data.get("std_label", "Normalized Std" if normalize else "Standard Deviation"))
        corr_label = str(data.get("corr_label", "Correlation"))
        if not has_negative:
            std_offset = 0.105 if wide_canvas else 0.165
            figure.text(
                pos.x0 + pos.width * 0.5,
                max(0.02, pos.y0 - std_offset),
                std_label,
                ha="center",
                va="bottom",
                fontsize=_safe_fontsize(selected, 0.0),
                color=SEMANTIC_COLORS["neutral_dark"],
            )
            # Place Correlation label cleanly outside the 45-degree arc ticks (zero overlap with '0.7')
            corr_mult = 1.27 if wide_canvas else 1.42
            corr_x = min(0.95, pos.x0 + pos.width * 0.7071 * corr_mult)
            corr_y = min(0.93, pos.y0 + pos.height * 0.7071 * corr_mult)
            figure.text(
                corr_x,
                corr_y,
                corr_label,
                ha="center",
                va="center",
                rotation=-45,
                fontsize=_safe_fontsize(selected, -0.2),
                color=SEMANTIC_COLORS["neutral_dark"],
            )
        else:
            axis.annotate(
                std_label,
                xy=(0.0, 0.0),
                xycoords="data",
                xytext=(0, -24),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=_safe_fontsize(selected, 0.0),
                color=SEMANTIC_COLORS["neutral_dark"],
                annotation_clip=False,
            )
            axis.annotate(
                corr_label,
                xy=(np.pi / 2.0, r_max),
                xycoords="data",
                xytext=(0, 26),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=_safe_fontsize(selected, -0.2),
                color=SEMANTIC_COLORS["neutral_dark"],
                annotation_clip=False,
            )
        if title:
            figure.text(
                max(0.04, pos.x0 - 0.03),
                0.97,
                title,
                ha="left",
                va="top",
                fontsize=_safe_fontsize(selected, 0.5),
                fontweight="bold",
                color=SEMANTIC_COLORS["neutral_dark"],
            )
        axis.legend(
            handles,
            labels,
            loc="upper left",
            bbox_to_anchor=(
                (1.18, 0.94)
                if (not has_negative and wide_canvas)
                else ((1.14, 0.95) if not has_negative else (1.03, 0.86))
            ),
            fontsize=_safe_fontsize(selected, -0.5),
            frameon=False,
        )
        return figure


_CORE_METRIC_ALIASES: dict[str, str] = {
    "r2": "r2",
    "r_2": "r2",
    "r2_score": "r2",
    "r_squared": "r2",
    "rsquared": "r2",
    "rmse": "rmse",
    "rmse_val": "rmse",
    "rmse_value": "rmse",
    "root_mean_squared_error": "rmse",
    "root_mean_square_error": "rmse",
    "mae": "mae",
    "mae_val": "mae",
    "mae_value": "mae",
    "mean_absolute_error": "mae",
}


def _canonical_metric_key(raw_key: Any) -> str | None:
    text = str(raw_key).strip().lower()
    if text.startswith("$") and text.endswith("$"):
        text = text[1:-1].strip()
    text = text.replace("²", "2").replace("^2", "2")
    text = re.sub(r"[\s\-]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return _CORE_METRIC_ALIASES.get(text)


def _metric_consistency_tolerance(
    canon: str,
    computed_val: float,
    explicit_tol: float | None = None,
) -> float:
    if explicit_tol is not None:
        return explicit_tol
    if canon == "r2":
        return 0.005
    return max(0.005, 0.01 * max(1.0, abs(computed_val)))


def render_prediction_marginal_grid(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """True-vs-predicted scatter with identity/fit lines, marginal densities, and metrics."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    y_true = _finite_1d(data, "y_true", min_len=3)
    y_pred = _finite_1d(data, "y_pred", min_len=3)
    _same_length(y_true, y_pred)

    groups_raw = data.get("groups")
    if groups_raw is not None:
        group_arr = np.asarray([str(item) for item in groups_raw])
        _same_length(y_true, group_arr)
    else:
        group_arr = None

    bins = int(data.get("bins", 18))
    if bins < 3 or bins > 120:
        raise ValueError("prediction-marginal-grid bins must be within 3..120")

    residuals = y_pred - y_true
    rmse_calc = float(np.sqrt(np.mean(residuals * residuals)))
    mae_calc = float(np.mean(np.abs(residuals)))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2_calc = float(1.0 - np.sum(residuals * residuals) / ss_tot) if ss_tot > 0 else float("nan")

    raw_metrics = data.get("metrics")
    if raw_metrics is not None and not isinstance(raw_metrics, Mapping):
        raise ValueError("prediction-marginal-grid 'metrics' must be a mapping")
    provided_metrics = raw_metrics or {}
    raw_tol = data.get("metrics_tolerance")
    explicit_tol: float | None = None
    if raw_tol is not None:
        explicit_tol = float(raw_tol)
        if not np.isfinite(explicit_tol) or explicit_tol < 0.0:
            raise ValueError(
                "prediction-marginal-grid metrics_tolerance must be non-negative and finite"
            )

    core_computed = {"r2": r2_calc, "rmse": rmse_calc, "mae": mae_calc}
    extra_metric_lines: list[str] = []
    for raw_key, raw_val in provided_metrics.items():
        canon = _canonical_metric_key(raw_key)
        if canon is not None:
            computed_val = core_computed[canon]
            try:
                provided_val = float(raw_val)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"prediction-marginal-grid metric '{raw_key}' must be numeric"
                ) from exc
            if np.isnan(computed_val) and np.isnan(provided_val):
                continue
            if not (np.isfinite(computed_val) and np.isfinite(provided_val)):
                raise ValueError(
                    f"prediction-marginal-grid provided metric '{raw_key}'={provided_val} "
                    f"conflicts with computed {canon}={computed_val}"
                )
            tol = _metric_consistency_tolerance(canon, computed_val, explicit_tol=explicit_tol)
            diff = abs(provided_val - computed_val)
            if diff > tol:
                raise ValueError(
                    f"prediction-marginal-grid provided metric '{raw_key}'={provided_val:.6g} "
                    f"conflicts with computed {canon}={computed_val:.6g} "
                    f"(diff={diff:.6g} > tol={tol:g})"
                )
        else:
            label_key = str(raw_key).strip()
            if isinstance(raw_val, str):
                extra_metric_lines.append(f"{label_key} = {raw_val}")
            elif isinstance(raw_val, (int, np.integer)) and not isinstance(raw_val, bool):
                extra_metric_lines.append(f"{label_key} = {int(raw_val)}")
            elif isinstance(raw_val, (float, np.floating)):
                num_val = float(raw_val)
                if not np.isfinite(num_val):
                    raise ValueError(f"prediction-marginal-grid metric '{raw_key}' must be finite")
                extra_metric_lines.append(f"{label_key} = {num_val:.3f}")
            else:
                raise ValueError(f"prediction-marginal-grid metric '{raw_key}' has unsupported value type")

    r2 = r2_calc
    rmse = rmse_calc
    mae = mae_calc

    lo = float(min(np.min(y_true), np.min(y_pred)))
    hi = float(max(np.max(y_true), np.max(y_pred)))
    pad = max(0.06 * (hi - lo), 1e-3)
    lim_lo, lim_hi = lo - pad, hi + pad
    show_fit = bool(data.get("show_fit", True))
    show_kde = bool(data.get("show_kde", True))
    title = str(data.get("title", "")).strip()

    with publication_style(selected, language=lang):
        figure = plt.figure(figsize=selected.figsize, layout="none")
        gs = figure.add_gridspec(
            2,
            2,
            width_ratios=(4.0, 1.15),
            height_ratios=(1.15, 4.0),
            wspace=0.06,
            hspace=0.06,
            left=0.13,
            right=0.96,
            top=0.89 if title else 0.94,
            bottom=0.18,
        )
        ax_main = figure.add_subplot(gs[1, 0])
        ax_top = figure.add_subplot(gs[0, 0], sharex=ax_main)
        ax_right = figure.add_subplot(gs[1, 1], sharey=ax_main)

        if group_arr is None:
            ax_main.scatter(
                y_true,
                y_pred,
                s=22,
                color=SEMANTIC_COLORS["primary"],
                edgecolors="white",
                linewidths=0.45,
                alpha=0.82,
                zorder=3,
                label=str(data.get("observation_label", "Predictions")),
            )
        else:
            unique_groups = list(dict.fromkeys(group_arr.tolist()))
            for idx, grp in enumerate(unique_groups):
                mask = group_arr == grp
                ax_main.scatter(
                    y_true[mask],
                    y_pred[mask],
                    s=22,
                    color=_SERIES_COLORS[idx % len(_SERIES_COLORS)],
                    marker=MARKERS[idx % len(MARKERS)],
                    edgecolors="white",
                    linewidths=0.45,
                    alpha=0.82,
                    zorder=3,
                    label=grp,
                )

        ax_main.plot(
            [lim_lo, lim_hi],
            [lim_lo, lim_hi],
            color=SEMANTIC_COLORS["neutral_mid"],
            linestyle="--",
            marker="None",
            linewidth=0.95,
            clip_on=True,
            label=str(data.get("identity_label", "$y = x$")),
            zorder=2,
        )
        if show_fit and float(np.std(y_true)) > 1e-12:
            slope, intercept = np.polyfit(y_true, y_pred, 1)
            x_line = np.linspace(lo, hi, 100)
            ax_main.plot(
                x_line,
                slope * x_line + intercept,
                color=SEMANTIC_COLORS["secondary"],
                linestyle="-",
                marker="None",
                linewidth=1.35,
                label=str(data.get("fit_label", "Linear fit")),
                zorder=4,
            )

        ax_main.set_xlim(lim_lo, lim_hi)
        ax_main.set_ylim(lim_lo, lim_hi)
        ax_main.set_xlabel(str(data.get("xlabel", "Observed value")))
        ax_main.set_ylabel(str(data.get("ylabel", "Predicted value")))
        metric_lines = [
            f"$R^2$ = {r2:.3f}" if np.isfinite(r2) else "$R^2$ = N/A",
            f"RMSE = {rmse:.3f}",
            f"MAE = {mae:.3f}",
            *extra_metric_lines,
        ]
        ax_main.text(
            0.04,
            0.95,
            "\n".join(metric_lines),
            transform=ax_main.transAxes,
            ha="left",
            va="top",
            fontsize=_safe_fontsize(selected, -0.6),
            color=SEMANTIC_COLORS["neutral_dark"],
            bbox={
                "boxstyle": "round,pad=0.3",
                "facecolor": "white",
                "edgecolor": SEMANTIC_COLORS["neutral_light"],
                "alpha": 0.92,
            },
            zorder=5,
        )
        ax_main.legend(loc="lower right", fontsize=_safe_fontsize(selected, -0.6))
        clean_axis(ax_main, "both")

        ax_top.hist(
            y_true,
            bins=bins,
            density=True,
            color=SEMANTIC_COLORS["primary_light"],
            edgecolor=SEMANTIC_COLORS["primary"],
            linewidth=0.6,
        )
        ax_right.hist(
            y_pred,
            bins=bins,
            density=True,
            orientation="horizontal",
            color=SEMANTIC_COLORS["secondary_light"],
            edgecolor=SEMANTIC_COLORS["secondary"],
            linewidth=0.6,
        )
        if show_kde:
            grid = np.linspace(lim_lo, lim_hi, 160)
            ax_top.plot(grid, _gaussian_kde_1d(y_true, grid), color=SEMANTIC_COLORS["primary"], linestyle="-", marker="None", linewidth=1.2)
            ax_right.plot(_gaussian_kde_1d(y_pred, grid), grid, color=SEMANTIC_COLORS["secondary"], linestyle="-", marker="None", linewidth=1.2)

        ax_top.tick_params(axis="both", which="both", bottom=False, left=False, labelbottom=False, labelleft=False)
        ax_right.tick_params(axis="both", which="both", bottom=False, left=False, labelbottom=False, labelleft=False)
        for spine in ("top", "right", "left"):
            ax_top.spines[spine].set_visible(False)
        for spine in ("top", "right", "bottom"):
            ax_right.spines[spine].set_visible(False)

        if title:
            figure.text(
                0.13,
                0.97,
                title,
                ha="left",
                va="top",
                fontsize=_safe_fontsize(selected, 0.5),
                fontweight="bold",
                color=SEMANTIC_COLORS["neutral_dark"],
            )
        return figure


def _parse_corr_violin_data(
    data: Mapping[str, Any],
) -> tuple[np.ndarray, list[str], list[np.ndarray], list[np.ndarray], list[str], tuple[str, str]]:
    feature_names = [str(item) for item in data.get("feature_names", [])]
    if "corr_matrix" in data and data["corr_matrix"] is not None:
        corr = _finite_2d(data, "corr_matrix")
        if corr.shape[0] != corr.shape[1] or corr.shape[0] < 2:
            raise ValueError("corr-split-violin corr_matrix must be square with size >= 2")
        if np.any(corr < -1.0 - 1e-6) or np.any(corr > 1.0 + 1e-6):
            raise ValueError("corr-split-violin corr_matrix entries must lie in [-1, 1]")
        if not feature_names:
            feature_names = [f"F{i + 1}" for i in range(corr.shape[0])]
        elif len(feature_names) != corr.shape[0]:
            raise ValueError("corr-split-violin feature_names must match corr_matrix size")
    elif "features" in data and data["features"] is not None:
        feat = _finite_2d(data, "features")
        if feat.shape[0] < 3 or feat.shape[1] < 2:
            raise ValueError("corr-split-violin features must have >= 3 samples and >= 2 features")
        if not feature_names:
            feature_names = [f"F{i + 1}" for i in range(feat.shape[1])]
        elif len(feature_names) != feat.shape[1]:
            raise ValueError("corr-split-violin feature_names must match features column count")
        corr = np.corrcoef(feat, rowvar=False)
        if not np.all(np.isfinite(corr)):
            raise ValueError("corr-split-violin feature columns must have non-zero variance")
    else:
        raise ValueError("corr-split-violin requires 'corr_matrix' or 'features'")

    if "group_a" in data and "group_b" in data:
        ga = _finite_2d(data, "group_a")
        gb = _finite_2d(data, "group_b")
        if ga.shape[1] != gb.shape[1] or ga.shape[0] < 2 or gb.shape[0] < 2:
            raise ValueError("group_a and group_b must have matching feature columns and >= 2 rows each")
        v_names = [str(item) for item in data.get("violin_features", feature_names)]
        if len(v_names) != ga.shape[1]:
            raise ValueError("violin_features must match group_a/group_b column count")
        g_names_raw = [str(item) for item in data.get("group_names", ("Group A", "Group B"))]
        if len(g_names_raw) != 2:
            raise ValueError("corr-split-violin requires exactly two group_names")
        return (
            corr,
            feature_names,
            [ga[:, j] for j in range(ga.shape[1])],
            [gb[:, j] for j in range(gb.shape[1])],
            v_names,
            (g_names_raw[0], g_names_raw[1]),
        )

    if "features" in data and "group_labels" in data:
        feat = _finite_2d(data, "features")
        raw_labels = [str(item) for item in data["group_labels"]]
        _same_length(feat, raw_labels)
        unique = list(dict.fromkeys(raw_labels))
        if len(unique) != 2:
            raise ValueError("corr-split-violin group_labels must contain exactly two distinct groups")
        mask_a = np.asarray([lbl == unique[0] for lbl in raw_labels], dtype=bool)
        mask_b = ~mask_a
        if np.count_nonzero(mask_a) < 2 or np.count_nonzero(mask_b) < 2:
            raise ValueError("Each group in corr-split-violin needs at least 2 observations")
        g_names_raw = [str(item) for item in data.get("group_names", unique)]
        if len(g_names_raw) != 2:
            raise ValueError("corr-split-violin requires exactly two group_names")
        return (
            corr,
            feature_names,
            [feat[mask_a, j] for j in range(feat.shape[1])],
            [feat[mask_b, j] for j in range(feat.shape[1])],
            feature_names,
            (g_names_raw[0], g_names_raw[1]),
        )

    raise ValueError("corr-split-violin requires ('group_a', 'group_b') or ('features', 'group_labels')")


def render_corr_split_violin(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """Two-panel composite: lower-triangle correlation heatmap + grouped split violins."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    corr, feat_names, dist_a, dist_b, violin_names, group_names = _parse_corr_violin_data(data)
    panel_labels = [str(item) for item in data.get("panel_labels", ("a", "b"))]
    if len(panel_labels) != 2:
        raise ValueError("corr-split-violin panel_labels must have length 2")

    with publication_style(selected, language=lang):
        figure = plt.figure(figsize=selected.figsize, layout="none")
        gs = figure.add_gridspec(
            1,
            2,
            width_ratios=(1.08, 1.02),
            wspace=0.40,
            left=0.11,
            right=0.97,
            top=0.87,
            bottom=0.25,
        )
        ax_left = figure.add_subplot(gs[0, 0])
        ax_right = figure.add_subplot(gs[0, 1])

        masked_corr = np.ma.masked_where(np.triu(np.ones_like(corr, dtype=bool), k=1), corr)
        cmap = plt.get_cmap(str(data.get("cmap", "RdBu_r"))).copy()
        cmap.set_bad(color="white")
        image = ax_left.imshow(
            masked_corr,
            cmap=cmap,
            vmin=float(data.get("vmin", -1.0)),
            vmax=float(data.get("vmax", 1.0)),
            aspect="auto",
        )
        n_feat = len(feat_names)
        ax_left.set_xticks(np.arange(n_feat), feat_names, rotation=30, ha="right")
        ax_left.set_yticks(np.arange(n_feat), feat_names)
        ax_left.tick_params(length=0, labelsize=_safe_fontsize(selected, -0.6))
        for spine in ax_left.spines.values():
            spine.set_visible(False)
        if n_feat <= 8:
            cell_fs = _safe_fontsize(selected, -1.0)
            for row in range(n_feat):
                for col in range(row + 1):
                    val = float(corr[row, col])
                    r_c, g_c, b_c, _ = image.cmap(image.norm(val))
                    # ITU-R BT.601 perceived luminance matching B&W grayscale print
                    lum = 0.299 * float(r_c) + 0.587 * float(g_c) + 0.114 * float(b_c)
                    if row == col:
                        cell_label = f"{val:.2f}"
                    elif abs(val) < 0.005:
                        cell_label = "0.00"
                    else:
                        cell_label = f"{val:+.2f}"
                    ax_left.text(
                        col,
                        row,
                        cell_label,
                        ha="center",
                        va="center",
                        fontsize=cell_fs,
                        color=SEMANTIC_COLORS["neutral_dark"] if lum >= 0.56 else "white",
                    )
        cbar = figure.colorbar(image, ax=ax_left, fraction=0.048, pad=0.03)
        cbar.set_label(str(data.get("colorbar_label", "Pearson r")), fontsize=_safe_fontsize(selected, -0.5))
        cbar.ax.tick_params(labelsize=_safe_fontsize(selected, -0.7))
        add_panel_label(ax_left, panel_labels[0], selected)

        color_a = SEMANTIC_COLORS["primary"]
        color_b = SEMANTIC_COLORS["secondary"]
        y_lows: list[float] = []
        y_highs: list[float] = []
        for idx, (arr_a, arr_b) in enumerate(zip(dist_a, dist_b)):
            grid_a, dens_a = _tapered_kde_curve(arr_a, bw_extend=0.35, n_grid=150)
            grid_b, dens_b = _tapered_kde_curve(arr_b, bw_extend=0.35, n_grid=150)
            y_lows.append(float(min(np.min(grid_a), np.min(grid_b))))
            y_highs.append(float(max(np.max(grid_a), np.max(grid_b))))
            peak_a = float(np.max(dens_a))
            peak_b = float(np.max(dens_b))
            width_a = (dens_a / peak_a) * 0.34 if peak_a > 0 else np.zeros_like(dens_a)
            width_b = (dens_b / peak_b) * 0.34 if peak_b > 0 else np.zeros_like(dens_b)

            ax_right.fill_betweenx(
                grid_a,
                idx - width_a,
                idx,
                facecolor=color_a,
                edgecolor=color_a,
                alpha=0.45,
                linewidth=0.85,
                label=group_names[0] if idx == 0 else None,
            )
            ax_right.fill_betweenx(
                grid_b,
                idx,
                idx + width_b,
                facecolor=color_b,
                edgecolor=color_b,
                alpha=0.45,
                linewidth=0.85,
                label=group_names[1] if idx == 0 else None,
            )
            q25_a, med_a, q75_a = [float(v) for v in np.percentile(arr_a, [25.0, 50.0, 75.0])]
            q25_b, med_b, q75_b = [float(v) for v in np.percentile(arr_b, [25.0, 50.0, 75.0])]
            ax_right.plot([idx - 0.06, idx - 0.06], [q25_a, q75_a], color=SEMANTIC_COLORS["neutral_dark"], linestyle="-", marker="None", linewidth=1.4, zorder=4)
            ax_right.scatter([idx - 0.06], [med_a], s=18, color="white", edgecolors=SEMANTIC_COLORS["neutral_dark"], linewidths=0.9, zorder=5)
            ax_right.plot([idx + 0.06, idx + 0.06], [q25_b, q75_b], color=SEMANTIC_COLORS["neutral_dark"], linestyle="-", marker="None", linewidth=1.4, zorder=4)
            ax_right.scatter([idx + 0.06], [med_b], s=18, color="white", edgecolors=SEMANTIC_COLORS["neutral_dark"], linewidths=0.9, zorder=5)

        y_min_all = min(y_lows)
        y_max_all = max(y_highs)
        y_span = max(y_max_all - y_min_all, 1e-3)
        ax_right.set_ylim(y_min_all - 0.05 * y_span, y_max_all + 0.22 * y_span)
        ax_right.set_xticks(np.arange(len(violin_names)), violin_names, rotation=28, ha="right")
        ax_right.tick_params(axis="x", labelsize=_safe_fontsize(selected, -0.6))
        ax_right.set_xlim(-0.55, len(violin_names) - 0.45)
        ax_right.set_ylabel(str(data.get("violin_ylabel", "Feature value")))
        ax_right.legend(
            loc="upper right",
            ncol=2 if (len(group_names[0]) + len(group_names[1]) <= 24) else 1,
            fontsize=_safe_fontsize(selected, -0.6),
            framealpha=0.92,
        )
        clean_axis(ax_right, "y")
        add_panel_label(ax_right, panel_labels[1], selected)
        return figure


def _beeswarm_offsets(
    values: np.ndarray,
    *,
    x_span: float | None = None,
    y_rows: int = 5,
    ax_width_pt: float = 220.0,
    ax_height_pt: float = 200.0,
    marker_size_pt2: float = 14.0,
    max_spread: float = 0.35,
) -> np.ndarray:
    """Deterministic 2D circle-packing beeswarm vertical offsets without random jitter."""
    n = values.size
    if n <= 1:
        return np.zeros(n, dtype=float)
    span = (
        float(x_span)
        if (x_span is not None and x_span > 1e-12)
        else float(np.max(values) - np.min(values))
    )
    if span <= 1e-12:
        slots = np.linspace(-max_spread * 0.75, max_spread * 0.75, n)
        center_order = np.argsort(np.abs(slots), kind="mergesort")
        return slots[center_order]

    d_pt = 2.0 * float(np.sqrt(marker_size_pt2 / np.pi)) * 1.18
    dx = max(span * (d_pt / max(ax_width_pt, 40.0)), 1e-12)
    dy = max(float(max(y_rows, 1)) * (d_pt / max(ax_height_pt, 40.0)), 1e-4)

    order = np.argsort(values, kind="mergesort")
    ux = values[order] / dx
    uy = np.zeros(n, dtype=float)
    sign_pref = 1.0

    for i in range(n):
        xi = float(ux[i])
        j = i - 1
        neighbors_x: list[float] = []
        neighbors_y: list[float] = []
        while j >= 0 and (xi - float(ux[j])) < 1.0:
            neighbors_x.append(float(ux[j]))
            neighbors_y.append(float(uy[j]))
            j -= 1
        if not neighbors_x:
            uy[i] = 0.0
            continue

        nx = np.asarray(neighbors_x, dtype=float)
        ny = np.asarray(neighbors_y, dtype=float)
        dx_nb = xi - nx
        touch = np.sqrt(np.maximum(0.0, 1.0 - dx_nb * dx_nb)) + 1e-4
        candidates = np.concatenate(([0.0], ny + touch, ny - touch))

        dist2 = (dx_nb[None, :] ** 2) + ((candidates[:, None] - ny[None, :]) ** 2)
        valid_mask = np.all(dist2 >= (1.0 - 1e-5), axis=1)
        valid_cands = candidates[valid_mask]
        if valid_cands.size == 0:
            best = float(np.max(np.abs(ny)) + 1.0) * sign_pref
        else:
            abs_c = np.abs(valid_cands)
            min_abs = float(np.min(abs_c))
            tied = valid_cands[abs_c <= min_abs + 1e-4]
            if tied.size > 1:
                same_sign = tied[tied * sign_pref >= 0.0]
                best = float(same_sign[0]) if same_sign.size > 0 else float(tied[0])
            else:
                best = float(tied[0])
        uy[i] = best
        if abs(best) > 1e-4:
            sign_pref = -1.0 if best > 0.0 else 1.0

    offsets_sorted = uy * dy
    max_abs = float(np.max(np.abs(offsets_sorted)))
    if max_abs > max_spread:
        offsets_sorted = offsets_sorted * (max_spread / max_abs)
    offsets = np.empty(n, dtype=float)
    offsets[order] = offsets_sorted
    return offsets


def render_shap_summary_combo(
    data: Mapping[str, Any], profile: str | FigureProfile = "double_column"
) -> Any:
    """Two-panel composite: mean |SHAP| bar importance + signed SHAP beeswarm."""
    import matplotlib.pyplot as plt

    selected = get_profile(profile)
    lang = _resolve_lang(data)
    shap_values = _finite_2d(data, "shap_values")
    feature_values = _finite_2d(data, "feature_values")
    if shap_values.shape != feature_values.shape:
        raise ValueError("shap_values and feature_values must have identical 2D shapes")
    if shap_values.shape[0] < 2:
        raise ValueError("shap-summary-combo requires at least 2 samples")
    feature_names = [str(item) for item in data.get("feature_names", [])]
    if len(feature_names) != shap_values.shape[1]:
        raise ValueError("feature_names must match the number of columns in shap_values")

    max_features = int(data.get("max_features", min(10, shap_values.shape[1])))
    if max_features < 1:
        raise ValueError("max_features must be at least 1")
    panel_labels = [str(item) for item in data.get("panel_labels", ("a", "b"))]
    if len(panel_labels) != 2:
        raise ValueError("shap-summary-combo panel_labels must have length 2")

    mean_abs = np.mean(np.abs(shap_values), axis=0)
    top_k = min(max_features, shap_values.shape[1])
    # Display top feature at top (y = top_k - 1 down to 0)
    ranked_desc = np.argsort(-mean_abs, kind="mergesort")[:top_k]
    ranked_plot = ranked_desc[::-1]

    with publication_style(selected, language=lang):
        figure = plt.figure(figsize=selected.figsize, layout="none")
        gs = figure.add_gridspec(
            1,
            2,
            width_ratios=(0.82, 1.38),
            wspace=0.14,
            left=0.20,
            right=0.88,
            top=0.88,
            bottom=0.19,
        )
        ax_left = figure.add_subplot(gs[0, 0])
        ax_right = figure.add_subplot(gs[0, 1], sharey=ax_left)

        y_pos = np.arange(top_k, dtype=float)
        bar_vals = mean_abs[ranked_plot]
        bar_names = [feature_names[i] for i in ranked_plot]
        ax_left.set_axisbelow(True)
        ax_left.barh(
            y_pos,
            bar_vals,
            height=0.60,
            color=SEMANTIC_COLORS["primary"],
            edgecolor=SEMANTIC_COLORS["neutral_dark"],
            linewidth=0.5,
            alpha=0.92,
            zorder=3,
        )
        max_bar = float(np.max(bar_vals)) if bar_vals.size else 1.0
        ax_left.set_xlim(0.0, max(max_bar * 1.28, 1e-3))
        val_fs = _safe_fontsize(selected, -0.9)
        for y_i, val in zip(y_pos, bar_vals):
            ax_left.text(
                val + max_bar * 0.03,
                y_i,
                f"{val:.3f}",
                va="center",
                ha="left",
                fontsize=val_fs,
                color=SEMANTIC_COLORS["neutral_dark"],
                zorder=4,
            )
        ax_left.set_yticks(y_pos, bar_names)
        ax_left.set_xlabel(str(data.get("bar_xlabel", "Mean |SHAP value|")))
        clean_axis(ax_left, "x")
        ax_left.set_axisbelow(True)
        add_panel_label(ax_left, panel_labels[0], selected)

        ax_right.set_axisbelow(True)
        ax_right.axvline(0.0, color=SEMANTIC_COLORS["neutral_dark"], linestyle="--", marker="None", linewidth=0.85, clip_on=True, zorder=2)
        cmap = plt.get_cmap(str(data.get("cmap", "viridis")))
        displayed_shap = shap_values[:, ranked_plot]
        global_x_span = float(np.max(displayed_shap) - np.min(displayed_shap))
        right_pos = ax_right.get_position()
        fig_w_in, fig_h_in = selected.figsize
        ax_w_pt = right_pos.width * fig_w_in * 72.0
        ax_h_pt = right_pos.height * fig_h_in * 72.0
        marker_size = 14.0

        scatter_handle = None
        for row_idx, feat_idx in enumerate(ranked_plot):
            s_col = shap_values[:, feat_idx]
            f_col = feature_values[:, feat_idx]
            f_lo, f_hi = [float(v) for v in np.percentile(f_col, [2.0, 98.0])]
            if f_hi - f_lo <= 1e-12:
                f_norm = np.full_like(f_col, 0.5)
            else:
                f_norm = np.clip((f_col - f_lo) / (f_hi - f_lo), 0.0, 1.0)
            y_swarm = float(row_idx) + _beeswarm_offsets(
                s_col,
                x_span=global_x_span if global_x_span > 1e-12 else None,
                y_rows=top_k,
                ax_width_pt=ax_w_pt,
                ax_height_pt=ax_h_pt,
                marker_size_pt2=marker_size,
                max_spread=0.35,
            )
            scatter_handle = ax_right.scatter(
                s_col,
                y_swarm,
                c=f_norm,
                cmap=cmap,
                vmin=0.0,
                vmax=1.0,
                s=marker_size,
                alpha=0.90,
                edgecolors=SEMANTIC_COLORS["neutral_dark"],
                linewidths=0.22,
                zorder=3,
            )

        ax_right.tick_params(axis="y", left=False, labelleft=False)
        ax_right.set_xlabel(str(data.get("beeswarm_xlabel", "SHAP value")))
        clean_axis(ax_right, "x")
        add_panel_label(ax_right, panel_labels[1], selected)

        if scatter_handle is not None:
            cbar = figure.colorbar(scatter_handle, ax=ax_right, fraction=0.045, pad=0.03)
            cbar.set_ticks([0.0, 1.0])
            cbar.set_ticklabels(["低", "高"] if lang == "zh" else ["Low", "High"])
            cbar.ax.tick_params(labelsize=_safe_fontsize(selected, -0.7))
            cbar.set_label(str(data.get("colorbar_label", "Feature value")), fontsize=_safe_fontsize(selected, -0.5))

        return figure


COMPOSITE_TEMPLATE_RENDERERS: dict[str, Callable[[Mapping[str, Any], str | FigureProfile], Any]] = {
    "paired-raincloud": render_paired_raincloud,
    "cv-roc-ci": render_cv_roc_ci,
    "taylor-diagram": render_taylor_diagram,
    "prediction-marginal-grid": render_prediction_marginal_grid,
    "corr-split-violin": render_corr_split_violin,
    "shap-summary-combo": render_shap_summary_combo,
}
