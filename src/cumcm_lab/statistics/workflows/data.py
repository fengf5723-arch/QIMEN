"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any, Callable, Iterable

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

from .._workflow_inputs import PreparedStatisticsData
from ..linear_regression import fit_ols, predict_ols
from ..logistic_regression import evaluate_binary, fit_logistic, predict_logistic
from ..regularization import fit_regularized, predict_regularized
from ..types import VariableType
from ..variables import MissingValueProcessor, build_design_matrix


from .evidence import _encode_binary


def _regression_split(
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    outcome: str,
    source_terms: list[str],
    stratify: bool,
) -> dict[str, Any]:
    columns = list(dict.fromkeys([outcome, *source_terms]))
    group_column = config["missing"].get("group_column")
    retained = list(columns)
    if isinstance(group_column, str) and group_column not in retained:
        retained.append(group_column)
    frame = prepared.raw_frame[retained].copy()
    frame = frame.loc[frame[outcome].notna()].copy()
    if config["missing"]["strategy"] == "complete_case":
        frame = frame.dropna(subset=source_terms).copy()
    if len(frame) < 4:
        raise ValueError("Regression requires at least four non-missing outcomes.")
    holdout = bool(config["validation"]["holdout"])
    if holdout:
        stratify_values = frame[outcome] if stratify else None
        train_index, test_index = train_test_split(
            frame.index.to_numpy(),
            test_size=float(config["validation"]["test_size"]),
            random_state=int(config["validation"]["random_seed"]),
            shuffle=True,
            stratify=stratify_values,
        )
        train = frame.loc[train_index].copy()
        evaluation = frame.loc[test_index].copy()
        evaluation_split = "stratified_holdout" if stratify else "holdout"
    else:
        train = frame.copy()
        evaluation = frame.iloc[0:0].copy()
        evaluation_split = "cross_validated_out_of_fold"

    raw_training_frame = train.copy()
    categorical = [
        term
        for term in source_terms
        if prepared.spec_map[term].variable_type
        in {VariableType.BINARY, VariableType.NOMINAL, VariableType.ORDINAL}
    ]
    processor = MissingValueProcessor(
        strategy=str(config["missing"]["strategy"]),
        group_column=group_column,
        user_values=config["missing"].get("user_values"),
    )
    train, _ = processor.fit_transform(
        train,
        columns=source_terms,
        categorical=categorical,
    )
    if holdout:
        evaluation, _ = processor.transform(evaluation, columns=source_terms)
    train, evaluation = _transform_frames(
        train,
        evaluation,
        config["analysis"]["transformations"],
        source_terms,
    )
    design_train, references = build_design_matrix(
        train,
        specs=prepared.spec_map,
        columns=source_terms,
        polynomial_terms=config["analysis"]["polynomial_terms"],
    )
    design_evaluation, _ = build_design_matrix(
        evaluation,
        specs=prepared.spec_map,
        columns=source_terms,
        reference_levels=references,
        polynomial_terms=config["analysis"]["polynomial_terms"],
    )
    design_train, design_evaluation = _add_interactions(
        design_train,
        design_evaluation,
        config["analysis"]["interactions"],
        source_terms,
    )
    y_train_raw = train[outcome].to_numpy()
    y_evaluation_raw = evaluation[outcome].to_numpy()
    return {
        "x_train": design_train.to_numpy(dtype=float),
        "x_evaluation": design_evaluation.to_numpy(dtype=float),
        "y_train": (
            y_train_raw
            if stratify
            else pd.to_numeric(train[outcome], errors="raise").to_numpy(dtype=float)
        ),
        "y_evaluation": (
            y_evaluation_raw
            if stratify
            else pd.to_numeric(
                evaluation[outcome],
                errors="raise",
            ).to_numpy(dtype=float)
        ),
        "y_train_raw": y_train_raw,
        "y_evaluation_raw": y_evaluation_raw,
        "feature_names": list(design_train.columns),
        "evaluation_split": evaluation_split,
        "raw_training_frame": raw_training_frame,
    }


def _full_regression_data(
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    outcome: str,
    source_terms: list[str],
    binary: bool,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    frame = prepared.analysis_frame[[outcome, *source_terms]].copy()
    frame = frame.dropna()
    frame, _ = _transform_frames(
        frame,
        frame.iloc[0:0].copy(),
        config["analysis"]["transformations"],
        source_terms,
    )
    design, _ = build_design_matrix(
        frame,
        specs=prepared.spec_map,
        columns=source_terms,
        polynomial_terms=config["analysis"]["polynomial_terms"],
    )
    design, _ = _add_interactions(
        design,
        design.iloc[0:0].copy(),
        config["analysis"]["interactions"],
        source_terms,
    )
    target = (
        frame[outcome].to_numpy()
        if binary
        else pd.to_numeric(frame[outcome], errors="raise").to_numpy(dtype=float)
    )
    return design.to_numpy(dtype=float), target, list(design.columns)


def _transform_frames(
    train: pd.DataFrame,
    evaluation: pd.DataFrame,
    transformations: dict[str, str],
    source_terms: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    left, right = train.copy(), evaluation.copy()
    for column, transformation in transformations.items():
        if column not in source_terms:
            continue
        train_values = pd.to_numeric(left[column], errors="raise").astype(float)
        evaluation_values = pd.to_numeric(
            right[column],
            errors="raise",
        ).astype(float)
        if transformation in {"none", None}:
            continue
        if transformation == "log1p":
            if (train_values <= -1).any() or (evaluation_values <= -1).any():
                raise ValueError(f"log1p transformation is invalid for {column}.")
            left[column] = np.log1p(train_values)
            right[column] = np.log1p(evaluation_values)
        elif transformation == "sqrt":
            if (train_values < 0).any() or (evaluation_values < 0).any():
                raise ValueError(f"sqrt transformation is invalid for {column}.")
            left[column] = np.sqrt(train_values)
            right[column] = np.sqrt(evaluation_values)
        elif transformation == "standardize":
            mean = float(train_values.mean())
            scale = float(train_values.std(ddof=0))
            if scale <= np.finfo(float).eps:
                raise ValueError(f"Cannot standardize constant variable {column}.")
            left[column] = (train_values - mean) / scale
            right[column] = (evaluation_values - mean) / scale
    return left, right


def _add_interactions(
    train: pd.DataFrame,
    evaluation: pd.DataFrame,
    interactions: list[list[str]],
    source_terms: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    left, right = train.copy(), evaluation.copy()
    for first, second in interactions:
        first_columns = _encoded_columns(left.columns, first)
        second_columns = _encoded_columns(left.columns, second)
        if not first_columns or not second_columns:
            raise ValueError(f"Could not encode interaction {first}:{second}.")
        for first_column in first_columns:
            for second_column in second_columns:
                name = f"{first_column}:{second_column}"
                left[name] = left[first_column] * left[second_column]
                right[name] = right[first_column] * right[second_column]
    if len(set(left.columns)) != len(left.columns):
        raise ValueError("Interaction expansion produced duplicate design columns.")
    return left, right


def _encoded_columns(columns: Iterable[str], source: str) -> list[str]:
    return [
        str(column)
        for column in columns
        if str(column) == source or str(column).startswith(f"{source}_")
    ]


def _continuous_oof(
    predictors: np.ndarray,
    outcome: np.ndarray,
    *,
    folds: int,
    random_seed: int,
    fit_predict: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
) -> tuple[np.ndarray, float]:
    splitter = KFold(n_splits=folds, shuffle=True, random_state=random_seed)
    predictions = np.empty(outcome.size, dtype=float)
    for train_index, valid_index in splitter.split(predictors):
        predictions[valid_index] = fit_predict(
            predictors[train_index],
            outcome[train_index],
            predictors[valid_index],
        )
    rmse = float(np.sqrt(np.mean((outcome - predictions) ** 2)))
    return predictions, rmse


def _mean_baseline_oof(
    outcome: np.ndarray,
    *,
    folds: int,
    random_seed: int,
) -> tuple[np.ndarray, float]:
    """Evaluate the mean baseline with a mean fitted inside every training fold."""
    values = np.asarray(outcome, dtype=float)
    splitter = KFold(n_splits=folds, shuffle=True, random_state=random_seed)
    predictions = np.empty(values.size, dtype=float)
    for train_index, valid_index in splitter.split(values):
        predictions[valid_index] = float(np.mean(values[train_index]))
    return predictions, float(np.sqrt(np.mean((values - predictions) ** 2)))


def _linear_oof_raw(
    raw_training_frame: pd.DataFrame,
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    outcome: str,
    source_terms: list[str],
    folds: int,
    random_seed: int,
) -> tuple[np.ndarray, float]:
    """Generate OOF OLS predictions with fold-local imputation and encoding."""
    splitter = KFold(n_splits=folds, shuffle=True, random_state=random_seed)
    predictions = np.empty(len(raw_training_frame), dtype=float)
    target = pd.to_numeric(
        raw_training_frame[outcome],
        errors="raise",
    ).to_numpy(dtype=float)
    for train_index, valid_index in splitter.split(raw_training_frame):
        fold_train = raw_training_frame.iloc[train_index].copy()
        fold_valid = raw_training_frame.iloc[valid_index].copy()
        train_design, valid_design = _fold_design(
            fold_train,
            fold_valid,
            prepared,
            config,
            source_terms=source_terms,
        )
        fold_target = pd.to_numeric(
            fold_train[outcome],
            errors="raise",
        ).to_numpy(dtype=float)
        fitted = fit_ols(
            train_design.to_numpy(dtype=float),
            fold_target,
            list(train_design.columns),
            robust_covariance=None,
        )
        predictions[valid_index] = predict_ols(
            fitted,
            valid_design.to_numpy(dtype=float),
        ).predicted_mean
    return predictions, float(np.sqrt(np.mean((target - predictions) ** 2)))


def _regularized_nested_cv_raw(
    raw_training_frame: pd.DataFrame,
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    outcome: str,
    source_terms: list[str],
    kind: str,
    folds: int,
    random_seed: int,
) -> tuple[np.ndarray, float, float]:
    """Select regularization within outer training folds when imputation is needed."""
    splitter = KFold(n_splits=folds, shuffle=True, random_state=random_seed)
    target = pd.to_numeric(
        raw_training_frame[outcome],
        errors="raise",
    ).to_numpy(dtype=float)
    predictions = np.empty(target.size, dtype=float)
    selected_alphas: list[float] = []
    for train_index, valid_index in splitter.split(raw_training_frame):
        fold_train = raw_training_frame.iloc[train_index].copy()
        fold_valid = raw_training_frame.iloc[valid_index].copy()
        train_design, valid_design = _fold_design(
            fold_train,
            fold_valid,
            prepared,
            config,
            source_terms=source_terms,
        )
        fold_target = pd.to_numeric(
            fold_train[outcome],
            errors="raise",
        ).to_numpy(dtype=float)
        inner_folds = _safe_folds(
            min(folds, len(fold_target) - 1),
            len(fold_target),
        )
        fitted = fit_regularized(
            train_design.to_numpy(dtype=float),
            fold_target,
            list(train_design.columns),
            kind=kind,
            alphas=config["models"]["regularization_alphas"],
            cv_folds=inner_folds,
            random_seed=random_seed,
        )
        predictions[valid_index] = predict_regularized(
            fitted,
            valid_design.to_numpy(dtype=float),
        )
        selected_alphas.append(float(fitted.selected_alpha))
    counts = {
        alpha: selected_alphas.count(alpha) for alpha in sorted(set(selected_alphas))
    }
    chosen = min(counts, key=lambda alpha: (-counts[alpha], alpha))
    return (
        predictions,
        float(np.sqrt(np.mean((target - predictions) ** 2))),
        float(chosen),
    )


def _binary_oof_raw(
    raw_training_frame: pd.DataFrame,
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    outcome: str,
    source_terms: list[str],
    zero: Any,
    one: Any,
    folds: int,
    random_seed: int,
    threshold: float,
) -> tuple[np.ndarray, dict[str, float]]:
    splitter = StratifiedKFold(
        n_splits=folds,
        shuffle=True,
        random_state=random_seed,
    )
    encoded = _encode_binary(raw_training_frame[outcome].to_numpy(), zero, one)
    probabilities = np.empty(encoded.size, dtype=float)
    for train_index, valid_index in splitter.split(raw_training_frame, encoded):
        fold_train = raw_training_frame.iloc[train_index].copy()
        fold_valid = raw_training_frame.iloc[valid_index].copy()
        train_design, valid_design = _fold_design(
            fold_train,
            fold_valid,
            prepared,
            config,
            source_terms=source_terms,
        )
        train_outcome = _encode_binary(
            fold_train[outcome].to_numpy(),
            zero,
            one,
        )
        fitted = fit_logistic(
            train_design.to_numpy(dtype=float),
            train_outcome,
            list(train_design.columns),
        )
        probabilities[valid_index] = predict_logistic(
            fitted,
            valid_design.to_numpy(dtype=float),
        )
    metrics = evaluate_binary(encoded, probabilities, threshold=threshold)
    return probabilities, {
        "accuracy": metrics.accuracy,
        "precision": metrics.precision,
        "recall": metrics.recall,
        "f1": metrics.f1,
        "roc_auc": metrics.roc_auc,
        "brier_score": metrics.brier_score,
    }


def _binary_baseline_oof(
    outcome: np.ndarray,
    *,
    folds: int,
    random_seed: int,
    threshold: float,
) -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Fit majority-class and event-rate baselines inside every training fold."""
    encoded = np.asarray(outcome, dtype=int)
    splitter = StratifiedKFold(
        n_splits=folds,
        shuffle=True,
        random_state=random_seed,
    )
    majority = np.empty(encoded.size, dtype=float)
    event_rate = np.empty(encoded.size, dtype=float)
    for train_index, valid_index in splitter.split(encoded, encoded):
        fold_rate = float(np.mean(encoded[train_index]))
        event_rate[valid_index] = fold_rate
        majority[valid_index] = 1.0 if fold_rate >= 0.5 else 0.0
    metrics = evaluate_binary(encoded, event_rate, threshold=threshold)
    return majority, event_rate, {
        "accuracy": metrics.accuracy,
        "precision": metrics.precision,
        "recall": metrics.recall,
        "f1": metrics.f1,
        "roc_auc": metrics.roc_auc,
        "brier_score": metrics.brier_score,
    }


def _fold_design(
    fold_train: pd.DataFrame,
    fold_valid: pd.DataFrame,
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    *,
    source_terms: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    categorical = [
        term
        for term in source_terms
        if prepared.spec_map[term].variable_type
        in {VariableType.BINARY, VariableType.NOMINAL, VariableType.ORDINAL}
    ]
    processor = MissingValueProcessor(
        strategy=str(config["missing"]["strategy"]),
        group_column=config["missing"].get("group_column"),
        user_values=config["missing"].get("user_values"),
    )
    train, _ = processor.fit_transform(
        fold_train,
        columns=source_terms,
        categorical=categorical,
    )
    valid, _ = processor.transform(fold_valid, columns=source_terms)
    if len(train) != len(fold_train) or len(valid) != len(fold_valid):
        raise ValueError(
            "Complete-case preprocessing changes fold row counts; use a "
            "pre-specified imputation strategy for cross-validation."
        )
    train, valid = _transform_frames(
        train,
        valid,
        config["analysis"]["transformations"],
        source_terms,
    )
    train_design, references = build_design_matrix(
        train,
        specs=prepared.spec_map,
        columns=source_terms,
        polynomial_terms=config["analysis"]["polynomial_terms"],
    )
    valid_design, _ = build_design_matrix(
        valid,
        specs=prepared.spec_map,
        columns=source_terms,
        reference_levels=references,
        polynomial_terms=config["analysis"]["polynomial_terms"],
    )
    return _add_interactions(
        train_design,
        valid_design,
        config["analysis"]["interactions"],
        source_terms,
    )


def _safe_folds(requested: int, observations: int) -> int:
    folds = min(int(requested), int(observations))
    if folds < 2:
        raise ValueError("Cross-validation requires at least two folds.")
    return folds


def _safe_stratified_folds(requested: int, outcome: np.ndarray) -> int:
    counts = np.bincount(np.asarray(outcome, dtype=int), minlength=2)
    folds = min(int(requested), int(np.min(counts)))
    if folds < 2:
        raise ValueError("Stratified validation requires two observations per class.")
    return folds


def _robust_covariance(config: dict[str, Any]) -> str | None:
    value = str(config["validation"]["robust_standard_errors"])
    return None if value == "none" else value.upper()


__all__ = [
    "_regression_split",
    "_full_regression_data",
    "_transform_frames",
    "_add_interactions",
    "_encoded_columns",
    "_continuous_oof",
    "_mean_baseline_oof",
    "_linear_oof_raw",
    "_regularized_nested_cv_raw",
    "_binary_oof_raw",
    "_binary_baseline_oof",
    "_fold_design",
    "_safe_folds",
    "_safe_stratified_folds",
    "_robust_covariance",
]
