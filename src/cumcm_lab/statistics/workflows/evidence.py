"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import stats

from .._workflow_context import clean_json
from .._workflow_inputs import PreparedStatisticsData
from ..anova import AnovaResult
from ..correlations import correlation_matrix
from ..multiple_testing import adjust_pvalues
from ..types import Alternative, HypothesisTestResult


from .common import _finite_max


def _linear_coefficient_rows(fitted: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in fitted.coefficients:
        robust_interval = item.robust_confidence_interval
        conventional = item.confidence_interval
        rows.append(
            {
                "term": item.name,
                "estimate": item.estimate,
                "standard_error": item.standard_error,
                "statistic": item.statistic,
                "p_value": item.p_value,
                "ci_lower": conventional.lower,
                "ci_upper": conventional.upper,
                "confidence": conventional.confidence,
                "robust_standard_error": item.robust_standard_error,
                "robust_statistic": item.robust_statistic,
                "robust_p_value": item.robust_p_value,
                "robust_ci_lower": (
                    robust_interval.lower if robust_interval is not None else None
                ),
                "robust_ci_upper": (
                    robust_interval.upper if robust_interval is not None else None
                ),
                "robust_covariance": fitted.robust_covariance,
                "degrees_of_freedom": fitted.degrees_of_freedom_residual,
                "test_distribution": "t",
                "standardized_estimate": fitted.standardized_coefficients.get(item.name),
                "source_model": "linear_regression",
            }
        )
    return rows


def _logistic_coefficient_rows(fitted: Any) -> list[dict[str, Any]]:
    return [
        {
            "term": item.name,
            "estimate": item.estimate,
            "standard_error": item.standard_error,
            "statistic": item.z_statistic,
            "p_value": item.p_value,
            "ci_lower": item.confidence_interval.lower,
            "ci_upper": item.confidence_interval.upper,
            "confidence": item.confidence_interval.confidence,
            "odds_ratio": item.odds_ratio,
            "odds_ratio_ci_lower": item.odds_ratio_confidence_interval.lower,
            "odds_ratio_ci_upper": item.odds_ratio_confidence_interval.upper,
            "degrees_of_freedom": None,
            "test_distribution": "normal",
            "source_model": "logistic_regression",
        }
        for item in fitted.coefficients
    ]


def _coefficient_hypotheses(
    coefficient_rows: list[dict[str, Any]],
    *,
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
    source_model: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    terms = [row for row in coefficient_rows if row["term"] != "intercept"]
    applicable = [
        item
        for item in prepared.hypotheses
        if item.primary_test == source_model or item.fallback_test == source_model
    ]
    if any(item.term is None for item in applicable):
        missing = [
            item.hypothesis_id for item in applicable if item.term is None
        ]
        raise ValueError(
            "Regression hypotheses require explicit coefficient terms: "
            + ", ".join(missing)
        )
    by_term = {str(item.term): item for item in applicable}
    if len(by_term) != len(applicable):
        raise ValueError(
            "Multiple registered hypotheses target the same coefficient term."
        )
    available_terms = {str(item["term"]) for item in terms}
    unknown_terms = sorted(set(by_term) - available_terms)
    if unknown_terms:
        raise ValueError(
            "Registered coefficient hypothesis target(s) were not estimated: "
            + ", ".join(unknown_terms)
        )
    for coefficient in terms:
        hypothesis = by_term.get(str(coefficient["term"]))
        statistic = (
            coefficient.get("robust_statistic")
            if coefficient.get("robust_statistic") is not None
            else coefficient["statistic"]
        )
        alternative = (
            hypothesis.alternative.value
            if hypothesis is not None
            else "two-sided"
        )
        raw_p = _directional_p_value(
            float(statistic),
            alternative=alternative,
            degrees_of_freedom=coefficient.get("degrees_of_freedom"),
        )
        rows.append(
            {
                "hypothesis_id": (
                    hypothesis.hypothesis_id
                    if hypothesis is not None
                    else None
                ),
                "evidence_id": (
                    hypothesis.hypothesis_id
                    if hypothesis is not None
                    else f"UNREGISTERED:{coefficient['term']}"
                ),
                "test": source_model,
                "term": coefficient["term"],
                "statistic": statistic,
                "p_value": float(raw_p),
                "alternative": alternative,
                "alpha": (
                    hypothesis.alpha
                    if hypothesis is not None
                    else float(config["hypotheses"]["alpha"])
                ),
                "estimate": coefficient["estimate"],
                "ci_lower": (
                    coefficient.get("robust_ci_lower")
                    if coefficient.get("robust_ci_lower") is not None
                    else coefficient["ci_lower"]
                ),
                "ci_upper": (
                    coefficient.get("robust_ci_upper")
                    if coefficient.get("robust_ci_upper") is not None
                    else coefficient["ci_upper"]
                ),
                "prespecified": (
                    hypothesis.prespecified
                    if hypothesis is not None
                    else False
                ),
                "declared_effect_size": (
                    hypothesis.effect_size
                    if hypothesis is not None
                    else None
                ),
                "method_role": (
                    (
                        "primary"
                        if hypothesis.primary_test == source_model
                        else "fallback"
                    )
                    if hypothesis is not None
                    else "coefficient_report"
                ),
                "multiplicity_role": (
                    (
                        "primary"
                        if hypothesis.primary_test == source_model
                        else "robustness"
                    )
                    if hypothesis is not None
                    else "exploratory"
                ),
                "note": (
                    None
                    if hypothesis is not None
                    else "Coefficient reported completely; no hypothesis was fabricated."
                ),
            }
        )
    return _adjust_hypothesis_rows(rows, config)


def _anova_hypothesis_rows(
    results: dict[str, AnovaResult],
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    tests = [
        (
            name,
            HypothesisTestResult(
                test=name,
                statistic=result.statistic,
                p_value=result.p_value,
                alternative="two-sided",
                n=sum(item.n for item in result.group_statistics),
                degrees_of_freedom=result.degrees_of_freedom,
                effect_size=result.effect_size,
                effect_size_name=result.effect_size_name,
                warnings=list(result.warnings),
            ),
        )
        for name, result in results.items()
    ]
    return _test_hypothesis_rows(tests, prepared, config)


def _test_hypothesis_rows(
    tests: Sequence[tuple[str, HypothesisTestResult]],
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, result in tests:
        matches = [
            item
            for item in prepared.hypotheses
            if item.primary_test == name or item.fallback_test == name
        ]
        if len(matches) > 1:
            raise ValueError(
                f"Multiple hypotheses target {name!r}; split them into "
                "separate configured analyses with explicit targets."
            )
        match = matches[0] if matches else None
        hypothesis = (
            match
            if match is not None
            else (
                prepared.hypotheses[0]
                if len(prepared.hypotheses) == 1
                else None
            )
        )
        interval = result.confidence_interval
        if match is not None and match.primary_test == name:
            method_role = "primary"
            multiplicity_role = "primary"
        elif match is not None and match.fallback_test == name:
            method_role = "fallback"
            multiplicity_role = "robustness"
        else:
            method_role = "robustness"
            multiplicity_role = "robustness"
        rows.append(
            {
                "hypothesis_id": (
                    hypothesis.hypothesis_id
                    if hypothesis is not None
                    else None
                ),
                "evidence_id": (
                    f"{hypothesis.hypothesis_id}:{name}"
                    if hypothesis is not None
                    else f"UNREGISTERED:{name}"
                ),
                "test": name,
                "method_role": method_role,
                "multiplicity_role": multiplicity_role,
                "statistic": result.statistic,
                "p_value": result.p_value,
                "alternative": result.alternative,
                "alpha": (
                    hypothesis.alpha
                    if hypothesis is not None
                    else float(config["hypotheses"]["alpha"])
                ),
                "degrees_of_freedom": result.degrees_of_freedom,
                "estimate": result.estimate,
                "ci_lower": interval.lower if interval else None,
                "ci_upper": interval.upper if interval else None,
                "effect_size": result.effect_size,
                "effect_size_name": result.effect_size_name,
                "prespecified": (
                    hypothesis.prespecified
                    if match is not None
                    else False
                ),
                "declared_effect_size": (
                    hypothesis.effect_size
                    if match is not None
                    else None
                ),
            }
        )
    return _adjust_hypothesis_rows(rows, config)


def _adjust_hypothesis_rows(
    rows: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    if not rows:
        return rows
    correction = str(config["hypotheses"]["multiple_testing"])
    active_indices = [
        index
        for index, row in enumerate(rows)
        if row.get("multiplicity_role", "primary") in {"primary", "posthoc"}
        and row.get("p_value") is not None
    ]
    if active_indices:
        adjusted = adjust_pvalues(
            [float(rows[index]["p_value"]) for index in active_indices],
            method=correction,
            alpha=float(config["hypotheses"]["alpha"]),
            family_id=str(config["hypotheses"]["family_id"]),
        )
        for position, index in enumerate(active_indices):
            row = rows[index]
            row["adjusted_p_value"] = float(
                adjusted.adjusted_p_values[position]
            )
            row["rejected"] = bool(adjusted.rejected[position])
            row["multiple_testing_method"] = adjusted.method
            row["family_id"] = adjusted.family_id
    default_alpha = float(config["hypotheses"].get("alpha", 0.05))
    for index, row in enumerate(rows):
        if index not in active_indices:
            row["adjusted_p_value"] = None
            row["rejected"] = bool(
                row.get("p_value") is not None
                and float(row["p_value"]) <= float(row.get("alpha", default_alpha))
            )
            row["multiple_testing_method"] = "not_a_separate_hypothesis"
            row["family_id"] = str(config["hypotheses"]["family_id"])
    return rows


def _correlation_rows(
    matrix: np.ndarray,
    names: list[str],
    *,
    correction: str,
    alpha: float,
    family_id: str,
    method: str = "pearson",
    alternative: str = "two-sided",
) -> list[dict[str, Any]]:
    if matrix.shape[1] < 2:
        return []
    result = correlation_matrix(
        matrix,
        names,
        method=method,
        alternative=alternative,
        correction=correction,
        alpha=alpha,
        family_id=family_id,
    )
    rows: list[dict[str, Any]] = []
    for left in range(len(names)):
        for right in range(left + 1, len(names)):
            rows.append(
                {
                    "first": names[left],
                    "second": names[right],
                    "method": method,
                    "alternative": alternative,
                    "coefficient": float(result.coefficients[left, right]),
                    "p_value": float(result.p_values[left, right]),
                    "adjusted_p_value": float(
                        result.adjusted_p_values[left, right]
                    ),
                    "rejected": bool(result.rejected[left, right]),
                    "n": int(result.sample_sizes[left, right]),
                    "multiple_testing_method": result.correction,
                    "family_id": result.family_id,
                }
            )
    return rows


def _vif_rows(result: Any) -> list[dict[str, Any]]:
    return [
        {
            "term": name,
            "vif": float(result.vif[index]),
            "tolerance": float(result.tolerance[index]),
            "condition_number": result.condition_number,
            "maximum_condition_index": _finite_max(result.condition_indices),
            "rank": result.rank,
            "near_linear_dependence": result.near_linear_dependence,
        }
        for index, name in enumerate(result.feature_names)
    ]


def _diagnostic_rows(
    payload: dict[str, Any],
    *,
    model: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, value in payload.items():
        if isinstance(value, (list, dict, np.ndarray)):
            continue
        rows.append(
            {
                "model": model,
                "diagnostic": key,
                "value": clean_json(value),
            }
        )
    return rows or [{"model": model, "diagnostic": "executed", "value": True}]


def _continuous_model_row(
    model: str,
    metrics: dict[str, float],
    *,
    cv_rmse: float,
    parameter_count: int,
    role: str,
    evaluation_split: str,
    aic: float | None = None,
    bic: float | None = None,
    selected_alpha: float | None = None,
) -> dict[str, Any]:
    return {
        "model": model,
        "role": role,
        "outcome_type": "continuous",
        "n": None,
        **metrics,
        "cv_rmse": cv_rmse,
        "parameter_count": parameter_count,
        "aic": aic,
        "bic": bic,
        "selected_alpha": selected_alpha,
        "evaluation_split": evaluation_split,
        "status": "succeeded",
        "validation_status": "passed",
        "diagnostic_high_risk": False,
        "notes": (
            "Cross-validation was confined to the training sample; the test set "
            "did not tune features or hyperparameters."
        ),
    }


def _test_model_row(
    name: str,
    result: HypothesisTestResult,
    *,
    diagnostic_high_risk: bool,
) -> dict[str, Any]:
    return {
        "model": name,
        "role": "candidate",
        "status": "succeeded",
        "validation_status": "passed",
        "statistic": result.statistic,
        "p_value": result.p_value,
        "effect_size": result.effect_size,
        "effect_size_name": result.effect_size_name,
        "diagnostic_high_risk": diagnostic_high_risk,
        "notes": "; ".join([*result.assumptions, *result.warnings]),
    }


def _prediction_rows(
    outcome: np.ndarray,
    predictions: dict[str, np.ndarray],
    *,
    split: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, observed in enumerate(outcome):
        for model, prediction in predictions.items():
            if len(prediction) != len(outcome):
                continue
            rows.append(
                {
                    "row": index,
                    "split": split,
                    "model": model,
                    "observed": float(observed),
                    "predicted": float(prediction[index]),
                    "residual": float(observed - prediction[index]),
                }
            )
    return rows


def _binary_prediction_rows(
    outcome: np.ndarray,
    probabilities: dict[str, np.ndarray],
    *,
    threshold: float,
    split: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, observed in enumerate(outcome):
        for model, probability in probabilities.items():
            rows.append(
                {
                    "row": index,
                    "split": split,
                    "model": model,
                    "observed": int(observed),
                    "probability": float(probability[index]),
                    "predicted_class": int(probability[index] >= threshold),
                    "threshold": threshold,
                }
            )
    return rows


def _binary_levels(
    values: pd.Series,
    reference_level: Any | None,
) -> tuple[Any, Any]:
    levels = sorted(values.dropna().unique().tolist(), key=str)
    if len(levels) != 2:
        raise ValueError("Binary outcome must have exactly two observed levels.")
    if reference_level is not None:
        if reference_level not in levels:
            raise ValueError("Binary outcome reference level is not observed.")
        zero = reference_level
        one = next(item for item in levels if item != zero)
        return zero, one
    return levels[0], levels[1]


def _encode_binary(values: Sequence[Any], zero: Any, one: Any) -> np.ndarray:
    series = pd.Series(values)
    unknown = set(series.dropna().unique()) - {zero, one}
    if unknown:
        raise ValueError(f"Binary outcome contains unknown level(s): {sorted(unknown)}")
    return series.map({zero: 0, one: 1}).to_numpy(dtype=int)


def _configured_alternative(
    prepared: PreparedStatisticsData,
    config: dict[str, Any],
) -> str:
    if prepared.hypotheses:
        return prepared.hypotheses[0].alternative.value
    value = str(config["hypotheses"]["alternative"]).replace("_", "-")
    return Alternative(value).value


def _directional_p_value(
    statistic: float,
    *,
    alternative: str,
    degrees_of_freedom: float | None,
) -> float:
    distribution = (
        stats.norm
        if degrees_of_freedom is None
        else stats.t(df=float(degrees_of_freedom))
    )
    if alternative == "two-sided":
        return float(2 * distribution.sf(abs(statistic)))
    if alternative == "greater":
        return float(distribution.sf(statistic))
    if alternative == "less":
        return float(distribution.cdf(statistic))
    raise ValueError(f"Unsupported alternative: {alternative}")


def _categorical_columns(config: dict[str, Any]) -> tuple[str, str]:
    analysis = config["analysis"]
    choices = [
        analysis.get("outcome"),
        analysis.get("group"),
        *analysis.get("predictors", []),
    ]
    names = list(dict.fromkeys(str(item) for item in choices if item))
    if len(names) < 2:
        raise ValueError(
            "A contingency/proportion task requires two configured categorical columns."
        )
    return names[0], names[1]


__all__ = [
    "_linear_coefficient_rows",
    "_logistic_coefficient_rows",
    "_coefficient_hypotheses",
    "_anova_hypothesis_rows",
    "_test_hypothesis_rows",
    "_adjust_hypothesis_rows",
    "_correlation_rows",
    "_vif_rows",
    "_diagnostic_rows",
    "_continuous_model_row",
    "_test_model_row",
    "_prediction_rows",
    "_binary_prediction_rows",
    "_binary_levels",
    "_encode_binary",
    "_configured_alternative",
    "_directional_p_value",
    "_categorical_columns",
]
