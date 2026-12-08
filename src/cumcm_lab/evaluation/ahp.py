"""Analytic hierarchy process with strict judgment-matrix provenance."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .types import WeightResult
from .weights import normalize_weights, validate_weights


RANDOM_INDEX = {
    1: 0.0,
    2: 0.0,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49,
    11: 1.51,
    12: 1.48,
    13: 1.56,
    14: 1.57,
    15: 1.59,
}


@dataclass
class AHPResult:
    """Both supported AHP weight estimates and consistency evidence."""

    matrix: np.ndarray
    weights: np.ndarray
    eigenvector_weights: np.ndarray
    geometric_mean_weights: np.ndarray
    lambda_max: float
    consistency_index: float
    consistency_ratio: float
    random_index: float
    consistency_threshold: float
    consistent: bool
    method: str
    source: str
    human_confirmed: bool
    reciprocity_max_error: float

    def to_weight_result(self) -> WeightResult:
        """Expose the selected estimate through the common weight contract."""
        return WeightResult(
            method="ahp",
            raw_weights=self.weights.copy(),
            weights=self.weights.copy(),
            source=self.source,
            details={
                "eigenvector_weights": self.eigenvector_weights,
                "geometric_mean_weights": self.geometric_mean_weights,
                "lambda_max": self.lambda_max,
                "consistency_index": self.consistency_index,
                "consistency_ratio": self.consistency_ratio,
                "random_index": self.random_index,
                "consistency_threshold": self.consistency_threshold,
                "reciprocity_max_error": self.reciprocity_max_error,
            },
            consistency={
                "lambda_max": self.lambda_max,
                "ci": self.consistency_index,
                "cr": self.consistency_ratio,
                "threshold": self.consistency_threshold,
                "passed": self.consistent,
            },
            human_confirmed=self.human_confirmed,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "matrix": self.matrix.tolist(),
            "weights": self.weights.tolist(),
            "eigenvector_weights": self.eigenvector_weights.tolist(),
            "geometric_mean_weights": self.geometric_mean_weights.tolist(),
            "lambda_max": self.lambda_max,
            "consistency_index": self.consistency_index,
            "consistency_ratio": self.consistency_ratio,
            "random_index": self.random_index,
            "consistency_threshold": self.consistency_threshold,
            "consistent": self.consistent,
            "method": self.method,
            "source": self.source,
            "human_confirmed": self.human_confirmed,
            "reciprocity_max_error": self.reciprocity_max_error,
        }


class AHPConsistencyError(ValueError):
    """Raised when a valid judgment matrix is too inconsistent for use."""

    def __init__(self, result: AHPResult):
        self.result = result
        super().__init__(
            "AHP judgment matrix failed consistency: "
            f"CR={result.consistency_ratio:.6g} exceeds "
            f"{result.consistency_threshold:.6g}. Expert re-judgment is required; "
            "the matrix was not automatically repaired."
        )


def validate_ahp_matrix(
    matrix: Sequence[Sequence[float]],
    *,
    expected_size: int | None = None,
    reciprocity_tolerance: float = 1e-6,
) -> np.ndarray:
    """Validate positivity, shape, diagonal, and positive reciprocity."""
    values = np.asarray(matrix, dtype=float)
    if values.ndim != 2 or values.shape[0] != values.shape[1] or values.shape[0] < 1:
        raise ValueError("AHP judgment matrix must be non-empty and square.")
    if expected_size is not None and values.shape[0] != expected_size:
        raise ValueError(
            f"AHP matrix dimension mismatch: expected {expected_size}, "
            f"got {values.shape[0]}."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("AHP judgment matrix must contain finite values.")
    if np.any(values <= 0):
        raise ValueError("AHP judgment matrix entries must all be positive.")
    if not np.allclose(np.diag(values), 1.0, rtol=0.0, atol=reciprocity_tolerance):
        raise ValueError("AHP judgment matrix diagonal entries must equal one.")
    reciprocal_error = np.max(np.abs(values * values.T - 1.0))
    if reciprocal_error > reciprocity_tolerance:
        raise ValueError(
            "AHP judgment matrix must be positive reciprocal; maximum "
            f"|a_ij*a_ji-1| is {reciprocal_error:.6g}."
        )
    return values.copy()


def calculate_ahp(
    matrix: Sequence[Sequence[float]],
    *,
    source: str,
    method: str = "eigenvector",
    expected_size: int | None = None,
    consistency_threshold: float = 0.10,
    reject_inconsistent: bool = True,
    reciprocity_tolerance: float = 1e-6,
    human_confirmed: bool = False,
) -> AHPResult:
    """Calculate AHP weights and reject inconsistent expert evidence by default."""
    if not source.strip():
        raise ValueError(
            "AHP requires an explicit judgment-matrix source; expert input is never invented."
        )
    if not isinstance(human_confirmed, bool):
        raise ValueError("human_confirmed must be a boolean.")
    if method not in {"eigenvector", "geometric_mean"}:
        raise ValueError("AHP method must be eigenvector or geometric_mean.")
    if not 0 <= consistency_threshold <= 1:
        raise ValueError("consistency_threshold must be between zero and one.")
    values = validate_ahp_matrix(
        matrix,
        expected_size=expected_size,
        reciprocity_tolerance=reciprocity_tolerance,
    )
    eigenvalues, eigenvectors = np.linalg.eig(values)
    principal_index = int(np.argmax(eigenvalues.real))
    principal_value = float(eigenvalues[principal_index].real)
    principal_vector = np.abs(eigenvectors[:, principal_index].real)
    eigen_weights = normalize_weights(principal_vector)
    geometric_weights = normalize_weights(
        np.exp(np.mean(np.log(values), axis=1))
    )
    selected = eigen_weights if method == "eigenvector" else geometric_weights
    # Consistency is defined from the matrix's maximum eigenvalue regardless
    # of which supported weight approximation is selected for reporting.
    lambda_max = principal_value
    size = values.shape[0]
    consistency_index = 0.0 if size <= 1 else max(0.0, (lambda_max - size) / (size - 1))
    random_index = _random_index(size)
    consistency_ratio = (
        0.0 if random_index == 0 else consistency_index / random_index
    )
    reciprocal_error = float(np.max(np.abs(values * values.T - 1.0)))
    result = AHPResult(
        matrix=values,
        weights=selected,
        eigenvector_weights=eigen_weights,
        geometric_mean_weights=geometric_weights,
        lambda_max=lambda_max,
        consistency_index=consistency_index,
        consistency_ratio=consistency_ratio,
        random_index=random_index,
        consistency_threshold=float(consistency_threshold),
        consistent=consistency_ratio <= consistency_threshold + 1e-12,
        method=method,
        source=source,
        human_confirmed=human_confirmed,
        reciprocity_max_error=reciprocal_error,
    )
    # Ensure the eigenvalue routine found the Perron root even when geometric
    # weights were selected for reporting.
    if principal_value + 1e-8 < size:
        raise ValueError("AHP principal eigenvalue is numerically invalid.")
    if reject_inconsistent and not result.consistent:
        raise AHPConsistencyError(result)
    return result


def synthesize_hierarchy(
    parent_weights: Sequence[float],
    local_weights: Sequence[Sequence[float]],
) -> np.ndarray:
    """Combine normalized parent and local AHP weights."""
    parent = validate_weights(parent_weights)
    local = np.asarray(local_weights, dtype=float)
    if local.ndim != 2 or local.shape[0] != parent.size:
        raise ValueError(
            "local_weights must have one normalized row for each parent criterion."
        )
    normalized_rows = np.vstack(
        [validate_weights(row) for row in local]
    )
    return normalize_weights(parent @ normalized_rows)


def perturb_ahp_matrix(
    matrix: Sequence[Sequence[float]],
    *,
    iterations: int = 200,
    log_scale: float = 0.05,
    random_seed: int = 20260726,
) -> dict[str, np.ndarray | int | float]:
    """Analyze controlled reciprocal perturbations without altering source judgments."""
    values = validate_ahp_matrix(matrix)
    if not isinstance(iterations, int) or isinstance(iterations, bool) or iterations < 1:
        raise ValueError("iterations must be a positive integer.")
    if not 0 < log_scale < 1:
        raise ValueError("log_scale must be between zero and one.")
    rng = np.random.default_rng(random_seed)
    size = values.shape[0]
    weights = np.empty((iterations, size), dtype=float)
    ratios = np.empty(iterations, dtype=float)
    for iteration in range(iterations):
        perturbed = values.copy()
        for left in range(size):
            for right in range(left + 1, size):
                factor = float(np.exp(rng.normal(0.0, log_scale)))
                perturbed[left, right] = values[left, right] * factor
                perturbed[right, left] = 1.0 / perturbed[left, right]
        result = calculate_ahp(
            perturbed,
            source="controlled sensitivity perturbation of supplied matrix",
            reject_inconsistent=False,
            human_confirmed=False,
        )
        weights[iteration] = result.weights
        ratios[iteration] = result.consistency_ratio
    return {
        "iterations": iterations,
        "log_scale": float(log_scale),
        "random_seed": int(random_seed),
        "weights": weights,
        "consistency_ratios": ratios,
        "mean_weights": np.mean(weights, axis=0),
        "std_weights": np.std(weights, axis=0, ddof=0),
    }


def _random_index(size: int) -> float:
    if size in RANDOM_INDEX:
        return RANDOM_INDEX[size]
    # Saaty's commonly used large-n approximation; recording it is preferable
    # to pretending a table value exists.
    return 1.98 * (size - 2) / size
