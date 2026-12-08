"""Binary logistic inference and probability-based validation metrics."""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import statsmodels.api as sm
from sklearn.calibration import calibration_curve
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from statsmodels.tools.sm_exceptions import (
    ConvergenceWarning,
    PerfectSeparationError,
    PerfectSeparationWarning,
)

from .types import (
    BinaryMetrics,
    ConfidenceInterval,
    _json_safe,
    as_numeric_matrix,
    as_numeric_vector,
)


@dataclass
class LogisticCoefficient:
    """Log-odds coefficient and corresponding odds-ratio inference."""

    name: str
    estimate: float
    standard_error: float
    z_statistic: float
    p_value: float
    confidence_interval: ConfidenceInterval
    odds_ratio: float
    odds_ratio_confidence_interval: ConfidenceInterval


@dataclass
class LogisticRegressionFit:
    """A fitted binary Logit model and serialized inferential output."""

    model: Any = field(repr=False)
    predictor_names: list[str] = field(default_factory=list)
    coefficient_names: list[str] = field(default_factory=list)
    coefficients: list[LogisticCoefficient] = field(default_factory=list)
    predicted_probabilities: np.ndarray = field(default_factory=lambda: np.empty(0))
    outcome: np.ndarray = field(default_factory=lambda: np.empty(0), repr=False)
    n: int = 0
    event_count: int = 0
    parameter_count: int = 0
    log_likelihood: float = 0.0
    null_log_likelihood: float = 0.0
    likelihood_ratio_statistic: float = 0.0
    likelihood_ratio_p_value: float = 0.0
    pseudo_r_squared: float = 0.0
    converged: bool = False
    add_intercept: bool = True
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "predictor_names": self.predictor_names,
                "coefficient_names": self.coefficient_names,
                "coefficients": [
                    {
                        "name": item.name,
                        "estimate": item.estimate,
                        "standard_error": item.standard_error,
                        "z_statistic": item.z_statistic,
                        "p_value": item.p_value,
                        "confidence_interval": item.confidence_interval.to_dict(),
                        "odds_ratio": item.odds_ratio,
                        "odds_ratio_confidence_interval": (
                            item.odds_ratio_confidence_interval.to_dict()
                        ),
                    }
                    for item in self.coefficients
                ],
                "predicted_probabilities": self.predicted_probabilities,
                "n": self.n,
                "event_count": self.event_count,
                "parameter_count": self.parameter_count,
                "log_likelihood": self.log_likelihood,
                "null_log_likelihood": self.null_log_likelihood,
                "likelihood_ratio_statistic": self.likelihood_ratio_statistic,
                "likelihood_ratio_p_value": self.likelihood_ratio_p_value,
                "pseudo_r_squared": self.pseudo_r_squared,
                "converged": self.converged,
                "add_intercept": self.add_intercept,
                "warnings": self.warnings,
            }
        )


def fit_logistic(
    predictors: Sequence[Sequence[float]] | Sequence[float] | np.ndarray,
    outcome: Sequence[int] | np.ndarray,
    feature_names: Sequence[str] | None = None,
    *,
    add_intercept: bool = True,
    confidence: float = 0.95,
    max_iterations: int = 200,
    allow_quasi_separation: bool = False,
) -> LogisticRegressionFit:
    """Fit an inferential Logit model, failing explicitly on complete separation."""
    matrix = np.asarray(predictors, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    matrix = as_numeric_matrix(matrix, label="predictors", minimum_rows=4)
    target = as_numeric_vector(outcome, label="outcome", minimum=4)
    if matrix.shape[0] != target.size:
        raise ValueError("predictors and outcome must have equal row counts.")
    unique = np.unique(target)
    if unique.tolist() != [0.0, 1.0]:
        raise ValueError("Logistic outcome must contain both binary levels 0 and 1.")
    names = (
        [str(item) for item in feature_names]
        if feature_names is not None
        else [f"x{index + 1}" for index in range(matrix.shape[1])]
    )
    if len(names) != matrix.shape[1] or len(set(names)) != len(names):
        raise ValueError("feature_names must be unique and match predictor columns.")
    if not 0 < float(confidence) < 1:
        raise ValueError("confidence must be between zero and one.")
    design = sm.add_constant(matrix, has_constant="add") if add_intercept else matrix.copy()
    if target.size <= design.shape[1]:
        raise ValueError("Logistic regression requires more observations than parameters.")
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("Logistic design matrix is rank deficient.")
    if min(int(np.sum(target == 0)), int(np.sum(target == 1))) < 2:
        raise ValueError("Logistic regression requires at least two observations per class.")
    recorded_warnings: list[str] = []
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            model = sm.Logit(target, design).fit(
                disp=False,
                maxiter=max_iterations,
                warn_convergence=True,
            )
        for item in caught:
            if issubclass(item.category, PerfectSeparationWarning):
                raise ValueError("Complete separation prevents ordinary logistic inference.")
            if issubclass(item.category, ConvergenceWarning):
                recorded_warnings.append(str(item.message))
            elif issubclass(item.category, RuntimeWarning):
                recorded_warnings.append(str(item.message))
    except PerfectSeparationError as exc:
        raise ValueError(
            "Complete separation prevents ordinary logistic inference."
        ) from exc
    except np.linalg.LinAlgError as exc:
        raise ValueError(
            "Logistic estimation failed because the information matrix is singular."
        ) from exc
    params = np.asarray(model.params, dtype=float)
    probabilities = np.asarray(model.predict(design), dtype=float)
    coefficient_magnitude = (
        float(np.max(np.abs(params))) if np.all(np.isfinite(params)) else float("inf")
    )
    extreme_fraction = float(np.mean((probabilities < 1e-8) | (probabilities > 1 - 1e-8)))
    complete_separation = False
    if np.all(np.isfinite(params)):
        linear_predictor = design @ params
        pos_eta = linear_predictor[target == 1]
        neg_eta = linear_predictor[target == 0]
        if pos_eta.size > 0 and neg_eta.size > 0:
            if add_intercept:
                complete_separation = float(np.min(pos_eta)) > float(np.max(neg_eta))
            else:
                complete_separation = float(np.min(pos_eta)) > 0.0 > float(np.max(neg_eta))
    converged = bool(model.mle_retvals.get("converged", False))
    if complete_separation and (
        not converged
        or coefficient_magnitude > 20
        or extreme_fraction > 0.95
        or float(getattr(model, "llf", -1.0)) > -1e-4
    ):
        raise ValueError("Complete separation prevents ordinary logistic inference.")
    if not converged:
        raise ValueError("Logistic regression did not converge.")
    quasi = coefficient_magnitude > 20 or extreme_fraction > 0.95
    if quasi and not allow_quasi_separation:
        raise ValueError(
            "Quasi-complete separation is suspected from extreme coefficients/probabilities."
        )
    if quasi:
        recorded_warnings.append(
            "Quasi-complete separation was explicitly allowed; coefficients may be unstable."
        )
    intervals = np.asarray(model.conf_int(alpha=1 - confidence), dtype=float)
    coefficient_names = (["intercept"] if add_intercept else []) + names
    coefficients: list[LogisticCoefficient] = []
    for index, name in enumerate(coefficient_names):
        estimate = float(model.params[index])
        lower = float(intervals[index, 0])
        upper = float(intervals[index, 1])
        coefficients.append(
            LogisticCoefficient(
                name,
                estimate,
                float(model.bse[index]),
                float(model.tvalues[index]),
                float(model.pvalues[index]),
                ConfidenceInterval(lower, upper, confidence, "wald_log_odds"),
                float(np.exp(estimate)),
                ConfidenceInterval(
                    float(np.exp(lower)),
                    float(np.exp(upper)),
                    confidence,
                    "wald_odds_ratio",
                ),
            )
        )
    recorded_warnings.append(
        "Odds ratios are neither probability differences nor risk ratios."
    )
    return LogisticRegressionFit(
        model,
        names,
        coefficient_names,
        coefficients,
        probabilities,
        target.astype(int),
        int(target.size),
        int(np.sum(target)),
        int(design.shape[1]),
        float(model.llf),
        float(model.llnull),
        float(model.llr),
        float(model.llr_pvalue),
        float(model.prsquared),
        converged,
        add_intercept,
        recorded_warnings,
    )


def predict_logistic(
    fitted: LogisticRegressionFit,
    predictors: Sequence[Sequence[float]] | Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Predict probabilities with a fitted inferential logistic model."""
    matrix = np.asarray(predictors, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    matrix = as_numeric_matrix(matrix, label="predictors")
    if matrix.shape[1] != len(fitted.predictor_names):
        raise ValueError("Prediction columns do not match the fitted model.")
    design = (
        sm.add_constant(matrix, has_constant="add")
        if fitted.add_intercept
        else matrix
    )
    probabilities = np.asarray(fitted.model.predict(design), dtype=float)
    if np.any((probabilities < 0) | (probabilities > 1)):
        raise ValueError("Logistic model produced invalid probabilities.")
    return probabilities


def evaluate_binary(
    outcome: Sequence[int] | np.ndarray,
    probabilities: Sequence[float] | np.ndarray,
    *,
    threshold: float = 0.5,
    calibration_bins: int = 10,
) -> BinaryMetrics:
    """Evaluate probability and threshold performance for a binary outcome."""
    target = as_numeric_vector(outcome, label="outcome", minimum=2)
    probability = as_numeric_vector(probabilities, label="probabilities", minimum=2)
    if target.size != probability.size:
        raise ValueError("outcome and probabilities must have equal length.")
    if np.unique(target).tolist() != [0.0, 1.0]:
        raise ValueError("Binary evaluation requires both outcome classes 0 and 1.")
    if np.any((probability < 0) | (probability > 1)):
        raise ValueError("Probabilities must lie between zero and one.")
    if not 0 < float(threshold) < 1:
        raise ValueError("threshold must be between zero and one.")
    if (
        not isinstance(calibration_bins, int)
        or isinstance(calibration_bins, bool)
        or calibration_bins < 2
    ):
        raise ValueError("calibration_bins must be an integer of at least two.")
    predicted = (probability >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(target, predicted, labels=[0, 1]).ravel()
    fraction_positive, mean_predicted = calibration_curve(
        target,
        probability,
        n_bins=min(calibration_bins, target.size),
        strategy="uniform",
    )
    calibration = [
        {
            "mean_predicted_probability": float(predicted_probability),
            "observed_event_rate": float(observed),
        }
        for predicted_probability, observed in zip(mean_predicted, fraction_positive)
    ]
    return BinaryMetrics(
        int(target.size),
        float(threshold),
        int(tn),
        int(fp),
        int(fn),
        int(tp),
        float(accuracy_score(target, predicted)),
        float(precision_score(target, predicted, zero_division=0)),
        float(recall_score(target, predicted, zero_division=0)),
        float(f1_score(target, predicted, zero_division=0)),
        float(roc_auc_score(target, probability)),
        float(brier_score_loss(target, probability)),
        calibration,
    )
