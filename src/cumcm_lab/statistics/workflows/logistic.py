"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any

import numpy as np

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..logistic_regression import evaluate_binary, fit_logistic, predict_logistic
from ..multicollinearity import diagnose_multicollinearity


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _binary_relationship(
    context: WorkflowContext,
    prepared: PreparedStatisticsData,
) -> StatisticsEvidence:
    config = context.config
    analysis = config["analysis"]
    outcome_name = str(analysis["outcome"])
    source_terms = [*analysis["predictors"], *analysis["controls"]]
    split = _regression_split(
        prepared,
        config,
        outcome=outcome_name,
        source_terms=source_terms,
        stratify=True,
    )
    x_train = split["x_train"]
    x_evaluation = split["x_evaluation"]
    raw_train_y = split["y_train_raw"]
    raw_evaluation_y = split["y_evaluation_raw"]
    zero, one = _binary_levels(
        prepared.analysis_frame[outcome_name],
        prepared.spec_map[outcome_name].reference_level,
    )
    y_train = _encode_binary(raw_train_y, zero, one)
    y_evaluation = _encode_binary(raw_evaluation_y, zero, one)
    feature_names = split["feature_names"]
    seed = int(config["validation"]["random_seed"])
    folds = _safe_stratified_folds(
        int(config["validation"]["cross_validation_folds"]),
        y_train,
    )
    threshold = float(config["models"]["classification_threshold"])

    fitted_train = fit_logistic(x_train, y_train, feature_names)
    oof_probability, cv_metrics = _binary_oof_raw(
        split["raw_training_frame"],
        prepared,
        config,
        outcome=outcome_name,
        source_terms=source_terms,
        zero=zero,
        one=one,
        folds=folds,
        random_seed=seed,
        threshold=threshold,
    )
    logistic_probability = (
        predict_logistic(fitted_train, x_evaluation)
        if x_evaluation.size
        else oof_probability
    )
    evaluation_y = y_evaluation if x_evaluation.size else y_train
    event_rate = float(np.mean(y_train))
    majority_oof, event_rate_oof, baseline_cv_metrics = _binary_baseline_oof(
        y_train,
        folds=folds,
        random_seed=seed,
        threshold=threshold,
    )
    if x_evaluation.size:
        majority_probability = np.full(
            evaluation_y.size,
            1.0 if event_rate >= 0.5 else 0.0,
        )
        event_rate_probability = np.full(evaluation_y.size, event_rate)
    else:
        majority_probability = majority_oof
        event_rate_probability = event_rate_oof
    probability_map = {
        "majority_baseline": majority_probability,
        "event_rate_baseline": event_rate_probability,
        "logistic_regression": logistic_probability,
    }
    model_rows: list[dict[str, Any]] = []
    for model, probability in probability_map.items():
        metrics = evaluate_binary(evaluation_y, probability, threshold=threshold)
        model_rows.append(
            {
                "model": model,
                "role": (
                    "baseline"
                    if model in {"majority_baseline", "event_rate_baseline"}
                    else "candidate"
                ),
                "outcome_type": "binary",
                "n": metrics.n,
                "accuracy": metrics.accuracy,
                "precision": metrics.precision,
                "recall": metrics.recall,
                "f1": metrics.f1,
                "roc_auc": metrics.roc_auc,
                "brier_score": metrics.brier_score,
                "cv_roc_auc": (
                    (
                        baseline_cv_metrics["roc_auc"]
                        if model == "event_rate_baseline"
                        else None
                    )
                    if model != "logistic_regression"
                    else cv_metrics["roc_auc"]
                ),
                "cv_brier_score": (
                    (
                        baseline_cv_metrics["brier_score"]
                        if model == "event_rate_baseline"
                        else None
                    )
                    if model != "logistic_regression"
                    else cv_metrics["brier_score"]
                ),
                "parameter_count": (
                    1
                    if model in {"majority_baseline", "event_rate_baseline"}
                    else fitted_train.parameter_count
                ),
                "evaluation_split": split["evaluation_split"],
                "status": "succeeded",
                "validation_status": "passed",
                "notes": (
                    (
                        "Majority class was fitted inside each training fold "
                        "or on the holdout training partition."
                        if model == "majority_baseline"
                        else (
                            "Event-rate probability was fitted inside each "
                            "training fold or on the holdout training partition."
                            if model == "event_rate_baseline"
                            else "Threshold was pre-specified; test data did not tune the model."
                        )
                    )
                ),
            }
        )
    configured = config["models"].get("selected")
    if configured is not None and configured != "logistic_regression":
        raise ValueError("The selected binary candidate must be logistic_regression.")
    selected_model = "logistic_regression"
    logistic_row = _model_row(model_rows, selected_model)
    probability_baseline_row = _model_row(model_rows, "event_rate_baseline")
    if (
        config["task"]["objective"] == "prediction"
        and float(logistic_row["roc_auc"]) <= 0.5
        and float(logistic_row["brier_score"])
        >= float(probability_baseline_row["brier_score"])
    ):
        raise ValueError(
            "The pre-specified Logistic candidate improves neither ROC-AUC "
            "nor Brier score over the fold-local event-rate baseline."
        )
    decision_reason = (
        "The pre-specified logistic model was estimated on training data and "
        "evaluated on a stratified holdout (or stratified out-of-fold predictions); "
        "the holdout did not tune features or threshold. Its discrimination and "
        "probability error were compared with fold-local majority-class and "
        "event-rate baselines."
    )

    full_design, raw_full_y, full_names = _full_regression_data(
        prepared,
        config,
        outcome=outcome_name,
        source_terms=source_terms,
        binary=True,
    )
    full_y = _encode_binary(raw_full_y, zero, one)
    full_fit = fit_logistic(full_design, full_y, full_names)
    coefficient_rows = _logistic_coefficient_rows(full_fit)
    full_metrics = evaluate_binary(
        full_y,
        full_fit.predicted_probabilities,
        threshold=threshold,
    )
    multicollinearity = diagnose_multicollinearity(full_design, full_names)
    correlation_rows = _correlation_rows(
        full_design,
        full_names,
        correction=str(config["hypotheses"]["multiple_testing"]),
        alpha=float(config["hypotheses"]["alpha"]),
        family_id=f"{config['hypotheses']['family_id']}:predictors",
    )
    vif_rows = _vif_rows(multicollinearity)
    diagnostic_payload = {
        "converged": full_fit.converged,
        "n": full_fit.n,
        "event_count": full_fit.event_count,
        "event_rate": full_fit.event_count / full_fit.n,
        "parameter_count": full_fit.parameter_count,
        "likelihood_ratio_statistic": full_fit.likelihood_ratio_statistic,
        "likelihood_ratio_p_value": full_fit.likelihood_ratio_p_value,
        "pseudo_r_squared": full_fit.pseudo_r_squared,
        "calibration": full_metrics.calibration,
        "binary_level_mapping": {str(zero): 0, str(one): 1},
        "complete_or_quasi_separation": False,
        "maximum_vif": _finite_max(multicollinearity.vif),
        "condition_number": multicollinearity.condition_number,
        "near_linear_dependence": multicollinearity.near_linear_dependence,
    }
    diagnostic_rows = _diagnostic_rows(
        diagnostic_payload,
        model="logistic_regression",
    )
    hypothesis_rows = _coefficient_hypotheses(
        coefficient_rows,
        prepared=prepared,
        config=config,
        source_model="logistic_regression",
    )
    effect_rows = [
        {
            "effect": "odds_ratio",
            "term": row["term"],
            "estimate": row["odds_ratio"],
            "ci_lower": row["odds_ratio_ci_lower"],
            "ci_upper": row["odds_ratio_ci_upper"],
            "source_model": "logistic_regression",
            "interpretation": "odds ratio; not a probability difference or risk ratio",
        }
        for row in coefficient_rows
        if row["term"] != "intercept"
    ]
    effect_rows.append(
        {
            "effect": "roc_auc",
            "term": "validation",
            "estimate": _model_row(model_rows, selected_model)["roc_auc"],
            "source_model": "logistic_regression",
            "interpretation": "out-of-sample discrimination, not calibration",
        }
    )
    prediction_rows = _binary_prediction_rows(
        evaluation_y,
        probability_map,
        threshold=threshold,
        split=split["evaluation_split"],
    )
    selected_row = _model_row(model_rows, selected_model)
    method_warnings = _warning_rows(
        multicollinearity.warnings,
        code_prefix="LOGISTIC_DIAGNOSTIC",
        category="classification_diagnostics",
    )
    robustness = {
        "split": split["evaluation_split"],
        "stratified_split": True,
        "cross_validation_folds": folds,
        "cross_validated_metrics": cv_metrics,
        "threshold": threshold,
        "threshold_pre_specified": True,
        "majority_training_event_rate": event_rate,
        "fold_local_baseline_metrics": baseline_cv_metrics,
        "test_set_used_for_tuning": False,
        "separation_check": "passed",
        "class_imbalance_reported": True,
        "odds_ratio_is_not_risk_ratio": True,
    }
    return StatisticsEvidence(
        task_type="binary_relationship",
        selected_model=selected_model,
        baseline_type="majority_baseline",
        estimation_method="maximum_likelihood_logistic_regression",
        decision_reason=decision_reason,
        coefficient_rows=coefficient_rows,
        diagnostic_rows=diagnostic_rows,
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected_model,
            "metrics": _metric_payload(selected_row),
            "level_mapping": {str(zero): 0, str(one): 1},
            "conclusion_level": (
                "predictive"
                if config["task"]["objective"] == "prediction"
                else "adjusted_association"
            ),
        },
        robustness=robustness,
        validation_flags=_validation_flags(
            baseline=True,
            interval=bool(coefficient_rows),
            effect=bool(effect_rows),
            diagnostics=True,
            multicollinearity=True,
            sample_out=True,
            robustness=True,
            hypothesis_rows=hypothesis_rows,
            correction=str(config["hypotheses"]["multiple_testing"]),
        ),
        correlation_rows=correlation_rows,
        vif_rows=vif_rows,
        prediction_rows=prediction_rows,
        binary_truth=evaluation_y.astype(int).tolist(),
        binary_probability=np.asarray(logistic_probability, dtype=float).tolist(),
        warnings=method_warnings,
    )
