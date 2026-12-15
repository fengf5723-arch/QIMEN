"""Descriptive stats, parametric/nonparametric tests, ANOVA, Kruskal-Wallis, and p-value adjustment."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multicomp import pairwise_tukeyhsd
from statsmodels.stats.oneway import anova_oneway


def _vec(values: Sequence[float] | np.ndarray, *, minimum: int = 1, label: str = "sample") -> np.ndarray:
    a = np.asarray(values, dtype=float).reshape(-1)
    if a.size < minimum or not bool(np.all(np.isfinite(a))):
        raise ValueError(f"{label} requires >= {minimum} finite numeric values.")
    return a


def descriptive_stats(data: pd.DataFrame | Sequence[Sequence[float]] | np.ndarray, *, columns: Sequence[str] | None = None) -> list[dict[str, Any]]:
    df = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame(np.asarray(data, dtype=float))
    cols = list(columns) if columns is not None else [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    out: list[dict[str, Any]] = []
    for col in cols:
        s = pd.to_numeric(df[col], errors="coerce")
        a = s.dropna().to_numpy(dtype=float); a = a[np.isfinite(a)]
        n = int(a.size)
        if n == 0:
            out.append({"column": str(col), "n": 0, "missing": int(s.isna().sum())}); continue
        q25, med, q75 = (float(x) for x in np.quantile(a, [0.25, 0.50, 0.75]))
        sd = float(np.std(a, ddof=1)) if n > 1 else 0.0
        out.append({
            "column": str(col), "n": n, "missing": int(s.isna().sum()), "mean": float(np.mean(a)), "std": sd,
            "median": med, "iqr": q75 - q25, "q25": q25, "q75": q75, "min": float(np.min(a)), "max": float(np.max(a)),
            "skewness": float(stats.skew(a, bias=False)) if (n >= 3 and sd > 1e-12) else None,
            "kurtosis": float(stats.kurtosis(a, bias=False)) if (n >= 4 and sd > 1e-12) else None,
            "shapiro_p_value": float(stats.shapiro(a).pvalue) if (3 <= n <= 5000 and sd > 1e-12) else None,
        })
    return out


def t_test(first: Sequence[float] | np.ndarray, second: Sequence[float] | np.ndarray | None = None, *, popmean: float = 0.0, equal_var: bool = False, paired: bool = False, alternative: str = "two-sided", confidence: float = 0.95) -> dict[str, Any]:
    """One-sample, Student/Welch two-sample, or paired t-test with Cohen's d and CI."""
    if alternative not in {"two-sided", "less", "greater"} or not (0.0 < confidence < 1.0):
        raise ValueError("Invalid alternative or confidence.")
    a = _vec(first, minimum=2, label="first")
    if second is None:
        sd = float(np.std(a, ddof=1))
        if sd <= 1e-15: raise ValueError("Zero sample variance.")
        res, diff, se, df = stats.ttest_1samp(a, popmean=popmean, alternative=alternative), float(np.mean(a) - popmean), sd / math.sqrt(a.size), float(a.size - 1)
        crit = float(stats.t.ppf(0.5 + 0.5 * confidence, df))
        return {"method": "one_sample_t", "statistic": float(res.statistic), "p_value": float(res.pvalue), "df": df, "difference": diff, "ci": [diff - crit * se, diff + crit * se], "effect_size": diff / sd, "effect_size_name": "cohens_d"}
    b = _vec(second, minimum=2, label="second")
    if paired:
        if a.size != b.size: raise ValueError("Paired t-test requires equal lengths.")
        d = a - b; sd = float(np.std(d, ddof=1))
        if sd <= 1e-15: raise ValueError("Zero paired-difference variance.")
        res, diff, se, df = stats.ttest_rel(a, b, alternative=alternative), float(np.mean(d)), sd / math.sqrt(d.size), float(d.size - 1)
        crit = float(stats.t.ppf(0.5 + 0.5 * confidence, df))
        return {"method": "paired_t", "statistic": float(res.statistic), "p_value": float(res.pvalue), "df": df, "difference": diff, "ci": [diff - crit * se, diff + crit * se], "effect_size": diff / sd, "effect_size_name": "cohens_dz"}
    res = stats.ttest_ind(a, b, equal_var=equal_var, alternative=alternative)
    va, vb, diff = float(np.var(a, ddof=1)), float(np.var(b, ddof=1)), float(np.mean(a) - np.mean(b))
    pooled = ((a.size - 1) * va + (b.size - 1) * vb) / (a.size + b.size - 2)
    if equal_var:
        df, se, m = float(a.size + b.size - 2), math.sqrt(pooled * (1.0 / a.size + 1.0 / b.size)), "student_t"
    else:
        ta, tb = va / a.size, vb / b.size
        df, se, m = float((ta + tb) ** 2 / max(ta * ta / (a.size - 1) + tb * tb / (b.size - 1), 1e-30)), math.sqrt(ta + tb), "welch_t"
    crit = float(stats.t.ppf(0.5 + 0.5 * confidence, df))
    return {"method": m, "statistic": float(res.statistic), "p_value": float(res.pvalue), "df": df, "difference": diff, "ci": [diff - crit * se, diff + crit * se], "effect_size": diff / math.sqrt(max(pooled, 1e-30)), "effect_size_name": "cohens_d"}


def mann_whitney_test(first: Sequence[float] | np.ndarray, second: Sequence[float] | np.ndarray, *, alternative: str = "two-sided") -> dict[str, Any]:
    a, b = _vec(first, minimum=1), _vec(second, minimum=1)
    res = stats.mannwhitneyu(a, b, alternative=alternative)
    return {"method": "mann_whitney_u", "statistic": float(res.statistic), "p_value": float(res.pvalue), "median_difference": float(np.median(a) - np.median(b)), "effect_size": float(2.0 * float(res.statistic) / (a.size * b.size) - 1.0), "effect_size_name": "rank_biserial_r"}


def wilcoxon_paired_test(before: Sequence[float] | np.ndarray, after: Sequence[float] | np.ndarray, *, alternative: str = "two-sided") -> dict[str, Any]:
    a, b = _vec(before, minimum=2), _vec(after, minimum=2)
    if a.size != b.size: raise ValueError("Wilcoxon requires equal lengths.")
    diff = b - a; nz = diff[np.abs(diff) > 1e-15]
    if nz.size == 0:
        return {"method": "wilcoxon_signed_rank", "statistic": 0.0, "p_value": 1.0, "median_difference": 0.0, "effect_size": 0.0, "effect_size_name": "rank_biserial_r"}
    res = stats.wilcoxon(nz, alternative=alternative)
    rk = stats.rankdata(np.abs(nz)); tot = nz.size * (nz.size + 1) / 2.0; wp = float(np.sum(rk[nz > 0]))
    return {"method": "wilcoxon_signed_rank", "statistic": float(res.statistic), "p_value": float(res.pvalue), "median_difference": float(np.median(diff)), "effect_size": float((2.0 * wp - tot) / tot), "effect_size_name": "rank_biserial_r"}


def _split_groups(values: Sequence[Any] | np.ndarray, group_labels: Sequence[Any] | None) -> tuple[list[np.ndarray], list[str], np.ndarray, np.ndarray]:
    if group_labels is None:
        samples = [_vec(g, minimum=2) for g in values]
        labels = [f"G{i + 1}" for i in range(len(samples))]
        fv, fg = np.concatenate(samples), np.concatenate([[l] * s.size for l, s in zip(labels, samples, strict=True)])
    else:
        fv = _vec(values, minimum=4); fg = np.asarray(list(group_labels), dtype=object).reshape(-1)
        if fv.size != fg.size: raise ValueError("values and group_labels length mismatch.")
        labels = list(dict.fromkeys(str(x) for x in fg))
        samples = [fv[np.asarray([str(x) == u for x in fg])] for u in labels]
    if len(samples) < 2 or any(s.size < 2 for s in samples): raise ValueError("Need >= 2 groups with >= 2 obs each.")
    return samples, labels, fv, fg


def one_way_anova(values: Sequence[Any] | np.ndarray, group_labels: Sequence[Any] | None = None, *, alpha: float = 0.05, welch: bool = False, include_posthoc: bool = True) -> dict[str, Any]:
    samples, labels, fv, fg = _split_groups(values, group_labels)
    lev = stats.levene(*samples, center="median")
    g_stats = [{"group": l, "n": int(s.size), "mean": float(np.mean(s)), "std": float(np.std(s, ddof=1))} for l, s in zip(labels, samples, strict=True)]
    if welch:
        res = anova_oneway(fv, groups=fg.astype(str), use_var="unequal", welch_correction=True)
        return {"method": "welch_anova", "statistic": float(res.statistic), "p_value": float(res.pvalue), "df": [float(x) for x in np.atleast_1d(res.df)], "levene_p_value": float(lev.pvalue), "groups": g_stats}
    omni = stats.f_oneway(*samples); gm = float(np.mean(fv))
    ss_b = float(sum(s.size * (float(np.mean(s)) - gm) ** 2 for s in samples))
    ss_w = float(sum(np.sum((s - np.mean(s)) ** 2) for s in samples))
    ph = []
    if include_posthoc:
        for row in pairwise_tukeyhsd(fv, fg.astype(str), alpha=alpha)._results_table.data[1:]:
            ph.append({"group1": str(row[0]), "group2": str(row[1]), "mean_diff": float(row[2]), "p_adj": float(row[3]), "ci": [float(row[4]), float(row[5])], "rejected": bool(row[6])})
    return {"method": "one_way_anova", "statistic": float(omni.statistic), "p_value": float(omni.pvalue), "df": [float(len(samples) - 1), float(fv.size - len(samples))], "eta_squared": ss_b / max(ss_b + ss_w, 1e-30), "levene_p_value": float(lev.pvalue), "groups": g_stats, "posthoc": ph}


def kruskal_wallis_test(values: Sequence[Any] | np.ndarray, group_labels: Sequence[Any] | None = None) -> dict[str, Any]:
    samples, labels, fv, _ = _split_groups(values, group_labels)
    res = stats.kruskal(*samples)
    return {"method": "kruskal_wallis", "statistic": float(res.statistic), "p_value": float(res.pvalue), "df": float(len(samples) - 1), "epsilon_squared": max(0.0, (float(res.statistic) - len(samples) + 1.0) / max(fv.size - len(samples), 1)), "groups": [{"group": l, "n": int(s.size), "median": float(np.median(s))} for l, s in zip(labels, samples, strict=True)]}


def adjust_pvalues(p_values: Sequence[float] | np.ndarray, *, method: str = "fdr_bh", alpha: float = 0.05) -> dict[str, Any]:
    """Order-preserving Bonferroni, Holm, or Benjamini-Hochberg FDR adjustment."""
    p = _vec(p_values, minimum=1, label="p_values")
    if bool(np.any((p < 0.0) | (p > 1.0))) or not (0.0 < alpha < 1.0): raise ValueError("Invalid p-values or alpha.")
    norm = {"bonferroni": "bonferroni", "holm": "holm", "fdr_bh": "fdr_bh", "bh": "fdr_bh", "benjamini_hochberg": "fdr_bh"}.get(method.strip().lower())
    if norm is None: raise ValueError(f"Unsupported method: {method!r}")
    m = p.size
    if norm == "bonferroni":
        adj = np.minimum(p * m, 1.0)
    else:
        ord_i = np.argsort(p, kind="stable"); ps = p[ord_i]
        adj_s = np.maximum.accumulate(ps * (m - np.arange(m))) if norm == "holm" else np.minimum.accumulate((ps * m / np.arange(1, m + 1))[::-1])[::-1]
        adj = np.empty(m, dtype=float); adj[ord_i] = np.clip(adj_s, 0.0, 1.0)
    return {"method": norm, "alpha": float(alpha), "raw_p_values": p.tolist(), "adjusted_p_values": adj.tolist(), "rejected": [bool(v <= alpha) for v in adj]}
