"""Leakage-free tabular ML classification with baseline retention and clustering stability."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np


def _normalize_cat_column(values: Any) -> np.ndarray:
    """Normalize per-cell missing tokens (None/NaN/pd.NA) to np.nan without fitting statistics."""
    out = np.empty(len(values), dtype=object)
    for idx, val in enumerate(values):
        if val is None or (isinstance(val, float) and math.isnan(val)) or type(val).__name__ == "NAType":
            out[idx] = np.nan
        else:
            out[idx] = str(val)
    return out


def _extract_tabular_matrix(
    X: Any,
    feature_names: Sequence[str] | None,
) -> tuple[np.ndarray, list[str], list[int]]:
    """Convert DataFrame or 2D array to raw array without fitting any global statistics."""
    inferred_names: list[str] | None = None
    categorical_cols: list[int] = []

    if hasattr(X, "columns") and hasattr(X, "iloc"):
        inferred_names = [str(col) for col in X.columns]
        n_rows, n_cols = int(X.shape[0]), int(X.shape[1])
        cols_out: list[np.ndarray] = []
        raw_cat_cols: list[Any] = []
        cat_positions: list[int] = []
        for idx in range(n_cols):
            series = X.iloc[:, idx]
            dtype_kind = getattr(series.dtype, "kind", "O")
            if dtype_kind in {"b", "i", "u", "f"}:
                cols_out.append(np.asarray(series, dtype=float))
            else:
                # Keep raw strings/objects per cell; encoding happens strictly inside CV folds.
                cat_positions.append(idx)
                raw_cat_cols.append(_normalize_cat_column(series.to_numpy(dtype=object)))
                cols_out.append(np.zeros(n_rows, dtype=float))
        arr = np.column_stack(cols_out) if cols_out else np.empty((n_rows, 0), dtype=float)
        if cat_positions:
            obj_arr = arr.astype(object)
            for pos, raw_col in zip(cat_positions, raw_cat_cols, strict=True):
                obj_arr[:, pos] = raw_col
            categorical_cols = cat_positions
            arr_out: np.ndarray = obj_arr
        else:
            arr_out = arr
    else:
        raw = np.asarray(X)
        if raw.ndim != 2:
            raise ValueError(f"X must be a 2D array or DataFrame; got shape {raw.shape}.")
        if raw.dtype.kind in {"b", "i", "u", "f"}:
            arr_out = np.asarray(raw, dtype=float)
        else:
            arr_out = raw.astype(object)
            for j in range(arr_out.shape[1]):
                try:
                    arr_out[:, j] = np.asarray(arr_out[:, j], dtype=float)
                except (TypeError, ValueError):
                    categorical_cols.append(j)
                    arr_out[:, j] = _normalize_cat_column(arr_out[:, j])
            if not categorical_cols:
                arr_out = np.asarray(arr_out, dtype=float)

    n_features = int(arr_out.shape[1])
    if n_features == 0:
        raise ValueError("X must have at least one feature column.")
    names = (
        [str(name) for name in feature_names]
        if feature_names is not None
        else (inferred_names if inferred_names is not None else [f"feature_{i}" for i in range(n_features)])
    )
    if len(names) != n_features:
        raise ValueError(f"feature_names length ({len(names)}) must match X column count ({n_features}).")
    return arr_out, names, categorical_cols


def _is_missing_cell(val: Any) -> bool:
    return val is None or (isinstance(val, (float, np.floating)) and math.isnan(float(val))) or type(val).__name__ == "NAType"


def _find_all_empty_columns(x_arr: np.ndarray, feature_names: Sequence[str]) -> list[str]:
    empty: list[str] = []
    is_float = x_arr.dtype.kind == "f"
    for j, name in enumerate(feature_names):
        col = x_arr[:, j]
        if (bool(np.all(np.isnan(col))) if is_float else all(_is_missing_cell(v) for v in col)):
            empty.append(str(name))
    return empty


def _build_fold_preprocessor(n_features: int, categorical_cols: Sequence[int]) -> Any:
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OrdinalEncoder, StandardScaler

    num_steps = [("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler())]
    if not categorical_cols:
        return Pipeline(num_steps)
    cat_set = set(categorical_cols)
    num_cols = [idx for idx in range(n_features) if idx not in cat_set]
    transformers: list[tuple[str, Any, list[int]]] = []
    if num_cols:
        transformers.append(("num", Pipeline(num_steps), num_cols))
    cat_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="constant", fill_value="__MISSING__", keep_empty_features=True)),
        ("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)),
        ("scaler", StandardScaler()),
    ])
    transformers.append(("cat", cat_pipe, list(categorical_cols)))
    return ColumnTransformer(transformers=transformers, remainder="drop")


def _make_classifiers(seed: int, n_train: int) -> dict[str, tuple[Any, bool]]:
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import (
        ExtraTreesClassifier, GradientBoostingClassifier, HistGradientBoostingClassifier, RandomForestClassifier,
    )
    from sklearn.linear_model import LogisticRegression

    s = int(seed)
    gbdt: Any = (
        HistGradientBoostingClassifier(max_iter=150, learning_rate=0.08, min_samples_leaf=max(4, min(20, n_train // 20)), random_state=s)
        if n_train >= 350
        else GradientBoostingClassifier(n_estimators=120, learning_rate=0.08, max_depth=3, random_state=s)
    )
    return {
        "majority_class": (DummyClassifier(strategy="prior", random_state=s), True),
        "logistic_l2": (LogisticRegression(C=1.0, max_iter=1000, random_state=s), True),
        "random_forest": (RandomForestClassifier(n_estimators=150, min_samples_leaf=2, random_state=s, n_jobs=1), False),
        "gradient_boosting": (gbdt, False),
        "extra_trees": (ExtraTreesClassifier(n_estimators=150, min_samples_leaf=2, random_state=s, n_jobs=1), False),
    }


def _compute_classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray,
    *,
    n_classes: int,
) -> dict[str, Any]:
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, roc_auc_score

    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    cm = confusion_matrix(y_true, y_pred, labels=list(range(n_classes))).tolist()

    roc_auc: float | None = None
    try:
        if np.unique(y_true).size != n_classes:
            roc_auc = None
        elif n_classes == 2:
            roc_auc = float(roc_auc_score(y_true, y_proba[:, 1]))
        else:
            roc_auc = float(
                roc_auc_score(y_true, y_proba, multi_class="ovr", average="macro")
            )
    except ValueError:
        roc_auc = None

    if n_classes == 2:
        brier = float(np.mean((y_proba[:, 1] - y_true.astype(float)) ** 2))
    else:
        y_onehot = np.eye(n_classes, dtype=float)[y_true]
        brier = float(np.mean(np.sum((y_proba - y_onehot) ** 2, axis=1)))

    return {
        "accuracy": acc,
        "macro_f1": macro_f1,
        "roc_auc": roc_auc,
        "brier_score": brier,
        "confusion_matrix": cm,
    }


def _predict_proba_aligned(clf: Any, x_proc: np.ndarray, n_classes: int) -> np.ndarray:
    raw = np.asarray(clf.predict_proba(x_proc), dtype=float)
    if raw.shape[1] == n_classes:
        return raw
    aligned = np.zeros((raw.shape[0], n_classes), dtype=float)
    aligned[:, np.asarray(clf.classes_, dtype=int)] = raw
    return aligned


def _score_metric(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray,
    *,
    metric: str,
    n_classes: int,
) -> float:
    from sklearn.metrics import accuracy_score, f1_score, roc_auc_score

    if metric == "accuracy":
        return float(accuracy_score(y_true, y_pred))
    if metric == "roc_auc":
        if np.unique(y_true).size != n_classes:
            raise ValueError("ROC AUC is undefined when validation classes are missing.")
        if n_classes == 2:
            return float(roc_auc_score(y_true, y_proba[:, 1]))
        return float(roc_auc_score(y_true, y_proba, multi_class="ovr", average="macro"))
    return float(f1_score(y_true, y_pred, average="macro", zero_division=0))


def _oof_permutation_importance(
    fold_bundles: Sequence[tuple[Any, Any, np.ndarray, np.ndarray]],
    feature_names: Sequence[str],
    *,
    metric: str,
    n_classes: int,
    n_repeats: int,
    seed: int,
) -> list[dict[str, Any]]:
    """Compute strictly out-of-fold permutation importance across validation splits."""
    n_features = len(feature_names)
    rng = np.random.default_rng(int(seed))
    drops_per_feature: list[list[float]] = [[] for _ in range(n_features)]

    for preprocessor, clf, x_val_raw, y_val in fold_bundles:
        x_val_proc = preprocessor.transform(x_val_raw)
        base_pred = clf.predict(x_val_proc)
        base_proba = _predict_proba_aligned(clf, x_val_proc, n_classes)
        base_score = _score_metric(y_val, base_pred, base_proba, metric=metric, n_classes=n_classes)
        for j in range(n_features):
            for _ in range(max(1, int(n_repeats))):
                x_perm = x_val_raw.copy()
                perm_idx = rng.permutation(x_perm.shape[0])
                x_perm[:, j] = x_perm[perm_idx, j]
                x_perm_proc = preprocessor.transform(x_perm)
                perm_pred = clf.predict(x_perm_proc)
                perm_proba = _predict_proba_aligned(clf, x_perm_proc, n_classes)
                perm_score = _score_metric(
                    y_val, perm_pred, perm_proba, metric=metric, n_classes=n_classes
                )
                drops_per_feature[j].append(float(base_score - perm_score))

    records: list[dict[str, Any]] = []
    for j, name in enumerate(feature_names):
        vals = np.asarray(drops_per_feature[j], dtype=float)
        records.append(
            {
                "feature": name,
                "importance_mean": float(np.mean(vals)),
                "importance_std": float(np.std(vals, ddof=1)) if vals.size > 1 else 0.0,
            }
        )
    records.sort(key=lambda item: (-float(item["importance_mean"]), str(item["feature"])))
    return records


def _build_cv_splits(
    x_arr: np.ndarray,
    y_enc: np.ndarray,
    *,
    cv_splits: int,
    seed: int,
    split_strategy: str,
    groups: Sequence[Any] | None,
    warnings: list[str],
) -> tuple[list[tuple[np.ndarray, np.ndarray]], int, str]:
    from sklearn.model_selection import GroupKFold, StratifiedGroupKFold, StratifiedKFold, TimeSeriesSplit

    n_samples = int(x_arr.shape[0])
    eff_splits = int(cv_splits)
    strategy = "group" if (groups is not None and split_strategy == "stratified") else split_strategy
    if strategy == "stratified":
        _, class_counts = np.unique(y_enc, return_counts=True)
        min_class_count = int(np.min(class_counts))
        if min_class_count < 2:
            raise ValueError("Every class in y must have at least 2 samples for stratified CV.")
        if min_class_count < eff_splits:
            eff_splits = min_class_count
            warnings.append(
                f"Smallest class has {min_class_count} samples; reduced cv_splits from {cv_splits} to {eff_splits}."
            )
        splitter = StratifiedKFold(n_splits=eff_splits, shuffle=True, random_state=int(seed))
        return list(splitter.split(x_arr, y_enc)), eff_splits, strategy
    if strategy == "group":
        if groups is None:
            raise ValueError("groups must be provided when split_strategy='group'.")
        groups_arr = np.asarray(list(groups), dtype=object).reshape(-1)
        if groups_arr.size != n_samples:
            raise ValueError(f"groups length ({groups_arr.size}) must match X row count ({n_samples}).")
        n_groups = int(np.unique(groups_arr).size)
        if n_groups < 2:
            raise ValueError("At least 2 distinct groups are required for group CV.")
        if n_groups < eff_splits:
            eff_splits = n_groups
            warnings.append(f"Only {n_groups} distinct groups; reduced cv_splits from {cv_splits} to {eff_splits}.")
        try:
            sgkf = StratifiedGroupKFold(n_splits=eff_splits, shuffle=True, random_state=int(seed))
            splits = list(sgkf.split(x_arr, y_enc, groups_arr))
            if any(np.unique(y_enc[tr]).size < 2 for tr, _ in splits):
                raise ValueError("Degenerate stratified group fold")
            return splits, eff_splits, strategy
        except ValueError:
            gkf = GroupKFold(n_splits=eff_splits)
            return list(gkf.split(x_arr, y_enc, groups_arr)), eff_splits, strategy
    if n_samples <= 2:
        raise ValueError("At least 3 samples are required for time-series CV.")
    if eff_splits >= n_samples:
        eff_splits = n_samples - 1
        warnings.append(f"Reduced cv_splits from {cv_splits} to {eff_splits} for n_samples={n_samples}.")
    return list(TimeSeriesSplit(n_splits=eff_splits).split(x_arr)), eff_splits, strategy


def evaluate_tabular_classifiers(
    X: Any,
    y: Any,
    *,
    feature_names: Sequence[str] | None = None,
    cv_splits: int = 5,
    seed: int = 20261123,
    min_margin_over_baseline: float = 0.005,
    selection_metric: str = "macro_f1",
    n_repeats_importance: int = 5,
    groups: Sequence[Any] | None = None,
    split_strategy: str = "stratified",
) -> dict[str, Any]:
    """Evaluate tabular classifiers with strictly fold-isolated preprocessing and baseline retention."""
    from sklearn.preprocessing import LabelEncoder

    if selection_metric not in {"macro_f1", "roc_auc", "accuracy"}:
        raise ValueError("selection_metric must be one of 'macro_f1', 'roc_auc', or 'accuracy'.")
    if split_strategy not in {"stratified", "group", "time"}:
        raise ValueError("split_strategy must be one of 'stratified', 'group', or 'time'.")
    if int(cv_splits) < 2:
        raise ValueError("cv_splits must be at least 2.")
    if float(min_margin_over_baseline) < 0.0:
        raise ValueError("min_margin_over_baseline must be non-negative.")

    x_arr, feat_names, cat_cols = _extract_tabular_matrix(X, feature_names)
    raw_labels = np.asarray(y, dtype=object).reshape(-1)
    if any(_is_missing_cell(v) or (isinstance(v, str) and not v.strip()) for v in raw_labels):
        raise ValueError("Missing class labels in y. Resolve unlabeled rows before splitting.")
    y_raw = np.asarray(y).reshape(-1)
    if x_arr.shape[0] != y_raw.size:
        raise ValueError(f"X row count ({x_arr.shape[0]}) must match y length ({y_raw.size}).")

    encoder = LabelEncoder()
    y_enc = np.asarray(encoder.fit_transform(y_raw), dtype=int)
    classes = [item.item() if hasattr(item, "item") else item for item in encoder.classes_]
    n_classes = len(classes)
    if n_classes < 2:
        raise ValueError("y must contain at least 2 distinct classes.")

    warnings: list[str] = []
    splits, eff_splits, effective_strategy = _build_cv_splits(
        x_arr, y_enc, cv_splits=int(cv_splits), seed=int(seed),
        split_strategy=split_strategy, groups=groups, warnings=warnings,
    )

    n_samples, n_features = int(x_arr.shape[0]), int(x_arr.shape[1])
    if selection_metric == "roc_auc" and any(
        np.unique(y_enc[val]).size != n_classes for _, val in splits
    ):
        raise ValueError("ROC AUC is undefined in a validation fold. Choose a valid split or macro_f1.")
    model_names = ("majority_class", "logistic_l2", "random_forest", "gradient_boosting", "extra_trees")
    oof_preds = {m: np.zeros(n_samples, dtype=int) for m in model_names}
    oof_probas = {m: np.zeros((n_samples, n_classes), dtype=float) for m in model_names}
    evaluated_mask = np.zeros(n_samples, dtype=bool)
    fold_scores: dict[str, list[float]] = {m: [] for m in model_names}
    fold_bundles: dict[str, list[tuple[Any, Any, np.ndarray, np.ndarray]]] = {m: [] for m in model_names}
    is_baseline_map: dict[str, bool] = {}
    fold_imputer_medians: list[float] = []
    fold_scaler_means: list[float] = []
    empty_train_cols: set[str] = set()

    for fold_idx, (train_idx, val_idx) in enumerate(splits):
        x_train_raw, y_train = x_arr[train_idx], y_enc[train_idx]
        x_val_raw, y_val = x_arr[val_idx], y_enc[val_idx]
        if np.unique(y_train).size < 2:
            raise ValueError(
                f"Training fold {fold_idx} has fewer than 2 classes under split_strategy='{effective_strategy}'."
            )
        evaluated_mask[val_idx] = True
        empty_train_cols.update(_find_all_empty_columns(x_train_raw, feat_names))

        preprocessor = _build_fold_preprocessor(n_features, cat_cols)
        x_train_proc = preprocessor.fit_transform(x_train_raw)
        x_val_proc = preprocessor.transform(x_val_raw)

        if not cat_cols:
            imp_stats = getattr(preprocessor.named_steps["imputer"], "statistics_", None)
            scl_means = getattr(preprocessor.named_steps["scaler"], "mean_", None)
            if imp_stats is not None and len(imp_stats) > 0:
                fold_imputer_medians.append(float(imp_stats[0]))
            if scl_means is not None and len(scl_means) > 0:
                fold_scaler_means.append(float(scl_means[0]))

        estimators = _make_classifiers(int(seed) + fold_idx, int(train_idx.size))
        for m_name, (clf, is_base) in estimators.items():
            is_baseline_map[m_name] = is_base
            clf.fit(x_train_proc, y_train)
            preds = np.asarray(clf.predict(x_val_proc), dtype=int)
            probas = _predict_proba_aligned(clf, x_val_proc, n_classes)
            oof_preds[m_name][val_idx] = preds
            oof_probas[m_name][val_idx] = probas
            fold_scores[m_name].append(
                _score_metric(y_val, preds, probas, metric=selection_metric, n_classes=n_classes)
            )
            fold_bundles[m_name].append((preprocessor, clf, x_val_raw, y_val))

    if empty_train_cols:
        warnings.append(
            f"All-missing feature column(s) encountered in training fold(s) and imputed as constant: {sorted(empty_train_cols)}."
        )

    eval_y = y_enc[evaluated_mask]
    models_summary: dict[str, dict[str, Any]] = {}
    for m_name in model_names:
        metrics = _compute_classification_metrics(
            eval_y, oof_preds[m_name][evaluated_mask], oof_probas[m_name][evaluated_mask], n_classes=n_classes
        )
        f_arr = np.asarray(fold_scores[m_name], dtype=float)
        metrics["fold_scores"] = [float(v) for v in f_arr]
        metrics["fold_mean"] = float(np.mean(f_arr))
        metrics["fold_std"] = float(np.std(f_arr, ddof=1)) if f_arr.size > 1 else 0.0
        metrics["is_baseline"] = bool(is_baseline_map[m_name])
        models_summary[m_name] = metrics

    def _primary_val(name: str) -> float:
        val = models_summary[name].get(selection_metric)
        if val is None or not math.isfinite(float(val)):
            raise ValueError(f"{selection_metric} is undefined for {name}.")
        return float(val)

    logistic_score = _primary_val("logistic_l2")
    majority_score = _primary_val("majority_class")
    best_baseline_name = "logistic_l2" if logistic_score >= majority_score else "majority_class"
    best_baseline_score = max(logistic_score, majority_score)
    complex_names = ("random_forest", "gradient_boosting", "extra_trees")
    best_complex = max(complex_names, key=_primary_val)
    best_complex_score = _primary_val(best_complex)
    margin = best_complex_score - best_baseline_score

    if margin >= float(min_margin_over_baseline) and best_complex_score > majority_score:
        selected_model = best_complex
        baseline_retained = False
        selection_reason = (
            f"Selected {best_complex} because out-of-fold {selection_metric} ({best_complex_score:.4f}) "
            f"exceeded best baseline {best_baseline_name} ({best_baseline_score:.4f}) by {margin:.4f} >= "
            f"{float(min_margin_over_baseline):.4f}."
        )
    else:
        selected_model = best_baseline_name
        baseline_retained = True
        selection_reason = (
            f"Retained baseline {best_baseline_name} ({selection_metric}={best_baseline_score:.4f}); "
            f"best complex candidate {best_complex} ({best_complex_score:.4f}) differed by {margin:.4f} < "
            f"required margin {float(min_margin_over_baseline):.4f}."
        )
        if best_baseline_name == "majority_class" or logistic_score <= majority_score:
            warnings.append(
                f"Neither logistic_l2 ({logistic_score:.4f}) nor complex models meaningfully outperformed "
                f"majority_class ({majority_score:.4f}) on {selection_metric}; predictive signal may be weak."
            )

    selected_importance = _oof_permutation_importance(
        fold_bundles[selected_model], feat_names, metric=selection_metric,
        n_classes=n_classes, n_repeats=int(n_repeats_importance), seed=int(seed) + 1000,
    )
    importance_by_model: dict[str, list[dict[str, Any]]] = {selected_model: selected_importance}
    if selected_model != "logistic_l2":
        importance_by_model["logistic_l2"] = _oof_permutation_importance(
            fold_bundles["logistic_l2"], feat_names, metric=selection_metric,
            n_classes=n_classes, n_repeats=int(n_repeats_importance), seed=int(seed) + 2000,
        )

    return {
        "selected_model": selected_model,
        "baseline_retained": baseline_retained,
        "best_baseline_model": best_baseline_name,
        "selection_metric": selection_metric,
        "min_margin_over_baseline": float(min_margin_over_baseline),
        "improvement_over_baseline": float(margin),
        "improvement_over_logistic": float(best_complex_score - logistic_score),
        "best_complex_model": best_complex,
        "selection_reason": selection_reason,
        "split_strategy": effective_strategy,
        "evaluated_row_count": int(np.sum(evaluated_mask)),
        "n_samples": n_samples,
        "n_features": n_features,
        "n_classes": n_classes,
        "classes": classes,
        "cv_splits": eff_splits,
        "seed": int(seed),
        "feature_names": feat_names,
        "models": models_summary,
        "feature_importance": selected_importance,
        "feature_importance_by_model": importance_by_model,
        "leakage_audit": {
            "preprocessing_fit_scope": "train_fold_only",
            "verified_no_global_fit": True,
            "split_strategy": effective_strategy,
            "fold_imputer_medians_first_feature": fold_imputer_medians,
            "fold_scaler_means_first_feature": fold_scaler_means,
        },
        "warnings": warnings,
    }


def _fit_cluster_labels(
    X_std: np.ndarray,
    *,
    algorithm: str,
    k: int,
    seed: int,
) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering, KMeans

    if algorithm == "kmeans":
        model = KMeans(n_clusters=int(k), n_init=10, random_state=int(seed))
        return np.asarray(model.fit_predict(X_std), dtype=int)
    model_agg = AgglomerativeClustering(n_clusters=int(k), linkage="ward")
    return np.asarray(model_agg.fit_predict(X_std), dtype=int)


def _preprocess_cluster_matrix(x_raw: np.ndarray, cat_cols: Sequence[int]) -> np.ndarray:
    preprocessor = _build_fold_preprocessor(int(x_raw.shape[1]), cat_cols)
    return np.asarray(preprocessor.fit_transform(x_raw), dtype=float)


def _bootstrap_cluster_ari(
    x_raw: np.ndarray,
    cat_cols: Sequence[int],
    labels_full: np.ndarray,
    *,
    algorithm: str,
    k: int,
    n_bootstrap: int,
    subsample_fraction: float,
    seed: int,
) -> tuple[float, float, tuple[float, float]]:
    from sklearn.metrics import adjusted_rand_score

    n_rows = int(x_raw.shape[0])
    sub_size = min(max(int(k) + 2, int(round(float(subsample_fraction) * n_rows))), n_rows)
    rng = np.random.default_rng(int(seed))
    aris: list[float] = []

    for b in range(max(1, int(n_bootstrap))):
        idx_a = np.sort(rng.choice(n_rows, size=sub_size, replace=False))
        idx_b = np.sort(rng.choice(n_rows, size=sub_size, replace=False))
        common, pos_a, pos_b = np.intersect1d(idx_a, idx_b, return_indices=True)
        x_sub_a = _preprocess_cluster_matrix(x_raw[idx_a], cat_cols)
        if common.size >= max(int(k) + 2, 6):
            x_sub_b = _preprocess_cluster_matrix(x_raw[idx_b], cat_cols)
            lab_a = _fit_cluster_labels(x_sub_a, algorithm=algorithm, k=k, seed=int(seed) + 2 * b + 1)
            lab_b = _fit_cluster_labels(x_sub_b, algorithm=algorithm, k=k, seed=int(seed) + 2 * b + 2)
            aris.append(float(adjusted_rand_score(lab_a[pos_a], lab_b[pos_b])))
        else:
            lab_sub = _fit_cluster_labels(x_sub_a, algorithm=algorithm, k=k, seed=int(seed) + b + 1)
            aris.append(float(adjusted_rand_score(labels_full[idx_a], lab_sub)))

    arr = np.asarray(aris, dtype=float)
    mean_ari = float(np.mean(arr))
    std_ari = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
    ci_ari = (float(np.quantile(arr, 0.025)), float(np.quantile(arr, 0.975)))
    return mean_ari, std_ari, ci_ari


def evaluate_clustering_stability(
    X: Any,
    *,
    k_range: Sequence[int] = (2, 3, 4, 5, 6),
    n_bootstrap: int = 20,
    subsample_fraction: float = 0.8,
    seed: int = 20261123,
) -> dict[str, Any]:
    """Compare standardized K-Means and Agglomerative clustering across k_range with bootstrap ARI stability."""
    from sklearn.metrics import (
        adjusted_rand_score,
        calinski_harabasz_score,
        davies_bouldin_score,
        silhouette_score,
    )

    if not (0.4 <= float(subsample_fraction) < 1.0):
        raise ValueError("subsample_fraction must lie in [0.4, 1.0).")
    if int(n_bootstrap) < 2:
        raise ValueError("n_bootstrap must be at least 2.")

    x_raw, feat_names, cat_cols = _extract_tabular_matrix(X, None)
    X_std = _preprocess_cluster_matrix(x_raw, cat_cols)
    n_samples = int(X_std.shape[0])
    warnings: list[str] = []
    empty_cols = _find_all_empty_columns(x_raw, feat_names)
    if empty_cols:
        warnings.append(f"All-missing feature column(s) imputed as constant: {sorted(empty_cols)}.")

    col_stds = np.std(X_std, axis=0) if X_std.size else np.zeros(0, dtype=float)
    max_std = float(np.max(col_stds)) if col_stds.size else 0.0
    unique_rows = int(np.unique(np.round(X_std, decimals=12), axis=0).shape[0])
    if unique_rows < 2 or max_std <= 1e-12:
        warnings.append("Constant or degenerate data (fewer than 2 distinct profiles); no meaningful cluster structure.")
        return {
            "clustering_supported": False,
            "recommended_k": None,
            "recommended_algorithm": None,
            "recommended_labels": [0] * n_samples,
            "recommendation_reason": "No clustering recommended: data is constant or has fewer than 2 distinct profiles.",
            "bootstrap_preprocessing_scope": "resample_only",
            "n_samples": n_samples,
            "n_features": len(feat_names),
            "feature_names": feat_names,
            "k_range": [],
            "n_bootstrap": int(n_bootstrap),
            "subsample_fraction": float(subsample_fraction),
            "seed": int(seed),
            "by_k": {},
            "evaluations": [],
            "warnings": warnings,
        }

    max_k_bound = min(n_samples, unique_rows + 1)
    valid_ks = sorted({int(k) for k in k_range if 2 <= int(k) < max_k_bound})
    if not valid_ks:
        raise ValueError(f"No valid cluster count k in {list(k_range)} for n_samples={n_samples}, unique_rows={unique_rows}.")
    if len(valid_ks) < len(set(int(k) for k in k_range)):
        warnings.append(f"Filtered invalid k values for n_samples={n_samples}, unique_rows={unique_rows}; evaluated k={valid_ks}.")

    candidates: list[dict[str, Any]] = []
    by_k: dict[int, dict[str, Any]] = {}

    for k in valid_ks:
        labels_km = _fit_cluster_labels(X_std, algorithm="kmeans", k=k, seed=int(seed))
        labels_ag = _fit_cluster_labels(X_std, algorithm="agglomerative", k=k, seed=int(seed))
        cross_method_ari = float(adjusted_rand_score(labels_km, labels_ag))
        k_entry: dict[str, Any] = {"k": k, "cross_method_ari": cross_method_ari, "algorithms": {}}

        for alg_idx, (alg, labels) in enumerate((("kmeans", labels_km), ("agglomerative", labels_ag))):
            n_unique = int(np.unique(labels).size)
            if n_unique < 2 or n_unique >= n_samples:
                sil, ch, db = -1.0, 0.0, math.inf
            else:
                sil = float(silhouette_score(X_std, labels))
                ch = float(calinski_harabasz_score(X_std, labels))
                db = float(davies_bouldin_score(X_std, labels))
            ari_mean, ari_std, ari_ci = _bootstrap_cluster_ari(
                x_raw, cat_cols, labels, algorithm=alg, k=k,
                n_bootstrap=int(n_bootstrap), subsample_fraction=float(subsample_fraction),
                seed=int(seed) + 100 * k + 37 * alg_idx,
            )
            composite = 0.55 * max(0.0, ari_mean) + 0.45 * max(0.0, sil)
            rec = {
                "k": k,
                "algorithm": alg,
                "silhouette": sil,
                "calinski_harabasz": ch,
                "davies_bouldin": db,
                "bootstrap_ari_mean": ari_mean,
                "bootstrap_ari_std": ari_std,
                "bootstrap_ari_ci": ari_ci,
                "cross_method_ari": cross_method_ari,
                "stability_composite_score": composite,
                "labels": labels.tolist(),
            }
            k_entry["algorithms"][alg] = rec
            candidates.append(rec)
        by_k[k] = k_entry

    best = max(
        candidates,
        key=lambda item: (
            float(item["stability_composite_score"]),
            float(item["bootstrap_ari_mean"]),
            float(item["silhouette"]),
            -int(item["k"]),
        ),
    )
    recommended_k = int(best["k"])
    recommended_algorithm = str(best["algorithm"])
    if float(best["bootstrap_ari_mean"]) < 0.65:
        warnings.append(
            f"Best cluster configuration (k={recommended_k}, {recommended_algorithm}) achieved "
            f"moderate/low subsample stability (bootstrap_ari_mean={best['bootstrap_ari_mean']:.3f}); "
            "clusters may reflect continuous gradients rather than well-separated groups."
        )

    summary_table = [
        {k_name: item[k_name] for k_name in (
            "k", "algorithm", "silhouette", "calinski_harabasz", "davies_bouldin",
            "bootstrap_ari_mean", "bootstrap_ari_std", "cross_method_ari", "stability_composite_score",
        )}
        for item in candidates
    ]

    return {
        "clustering_supported": True,
        "recommended_k": recommended_k,
        "recommended_algorithm": recommended_algorithm,
        "recommended_labels": list(best["labels"]),
        "recommendation_reason": (
            f"Selected k={recommended_k} ({recommended_algorithm}) maximizing joint subsample stability "
            f"(bootstrap_ari_mean={best['bootstrap_ari_mean']:.4f} +/- {best['bootstrap_ari_std']:.4f}) "
            f"and cluster separation (silhouette={best['silhouette']:.4f}, davies_bouldin={best['davies_bouldin']:.4f})."
        ),
        "bootstrap_preprocessing_scope": "resample_only",
        "n_samples": n_samples,
        "n_features": len(feat_names),
        "feature_names": feat_names,
        "k_range": valid_ks,
        "n_bootstrap": int(n_bootstrap),
        "subsample_fraction": float(subsample_fraction),
        "seed": int(seed),
        "by_k": by_k,
        "evaluations": summary_table,
        "warnings": warnings,
    }


__all__ = ["evaluate_clustering_stability", "evaluate_tabular_classifiers"]
