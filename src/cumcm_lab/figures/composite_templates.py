"""Six publication-grade composite Matplotlib templates driven by validated numeric data."""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .style import (
    LINESTYLES, MARKERS, SEMANTIC_COLORS as C, SERIES_COLORS, FigureProfile,
    add_panel_label, clean_axis, finite_1d, finite_2d, get_profile,
    infer_language, publication_style, safe_fontsize, same_length,
)

_T95 = {1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706, 6: 2.4469, 7: 2.3646, 8: 2.3060,
        9: 2.2622, 10: 2.2281, 12: 2.1788, 15: 2.1314, 20: 2.0860, 30: 2.0423, 60: 2.0003, 120: 1.9799}
_METRIC_ALIASES = {
    "r2": "r2", "r_2": "r2", "r2_score": "r2", "r_squared": "r2", "rsquared": "r2",
    "rmse": "rmse", "rmse_val": "rmse", "rmse_value": "rmse", "root_mean_squared_error": "rmse", "root_mean_square_error": "rmse",
    "mae": "mae", "mae_val": "mae", "mae_value": "mae", "mean_absolute_error": "mae",
}


def _trapezoid(y: np.ndarray, x: np.ndarray) -> float:
    fn = getattr(np, "trapezoid", None)
    return float(fn(y, x)) if fn is not None else float(np.trapz(y, x))


def _silverman_bw(values: np.ndarray, *, span: float = 1.0) -> float:
    n, std = values.size, (float(np.std(values, ddof=1)) if values.size > 1 else 0.0)
    q25, q75 = np.percentile(values, [25.0, 75.0])
    iqr_s = float((q75 - q25) / 1.34)
    sc = min(std, iqr_s) if (std > 0 and iqr_s > 0) else max(std, iqr_s)
    return max(span * 0.08, 1e-3) if sc <= 1e-12 else max(1.06 * sc * (n ** -0.2), 1e-6)


def _kde_1d(values: np.ndarray, grid: np.ndarray, *, bw: float | None = None) -> np.ndarray:
    bw = bw or _silverman_bw(values, span=float(grid[-1] - grid[0]) if grid.size > 1 else 1.0)
    d = (grid[:, None] - values[None, :]) / bw
    return np.mean(np.exp(-0.5 * d * d), axis=1) / (bw * np.sqrt(2.0 * np.pi))


def _tapered_kde(values: np.ndarray, *, n_grid: int = 160) -> tuple[np.ndarray, np.ndarray]:
    vmin, vmax = float(np.min(values)), float(np.max(values))
    bw = _silverman_bw(values, span=max(vmax - vmin, 1e-3))
    ext = max(0.35 * bw, 1e-3)
    lo, hi = vmin - ext, vmax + ext
    grid, taper = np.linspace(lo, hi, n_grid), np.ones(n_grid)
    lm, hm = grid < vmin, grid > vmax
    if np.any(lm):
        taper[lm] = 0.5 * (1.0 - np.cos(np.pi * np.clip((grid[lm] - lo) / ext, 0.0, 1.0)))
    if np.any(hm):
        taper[hm] = 0.5 * (1.0 - np.cos(np.pi * np.clip((hi - grid[hm]) / ext, 0.0, 1.0)))
    out = _kde_1d(values, grid, bw=bw) * taper
    out[0] = out[-1] = 0.0
    return grid, out


def _paired_stats(a: np.ndarray, b: np.ndarray, *, test: str = "wilcoxon") -> tuple[float, float, str]:
    diff, m, md = b - a, str(test).strip().lower(), float(np.mean(b - a))
    if m not in {"wilcoxon", "ttest", "ttest_rel"}:
        raise ValueError("paired_test must be 'wilcoxon' or 'ttest_rel'")
    if np.allclose(diff, 0.0, atol=1e-12):
        return md, 1.0, ("Wilcoxon" if m == "wilcoxon" else "t-test")
    if m == "wilcoxon":
        try:
            from scipy.stats import wilcoxon
            pv = float(wilcoxon(diff, zero_method="wilcox", alternative="two-sided").pvalue)
            if np.isfinite(pv):
                return md, pv, "Wilcoxon"
        except Exception:
            pass
    try:
        from scipy.stats import ttest_rel
        if float(np.std(diff, ddof=1)) <= 1e-12:
            return md, 0.0, "t-test"
        pv = float(ttest_rel(b, a).pvalue)
        return md, (pv if np.isfinite(pv) else 1.0), "t-test"
    except Exception:
        return md, float("nan"), "t-test"


def render_paired_raincloud(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    sel, lang = get_profile(profile), infer_language(data)
    if data.get("groups") is None:
        raise ValueError("paired-raincloud requires 'groups'")
    groups = [np.asarray(g, dtype=float) for g in data["groups"]]
    if len(groups) < 2 or any(a.ndim != 1 or a.size < 3 or not np.all(np.isfinite(a)) for a in groups):
        raise ValueError("paired-raincloud requires >=2 finite 1D groups with >=3 samples")
    labels = [str(x) for x in data.get("labels", [f"Condition {i + 1}" for i in range(len(groups))])]
    if len(labels) != len(groups):
        raise ValueError("paired-raincloud labels must match groups")
    eq_len = len({a.size for a in groups}) == 1
    paired = bool(data.get("paired", eq_len))
    if paired and not eq_len:
        raise ValueError("Paired raincloud requires equal group lengths")
    show_st = bool(data.get("show_stats", True))
    md, pv, tn = _paired_stats(groups[0], groups[1], test=str(data.get("paired_test", "wilcoxon"))) if (paired and len(groups) == 2 and show_st) else (float("nan"), float("nan"), "")
    rng, ng = np.random.default_rng(int(data.get("seed", 42))), len(groups)
    mirrored, stacked = (ng == 2), (paired and ng > 2)
    title, hi_idx = str(data.get("title", "")).strip(), data.get("highlight_index")
    with publication_style(sel, language=lang):
        fig, ax = plt.subplots(figsize=sel.figsize)
        s_xs, y_lo, y_hi = [], [], []
        for idx, vals in enumerate(groups):
            col = C["selected"] if (hi_idx is not None and int(hi_idx) == idx) else SERIES_COLORS[idx % len(SERIES_COLORS)]
            grid, dens = _tapered_kde(vals, n_grid=180)
            y_lo.append(float(np.min(grid)))
            y_hi.append(float(np.max(grid)))
            pk = float(np.max(dens))
            sc = (dens / pk) * (0.34 if stacked else 0.28) if pk > 0 else np.zeros_like(dens)
            if mirrored:
                d = -1.0 if idx == 0 else 1.0
                bv, bx, px = idx + d * 0.14, idx + d * 0.06, idx - d * 0.12 + rng.uniform(-0.035, 0.035, vals.size)
            elif stacked:
                d, bv = 1.0, float(ng - 1) + 0.24
                bx = -0.10 if idx == 0 else (float(idx) + 0.10 if idx == ng - 1 else float(idx))
                px = float(idx) + (0.04 if idx == 0 else (-0.04 if idx == ng - 1 else 0.0)) + rng.uniform(-0.025, 0.025, vals.size)
            else:
                d, bv, bx, px = 1.0, idx + 0.10, idx, idx - 0.13 + rng.uniform(-0.04, 0.04, vals.size)
            ax.fill_betweenx(grid, bv, bv + d * sc, facecolor=col, edgecolor=col, alpha=0.26 if stacked else 0.32, lw=0.9, label=labels[idx] if stacked else None, zorder=2)
            q25, med, q75 = [float(v) for v in np.percentile(vals, [25.0, 50.0, 75.0])]
            iqr = q75 - q25
            lw, hw = float(np.min(vals[vals >= q25 - 1.5 * iqr])), float(np.max(vals[vals <= q75 + 1.5 * iqr]))
            ax.plot([bx, bx], [lw, q25], color=C["neutral_dark"], ls="-", marker="None", lw=0.9, zorder=3)
            ax.plot([bx, bx], [q75, hw], color=C["neutral_dark"], ls="-", marker="None", lw=0.9, zorder=3)
            ax.add_patch(Rectangle((bx - 0.0325, q25), 0.065, max(iqr, 1e-9), facecolor="white", edgecolor=col, lw=1.1, zorder=4))
            ax.plot([bx - 0.0325, bx + 0.0325], [med, med], color=C["neutral_dark"], ls="-", marker="None", lw=1.6, zorder=5)
            ax.scatter(px, vals, s=18, color=col, edgecolors="white", linewidths=0.45, alpha=0.85, zorder=4)
            s_xs.append(px)
        if paired:
            for i in range(ng - 1):
                for k in range(groups[i].size):
                    ax.plot([s_xs[i][k], s_xs[i + 1][k]], [groups[i][k], groups[i + 1][k]], color=C["neutral_mid"], ls="-", marker="None", alpha=0.32, lw=0.7, zorder=1)
        ym, yM = min(y_lo), max(y_hi)
        sp = max(yM - ym, 1e-3)
        ax.set(ylim=(ym - 0.05 * sp, yM + (0.22 if ((paired and ng == 2 and show_st) or stacked) else 0.07) * sp),
               xlim=((-0.36, float(ng - 1) + 0.68) if stacked else (-0.56, ng - 0.44)),
               xlabel=str(data.get("xlabel", "")), ylabel=str(data.get("ylabel", "Metric value")))
        if paired and ng == 2 and show_st and np.isfinite(pv):
            ds = f"{md:+.3g}" if (0 < abs(md) < 0.1) else f"{md:+.2f}"
            ps = "p < 0.001" if pv < 1e-3 else f"p = {pv:.3f}"
            st = f"配对均值差 Δ = {ds}\n{tn} {ps}" if lang == "zh" else f"Paired Δ = {ds}\n{tn} {ps}"
            ax.text(0.98, 0.96, st, transform=ax.transAxes, ha="right", va="top", fontsize=safe_fontsize(sel, -0.7),
                    color=C["neutral_dark"], bbox={"boxstyle": "round,pad=0.28", "facecolor": "white", "edgecolor": C["neutral_light"], "alpha": 0.92}, zorder=6)
        if stacked:
            ax.legend(loc="upper center", ncol=min(ng, 4), fontsize=safe_fontsize(sel, -0.7), frameon=False)
        ax.set_xticks(np.arange(ng), labels)
        if title:
            ax.set_title(title)
        clean_axis(ax, "y")
        fig.subplots_adjust(left=0.14, right=0.96, top=0.88 if title else 0.94, bottom=0.19)
        return fig


def _t_crit95(df: int) -> float:
    if df < 1:
        raise ValueError("df must be >= 1")
    try:
        from scipy.stats import t as student_t
        return float(student_t.ppf(0.975, df))
    except Exception:
        if df in _T95:
            return _T95[df]
        if df > 120:
            return 1.959964
        ks = sorted(_T95)
        for lo, hi in zip(ks[:-1], ks[1:]):
            if lo < df < hi:
                f = (df - lo) / (hi - lo)
                return _T95[lo] * (1 - f) + _T95[hi] * f
        return 1.959964


def _prep_roc(fpr: np.ndarray, tpr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    cf, ct = np.clip(fpr, 0.0, 1.0), np.clip(tpr, 0.0, 1.0)
    o = np.lexsort((ct, cf))
    sf, st = cf[o], ct[o]
    pf, pt = sf, st
    if pf[0] > 0 or pt[0] > 0:
        pf, pt = np.concatenate(([0.0], pf)), np.concatenate(([0.0], pt))
    if pf[-1] < 1 or pt[-1] < 1:
        pf, pt = np.concatenate((pf, [1.0])), np.concatenate((pt, [1.0]))
    uf, inv = np.unique(sf, return_inverse=True)
    ut = np.full(uf.shape, -np.inf, dtype=float)
    np.maximum.at(ut, inv, st)
    if uf[0] > 0:
        uf, ut = np.concatenate(([0.0], uf)), np.concatenate(([0.0], ut))
    uf, ut = (np.concatenate((uf, [1.0])), np.concatenate((ut, [1.0]))) if uf[-1] < 1 else (uf, np.r_[ut[:-1], 1.0])
    return pf, pt, uf, ut


def render_cv_roc_ci(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    sel, lang = get_profile(profile), infer_language(data)
    if "models" in data:
        models = [{"name": str(m.get("name", m.get("label", f"Model {i + 1}"))), "folds": list(m.get("folds", [])), "fold_aucs": m.get("fold_aucs")} for i, m in enumerate(data["models"])]
    elif "folds" in data:
        models = [{"name": str(data.get("model_name", data.get("label", "Model"))), "folds": list(data["folds"]), "fold_aucs": data.get("fold_aucs")}]
    else:
        raise ValueError("cv-roc-ci requires 'folds' or 'models'")
    gp, bmode, bmult = int(data.get("grid_points", 200)), str(data.get("band_mode", "ci95")).strip().lower(), float(data.get("band_multiplier", 1.0))
    if not models or any(not m["folds"] for m in models) or gp < 20 or bmode not in {"ci95", "sd"} or not np.isfinite(bmult) or bmult <= 0:
        raise ValueError("Invalid cv-roc-ci inputs")
    show_folds, fpr_grid, title = bool(data.get("show_folds", len(models) <= 2)), np.linspace(0.0, 1.0, gp), str(data.get("title", "")).strip()
    with publication_style(sel, language=lang):
        fig, ax = plt.subplots(figsize=sel.figsize)
        ax.plot([0, 1], [0, 1], ls="--", marker="None", lw=0.9, color=C["neutral_mid"], label=str(data.get("chance_label", "Chance (AUC = 0.500)")), zorder=1)
        for mi, mdl in enumerate(models):
            col, ls, itprs, caucs = SERIES_COLORS[mi % len(SERIES_COLORS)], LINESTYLES[mi % len(LINESTYLES)], [], []
            for fi, fold in enumerate(mdl["folds"]):
                fpr, tpr = (finite_1d(fold, "fpr", min_len=2), finite_1d(fold, "tpr", min_len=2)) if isinstance(fold, Mapping) else (np.asarray(fold[0], dtype=float), np.asarray(fold[1], dtype=float))
                same_length(fpr, tpr)
                if fpr.ndim != 1 or fpr.size < 2 or not (np.all(np.isfinite(fpr)) and np.all(np.isfinite(tpr))) or np.any((fpr < -1e-9) | (fpr > 1 + 1e-9) | (tpr < -1e-9) | (tpr > 1 + 1e-9)):
                    raise ValueError(f"Fold {fi} ROC coordinates must be finite in [0, 1]")
                pf, pt, ef, et = _prep_roc(fpr, tpr)
                if show_folds:
                    ax.plot(pf, pt, color=col, ls="-", marker="None", alpha=0.20, lw=0.7, zorder=2)
                it = np.interp(fpr_grid, ef, et)
                it[0], it[-1] = 0.0, 1.0
                itprs.append(it)
                caucs.append(_trapezoid(pt, pf))
            aucs = np.asarray(mdl["fold_aucs"] if mdl["fold_aucs"] is not None else caucs, dtype=float)
            if aucs.ndim != 1 or aucs.size != len(mdl["folds"]) or not np.all(np.isfinite(aucs)):
                raise ValueError("fold_aucs mismatch")
            stack = np.vstack(itprs)
            k, mt = stack.shape[0], np.mean(stack, axis=0)
            mt[0], mt[-1] = 0.0, 1.0
            hw = (_t_crit95(k - 1) * np.std(stack, axis=0, ddof=1) / np.sqrt(k) if bmode == "ci95" else bmult * np.std(stack, axis=0, ddof=1)) if k > 1 else np.zeros_like(mt)
            ax.fill_between(fpr_grid, np.clip(mt - hw, 0, 1), np.clip(mt + hw, 0, 1), color=col, alpha=0.18, lw=0, zorder=3)
            ax.plot(fpr_grid, mt, color=col, ls=ls, marker="None", lw=1.6, label=f"{mdl['name']} (AUC = {float(np.mean(aucs)):.3f} ± {float(np.std(aucs, ddof=1)) if aucs.size > 1 else 0.0:.3f})", zorder=4)
        handles, lbls = ax.get_legend_handles_labels()
        if any(len(m["folds"]) > 1 for m in models):
            desc = ("阴影带：95% CI" if lang == "zh" else "Shaded band: 95% CI") if bmode == "ci95" else (f"阴影带：±{bmult:g} SD" if lang == "zh" else f"Shaded band: ±{bmult:g} SD")
            handles.append(Patch(facecolor=SERIES_COLORS[0] if len(models) == 1 else C["neutral_mid"], edgecolor="none", alpha=0.26, label=desc))
            lbls.append(desc)
        ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel=str(data.get("xlabel", "False Positive Rate")), ylabel=str(data.get("ylabel", "True Positive Rate")), title=title)
        ax.legend(handles, lbls, loc=str(data.get("legend_location", "lower right")), fontsize=safe_fontsize(sel, -0.6))
        clean_axis(ax, "both")
        fig.subplots_adjust(left=0.14, right=0.96, top=0.88 if title else 0.94, bottom=0.19)
        return fig


def _pick_rmsd_idx(cx: np.ndarray, cy: np.ndarray, rr: np.ndarray, vidx: np.ndarray,
                   r_max: float, m_xy: np.ndarray, ref_xy: tuple[float, float], placed: Sequence[tuple[float, float]]) -> int | None:
    cands = vidx[rr[vidx] < r_max * 0.88]
    if cands.size == 0:
        return None
    xc, yc, rc, pool = cx[cands], cy[cands], rr[cands], cands
    for mo, mb, my, mor in ((0.12, 0.09, 0.09, 0.10), (0.08, 0.06, 0.06, 0.07)):
        ok = ((r_max - rc) / r_max >= mo) & (yc / r_max >= mb) & (np.abs(xc) / r_max >= my) & (rc / r_max >= mor)
        if np.any(ok):
            pool = cands[ok]
            break
    px, py, pr = cx[pool], cy[pool], rr[pool]
    dm = np.min(np.hypot(px[:, None] - m_xy[None, :, 0], py[:, None] - m_xy[None, :, 1]), axis=1) / r_max if m_xy.size else np.full(pool.shape, np.inf)
    dr = np.hypot(px - ref_xy[0], py - ref_xy[1]) / r_max
    dp = (np.min(np.hypot(px[:, None] - np.asarray(placed)[None, :, 0], py[:, None] - np.asarray(placed)[None, :, 1]), axis=1) / r_max) if placed else np.full(pool.shape, np.inf)
    dnr = np.minimum(dm, dp)
    de = np.minimum(np.minimum((r_max - pr) / r_max, py / r_max), np.minimum(np.abs(px) / r_max, pr / r_max))
    return int(pool[int(np.argmax(1.2 * np.minimum(dnr, 0.28) + 0.45 * np.minimum(np.minimum(dnr, dr), 0.25) + 0.2 * dnr + 0.5 * np.minimum(de, 0.20)))])


def render_taylor_diagram(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    sel, lang = get_profile(profile), infer_language(data)
    ref_arr = finite_1d(data, "reference", min_len=2) if data.get("reference") is not None else None
    ref_std = float(np.std(ref_arr, ddof=0)) if ref_arr is not None else (float(data["reference_std"]) if "reference_std" in data else -1.0)
    raw_m = list(data.get("models", []))
    if not np.isfinite(ref_std) or ref_std <= 0 or not raw_m:
        raise ValueError("taylor-diagram requires positive finite reference_std/reference and non-empty models")
    norm, parsed = bool(data.get("normalize", False)), []
    for i, it in enumerate(raw_m):
        name = str(it.get("name", it.get("label", f"Model {i + 1}")))
        if it.get("predictions") is not None:
            if ref_arr is None:
                raise ValueError("Model 'predictions' requires 'reference'")
            pred = finite_1d(it, "predictions", min_len=2)
            same_length(ref_arr, pred)
            ms, corr = float(np.std(pred, ddof=0)), float(np.corrcoef(ref_arr, pred)[0, 1])
            if ms <= 0:
                raise ValueError(f"Model '{name}' has zero variance")
        else:
            ms, corr = float(it["std"]), float(it["corr"])
        if not np.isfinite(ms) or ms < 0 or not np.isfinite(corr) or abs(corr) > 1 + 1e-9:
            raise ValueError(f"Invalid std/corr for '{name}'")
        parsed.append((name, ms / (ref_std if norm else 1.0), float(np.clip(corr, -1.0, 1.0))))
    ref_r, has_neg = (1.0 if norm else ref_std), any(c < 0 for _, _, c in parsed)
    max_deg, max_rad = (180.0 if has_neg else 90.0), np.deg2rad(180.0 if has_neg else 90.0)
    r_max = float(data.get("max_std", max(ref_r, max(r for _, r, _ in parsed)) * 1.30))
    if not np.isfinite(r_max) or r_max <= max(ref_r, max(r for _, r, _ in parsed)):
        raise ValueError("max_std must exceed reference and model std")
    title, tfs = str(data.get("title", "")).strip(), safe_fontsize(sel, -0.6)
    cticks = [-1.0, -0.9, -0.7, -0.4, 0.0, 0.4, 0.7, 0.9, 1.0] if has_neg else [0.0, 0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0]
    with publication_style(sel, language=lang):
        fig = plt.figure(figsize=sel.figsize, layout="none")
        ax = fig.add_subplot(111, projection="polar")
        ax.set_anchor("W")
        ax.set_theta_zero_location("E")
        ax.set_theta_direction(1)
        ax.set(thetamin=0.0, thetamax=max_deg, rlim=(0.0, r_max), rlabel_position=90.0)
        ax.set_thetagrids([float(np.degrees(np.arccos(c))) for c in cticks], labels=[f"{c:g}" for c in cticks], fontsize=tfs)
        ax.tick_params(axis="x", pad=4, labelsize=tfs)
        ax.tick_params(axis="y", labelsize=tfs)
        ax.grid(color=C["neutral_light"], lw=0.6, alpha=0.8)
        ta, phi = np.linspace(0, max_rad, 200), np.linspace(0, 2 * np.pi, 360)
        ax.plot(ta, np.full_like(ta, ref_r), color=C["neutral_dark"], ls=":", marker="None", lw=1.0, zorder=2)
        m_xy = np.asarray([(r * c, r * float(np.sqrt(max(0.0, 1 - c * c)))) for _, r, c in parsed], dtype=float)
        placed, rmsd_ok = [], False
        for lvl in (0.25, 0.5, 0.75, 1.0):
            lv = ref_r * lvl
            cx, cy = ref_r + lv * np.cos(phi), lv * np.sin(phi)
            rr, tt = np.hypot(cx, cy), np.arctan2(cy, cx)
            val = (tt >= 0) & (tt <= max_rad) & (rr <= r_max * 0.995)
            if np.count_nonzero(val) < 4:
                continue
            ax.plot(np.where(val, tt, np.nan), np.where(val, rr, np.nan), color=C["feasible"], ls="--", marker="None", lw=0.85, alpha=0.78, zorder=2)
            rmsd_ok = True
            pk = _pick_rmsd_idx(cx, cy, rr, np.flatnonzero(val), r_max, m_xy, (ref_r, 0.0), placed)
            if pk is not None:
                ax.text(tt[pk], rr[pk], f"{lv:.3g}", color=C["feasible"], fontsize=safe_fontsize(sel, -1.0), ha="center", va="center", bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.6, "alpha": 0.85}, zorder=3)
                placed.append((float(cx[pk]), float(cy[pk])))
        ax.scatter([0.0], [ref_r], marker="*", s=125, color=C["threshold"], edgecolors="white", linewidths=0.6, clip_on=False, zorder=6, label=str(data.get("reference_label", "Reference")))
        for i, (name, mr, c) in enumerate(parsed):
            ax.scatter([float(np.arccos(c))], [mr], marker=MARKERS[i % len(MARKERS)], s=44, color=SERIES_COLORS[i % len(SERIES_COLORS)], edgecolors="white", linewidths=0.5, zorder=5, label=name)
        handles, lbls = ax.get_legend_handles_labels()
        if rmsd_ok:
            rl = str(data.get("rmsd_label", "中心化 RMSD" if lang == "zh" else "Centered RMSD"))
            handles.append(Line2D([0], [0], color=C["feasible"], ls="--", lw=1.0, label=rl))
            lbls.append(rl)
        wide = (sel.figsize[0] / max(sel.figsize[1], 1e-6)) >= 1.55
        if not has_neg:
            fig.subplots_adjust(left=0.11 if wide else 0.09, right=0.68 if wide else 0.60, top=(0.86 if title else 0.89) if wide else (0.79 if title else 0.84), bottom=0.15 if wide else 0.21)
        else:
            fig.subplots_adjust(left=0.07, right=0.77 if wide else 0.72, top=0.83 if title else 0.89, bottom=0.14)
        ax.apply_aspect()
        pos = ax.get_position()
        std_l, cor_l = str(data.get("std_label", "Normalized Std" if norm else "Standard Deviation")), str(data.get("corr_label", "Correlation"))
        if not has_neg:
            fig.text(pos.x0 + pos.width * 0.5, max(0.02, pos.y0 - (0.105 if wide else 0.165)), std_l, ha="center", va="bottom", fontsize=safe_fontsize(sel), color=C["neutral_dark"])
            cm = 1.27 if wide else 1.42
            fig.text(min(0.95, pos.x0 + pos.width * 0.7071 * cm), min(0.93, pos.y0 + pos.height * 0.7071 * cm), cor_l, ha="center", va="center", rotation=-45, fontsize=safe_fontsize(sel, -0.2), color=C["neutral_dark"])
        else:
            ax.annotate(std_l, xy=(0, 0), xytext=(0, -24), textcoords="offset points", ha="center", va="top", fontsize=safe_fontsize(sel), color=C["neutral_dark"], annotation_clip=False)
            ax.annotate(cor_l, xy=(np.pi / 2, r_max), xytext=(0, 26), textcoords="offset points", ha="center", va="bottom", fontsize=safe_fontsize(sel, -0.2), color=C["neutral_dark"], annotation_clip=False)
        if title:
            fig.text(max(0.04, pos.x0 - 0.03), 0.97, title, ha="left", va="top", fontsize=safe_fontsize(sel, 0.5), fontweight="bold", color=C["neutral_dark"])
        ax.legend(handles, lbls, loc="upper left", bbox_to_anchor=(1.18, 0.94) if (not has_neg and wide) else ((1.14, 0.95) if not has_neg else (1.03, 0.86)), fontsize=safe_fontsize(sel, -0.5), frameon=False)
        return fig


def render_prediction_marginal_grid(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    sel, lang = get_profile(profile), infer_language(data)
    yt, yp = finite_1d(data, "y_true", min_len=3), finite_1d(data, "y_pred", min_len=3)
    same_length(yt, yp)
    garr = np.asarray([str(x) for x in data["groups"]]) if data.get("groups") is not None else None
    if garr is not None:
        same_length(yt, garr)
    bins = int(data.get("bins", 18))
    if not 3 <= bins <= 120:
        raise ValueError("bins must be within 3..120")
    res = yp - yt
    rmse, mae = float(np.sqrt(np.mean(res * res))), float(np.mean(np.abs(res)))
    ss_t = float(np.sum((yt - np.mean(yt)) ** 2))
    r2 = float(1.0 - np.sum(res * res) / ss_t) if ss_t > 0 else float("nan")
    core, extra = {"r2": r2, "rmse": rmse, "mae": mae}, []
    etol = float(data["metrics_tolerance"]) if data.get("metrics_tolerance") is not None else None
    if etol is not None and (not np.isfinite(etol) or etol < 0):
        raise ValueError("metrics_tolerance must be non-negative")
    for k, v in (data.get("metrics") or {}).items():
        ck = _METRIC_ALIASES.get(re.sub(r"_+", "_", re.sub(r"[\s\-]+", "_", str(k).strip().strip("$").lower().replace("²", "2").replace("^2", "2"))).strip("_"))
        if ck is not None:
            cv, pv = core[ck], float(v)
            if not (np.isnan(cv) and np.isnan(pv)):
                tol = etol if etol is not None else (0.005 if ck == "r2" else max(0.005, 0.01 * max(1.0, abs(cv))))
                if not (np.isfinite(cv) and np.isfinite(pv)) or abs(pv - cv) > tol:
                    raise ValueError(f"Metric '{k}'={pv:.6g} conflicts with computed {ck}={cv:.6g}")
        elif isinstance(v, (str, int, np.integer)) and not isinstance(v, bool):
            extra.append(f"{str(k).strip()} = {v if isinstance(v, str) else int(v)}")
        elif isinstance(v, (float, np.floating)) and np.isfinite(float(v)):
            extra.append(f"{str(k).strip()} = {float(v):.3f}")
        else:
            raise ValueError(f"Unsupported metric value for '{k}'")
    lo, hi = float(min(np.min(yt), np.min(yp))), float(max(np.max(yt), np.max(yp)))
    pad = max(0.06 * (hi - lo), 1e-3)
    llo, lhi, title = lo - pad, hi + pad, str(data.get("title", "")).strip()
    with publication_style(sel, language=lang):
        fig = plt.figure(figsize=sel.figsize, layout="none")
        gs = fig.add_gridspec(2, 2, width_ratios=(4.0, 1.15), height_ratios=(1.15, 4.0), wspace=0.06, hspace=0.06, left=0.13, right=0.96, top=0.89 if title else 0.94, bottom=0.18)
        ax, ax_t, ax_r = fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 1])
        ax_t.sharex(ax)
        ax_r.sharey(ax)
        if garr is None:
            ax.scatter(yt, yp, s=22, color=C["primary"], edgecolors="white", linewidths=0.45, alpha=0.82, zorder=3, label=str(data.get("observation_label", "Predictions")))
        else:
            for i, g in enumerate(dict.fromkeys(garr.tolist())):
                m = garr == g
                ax.scatter(yt[m], yp[m], s=22, color=SERIES_COLORS[i % len(SERIES_COLORS)], marker=MARKERS[i % len(MARKERS)], edgecolors="white", linewidths=0.45, alpha=0.82, zorder=3, label=g)
        ax.plot([llo, lhi], [llo, lhi], color=C["neutral_mid"], ls="--", marker="None", lw=0.95, label=str(data.get("identity_label", "$y = x$")), zorder=2)
        if bool(data.get("show_fit", True)) and float(np.std(yt)) > 1e-12:
            sl, ic = np.polyfit(yt, yp, 1)
            xl = np.linspace(lo, hi, 100)
            ax.plot(xl, sl * xl + ic, color=C["secondary"], ls="-", marker="None", lw=1.35, label=str(data.get("fit_label", "Linear fit")), zorder=4)
        ax.set(xlim=(llo, lhi), ylim=(llo, lhi), xlabel=str(data.get("xlabel", "Observed value")), ylabel=str(data.get("ylabel", "Predicted value")))
        ax.text(0.04, 0.95, "\n".join([f"$R^2$ = {r2:.3f}" if np.isfinite(r2) else "$R^2$ = N/A", f"RMSE = {rmse:.3f}", f"MAE = {mae:.3f}", *extra]),
                transform=ax.transAxes, ha="left", va="top", fontsize=safe_fontsize(sel, -0.6), color=C["neutral_dark"],
                bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "edgecolor": C["neutral_light"], "alpha": 0.92}, zorder=5)
        ax.legend(loc="lower right", fontsize=safe_fontsize(sel, -0.6))
        clean_axis(ax, "both")
        ax_t.hist(yt, bins=bins, density=True, color=C["primary_light"], edgecolor=C["primary"], lw=0.6)
        ax_r.hist(yp, bins=bins, density=True, orientation="horizontal", color=C["secondary_light"], edgecolor=C["secondary"], lw=0.6)
        if bool(data.get("show_kde", True)):
            g = np.linspace(llo, lhi, 160)
            ax_t.plot(g, _kde_1d(yt, g), color=C["primary"], ls="-", marker="None", lw=1.2)
            ax_r.plot(_kde_1d(yp, g), g, color=C["secondary"], ls="-", marker="None", lw=1.2)
        for sub, hs in ((ax_t, ("top", "right", "left")), (ax_r, ("top", "right", "bottom"))):
            sub.tick_params(axis="both", which="both", bottom=False, left=False, labelbottom=False, labelleft=False)
            for sp in hs:
                sub.spines[sp].set_visible(False)
        if title:
            fig.text(0.13, 0.97, title, ha="left", va="top", fontsize=safe_fontsize(sel, 0.5), fontweight="bold", color=C["neutral_dark"])
        return fig


def render_corr_split_violin(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    sel, lang = get_profile(profile), infer_language(data)
    fnames = [str(x) for x in data.get("feature_names", [])]
    if data.get("corr_matrix") is not None:
        corr = finite_2d(data, "corr_matrix")
        if corr.shape[0] != corr.shape[1] or corr.shape[0] < 2 or np.any(np.abs(corr) > 1 + 1e-6):
            raise ValueError("Invalid corr_matrix")
        fnames = fnames or [f"F{i + 1}" for i in range(corr.shape[0])]
    elif data.get("features") is not None:
        feat = finite_2d(data, "features")
        if feat.shape[0] < 3 or feat.shape[1] < 2:
            raise ValueError("features need >=3 rows and >=2 cols")
        fnames, corr = (fnames or [f"F{i + 1}" for i in range(feat.shape[1])]), np.corrcoef(feat, rowvar=False)
        if not np.all(np.isfinite(corr)):
            raise ValueError("Zero-variance feature column")
    else:
        raise ValueError("corr-split-violin requires 'corr_matrix' or 'features'")
    if "group_a" in data and "group_b" in data:
        ga, gb = finite_2d(data, "group_a"), finite_2d(data, "group_b")
        if ga.shape[1] != gb.shape[1] or ga.shape[0] < 2 or gb.shape[0] < 2:
            raise ValueError("group_a/group_b mismatch")
        da, db = [ga[:, j] for j in range(ga.shape[1])], [gb[:, j] for j in range(gb.shape[1])]
        vnames, gnames = [str(x) for x in data.get("violin_features", fnames)], [str(x) for x in data.get("group_names", ("Group A", "Group B"))]
    elif "features" in data and "group_labels" in data:
        feat, rl = finite_2d(data, "features"), [str(x) for x in data["group_labels"]]
        same_length(feat, rl)
        uniq = list(dict.fromkeys(rl))
        ma = np.asarray([x == uniq[0] for x in rl], dtype=bool) if len(uniq) == 2 else np.zeros(0, dtype=bool)
        if len(uniq) != 2 or np.count_nonzero(ma) < 2 or np.count_nonzero(~ma) < 2:
            raise ValueError("group_labels must define 2 groups with >=2 rows each")
        da, db, vnames, gnames = [feat[ma, j] for j in range(feat.shape[1])], [feat[~ma, j] for j in range(feat.shape[1])], fnames, [str(x) for x in data.get("group_names", uniq)]
    else:
        raise ValueError("corr-split-violin requires ('group_a','group_b') or ('features','group_labels')")
    plbls = [str(x) for x in data.get("panel_labels", ("a", "b"))]
    if len(fnames) != corr.shape[0] or len(vnames) != len(da) or len(gnames) != 2 or len(plbls) != 2:
        raise ValueError("corr-split-violin label length mismatch")
    with publication_style(sel, language=lang):
        fig = plt.figure(figsize=sel.figsize, layout="none")
        gs = fig.add_gridspec(1, 2, width_ratios=(1.08, 1.02), wspace=0.40, left=0.11, right=0.97, top=0.87, bottom=0.25)
        ax_l, ax_r = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
        cm = plt.get_cmap(str(data.get("cmap", "RdBu_r"))).copy()
        cm.set_bad(color="white")
        im = ax_l.imshow(np.ma.masked_where(np.triu(np.ones_like(corr, dtype=bool), k=1), corr), cmap=cm, vmin=float(data.get("vmin", -1.0)), vmax=float(data.get("vmax", 1.0)), aspect="auto")
        nf = len(fnames)
        ax_l.set_xticks(np.arange(nf), fnames, rotation=30, ha="right")
        ax_l.set_yticks(np.arange(nf), fnames)
        ax_l.tick_params(length=0, labelsize=safe_fontsize(sel, -0.6))
        for sp in ax_l.spines.values():
            sp.set_visible(False)
        if nf <= 8:
            cfs = safe_fontsize(sel, -1.0)
            for r in range(nf):
                for c in range(r + 1):
                    v = float(corr[r, c])
                    rc, gc, bc, _ = im.cmap(im.norm(v))
                    lbl = f"{v:.2f}" if r == c else ("0.00" if abs(v) < 0.005 else f"{v:+.2f}")
                    ax_l.text(c, r, lbl, ha="center", va="center", fontsize=cfs, color=C["neutral_dark"] if (0.299 * rc + 0.587 * gc + 0.114 * bc) >= 0.56 else "white")
        cb = fig.colorbar(im, ax=ax_l, fraction=0.048, pad=0.03)
        cb.set_label(str(data.get("colorbar_label", "Pearson r")), fontsize=safe_fontsize(sel, -0.5))
        cb.ax.tick_params(labelsize=safe_fontsize(sel, -0.7))
        add_panel_label(ax_l, plbls[0], sel)
        ylo, yhi = [], []
        for idx, (aa, ab) in enumerate(zip(da, db)):
            ga, dsa = _tapered_kde(aa, n_grid=150)
            gb, dsb = _tapered_kde(ab, n_grid=150)
            ylo.append(float(min(np.min(ga), np.min(gb))))
            yhi.append(float(max(np.max(ga), np.max(gb))))
            wa = (dsa / float(np.max(dsa))) * 0.34 if np.max(dsa) > 0 else np.zeros_like(dsa)
            wb = (dsb / float(np.max(dsb))) * 0.34 if np.max(dsb) > 0 else np.zeros_like(dsb)
            ax_r.fill_betweenx(ga, idx - wa, idx, facecolor=C["primary"], edgecolor=C["primary"], alpha=0.45, lw=0.85, label=gnames[0] if idx == 0 else None)
            ax_r.fill_betweenx(gb, idx, idx + wb, facecolor=C["secondary"], edgecolor=C["secondary"], alpha=0.45, lw=0.85, label=gnames[1] if idx == 0 else None)
            for off, arr in ((-0.06, aa), (0.06, ab)):
                q25, med, q75 = [float(v) for v in np.percentile(arr, [25.0, 50.0, 75.0])]
                ax_r.plot([idx + off, idx + off], [q25, q75], color=C["neutral_dark"], ls="-", marker="None", lw=1.4, zorder=4)
                ax_r.scatter([idx + off], [med], s=18, color="white", edgecolors=C["neutral_dark"], linewidths=0.9, zorder=5)
        ym, yM = min(ylo), max(yhi)
        ax_r.set(ylim=(ym - 0.05 * max(yM - ym, 1e-3), yM + 0.22 * max(yM - ym, 1e-3)), xlim=(-0.55, len(vnames) - 0.45), ylabel=str(data.get("violin_ylabel", "Feature value")))
        ax_r.set_xticks(np.arange(len(vnames)), vnames, rotation=28, ha="right")
        ax_r.tick_params(axis="x", labelsize=safe_fontsize(sel, -0.6))
        ax_r.legend(loc="upper right", ncol=2 if len(gnames[0]) + len(gnames[1]) <= 24 else 1, fontsize=safe_fontsize(sel, -0.6), framealpha=0.92)
        clean_axis(ax_r, "y")
        add_panel_label(ax_r, plbls[1], sel)
        return fig


def _beeswarm(values: np.ndarray, *, x_span: float | None, y_rows: int, ax_w: float, ax_h: float, ms: float = 14.0, max_sp: float = 0.35) -> np.ndarray:
    n = values.size
    if n <= 1:
        return np.zeros(n, dtype=float)
    span = float(x_span) if (x_span is not None and x_span > 1e-12) else float(np.max(values) - np.min(values))
    if span <= 1e-12:
        sl = np.linspace(-max_sp * 0.75, max_sp * 0.75, n)
        return sl[np.argsort(np.abs(sl), kind="mergesort")]
    d_pt = 2.0 * float(np.sqrt(ms / np.pi)) * 1.18
    dx, dy = max(span * (d_pt / max(ax_w, 40.0)), 1e-12), max(float(max(y_rows, 1)) * (d_pt / max(ax_h, 40.0)), 1e-4)
    order = np.argsort(values, kind="mergesort")
    ux, uy, sign = values[order] / dx, np.zeros(n, dtype=float), 1.0
    for i in range(n):
        xi, j, nbx, nby = float(ux[i]), i - 1, [], []
        while j >= 0 and (xi - float(ux[j])) < 1.0:
            nbx.append(float(ux[j]))
            nby.append(float(uy[j]))
            j -= 1
        if not nbx:
            continue
        nx, ny = np.asarray(nbx), np.asarray(nby)
        dxn = xi - nx
        touch = np.sqrt(np.maximum(0.0, 1.0 - dxn * dxn)) + 1e-4
        cands = np.concatenate(([0.0], ny + touch, ny - touch))
        valid = cands[np.all((dxn[None, :] ** 2) + ((cands[:, None] - ny[None, :]) ** 2) >= (1.0 - 1e-5), axis=1)]
        if valid.size == 0:
            best = float(np.max(np.abs(ny)) + 1.0) * sign
        else:
            ac = np.abs(valid)
            tied = valid[ac <= float(np.min(ac)) + 1e-4]
            same = tied[tied * sign >= 0] if tied.size > 1 else tied
            best = float(same[0]) if same.size else float(tied[0])
        uy[i] = best
        if abs(best) > 1e-4:
            sign = -1.0 if best > 0 else 1.0
    offs = uy * dy
    ma = float(np.max(np.abs(offs)))
    if ma > max_sp:
        offs *= max_sp / ma
    out = np.empty(n, dtype=float)
    out[order] = offs
    return out


def render_shap_summary_combo(data: Mapping[str, Any], profile: str | FigureProfile = "double_column") -> Any:
    import matplotlib.pyplot as plt
    sel, lang = get_profile(profile), infer_language(data)
    sv, fv = finite_2d(data, "shap_values"), finite_2d(data, "feature_values")
    fnames = [str(x) for x in data.get("feature_names", [])]
    max_f, plbls = int(data.get("max_features", min(10, sv.shape[1]))), [str(x) for x in data.get("panel_labels", ("a", "b"))]
    if sv.shape != fv.shape or sv.shape[0] < 2 or len(fnames) != sv.shape[1] or max_f < 1 or len(plbls) != 2:
        raise ValueError("Invalid shap-summary-combo inputs")
    mabs, top_k = np.mean(np.abs(sv), axis=0), min(max_f, sv.shape[1])
    ranked = np.argsort(-mabs, kind="mergesort")[:top_k][::-1]
    with publication_style(sel, language=lang):
        fig = plt.figure(figsize=sel.figsize, layout="none")
        gs = fig.add_gridspec(1, 2, width_ratios=(0.82, 1.38), wspace=0.14, left=0.20, right=0.88, top=0.88, bottom=0.19)
        ax_l, ax_r = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
        ax_r.sharey(ax_l)
        yp, bv = np.arange(top_k, dtype=float), mabs[ranked]
        ax_l.set_axisbelow(True)
        ax_l.barh(yp, bv, height=0.60, color=C["primary"], edgecolor=C["neutral_dark"], lw=0.5, alpha=0.92, zorder=3)
        mb = float(np.max(bv)) if bv.size else 1.0
        ax_l.set(xlim=(0.0, max(mb * 1.28, 1e-3)), xlabel=str(data.get("bar_xlabel", "Mean |SHAP value|")))
        for yi, v in zip(yp, bv):
            ax_l.text(v + mb * 0.03, yi, f"{v:.3f}", va="center", ha="left", fontsize=safe_fontsize(sel, -0.9), color=C["neutral_dark"], zorder=4)
        ax_l.set_yticks(yp, [fnames[i] for i in ranked])
        clean_axis(ax_l, "x")
        add_panel_label(ax_l, plbls[0], sel)
        ax_r.set_axisbelow(True)
        ax_r.axvline(0.0, color=C["neutral_dark"], ls="--", marker="None", lw=0.85, zorder=2)
        cm, gspan = plt.get_cmap(str(data.get("cmap", "viridis"))), float(np.max(sv[:, ranked]) - np.min(sv[:, ranked]))
        rp = ax_r.get_position()
        ax_w, ax_h, ms, sc = rp.width * sel.figsize[0] * 72.0, rp.height * sel.figsize[1] * 72.0, 14.0, None
        for ri, fi in enumerate(ranked):
            scol, fcol = sv[:, fi], fv[:, fi]
            flo, fhi = [float(v) for v in np.percentile(fcol, [2.0, 98.0])]
            fn = np.full_like(fcol, 0.5) if fhi - flo <= 1e-12 else np.clip((fcol - flo) / (fhi - flo), 0.0, 1.0)
            ys = float(ri) + _beeswarm(scol, x_span=gspan if gspan > 1e-12 else None, y_rows=top_k, ax_w=ax_w, ax_h=ax_h, ms=ms)
            sc = ax_r.scatter(scol, ys, c=fn, cmap=cm, vmin=0.0, vmax=1.0, s=ms, alpha=0.90, edgecolors=C["neutral_dark"], linewidths=0.22, zorder=3)
        ax_r.tick_params(axis="y", left=False, labelleft=False)
        ax_r.set_xlabel(str(data.get("beeswarm_xlabel", "SHAP value")))
        clean_axis(ax_r, "x")
        add_panel_label(ax_r, plbls[1], sel)
        if sc is not None:
            cb = fig.colorbar(sc, ax=ax_r, fraction=0.045, pad=0.03)
            cb.set_ticks([0.0, 1.0])
            cb.set_ticklabels(["低", "高"] if lang == "zh" else ["Low", "High"])
            cb.ax.tick_params(labelsize=safe_fontsize(sel, -0.7))
            cb.set_label(str(data.get("colorbar_label", "Feature value")), fontsize=safe_fontsize(sel, -0.5))
        return fig


COMPOSITE_TEMPLATE_RENDERERS: dict[str, Callable[[Mapping[str, Any], str | FigureProfile], Any]] = {
    "paired-raincloud": render_paired_raincloud, "cv-roc-ci": render_cv_roc_ci,
    "taylor-diagram": render_taylor_diagram, "prediction-marginal-grid": render_prediction_marginal_grid,
    "corr-split-violin": render_corr_split_violin, "shap-summary-combo": render_shap_summary_combo,
}
