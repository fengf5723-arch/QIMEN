"""Exact, independently replayable Farkas certificates for linear infeasibility.

A numerical LP only proposes row multipliers. A certificate is accepted only
when rational arithmetic proves a nonnegative combination ``0 <= negative``.
Integer domains are relaxed; failure to obtain this proof says nothing about
integer feasibility and must never be represented as a feasible solution.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from numbers import Real
from typing import Any

from .problem import OptimizationProblem


@dataclass(frozen=True)
class _Row:
    row_id: str
    coefficients: dict[str, Fraction]
    rhs: Fraction


class _DeadlineExceeded(Exception):
    pass


def _remaining(deadline: float | None) -> float:
    if deadline is None:
        return math.inf
    remaining = deadline - time.perf_counter()
    if remaining <= 0:
        raise _DeadlineExceeded
    return remaining


def _number(value: Any, label: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("INFEASIBILITY_NONNUMERIC:" + label)
    try:
        if not math.isfinite(float(value)):
            raise ValueError("INFEASIBILITY_NONFINITE:" + label)
        return Fraction(str(value))
    except (OverflowError, TypeError, ZeroDivisionError) as exc:
        raise ValueError("INFEASIBILITY_INVALID_NUMBER:" + label) from exc


def _fraction_text(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _parse_fraction(value: Any, label: str) -> Fraction:
    if not isinstance(value, str) or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)/[1-9][0-9]*", value):
        raise ValueError("INFEASIBILITY_INVALID_RATIONAL:" + label)
    try:
        result = Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("INFEASIBILITY_INVALID_RATIONAL:" + label) from exc
    if _fraction_text(result) != value:
        raise ValueError("INFEASIBILITY_NONCANONICAL_RATIONAL:" + label)
    return result


def _row(row_id: str, coefficients: dict[str, Fraction], rhs: Fraction) -> _Row:
    return _Row(row_id, {name: value for name, value in coefficients.items() if value}, rhs)


def _problem_rows(problem: OptimizationProblem) -> tuple[list[str], list[_Row]]:
    """Read the solver-neutral object for candidate generation only."""
    names = list(problem.variable_names)
    if len(set(names)) != len(names) or any(not isinstance(name, str) or not name for name in names):
        raise ValueError("INFEASIBILITY_INVALID_VARIABLES")
    rows = []
    for variable in problem.variables:
        lower = None if variable.lower_bound is None else _number(variable.lower_bound, variable.name)
        upper = None if variable.upper_bound is None else _number(variable.upper_bound, variable.name)
        kind = variable.variable_type.value
        if kind not in {"continuous", "integer", "binary"}:
            raise ValueError("INFEASIBILITY_INVALID_VARIABLE_TYPE")
        if kind == "binary":
            lower = max(Fraction(0), lower) if lower is not None else Fraction(0)
            upper = min(Fraction(1), upper) if upper is not None else Fraction(1)
        if lower is not None:
            rows.append(_row("variable:" + variable.name + ":lower", {variable.name: Fraction(-1)}, -lower))
        if upper is not None:
            rows.append(_row("variable:" + variable.name + ":upper", {variable.name: Fraction(1)}, upper))
    constraint_names = set()
    for constraint in problem.constraints:
        if constraint.name in constraint_names:
            raise ValueError("INFEASIBILITY_DUPLICATE_CONSTRAINT")
        constraint_names.add(constraint.name)
        if constraint.hard is False:
            continue
        if constraint.hard is not True:
            raise ValueError("INFEASIBILITY_INVALID_HARD_FLAG")
        coefficients = {name: _number(value, constraint.name) for name, value in constraint.expression.coefficients.items()}
        if set(coefficients) - set(names):
            raise ValueError("INFEASIBILITY_UNKNOWN_VARIABLE")
        rhs = _number(constraint.rhs, constraint.name) - _number(constraint.expression.constant, constraint.name)
        sense = constraint.sense.value
        if sense in {"less_equal", "equal"}:
            rows.append(_row("constraint:" + constraint.name + ":upper", coefficients, rhs))
        if sense in {"greater_equal", "equal"}:
            rows.append(_row("constraint:" + constraint.name + ":lower", {name: -value for name, value in coefficients.items()}, -rhs))
        if sense not in {"less_equal", "greater_equal", "equal"}:
            raise ValueError("INFEASIBILITY_INVALID_SENSE")
    return names, rows


def _raw_config_rows(config: Mapping[str, Any]) -> tuple[list[str], list[_Row]]:
    """Independently reconstruct raw constraints; never call build_problem.

    Source numbers are interpreted as the exact decimals in the JSON numeric
    values, not as approximate binary floats used by a solver adapter.
    """
    variables = config.get("variables")
    if not isinstance(variables, list) or not variables:
        raise ValueError("INFEASIBILITY_INVALID_VARIABLES")
    names, rows = [], []
    for variable in variables:
        if not isinstance(variable, Mapping):
            raise ValueError("INFEASIBILITY_INVALID_VARIABLE")
        name = variable.get("name")
        if not isinstance(name, str) or not name or name in names:
            raise ValueError("INFEASIBILITY_INVALID_VARIABLE_NAME")
        names.append(name)
        kind = variable.get("type", "continuous")
        if kind not in {"continuous", "integer", "binary"}:
            raise ValueError("INFEASIBILITY_INVALID_VARIABLE_TYPE")
        low, high = variable.get("lower_bound"), variable.get("upper_bound")
        low = _number(low, name + ":lower") if low is not None else None
        high = _number(high, name + ":upper") if high is not None else None
        if kind == "binary":
            low = Fraction(0) if low is None else max(low, Fraction(0))
            high = Fraction(1) if high is None else min(high, Fraction(1))
        if low is not None:
            rows.append(_row(f"variable:{name}:lower", {name: Fraction(-1)}, -low))
        if high is not None:
            rows.append(_row(f"variable:{name}:upper", {name: Fraction(1)}, high))
    section = config.get("constraints")
    groups = section.get("groups") if isinstance(section, Mapping) else None
    if not isinstance(groups, list):
        raise ValueError("INFEASIBILITY_INVALID_CONSTRAINTS")
    seen = set()
    for item in groups:
        if not isinstance(item, Mapping):
            raise ValueError("INFEASIBILITY_INVALID_CONSTRAINT")
        name = item.get("name")
        if not isinstance(name, str) or not name or name in seen:
            raise ValueError("INFEASIBILITY_INVALID_CONSTRAINT_NAME")
        seen.add(name)
        hard = item.get("hard", True)
        if hard is False:
            continue
        if hard is not True:
            raise ValueError("INFEASIBILITY_INVALID_HARD_FLAG")
        nested = item.get("expression")
        expression = nested if isinstance(nested, Mapping) else item
        coefficients = expression.get("coefficients")
        if not isinstance(coefficients, Mapping) or set(coefficients) - set(names):
            raise ValueError("INFEASIBILITY_INVALID_COEFFICIENTS")
        exact = {key: _number(value, name + ":" + key) for key, value in coefficients.items()}
        right = _number(item.get("rhs", 0), name + ":rhs")
        constant = _number(expression.get("constant", 0), name + ":constant")
        sense = item.get("type", item.get("sense", "less_equal"))
        if sense == "less_equal":
            rows.append(_row(f"constraint:{name}:upper", exact, right - constant))
        elif sense == "greater_equal":
            rows.append(_row(f"constraint:{name}:lower", {key: -value for key, value in exact.items()}, constant - right))
        elif sense == "equal":
            rows.append(_row(f"constraint:{name}:upper", exact, right - constant))
            rows.append(_row(f"constraint:{name}:lower", {key: -value for key, value in exact.items()}, constant - right))
        else:
            raise ValueError("INFEASIBILITY_INVALID_SENSE")
    return names, rows


def _system_hash(names: list[str], rows: list[_Row]) -> str:
    payload = {"variable_names": names, "rows": [
        {"row_id": row.row_id, "coefficients": {key: _fraction_text(value) for key, value in row.coefficients.items()},
         "rhs": _fraction_text(row.rhs)} for row in rows]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _combination(names: list[str], rows: list[_Row], weights: list[Fraction],
                 deadline: float | None = None) -> tuple[dict[str, Fraction], Fraction]:
    total = dict.fromkeys(names, Fraction(0))
    right = Fraction(0)
    if len(rows) != len(weights):
        raise ValueError("INFEASIBILITY_MULTIPLIER_LENGTH")
    for row, weight in zip(rows, weights, strict=True):
        _remaining(deadline)
        if weight < 0:
            raise ValueError("INFEASIBILITY_NEGATIVE_MULTIPLIER")
        if not weight:
            continue
        for name, coefficient in row.coefficients.items():
            total[name] += weight * coefficient
        right += weight * row.rhs
    return total, right


def _verified_system(names: list[str], rows: list[_Row], certificate: Mapping[str, Any],
                     deadline: float | None = None) -> dict[str, Any]:
    if (certificate.get("schema_version") != 1 or certificate.get("kind") != "linear_farkas"
            or certificate.get("scope") != "linear_relaxation"):
        raise ValueError("INFEASIBILITY_CERTIFICATE_KIND")
    if certificate.get("variable_names") != names or certificate.get("system_sha256") != _system_hash(names, rows):
        raise ValueError("INFEASIBILITY_CERTIFICATE_SYSTEM_MISMATCH")
    supplied = certificate.get("multipliers")
    if not isinstance(supplied, list) or not supplied:
        raise ValueError("INFEASIBILITY_MULTIPLIERS_REQUIRED")
    by_id = {row.row_id: index for index, row in enumerate(rows)}
    if len(by_id) != len(rows):
        raise ValueError("INFEASIBILITY_DUPLICATE_ROW")
    weights, seen = [Fraction(0) for _ in rows], set()
    for item in supplied:
        _remaining(deadline)
        if not isinstance(item, Mapping):
            raise ValueError("INFEASIBILITY_INVALID_MULTIPLIER")
        row_id = item.get("row_id")
        if not isinstance(row_id, str) or row_id not in by_id or row_id in seen:
            raise ValueError("INFEASIBILITY_UNKNOWN_OR_DUPLICATE_ROW")
        seen.add(row_id)
        weights[by_id[row_id]] = _parse_fraction(item.get("value"), row_id)
    total, right = _combination(names, rows, weights, deadline)
    if any(total.values()):
        raise ValueError("INFEASIBILITY_NONZERO_EXACT_COEFFICIENT")
    if right >= 0:
        raise ValueError("INFEASIBILITY_NO_STRICT_CONTRADICTION")
    if _parse_fraction(certificate.get("weighted_rhs"), "weighted_rhs") != right:
        raise ValueError("INFEASIBILITY_REPORTED_RHS_MISMATCH")
    return {"passed": True, "infeasible": True, "kind": "linear_farkas",
            "scope": "linear_relaxation", "system_sha256": certificate["system_sha256"],
            "weighted_rhs": _fraction_text(right),
            "weighted_coefficients": {key: _fraction_text(value) for key, value in total.items()},
            "participating_rows": [
                {"row_id": row.row_id, "multiplier": _fraction_text(weight),
                 "coefficients": {key: _fraction_text(value) for key, value in row.coefficients.items()},
                 "rhs": _fraction_text(row.rhs), "weighted_rhs": _fraction_text(weight * row.rhs)}
                for row, weight in zip(rows, weights, strict=True) if weight],
            "proof": "A nonnegative sum of original constraints and bounds gives 0 <= " + _fraction_text(right),
            "verification_scope": "raw_linear_constraints_and_variable_bounds_exact_rational"}


def verify_linear_infeasibility_certificate(raw_config: Mapping[str, Any],
                                            certificate: Mapping[str, Any]) -> dict[str, Any]:
    """Replay a proof against raw config, raising ValueError for any invalidity.

    No solver status, reported objective, claimed coefficient cancellation, or
    model-object serialization is trusted. Objectives are irrelevant to this
    feasibility proof; normal artifact/config provenance still binds the run.
    """
    if not isinstance(raw_config, Mapping) or not isinstance(certificate, Mapping):
        raise ValueError("INFEASIBILITY_INVALID_DOCUMENT")
    names, rows = _raw_config_rows(raw_config)
    return _verified_system(names, rows, certificate)


def _load_linprog():
    from scipy.optimize import linprog
    return linprog


def _rational_reconstruction(names: list[str], rows: list[_Row], approximate: list[float],
                             support: list[int], deadline: float) -> list[Fraction] | None:
    """Solve cancellation and normalization on the numerical active support."""
    width = len(support)
    if not width:
        return None
    matrix = [[rows[index].coefficients.get(name, Fraction(0)) for index in support] + [Fraction(0)] for name in names]
    matrix.append([Fraction(1)] * width + [Fraction(1)])
    pivots, pivot_row = [], 0
    for column in range(width):
        _remaining(deadline)
        found = next((i for i in range(pivot_row, len(matrix)) if matrix[i][column]), None)
        if found is None:
            continue
        matrix[pivot_row], matrix[found] = matrix[found], matrix[pivot_row]
        divisor = matrix[pivot_row][column]
        matrix[pivot_row] = [value / divisor for value in matrix[pivot_row]]
        for i in range(len(matrix)):
            _remaining(deadline)
            if i == pivot_row or not matrix[i][column]:
                continue
            factor = matrix[i][column]
            matrix[i] = [left - factor * right for left, right in zip(matrix[i], matrix[pivot_row], strict=True)]
        pivots.append(column)
        pivot_row += 1
        if pivot_row == len(matrix):
            break
    if any(not any(row[:-1]) and row[-1] for row in matrix):
        return None
    free = [column for column in range(width) if column not in pivots]
    solution = [Fraction(str(max(0.0, approximate[index]))).limit_denominator(1_000_000) for index in support]
    for i, column in enumerate(pivots):
        _remaining(deadline)
        solution[column] = matrix[i][-1] - sum((matrix[i][j] * solution[j] for j in free), Fraction(0))
    if any(value < 0 for value in solution):
        return None
    weights = [Fraction(0) for _ in rows]
    for index, value in zip(support, solution, strict=True):
        weights[index] = value
    return weights


def generate_linear_infeasibility_certificate(problem: OptimizationProblem, *,
                                               time_limit_seconds: float) -> dict[str, Any]:
    """Propose and exactly check one bounded auxiliary-LP certificate.

    ``time_limit_seconds`` is the caller's remaining budget, not a fresh solve
    allowance. A false ``certified`` means no proof was obtained; it does not
    mean that the original LP or MILP is feasible.
    """
    started = time.perf_counter()
    record: dict[str, Any] = {"certified": False, "certificate": None,
                              "solve_invocations": 0, "runtime_seconds": 0.0,
                              "failure_reason": None, "solver_receipt": None,
                              "scope": "linear_relaxation"}

    def finish(reason: str | None) -> dict[str, Any]:
        record["failure_reason"] = reason
        record["runtime_seconds"] = time.perf_counter() - started
        return record

    if (isinstance(time_limit_seconds, bool) or not isinstance(time_limit_seconds, Real)
            or not math.isfinite(float(time_limit_seconds))):
        return finish("invalid_time_budget")
    if time_limit_seconds <= 0:
        return finish("time_budget_exhausted")
    deadline = started + float(time_limit_seconds)
    try:
        names, rows = _problem_rows(problem)
        _remaining(deadline)
        if not rows:
            return finish("no_constraint_or_bound_rows")
        try:
            linprog = _load_linprog()
        except ImportError:
            return finish("scipy_unavailable")
        _remaining(deadline)
        objective = [float(row.rhs) for row in rows]
        equalities = [[float(row.coefficients.get(name, 0)) for row in rows] for name in names]
        equalities.append([1.0] * len(rows))
        if not all(math.isfinite(value) for row in [objective, *equalities] for value in row):
            return finish("coefficient_outside_numeric_range")
        remaining = _remaining(deadline)
        record["solve_invocations"] = 1
        raw = linprog(objective, A_eq=equalities, b_eq=[0.0] * len(names) + [1.0],
                      bounds=(0.0, None), method="highs", options={"time_limit": remaining})
        raw_values = getattr(raw, "x", None)
        approximate = None if raw_values is None else [float(value) for value in raw_values]
        raw_objective = getattr(raw, "fun", None)
        record["solver_receipt"] = {
            "solver": "scipy.optimize.linprog:highs", "status": int(getattr(raw, "status", -1)),
            "message": str(getattr(raw, "message", "")),
            "objective": float(raw_objective) if raw_objective is not None and math.isfinite(float(raw_objective)) else None,
            "multipliers": None if approximate is None else [value if math.isfinite(value) else None for value in approximate],
            "time_limit_seconds": remaining}
        _remaining(deadline)
        if approximate is None or len(approximate) != len(rows) or not all(math.isfinite(value) for value in approximate):
            return finish("solver_returned_no_certificate_candidate")
        def accept(weights):
            total, right = _combination(names, rows, weights, deadline)
            if any(total.values()) or right >= 0:
                return False
            certificate = {"schema_version": 1, "kind": "linear_farkas", "scope": "linear_relaxation",
                           "variable_names": names, "system_sha256": _system_hash(names, rows),
                           "multipliers": [{"row_id": row.row_id, "value": _fraction_text(weight)}
                                           for row, weight in zip(rows, weights, strict=True) if weight],
                           "weighted_rhs": _fraction_text(right)}
            record["verification"] = _verified_system(names, rows, certificate, deadline)
            _remaining(deadline)
            record["certificate"] = certificate
            record["certified"] = True
            return True

        simple = [Fraction(str(max(0.0, value))).limit_denominator(1_000_000) for value in approximate]
        if accept(simple):
            return finish(None)
        scale = max(approximate, default=0.0)
        supports = [[i for i, value in enumerate(approximate) if value > max(0.0, scale * 1e-9)],
                    [i for i, value in enumerate(approximate) if value > 0.0]]
        tried = set()
        for support in supports:
            _remaining(deadline)
            key = tuple(support)
            if key in tried:
                continue
            tried.add(key)
            exact = _rational_reconstruction(names, rows, approximate, support, deadline)
            if exact is not None and accept(exact):
                return finish(None)
        return finish("no_exact_farkas_certificate")
    except _DeadlineExceeded:
        return finish("time_budget_exhausted")
    except Exception as exc:
        record["exception"] = {"type": type(exc).__name__, "message": str(exc)}
        return finish("certificate_generation_failed")
