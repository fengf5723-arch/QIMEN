"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any

import numpy as np

from .._workflow_context import WorkflowContext
from .._workflow_inputs import PreparedStatisticsData
from ..bootstrap import bootstrap_regression_coefficients
from ..comparison import continuous_metrics
from ..diagnostics import component_residuals, diagnose_linear_model
from ..linear_regression import fit_ols, predict_ols
from ..multicollinearity import diagnose_multicollinearity
from ..regularization import fit_regularized, predict_regularized
from ..selection import select_primary_model


from .contracts import StatisticsEvidence
from .common import *  # noqa: F403
from .data import *  # noqa: F403
from .evidence import *  # noqa: F403
from .posthoc import *  # noqa: F403
from .robustness import *  # noqa: F403


def _linear_relationship(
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
        stratify=False,
    )
    x_train, y_train = split["x_train"], split["y_train"]
    x_evaluation, y_evaluation = split["x_evaluation"], split["y_evaluation"]
    feature_names = split["feature_names"]
    folds = _safe_folds(
        int(config["validation"]["cross_validation_folds"]),
        len(y_train),
    )
    seed = int(config["validation"]["random_seed"])
    robust_type = _robust_covariance(config)

    ols_train = fit_ols(
        x_train,
        y_train,
        feature_names,
        robust_covariance=robust_type,
    )
    ols_oof, ols_cv_rmse = _linear_oof_raw(
        split["raw_training_frame"],
        prepared,
        config,
        outcome=outcome_name,
        source_terms=source_terms,
        folds=folds,
        random_seed=seed,
    )
    baseline_oof, baseline_cv_rmse = _mean_baseline_oof(
        y_train,
        folds=folds,
        random_seed=seed,
    )
    evaluation_size = y_evaluation.size if x_evaluation.size else y_train.size
    evaluation_predictions: dict[str, np.ndarray] = {
        "mean_baseline": (
            np.full(evaluation_size, float(np.mean(y_train)))
            if x_evaluation.size
            else baseline_oof
        ),
        "linear_regression": (
            np.asarray(predict_ols(ols_train, x_evaluation).predicted_mean)
            if x_evaluation.size
            else ols_oof
        ),
    }
    model_rows: list[dict[str, Any]] = []
    baseline_metrics = continuous_metrics(
        y_evaluation if x_evaluation.size else y_train,
        evaluation_predictions["mean_baseline"],
    )
    model_rows.append(
        _continuous_model_row(
            "mean_baseline",
            baseline_metrics,
            cv_rmse=baseline_cv_rmse,
            parameter_count=1,
            role="baseline",
            evaluation_split=split["evaluation_split"],
        )
    )
    ols_metrics = continuous_metrics(
        y_evaluation if x_evaluation.size else y_train,
        evaluation_predictions["linear_regression"],
    )
    model_rows.append(
        _continuous_model_row(
            "linear_regression",
            ols_metrics,
            cv_rmse=ols_cv_rmse,
            parameter_count=ols_train.parameter_count,
            role="candidate",
            evaluation_split=split["evaluation_split"],
            aic=ols_train.aic,
            bic=ols_train.bic,
        )
    )

    regularized: dict[str, Any] = {}
    regularization_path_rows: list[dict[str, Any]] = []
    for kind in ("ridge", "lasso"):
        if kind not in config["models"]["candidates"]:
            continue
        regularized_oof, nested_rmse, outer_alpha = _regularized_nested_cv_raw(
            split["raw_training_frame"],
            prepared,
            config,
            outcome=outcome_name,
            source_terms=source_terms,
            kind=kind,
            folds=folds,
            random_seed=seed,
        )
        result = fit_regularized(
            x_train,
            y_train,
            feature_names,
            kind=kind,
            alphas=config["models"]["regularization_alphas"],
            cv_folds=folds,
            random_seed=seed,
        )
        path_result = result
        selected_cv_rmse = nested_rmse
        regularized[kind] = result
        prediction = (
            predict_regularized(result, x_evaluation)
            if x_evaluation.size
            else regularized_oof
        )
        evaluation_predictions[kind] = prediction
        metrics = continuous_metrics(
            y_evaluation if x_evaluation.size else y_train,
            prediction,
        )
        model_rows.append(
            _continuous_model_row(
                kind,
                metrics,
                cv_rmse=selected_cv_rmse,
                parameter_count=int(np.count_nonzero(result.coefficients)) + 1,
                role="candidate",
                evaluation_split=split["evaluation_split"],
                selected_alpha=result.selected_alpha,
            )
        )
        model_rows[-1]["outer_cv_selected_alpha_mode"] = outer_alpha
        for alpha_index, alpha in enumerate(path_result.alphas):
            for term_index, term in enumerate(feature_names):
                regularization_path_rows.append(
                    {
                        "model": kind,
                        "alpha": float(alpha),
                        "term": term,
                        "coefficient": float(
                            path_result.coefficient_path[alpha_index, term_index]
                        ),
                        "selected": bool(np.isclose(alpha, result.selected_alpha)),
                    }
                )

    candidate_names = set(config["models"]["candidates"])
    selectable = [
        row
        for row in model_rows
        if row["model"] in candidate_names and row["role"] == "candidate"
    ]
    if not selectable:
        raise ValueError("No configured continuous candidate model was executed.")
    selection = select_primary_model(
        selectable,
        objective=str(config["task"]["objective"]),
        configured=config["models"].get("selected"),
    )
    selected_model = str(selection["selected_model"])

    full_design, full_target, full_names = _full_regression_data(
        prepared,
        config,
        outcome=outcome_name,
        source_terms=source_terms,
        binary=False,
    )
    full_ols = fit_ols(
        full_design,
        full_target,
        full_names,
        robust_covariance=robust_type,
    )
    diagnostics = diagnose_linear_model(
        full_ols,
        alpha=float(config["hypotheses"]["alpha"]),
    )
    partial_residuals = component_residuals(full_ols)
    diagnostic_payload = {
        **diagnostics.to_dict(),
        "fitted_values": full_ols.fitted_values.tolist(),
        "residuals": full_ols.residuals.tolist(),
        "component_residuals": {
            name: values.tolist()
            for name, values in partial_residuals.items()
        },
        "component_residual_guidance": (
            "Inspect curvature jointly with mechanism and pre-specified "
            "transformations; do not add terms by mechanical significance search."
        ),
    }
    diagnostic_rows = _diagnostic_rows(diagnostic_payload, model="linear_regression")
    ols_coefficient_rows = _linear_coefficient_rows(full_ols)
    coefficient_rows = list(ols_coefficient_rows)
    if selected_model in regularized:
        evaluation_regularized = regularized[selected_model]
        selected_regularized = fit_regularized(
            full_design,
            full_target,
            full_names,
            kind=selected_model,
            alphas=[evaluation_regularized.selected_alpha],
            cv_folds=_safe_folds(folds, len(full_target)),
            random_seed=seed,
        )
        selected_rows = [
            {
                "term": "intercept",
                "estimate": selected_regularized.intercept,
                "standard_error": None,
                "statistic": None,
                "p_value": None,
                "ci_lower": None,
                "ci_upper": None,
                "confidence": None,
                "selected_alpha": selected_regularized.selected_alpha,
                "source_model": selected_model,
                "inference_available": False,
                "fit_sample_size": int(len(full_target)),
                "refit_after_validation": True,
                "alpha_source": "training_nested_cross_validation",
            },
            *[
                {
                    "term": term,
                    "estimate": float(selected_regularized.coefficients[index]),
                    "standard_error": None,
                    "statistic": None,
                    "p_value": None,
                    "ci_lower": None,
                    "ci_upper": None,
                    "confidence": None,
                    "selected_alpha": selected_regularized.selected_alpha,
                    "source_model": selected_model,
                    "inference_available": False,
                    "fit_sample_size": int(len(full_target)),
                    "refit_after_validation": True,
                    "alpha_source": "training_nested_cross_validation",
                }
                for index, term in enumerate(full_names)
            ],
        ]
        coefficient_rows = [*selected_rows, *ols_coefficient_rows]
        diagnostic_payload["selected_model_diagnostics"] = (
            "Prediction evidence is out-of-fold/holdout; residual and inferential "
            "diagnostics below belong to the full-data OLS comparator. The selected "
            "regularized alpha was chosen without the holdout and then refitted on "
            "the full analysis sample after validation."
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
    maximum_vif = _finite_max(multicollinearity.vif)
    diagnostic_payload.update(
        {
            "maximum_vif": maximum_vif,
            "condition_number": multicollinearity.condition_number,
            "near_linear_dependence": (
                multicollinearity.near_linear_dependence
            ),
            "multicollinearity_warnings": list(
                multicollinearity.warnings
            ),
        }
    )

    bootstrap = bootstrap_regression_coefficients(
        full_design,
        full_target,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        confidence=1 - float(config["hypotheses"]["alpha"]),
        random_seed=seed,
    )
    bootstrap_names = ["intercept", *full_names]
    bootstrap_rows = [
        {
            "statistic": "regression_coefficient",
            "term": name,
            "estimate": float(bootstrap.estimate[index]),
            "ci_lower": float(bootstrap.lower[index]),
            "ci_upper": float(bootstrap.upper[index]),
            "confidence": bootstrap.confidence,
            "iterations": bootstrap.iterations,
            "successful_iterations": bootstrap.successful_iterations,
            "resampling_unit": bootstrap.resampling_unit,
        }
        for index, name in enumerate(bootstrap_names)
    ]
    bootstrap_values = _regression_bootstrap_draws(
        full_design,
        full_target,
        iterations=int(config["validation"]["bootstrap_iterations"]),
        random_seed=seed,
        coefficient_index=min(1, full_design.shape[1]),
    )

    hypothesis_rows = _coefficient_hypotheses(
        ols_coefficient_rows,
        prepared=prepared,
        config=config,
        source_model="linear_regression",
    )
    effect_rows = [
        {
            "effect": "standardized_coefficient",
            "term": term,
            "estimate": float(value),
            "source_model": "linear_regression",
            "interpretation": "standard-deviation change in outcome per predictor SD",
        }
        for term, value in full_ols.standardized_coefficients.items()
    ]
    effect_rows.append(
        {
            "effect": "r_squared",
            "term": "model",
            "estimate": full_ols.r_squared,
            "source_model": "linear_regression",
            "interpretation": "sample variance proportion, not causal importance",
        }
    )
    selected_row = _model_row(model_rows, selected_model)
    predictions = _prediction_rows(
        y_evaluation if x_evaluation.size else y_train,
        evaluation_predictions,
        split=split["evaluation_split"],
    )
    method_warnings = _warning_rows(
        [
            *diagnostics.warnings,
            *multicollinearity.warnings,
            *[
                warning
                for result in regularized.values()
                for warning in result.warnings
            ],
        ],
        code_prefix="LINEAR_DIAGNOSTIC",
        category="regression_diagnostics",
    )
    robustness = {
        "holdout_or_oof_split": split["evaluation_split"],
        "cross_validation_folds": folds,
        "ols_cv_rmse": ols_cv_rmse,
        "robust_covariance": robust_type,
        "bootstrap_iterations": bootstrap.iterations,
        "regularized_candidates": {
            name: {
                "selected_alpha": result.selected_alpha,
                "cv_rmse": float(
                    _model_row(model_rows, name)["cv_rmse"]
                ),
            }
            for name, result in regularized.items()
        },
        "influential_rows_retained": diagnostics.influential_rows,
        "automatic_outlier_deletion": False,
        "test_set_used_for_tuning": False,
        "p_value_stepwise_selection": False,
    }
    return StatisticsEvidence(
        task_type="linear_relationship",
        selected_model=selected_model,
        baseline_type="mean_baseline",
        estimation_method=(
            "ordinary_least_squares"
            if selected_model == "linear_regression"
            else f"standardized_{selected_model}_training_fold_cv"
        ),
        decision_reason=str(selection["decision_reason"]),
        coefficient_rows=coefficient_rows,
        diagnostic_rows=diagnostic_rows,
        diagnostic_payload=diagnostic_payload,
        model_comparison_rows=model_rows,
        hypothesis_rows=hypothesis_rows,
        effect_size_rows=effect_rows,
        primary_results={
            "selected_model": selected_model,
            "metrics": _metric_payload(selected_row),
            "ols_inference": {
                "r_squared": full_ols.r_squared,
                "adjusted_r_squared": full_ols.adjusted_r_squared,
                "aic": full_ols.aic,
                "bic": full_ols.bic,
                "robust_covariance": robust_type,
            },
            "coefficient_evidence": (
                "Selected regularized coefficients have no fabricated p-values or "
                "confidence intervals; OLS rows are an explicitly labelled "
                "inferential comparator."
                if selected_model in regularized
                else "OLS coefficient, robust-inference, and bootstrap evidence."
            ),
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
        regularization_path_rows=regularization_path_rows,
        prediction_rows=predictions,
        bootstrap_rows=bootstrap_rows,
        bootstrap_values=bootstrap_values,
        warnings=method_warnings,
    )
