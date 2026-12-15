"""Leakage-free fold-isolated tabular classification with honest single-class ROC-AUC & baseline retention."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import ExtraTreesClassifier, GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold, StratifiedKFold, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OrdinalEncoder, StandardScaler


_MISSING_TOKENS = {"", "nan", "none", "null", "na", "<na>"}


def _is_missing(v: Any) -> bool:
    return (
        v is None
        or (isinstance(v, (float, np.floating)) and math.isnan(float(v)))
        or type(v).__name__ == "NAType"
        or (isinstance(v, str) and v.strip().lower() in _MISSING_TOKENS)
    )


def _extract_matrix(X: Any, feature_names: Sequence[str] | None) -> tuple[np.ndarray, list[str], list[int]]:
    cats, inf = [], None
    if hasattr(X, "columns") and hasattr(X, "iloc"):
        inf = [str(c) for c in X.columns]
        cols, raw_c = [], {}
        for j in range(X.shape[1]):
            s = X.iloc[:, j]
            if pd.api.types.is_numeric_dtype(s):
                cols.append(pd.to_numeric(s, errors="coerce").to_numpy(dtype=float))
            else:
                cats.append(j); raw_c[j] = np.asarray([np.nan if _is_missing(v) else str(v) for v in s.to_numpy(dtype=object)], dtype=object)
                cols.append(np.zeros(X.shape[0], dtype=float))
        mat = np.column_stack(cols) if cols else np.empty((X.shape[0], 0), dtype=float)
        if cats:
            mat = mat.astype(object)
            for j, a in raw_c.items(): mat[:, j] = a
    else:
        raw = np.asarray(X)
        if raw.ndim != 2 or raw.shape[1] == 0: raise ValueError("X must be non-empty 2D.")
        if raw.dtype.kind in {"b", "i", "u", "f"}:
            mat = np.asarray(raw, dtype=float)
        else:
            mat = raw.astype(object)
            for j in range(mat.shape[1]):
                try: mat[:, j] = np.asarray(mat[:, j], dtype=float)
                except (TypeError, ValueError):
                    cats.append(j); mat[:, j] = np.asarray([np.nan if _is_missing(v) else str(v) for v in mat[:, j]], dtype=object)
            if not cats: mat = np.asarray(mat, dtype=float)
    names = [str(n) for n in feature_names] if feature_names is not None else (inf or [f"f_{i}" for i in range(mat.shape[1])])
    if len(names) != mat.shape[1]: raise ValueError("feature_names length mismatch.")
    return mat, names, cats


def _fold_prep(n_feat: int, cats: Sequence[int]) -> Any:
    num_p = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler())])
    if not cats: return num_p
    num_c = [j for j in range(n_feat) if j not in set(cats)]
    cat_p = Pipeline([("imputer", SimpleImputer(strategy="constant", fill_value="__MISSING__", keep_empty_features=True)), ("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)), ("scaler", StandardScaler())])
    return ColumnTransformer(([("num", num_p, num_c)] if num_c else []) + [("cat", cat_p, list(cats))], remainder="drop")


def _proba(clf: Any, xp: np.ndarray, nc: int) -> np.ndarray:
    raw = np.asarray(clf.predict_proba(xp), dtype=float)
    if raw.shape[1] == nc: return raw
    out = np.zeros((raw.shape[0], nc), dtype=float); out[:, np.asarray(clf.classes_, dtype=int)] = raw
    return out


def _safe_auc(yt: np.ndarray, yp: np.ndarray, nc: int) -> float | None:
    if np.unique(yt).size < nc: return None
    try: return float(roc_auc_score(yt, yp[:, 1]) if nc == 2 else roc_auc_score(yt, yp, multi_class="ovr", average="macro"))
    except ValueError: return None


def _splits(x: np.ndarray, y: np.ndarray, k: int, seed: int, strat: str, groups: Sequence[Any] | None, warns: list[str]) -> tuple[list[tuple[np.ndarray, np.ndarray]], int, str]:
    st = "group" if (groups is not None and strat == "stratified") else strat
    if st == "stratified":
        mc = int(np.min(np.unique(y, return_counts=True)[1]))
        if mc < 2: raise ValueError("Every class requires >= 2 samples for stratified CV.")
        if mc < k: warns.append(f"Reduced cv_splits {k} -> {mc}."); k = mc
        return list(StratifiedKFold(n_splits=k, shuffle=True, random_state=seed).split(x, y)), k, st
    if st == "group":
        if groups is None: raise ValueError("groups required for split_strategy='group'.")
        g = np.asarray(list(groups), dtype=object).reshape(-1)
        ng = int(np.unique(g).size)
        if g.size != x.shape[0] or ng < 2: raise ValueError("Need >= 2 groups matching X rows.")
        k = min(k, ng)
        try:
            sp = list(StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed).split(x, y, g))
            if any(np.unique(y[tr]).size < 2 for tr, _ in sp): raise ValueError("degenerate")
            return sp, k, st
        except ValueError:
            return list(GroupKFold(n_splits=k).split(x, y, g)), k, st
    if st == "time":
        if x.shape[0] <= 2: raise ValueError("TimeSeriesSplit needs >= 3 rows.")
        k = min(k, x.shape[0] - 1)
        return list(TimeSeriesSplit(n_splits=k).split(x)), k, st
    raise ValueError(f"Unsupported split_strategy: {strat!r}")


def evaluate_tabular_classifiers(
    X: Any, y: Any, *, feature_names: Sequence[str] | None = None, cv_splits: int = 5,
    seed: int = 20261123, min_margin_over_baseline: float = 0.005, selection_metric: str = "macro_f1",
    groups: Sequence[Any] | None = None, split_strategy: str = "stratified",
    missing_label_policy: str = "reject", allow_metric_fallback: bool = False,
) -> dict[str, Any]:
    """Fold-isolated tabular classification with strict missing-label & single-class AUC guards."""
    if selection_metric not in {"macro_f1", "roc_auc", "accuracy"} or missing_label_policy not in {"reject", "drop"}:
        raise ValueError("Invalid selection_metric or missing_label_policy.")
    x_arr, f_names, cats = _extract_matrix(X, feature_names)
    raw_y = np.asarray(y, dtype=object).reshape(-1)
    if x_arr.shape[0] != raw_y.size: raise ValueError("X and y row counts differ.")
    miss = np.asarray([_is_missing(v) or (isinstance(v, str) and not v.strip()) for v in raw_y], dtype=bool)
    dropped = int(np.sum(miss))
    if dropped > 0:
        if missing_label_policy == "reject":
            raise ValueError(f"Missing class labels ({dropped} row(s)); remove or set missing_label_policy='drop' before splitting.")
        keep = ~miss; x_arr, raw_y = x_arr[keep], raw_y[keep]
        if groups is not None: groups = [g for g, ok in zip(groups, keep, strict=True) if ok]
    enc = LabelEncoder()
    y_enc = np.asarray(enc.fit_transform(raw_y.astype(str) if raw_y.dtype == object else raw_y), dtype=int)
    classes = [c.item() if hasattr(c, "item") else c for c in enc.classes_]
    nc = len(classes)
    if nc < 2: raise ValueError("y must contain >= 2 distinct non-missing classes.")
    warns: list[str] = []
    splits, ek, est = _splits(x_arr, y_enc, cv_splits, seed, split_strategy, groups, warns)
    sc_folds = [i for i, (_, va) in enumerate(splits) if np.unique(y_enc[va]).size < nc]
    req_m, eff_m, fb = selection_metric, selection_metric, False
    if selection_metric == "roc_auc" and sc_folds:
        if not allow_metric_fallback:
            raise ValueError(f"ROC AUC undefined on single-class validation fold(s) {sc_folds}; use macro_f1 or allow_metric_fallback=True.")
        eff_m, fb = "macro_f1", True
        warns.append(f"Requested roc_auc undefined on fold(s) {sc_folds}; switched selection metric to macro_f1 (roc_auc kept None).")

    m_names = ("majority_class", "logistic_l2", "random_forest", "gradient_boosting", "extra_trees")
    n, nf = x_arr.shape
    oof_p = {m: np.zeros(n, dtype=int) for m in m_names}
    oof_pr = {m: np.zeros((n, nc), dtype=float) for m in m_names}
    eval_m = np.zeros(n, dtype=bool)
    f_aucs: dict[str, list[float | None]] = {m: [] for m in m_names}
    f_sel: dict[str, list[float]] = {m: [] for m in m_names}
    f_meds, f_means = [], []
    for fi, (tr, va) in enumerate(splits):
        xtr, ytr, xva, yva = x_arr[tr], y_enc[tr], x_arr[va], y_enc[va]
        if np.unique(ytr).size < 2: raise ValueError(f"Training fold {fi} has < 2 classes.")
        eval_m[va] = True
        prep = _fold_prep(nf, cats)
        xtr_p, xva_p = prep.fit_transform(xtr), prep.transform(xva)
        if not cats:
            f_meds.append(float(prep.named_steps["imputer"].statistics_[0]))
            f_means.append(float(prep.named_steps["scaler"].mean_[0]))
        s = int(seed) + fi
        clfs = {"majority_class": DummyClassifier(strategy="prior", random_state=s), "logistic_l2": LogisticRegression(C=1.0, max_iter=1000, random_state=s), "random_forest": RandomForestClassifier(n_estimators=100, min_samples_leaf=2, random_state=s, n_jobs=1), "gradient_boosting": GradientBoostingClassifier(n_estimators=80, max_depth=3, random_state=s), "extra_trees": ExtraTreesClassifier(n_estimators=100, min_samples_leaf=2, random_state=s, n_jobs=1)}
        for m, clf in clfs.items():
            clf.fit(xtr_p, ytr)
            pr, pb = np.asarray(clf.predict(xva_p), dtype=int), _proba(clf, xva_p, nc)
            oof_p[m][va], oof_pr[m][va] = pr, pb
            af = _safe_auc(yva, pb, nc); f_aucs[m].append(af)
            f_sel[m].append(float(accuracy_score(yva, pr)) if eff_m == "accuracy" else (float(af) if (eff_m == "roc_auc" and af is not None) else float(f1_score(yva, pr, average="macro", zero_division=0))))
    ey = y_enc[eval_m]
    m_out: dict[str, dict[str, Any]] = {}
    for m in m_names:
        ep, epr = oof_p[m][eval_m], oof_pr[m][eval_m]
        brier = float(np.mean((epr[:, 1] - ey.astype(float)) ** 2)) if nc == 2 else float(np.mean(np.sum((epr - np.eye(nc)[ey]) ** 2, axis=1)))
        m_out[m] = {"is_baseline": m in {"majority_class", "logistic_l2"}, "accuracy": float(accuracy_score(ey, ep)), "macro_f1": float(f1_score(ey, ep, average="macro", zero_division=0)), "roc_auc": None if sc_folds else _safe_auc(ey, epr, nc), "fold_roc_auc": f_aucs[m], "brier_score": brier, "confusion_matrix": confusion_matrix(ey, ep, labels=list(range(nc))).tolist(), "fold_scores": f_sel[m], "fold_mean": float(np.mean(f_sel[m]))}
    _mv = lambda name: float(m_out[name][eff_m])
    maj_s, log_s = _mv("majority_class"), _mv("logistic_l2")
    best_b, best_bs = ("logistic_l2", log_s) if log_s >= maj_s else ("majority_class", maj_s)
    best_c = max(("random_forest", "gradient_boosting", "extra_trees"), key=_mv)
    margin = _mv(best_c) - best_bs
    sel = best_c if (margin >= float(min_margin_over_baseline) and _mv(best_c) > maj_s) else best_b
    return {
        "selected_model": sel, "best_baseline_model": best_b, "baseline_retained": sel in {"majority_class", "logistic_l2"},
        "requested_selection_metric": req_m, "selection_metric": eff_m, "effective_selection_metric": eff_m, "metric_fallback_used": fb,
        "improvement_over_baseline": float(margin), "split_strategy": est, "cv_splits": ek, "dropped_missing_label_rows": dropped,
        "single_class_val_folds": sc_folds, "classes": classes, "feature_names": f_names, "models": m_out,
        "leakage_audit": {"preprocessing_fit_scope": "train_fold_only", "verified_no_global_fit": True, "fold_imputer_medians_col0": f_meds, "fold_scaler_means_col0": f_means},
        "warnings": warns,
    }
