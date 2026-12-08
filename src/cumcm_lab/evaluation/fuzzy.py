"""Basic one-level and two-level fuzzy comprehensive evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from .weights import validate_weights


@dataclass
class FuzzyResult:
    """Fuzzy composition result with explicit grade interpretation."""

    membership: np.ndarray
    grade_index: int
    grade: str
    score: float | None
    relation_matrix: np.ndarray
    weights: np.ndarray
    grades: list[str]
    operator: str
    intermediate_memberships: np.ndarray | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "membership": self.membership.tolist(),
            "grade_index": self.grade_index,
            "grade": self.grade,
            "score": self.score,
            "relation_matrix": self.relation_matrix.tolist(),
            "weights": self.weights.tolist(),
            "weight_sum": float(self.weights.sum()),
            "grades": list(self.grades),
            "operator": self.operator,
            "intermediate_memberships": (
                None
                if self.intermediate_memberships is None
                else self.intermediate_memberships.tolist()
            ),
        }


def triangular_membership(
    value: float,
    left: float,
    peak: float,
    right: float,
) -> float:
    """Evaluate a triangular (including one-sided shoulder) membership."""
    if not left <= peak <= right or left == right:
        raise ValueError("Triangular parameters must satisfy left <= peak <= right.")
    x = float(value)
    if x < left or x > right:
        return 0.0
    if x == peak:
        return 1.0
    if x < peak:
        return 1.0 if peak == left else (x - left) / (peak - left)
    return 1.0 if peak == right else (right - x) / (right - peak)


def trapezoidal_membership(
    value: float,
    left: float,
    plateau_left: float,
    plateau_right: float,
    right: float,
) -> float:
    """Evaluate a trapezoidal (including shoulder) membership."""
    if not left <= plateau_left <= plateau_right <= right or left == right:
        raise ValueError(
            "Trapezoidal parameters must satisfy left <= b <= c <= right."
        )
    x = float(value)
    if x < left or x > right:
        return 0.0
    if plateau_left <= x <= plateau_right:
        return 1.0
    if x < plateau_left:
        return 1.0 if plateau_left == left else (x - left) / (plateau_left - left)
    return 1.0 if plateau_right == right else (right - x) / (right - plateau_right)


def piecewise_linear_membership(
    value: float,
    points: Sequence[Sequence[float]],
) -> float:
    """Evaluate an explicitly supplied piecewise-linear membership curve."""
    array = np.asarray(points, dtype=float)
    if array.ndim != 2 or array.shape[0] < 2 or array.shape[1] != 2:
        raise ValueError("Piecewise points must be an N-by-2 matrix with N >= 2.")
    if not np.all(np.isfinite(array)):
        raise ValueError("Piecewise membership points must be finite.")
    if np.any(np.diff(array[:, 0]) <= 0):
        raise ValueError("Piecewise membership x coordinates must strictly increase.")
    if np.any((array[:, 1] < 0) | (array[:, 1] > 1)):
        raise ValueError("Piecewise membership values must be between zero and one.")
    return float(np.interp(float(value), array[:, 0], array[:, 1], left=0.0, right=0.0))


def membership_from_definition(
    value: float,
    definition: Mapping[str, Any],
) -> float:
    """Dispatch one controlled membership definition; no arbitrary code runs."""
    kind = definition.get("type")
    parameters = definition.get("parameters", definition.get("params"))
    if not isinstance(parameters, Sequence) or isinstance(parameters, (str, bytes)):
        raise ValueError("Membership definition parameters must be an array.")
    if kind == "triangular":
        if len(parameters) != 3:
            raise ValueError("Triangular membership requires three parameters.")
        return triangular_membership(float(value), *(float(item) for item in parameters))
    if kind == "trapezoidal":
        if len(parameters) != 4:
            raise ValueError("Trapezoidal membership requires four parameters.")
        return trapezoidal_membership(float(value), *(float(item) for item in parameters))
    if kind == "piecewise_linear":
        return piecewise_linear_membership(float(value), parameters)
    raise ValueError(f"Unsupported membership function type: {kind!r}")


def build_relation_matrix(
    factor_values: Sequence[float],
    definitions: Sequence[Sequence[Mapping[str, Any]]],
    *,
    row_sum_tolerance: float = 1e-6,
) -> np.ndarray:
    """Build a factor-by-grade relation matrix from explicit functions."""
    values = np.asarray(factor_values, dtype=float)
    if values.ndim != 1 or not np.all(np.isfinite(values)):
        raise ValueError("factor_values must be a finite one-dimensional array.")
    if len(definitions) != values.size:
        raise ValueError("Each factor requires one list of grade memberships.")
    grade_count = len(definitions[0]) if definitions else 0
    if grade_count < 2 or any(len(row) != grade_count for row in definitions):
        raise ValueError("All factors require the same, at least two, grade definitions.")
    relation = np.asarray(
        [
            [
                membership_from_definition(float(value), definition)
                for definition in factor_definitions
            ]
            for value, factor_definitions in zip(values, definitions)
        ],
        dtype=float,
    )
    validate_fuzzy_relation(relation, row_sum_tolerance=row_sum_tolerance)
    return relation


def validate_fuzzy_relation(
    relation_matrix: Sequence[Sequence[float]],
    *,
    row_sum_tolerance: float = 1e-6,
) -> np.ndarray:
    """Reject invalid or unnormalized fuzzy relation matrices."""
    relation = np.asarray(relation_matrix, dtype=float)
    if relation.ndim != 2 or relation.shape[0] < 1 or relation.shape[1] < 2:
        raise ValueError("Fuzzy relation matrix must be factors-by-grades with >=2 grades.")
    if not np.all(np.isfinite(relation)):
        raise ValueError("Fuzzy relation matrix must be finite.")
    if np.any((relation < 0) | (relation > 1)):
        raise ValueError("Fuzzy memberships must be between zero and one.")
    row_sums = np.sum(relation, axis=1)
    if not np.allclose(row_sums, 1.0, rtol=0.0, atol=row_sum_tolerance):
        raise ValueError(
            "Every fuzzy relation row must sum to one; observed "
            f"{row_sums.tolist()}."
        )
    return relation.copy()


def fuzzy_evaluate(
    relation_matrix: Sequence[Sequence[float]],
    weights: Sequence[float],
    grades: Sequence[str],
    *,
    grade_scores: Sequence[float] | None = None,
    operator: str = "weighted_average",
) -> FuzzyResult:
    """Perform one-level weighted-average fuzzy composition."""
    if operator != "weighted_average":
        raise ValueError("v0.4.0 supports the weighted_average fuzzy operator only.")
    relation = validate_fuzzy_relation(relation_matrix)
    checked = validate_weights(weights, expected_size=relation.shape[0])
    grade_names = [str(item) for item in grades]
    if len(grade_names) != relation.shape[1] or len(set(grade_names)) != len(grade_names):
        raise ValueError("Grades must be unique and match relation-matrix columns.")
    membership = checked @ relation
    total = float(np.sum(membership))
    if total <= 0:
        raise ValueError("Fuzzy composition produced zero total membership.")
    membership = membership / total
    grade_index = int(np.argmax(membership))
    score: float | None = None
    if grade_scores is not None:
        numeric_scores = np.asarray(grade_scores, dtype=float)
        if numeric_scores.ndim != 1 or numeric_scores.size != relation.shape[1]:
            raise ValueError("grade_scores must match the number of grades.")
        if not np.all(np.isfinite(numeric_scores)):
            raise ValueError("grade_scores must be finite.")
        score = float(membership @ numeric_scores)
    return FuzzyResult(
        membership,
        grade_index,
        grade_names[grade_index],
        score,
        relation,
        checked,
        grade_names,
        operator,
    )


def fuzzy_evaluate_two_level(
    group_relations: Sequence[Sequence[Sequence[float]]],
    factor_weights: Sequence[Sequence[float]],
    group_weights: Sequence[float],
    grades: Sequence[str],
    *,
    grade_scores: Sequence[float] | None = None,
    operator: str = "weighted_average",
) -> FuzzyResult:
    """Compose factor memberships within groups, then across groups."""
    if len(group_relations) != len(factor_weights) or not group_relations:
        raise ValueError("Each non-empty factor group requires local weights.")
    intermediate: list[np.ndarray] = []
    for relation, weights in zip(group_relations, factor_weights):
        result = fuzzy_evaluate(
            relation,
            weights,
            grades,
            grade_scores=None,
            operator=operator,
        )
        intermediate.append(result.membership)
    group_relation = np.vstack(intermediate)
    final = fuzzy_evaluate(
        group_relation,
        group_weights,
        grades,
        grade_scores=grade_scores,
        operator=operator,
    )
    final.intermediate_memberships = group_relation
    return final
