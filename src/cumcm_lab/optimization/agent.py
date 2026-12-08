"""Bounded optimization execution with checks against the explicit configuration."""
from __future__ import annotations

import copy
import csv
import math
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..agent.domain import DomainRuntime, DomainSpec, _digest, _read, _snapshot, run_domain_agent
from ..io.tabular import atomic_write_json
from ..experiments.warnings import WarningRegistry
from ..workflows.artifacts import verify_artifact_index
from .config import config_sha256, load_optimization_config, resolve_project_file
from .pipeline import OptimizationPipelineError, run_optimization_pipeline

VALIDATION_FILE = "agent-independent-validation.json"


def _fail(message: str):
    raise ValueError("OPTIMIZATION_INDEPENDENT_VALIDATION:" + message)


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        _fail("NONNUMERIC:" + label)
    try:
        number = float(value)
    except (ValueError, TypeError):
        _fail("NONNUMERIC:" + label)
    if not math.isfinite(number):
        _fail("NONFINITE:" + label)
    return number


def _same(left: Any, right: Any, label: str):
    if not math.isclose(_number(left, label), _number(right, label), rel_tol=1e-7, abs_tol=1e-7):
        _fail("VALUE_MISMATCH:" + label)


def _expression(item: dict, values: dict, label: str) -> float:
    expression = item.get("expression", item)
    coefficients = expression.get("coefficients")
    if not isinstance(coefficients, dict) or set(coefficients) - set(values):
        _fail("COEFFICIENT_VARIABLES:" + label)
    return math.fsum([_number(expression.get("constant", 0.0), label)] + [
        _number(coefficient, label) * values[name] for name, coefficient in coefficients.items()])


def _objective_value(config: dict, values: dict, label: str, weights: list | None = None) -> float:
    objectives = config["objectives"]
    if weights is None and len(objectives) == 1:
        return _expression(objectives[0], values, label)
    raw_weights = [row.get("weight", 1.0) for row in objectives] if weights is None else list(weights)
    if len(raw_weights) != len(objectives):
        _fail("OBJECTIVE_WEIGHTS:" + label)
    primary_sense = objectives[0].get("sense", config["task"]["objective_sense"])
    total = 0.0
    for idx, (row, weight) in enumerate(zip(objectives, raw_weights)):
        sense = row.get("sense", primary_sense)
        sign = 1.0 if sense == primary_sense else -1.0
        total += _number(weight, f"{label}:weight:{idx}") * sign * _expression(row, values, f"{label}:{idx}")
    return total


def _check_values(config: dict, result: dict, label: str) -> dict:
    variables = config["variables"]
    names = [row["name"] for row in variables]
    raw_values = result.get("values", {})
    if len(set(names)) != len(names) or set(raw_values) != set(names):
        _fail("VARIABLE_COVERAGE:" + label)
    values = {name: _number(raw_values[name], name) for name in names}
    for row in variables:
        name, kind = row["name"], row.get("type", "continuous")
        value = values[name]
        lower, upper = row.get("lower_bound"), row.get("upper_bound")
        if lower is not None and value < _number(lower, name) - 1e-6:
            _fail("LOWER_BOUND:" + name)
        if upper is not None and value > _number(upper, name) + 1e-6:
            _fail("UPPER_BOUND:" + name)
        if kind == "binary" and not -1e-6 <= value <= 1 + 1e-6:
            _fail("BINARY_BOUND:" + name)
        if kind in {"integer", "binary"} and abs(value - round(value)) > 1e-5:
            _fail("INTEGRALITY:" + name)
        if kind not in {"continuous", "integer", "binary"}:
            _fail("VARIABLE_TYPE:" + name)
    checks = []
    for row in config["constraints"]["groups"]:
        name = row["name"]
        lhs = _expression(row, values, name)
        rhs = _number(row.get("rhs", 0.0), name)
        sense = row.get("type", row.get("sense", "less_equal"))
        violation = {"less_equal": max(0.0, lhs-rhs), "greater_equal": max(0.0, rhs-lhs),
                     "equal": abs(lhs-rhs)}.get(sense)
        if violation is None or not math.isfinite(lhs) or violation > 1e-6:
            _fail("HARD_CONSTRAINT:" + name)
        checks.append({"name": name, "sense": sense, "lhs": lhs, "rhs": rhs,
                       "violation": violation, "passed": True})
    objective = _objective_value(
        config,
        values,
        "objective",
        weights=(result.get("metadata") or {}).get("objective_weights"),
    )
    _same(result.get("objective_value"), objective, label + ":objective")
    if result.get("has_feasible_solution") is not True:
        _fail("NO_VERIFIED_FEASIBLE_RESULT:" + label)
    return {"objective_value": objective, "values": values, "constraint_checks": checks}


def _csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _verify_rejected_baseline_report(config: dict, original: dict, old: dict,
                                     values: dict, objective: float) -> list[str]:
    """Replay every recorded old violation, including bounds after another failure."""
    report = old.get("validation", {})
    if original.get("metadata", {}).get("feasibility_report") != report:
        _fail("RECOVERY_OLD_VALIDATION_MISMATCH")
    variables = report.get("variable_checks", [])
    constraints = report.get("constraint_checks", [])
    if (len(variables) != len(config["variables"]) or
            [row.get("name") for row in variables] != [row["name"] for row in config["variables"]]
            or len(constraints) != len(config["constraints"]["groups"]) or
            [row.get("name") for row in constraints] != [row["name"] for row in config["constraints"]["groups"]]):
        _fail("RECOVERY_OLD_VALIDATION_COVERAGE")
    violations, bounds, integers, residuals = [], [], [], []
    for variable, row in zip(config["variables"], variables):
        name, kind = variable["name"], variable.get("type", "continuous")
        value = values[name]
        lower, upper = variable.get("lower_bound"), variable.get("upper_bound")
        lo = float(lower) if lower is not None else -math.inf
        hi = float(upper) if upper is not None else math.inf
        if kind == "binary":
            lo, hi = max(0.0, lo), min(1.0, hi)
        bound = max(0.0, lo-value, value-hi)
        integer = abs(value-round(value)) if kind in {"binary", "integer"} else 0.0
        passed = bound <= 1e-7 and integer <= 1e-6
        if not passed:
            violations.append("variable:" + name)
        if row.get("type") != kind or row.get("lower_bound") != lower or row.get("upper_bound") != upper or row.get("passed") is not passed:
            _fail("RECOVERY_OLD_VARIABLE_STATUS:" + name)
        for key, expected in (("value", value), ("bound_violation", bound), ("integrality_violation", integer)):
            _same(row.get(key), expected, "old_validation:" + name + ":" + key)
        bounds.append(bound)
        integers.append(integer)
    for constraint, row in zip(config["constraints"]["groups"], constraints):
        name = constraint["name"]
        lhs, rhs = _expression(constraint, values, name), _number(constraint.get("rhs", 0.0), name)
        sense = constraint.get("type", constraint.get("sense", "less_equal"))
        slack = {"less_equal": rhs-lhs, "greater_equal": lhs-rhs, "equal": -abs(lhs-rhs)}[sense]
        violation, passed = max(0.0, -slack), max(0.0, -slack) <= 1e-7
        hard = constraint.get("hard", True)
        if hard and not passed:
            violations.append("constraint:" + name)
        if row.get("sense") != sense or row.get("hard") is not hard or row.get("passed") is not passed or row.get("binding") is not (abs(slack) <= 1e-7):
            _fail("RECOVERY_OLD_CONSTRAINT_STATUS:" + name)
        for key, expected in (("lhs", lhs), ("rhs", rhs), ("slack", slack), ("violation", violation)):
            _same(row.get(key), expected, "old_validation:" + name + ":" + key)
        residuals.append(violation)
    if (not violations or report.get("feasible") is not False or old.get("violations") != violations
            or report.get("hard_constraint_violations") != violations):
        _fail("RECOVERY_OLD_VIOLATION_SET_CHANGED")
    for key, expected in (("objective_value_recalculated", objective), ("maximum_bound_violation", max(bounds, default=0.0)),
                          ("maximum_integrality_violation", max(integers, default=0.0)),
                          ("maximum_constraint_violation", max(residuals, default=0.0))):
        _same(report.get(key), expected, "old_validation:" + key)
    return violations


def _verify_baseline_recovery(project: Path, experiment_id: str, config: dict,
                              baseline: dict, seen: frozenset[str], *, terminal_infeasible: bool = False) -> dict | None:
    """Check recorded initialization against raw coefficients, never the zero optimum."""
    folder = project / "experiments/runs" / experiment_id
    recovery_path = folder / "baseline-recovery.json"
    if not recovery_path.exists():
        if baseline.get("metadata", {}).get("role") == "feasible_initialization":
            _fail("RECOVERY_RECORD_MISSING")
        return None
    record = _read(recovery_path)
    original = _read(folder / "configured-baseline-result.json")
    from .config import build_problem
    expected_problem = json.loads(json.dumps(asdict(build_problem(config))))
    if record.get("original_problem") != expected_problem:
        _fail("RECOVERY_ORIGINAL_MODEL_CHANGED")
    zero_problem = record.get("feasibility_problem")
    if not isinstance(zero_problem, dict):
        _fail("RECOVERY_FEASIBILITY_MODEL_MISSING")
    if {k: v for k, v in zero_problem.items() if k != "objectives"} != {
            k: v for k, v in expected_problem.items() if k != "objectives"}:
        _fail("RECOVERY_CONSTRAINTS_OR_DOMAINS_CHANGED")
    zero_objectives = zero_problem.get("objectives", [])
    if (len(zero_objectives) != 1 or zero_objectives[0].get("expression") != {"coefficients": {}, "constant": 0.0}
            or zero_objectives[0].get("sense") != "minimize"
            or zero_objectives[0].get("weight") != 1.0
            or zero_objectives[0].get("normalization_min") is not None
            or zero_objectives[0].get("normalization_max") is not None):
        _fail("RECOVERY_OBJECTIVE_NOT_ZERO")
    if record.get("role") != "feasible_initialization" or record.get("configured_method") != config["baseline"]["method"]:
        _fail("RECOVERY_METHOD_CHANGED")
    old = record.get("configured_baseline", {})
    if (old.get("result") != original or old.get("feasible") is not False
            or old.get("valid_for_comparison") is not False
            or original.get("has_feasible_solution") is not False):
        _fail("RECOVERY_OLD_BASELINE_RECORD_MISMATCH")
    old_values = original.get("values", {})
    if config["baseline"]["method"] == "explicit":
        explicit = config["baseline"].get("values", {})
        if set(explicit) - {row["name"] for row in config["variables"]}:
            _fail("RECOVERY_OLD_BASELINE_UNKNOWN_VARIABLE")
        for variable in config["variables"]:
            name = variable["name"]
            fallback = variable.get("lower_bound")
            if variable.get("type") == "binary":
                fallback = max(0.0, float(fallback or 0.0))
            _same(old_values.get(name), explicit.get(name, fallback), "configured_baseline:" + name)
    if set(old_values) != {row["name"] for row in config["variables"]}:
        _fail("RECOVERY_OLD_BASELINE_VARIABLE_COVERAGE")
    old_values = {name: _number(value, "old_baseline:" + name) for name, value in old_values.items()}
    old_cost = _objective_value(
        config,
        old_values,
        "old_baseline_objective",
        weights=(original.get("metadata") or {}).get("objective_weights"),
    )
    _same(old.get("objective_arithmetic_value"), old_cost, "old_baseline_arithmetic")
    old_violations = _verify_rejected_baseline_report(config, original, old, old_values, old_cost)
    if terminal_infeasible:
        from .infeasibility import verify_linear_infeasibility_certificate
        if (record.get("success") is not False or record.get("solver_result", {}).get("status") != "infeasible"
                or record.get("initialization_result", {}).get("status") != "infeasible"
                or baseline.get("status") != "infeasible" or baseline.get("values")
                or baseline.get("has_feasible_solution") is not False):
            _fail("INFEASIBILITY_RECOVERY_STATUS")
        certificate_report = verify_linear_infeasibility_certificate(config, record.get("infeasibility_certificate"))
        return {"old_baseline_feasible": False, "old_baseline_violations": old_violations,
                "old_baseline_objective_arithmetic_value": old_cost,
                "old_baseline_valid_for_comparison": False, "certificate_validation": certificate_report,
                "recovery_sha256": _digest(recovery_path),
                "configured_baseline_sha256": _digest(folder / "configured-baseline-result.json")}
    if record.get("success") is not True or record.get("failure_reason") not in (None, ""):
        _fail("RECOVERY_NOT_SUCCESSFUL")
    initialization = record.get("initialization_result", {})
    if initialization != baseline:
        _fail("RECOVERY_INITIALIZATION_FILE_MISMATCH")
    if (initialization.get("status") != "feasible" or initialization.get("proven_optimal") is not False
            or any(initialization.get(key) is not None for key in ("best_bound", "absolute_gap", "relative_gap"))
            or initialization.get("metadata", {}).get("role") != "feasible_initialization"
            or initialization.get("metadata", {}).get("baseline_method") != "feasibility_initialization"):
        _fail("RECOVERY_INITIALIZATION_OPTIMALITY_OR_ROLE")
    checked = _check_values(config, initialization, "initialization")
    zero_config = copy.deepcopy(config)
    zero_config["objectives"] = [{"coefficients": {}, "constant": 0.0}]
    zero_result = record.get("solver_result", {})
    if zero_result.get("status") not in {"optimal", "feasible", "time_limit", "iteration_limit"}:
        _fail("RECOVERY_SOLVER_STATUS")
    zero_checked = _check_values(zero_config, zero_result, "feasibility_subproblem")
    if zero_checked["values"] != checked["values"]:
        _fail("RECOVERY_POINT_CHANGED")
    for label, objective in (("initialization_validation", checked["objective_value"]), ("feasibility_validation", 0.0)):
        validation = record.get(label, {})
        if validation.get("feasible") is not True:
            _fail("RECOVERY_VALIDATION_NOT_PASSED:" + label)
        _same(validation.get("objective_value_recalculated"), objective, label + ":objective")
    reused = record.get("reused_from")
    if reused is not None:
        if not isinstance(reused, dict) or not re.fullmatch(r"EXP-[A-Za-z0-9_-]+", str(reused.get("experiment_id", ""))):
            _fail("RECOVERY_INVALID_REUSE_SOURCE")
        source_id = reused["experiment_id"]
        source_path = project / "experiments/runs" / source_id / "baseline-recovery.json"
        if source_id in seen:
            _fail("RECOVERY_REUSE_CYCLE")
        if reused.get("sha256") != _digest(source_path):
            _fail("RECOVERY_SOURCE_HASH_CHANGED")
        source_record = _read(source_path)
        if record.get("solver_calls") != 0:
            _fail("RECOVERY_REUSE_SOLVER_CALLS")
        if {key: value for key, value in record.items() if key not in {"reused_from", "solver_calls"}} != {
                key: value for key, value in source_record.items() if key != "solver_calls"}:
            _fail("RECOVERY_REUSED_RECORD_CHANGED")
        verify_registered_optimization(project, source_id, _recovery_seen=seen)
    return {"method": "feasibility_initialization", "old_baseline_feasible": False,
            "old_baseline_violations": old_violations,
            "old_baseline_objective_arithmetic_value": old_cost, "old_baseline_valid_for_comparison": False,
            "initialization_objective": checked["objective_value"], "original_objective_proven_optimal": False,
            "reused_from": reused, "recovery_sha256": _digest(recovery_path),
            "configured_baseline_sha256": _digest(folder / "configured-baseline-result.json")}


def verify_optimization_computation(project: Path, experiment_id: str, *, _recovery_seen=frozenset()) -> dict:
    """Recalculate raw coefficients independently of solver feasibility claims."""
    if experiment_id in _recovery_seen:
        _fail("RECOVERY_REUSE_CYCLE")
    seen = frozenset(_recovery_seen) | {experiment_id}
    folder = project / "experiments/runs" / experiment_id
    config = _read(folder / "effective-config.json")
    detail = _read(folder / "experiment.json")
    config_path = resolve_project_file(project, detail["config_file"])
    configured, _ = load_optimization_config(config_path)
    if configured != config:
        _fail("EFFECTIVE_CONFIG_CHANGED")
    input_files = [config_path, *[resolve_project_file(project, path) for path in config["data"]["files"]]]
    input_hashes = {path.relative_to(project).as_posix(): _digest(path) for path in input_files}
    result, baseline = _read(folder / "solver-result.json"), _read(folder / "baseline-result.json")
    if (folder / "scientific-verdict.json").exists():
        verdict = _read(folder / "scientific-verdict.json")
        recovery = _verify_baseline_recovery(project, experiment_id, config, baseline, seen, terminal_infeasible=True)
        record = _read(folder / "baseline-recovery.json")
        if (verdict.get("scientific_outcome") != "infeasible" or verdict.get("solution_adopted") is not False
                or verdict.get("missing_information") is not False
                or verdict.get("baseline_valid_for_comparison") is not False
                or verdict.get("certificate") != record.get("infeasibility_certificate")
                or result.get("status") != "infeasible" or result.get("values")
                or result.get("has_feasible_solution") is not False or result.get("proven_optimal") is not False
                or any(result.get(k) is not None for k in ("objective_value", "best_bound", "absolute_gap", "relative_gap"))):
            _fail("INFEASIBILITY_VERDICT_INVALID")
        return {"passed": True, "experiment_id": experiment_id, "scientific_outcome": "infeasible",
                "solution_adopted": False, "configuration_hash": config_sha256(config),
                "input_hashes": input_hashes, "baseline_recovery": recovery,
                "verification_scope": "exact_rational_linear_infeasibility_certificate"}
    checked = _check_values(config, result, "solver")
    base = _check_values(config, baseline, "baseline")
    recovery = _verify_baseline_recovery(project, experiment_id, config, baseline, seen)
    status = result.get("status")
    if status not in {"optimal", "feasible", "time_limit", "iteration_limit"}:
        _fail("RESULT_STATUS:" + str(status))
    gap = result.get("relative_gap")
    if gap is not None and _number(gap, "gap") < 0:
        _fail("NEGATIVE_GAP")
    if status in {"time_limit", "iteration_limit"} and gap is None:
        raise RuntimeError("OPTIMIZATION_LIMIT_WITHOUT_GAP")
    if result.get("proven_optimal"):
        if status != "optimal" or (gap is not None and _number(gap, "gap") != 0.0):
            _fail("UNSUPPORTED_OPTIMALITY")
        if result.get("solver_name") == "scipy_milp" and gap is None:
            _fail("MILP_OPTIMALITY_WITHOUT_GAP")
    sense = config["task"]["objective_sense"]
    objective_sense = config["objectives"][0].get("sense", sense)
    if sense not in {"minimize", "maximize"} or objective_sense != sense:
        _fail("OBJECTIVE_SENSE")
    objective = checked["objective_value"]
    bound = result.get("best_bound")
    if bound is not None:
        bound = _number(bound, "best_bound")
        if ((sense == "minimize" and bound > objective + 1e-6)
                or (sense == "maximize" and bound < objective - 1e-6)):
            _fail("BOUND_DIRECTION")
        if result.get("absolute_gap") is not None:
            _same(result["absolute_gap"], abs(objective-bound), "absolute_gap")
        if result.get("proven_optimal"):
            _same(bound, objective, "optimal_bound")
    prefix = f"{experiment_id}-{config['task']['question_id']}"
    tables = project / "outputs/tables"
    decisions = _csv(tables / f"{prefix}-decision-variables.csv")
    if len(decisions) != len(checked["values"]) or {row["variable"] for row in decisions} != set(checked["values"]):
        _fail("DECISION_TABLE_COVERAGE")
    for row in decisions:
        _same(row["value"], checked["values"][row["variable"]], "decision_table")
    constraints = _csv(tables / f"{prefix}-constraint-check.csv")
    expected = {row["name"]: row for row in checked["constraint_checks"]}
    if len(constraints) != len(expected) or {row["name"] for row in constraints} != set(expected):
        _fail("CONSTRAINT_TABLE_COVERAGE")
    for row in constraints:
        reference = expected[row["name"]]
        for key in ("lhs", "rhs", "violation"):
            _same(row[key], reference[key], "constraint_table:" + key)
        if row["sense"] != reference["sense"] or row["passed"].lower() != "true":
            _fail("CONSTRAINT_TABLE_STATUS")
    comparisons = _csv(tables / f"{prefix}-baseline-comparison.csv")
    if len(comparisons) != 1:
        _fail("COMPARISON_TABLE_COVERAGE")
    comparison = comparisons[0]
    _same(comparison["solver_objective"], objective, "comparison_solver")
    _same(comparison["baseline_objective"], base["objective_value"], "comparison_baseline")
    if comparison["objective_sense"] != sense or comparison["solution_status"] != status:
        _fail("COMPARISON_TABLE_STATUS")
    for row in [*decisions, *constraints, *comparisons]:
        if row["experiment_id"] != experiment_id or row["question_id"] != config["task"]["question_id"]:
            _fail("TABLE_IDENTITY")
    worse = objective > base["objective_value"] + 1e-6 if sense == "minimize" else objective < base["objective_value"] - 1e-6
    if worse:
        if result.get("proven_optimal"):
            _fail("OPTIMAL_RESULT_WORSE_THAN_FEASIBLE_BASELINE")
        raise RuntimeError("OPTIMIZATION_CANDIDATE_WORSE_THAN_BASELINE")
    return {"passed": True, "experiment_id": experiment_id, **checked,
            "baseline_objective": base["objective_value"], "configuration_hash": config_sha256(config),
            "input_hashes": input_hashes,
            "verification_scope": "explicit_linear_configuration_not_problem_statement",
            **({"baseline_recovery": recovery} if recovery is not None else {})}


def _validate_before_adoption(project: Path, experiment_id: str) -> Path:
    report = verify_optimization_computation(project, experiment_id)
    config = _read(project / "experiments/runs" / experiment_id / "effective-config.json")
    if WarningRegistry.for_project(project).has_unresolved_high(
            experiment_id=experiment_id, question_id=config["task"]["question_id"]):
        _fail("UNRESOLVED_HIGH_WARNING")
    path = project / "experiments/runs" / experiment_id / VALIDATION_FILE
    atomic_write_json(path, report)
    return path


def verify_registered_optimization(project: Path, experiment_id: str, *, _recovery_seen=frozenset()) -> dict:
    folder = project / "experiments/runs" / experiment_id
    index = _read(folder / "artifact-index.json")
    errors = verify_artifact_index(project, index)
    if errors:
        raise ValueError("OPTIMIZATION_ARTIFACT_INVALID:" + errors[0])
    detail = _read(folder / "experiment.json")
    if detail.get("status") != "succeeded":
        raise ValueError("OPTIMIZATION_EXPERIMENT_NOT_SUCCEEDED")
    config = _read(folder / "effective-config.json")
    if detail["parameters"] != config or detail["configuration_hash"] != config_sha256(config):
        _fail("REGISTERED_CONFIG_MISMATCH")
    if WarningRegistry.for_project(project).has_unresolved_high(
            experiment_id=experiment_id, question_id=detail["question_id"]):
        _fail("UNRESOLVED_HIGH_WARNING")
    warnings = _read(folder / "warnings-snapshot.json")
    if any(row["severity"] == "high" and row["resolved"] is not True for row in warnings["warnings"]):
        _fail("UNRESOLVED_HIGH_WARNING")
    if (folder / "baseline-recovery.json").exists():
        indexed = {row.get("original_path", row.get("path")) for row in index["artifacts"]}
        for filename in ("baseline-recovery.json", "configured-baseline-result.json"):
            if (folder / filename).relative_to(project).as_posix() not in indexed:
                _fail("RECOVERY_ARTIFACT_NOT_INDEXED:" + filename)
    report = verify_optimization_computation(project, experiment_id, _recovery_seen=_recovery_seen)
    if _read(folder / VALIDATION_FILE) != report:
        _fail("REGISTERED_REPORT_MISMATCH")
    result = _read(folder / "solver-result.json")
    if report.get("scientific_outcome") == "infeasible":
        indexed = {row.get("original_path", row.get("path")) for row in index["artifacts"]}
        if (folder / "scientific-verdict.json").relative_to(project).as_posix() not in indexed:
            _fail("INFEASIBILITY_VERDICT_NOT_INDEXED")
        if (detail.get("scientific_outcome") != "infeasible" or detail.get("solution_adopted") is not False
                or detail.get("selected_for_paper") is not False
                or detail.get("solver_status_normalized") != "infeasible"
                or detail.get("objective_value") is not None or detail.get("proven_optimal") is not False):
            _fail("REGISTERED_INFEASIBILITY_STATUS")
        return report
    manifest = _read(_snapshot(project, index, "outputs/results-manifest.json"))
    question = manifest["questions"][detail["question_id"]]
    if question["status"] != "validated" or question["source_experiment"] != experiment_id:
        _fail("MANIFEST_SOURCE")
    _same(question["objective_value"], report["objective_value"], "manifest_objective")
    _same(detail["objective_value"], report["objective_value"], "registered_objective")
    for key, other in (("solution_status", result["status"]), ("proven_optimal", result["proven_optimal"]),
                       ("objective_sense", config["task"]["objective_sense"])):
        if question[key] != other:
            _fail("MANIFEST_STATUS:" + key)
    for key in ("relative_gap", "best_bound", "absolute_gap"):
        if question[key] != result[key]:
            _fail("MANIFEST_EVIDENCE:" + key)
    return report


class OptimizationRuntime(DomainRuntime):
    """Optimization checkpoint instrumentation entry point."""


def _prepare(config: dict, supplied: dict) -> tuple[dict, dict]:
    if config["task"]["type"] == "multiobjective" or len(config["objectives"]) != 1 or not config["variables"]:
        raise ValueError("OPTIMIZATION_AGENT_REQUIRES_EXPLICIT_SINGLE_OBJECTIVE_LINEAR_MODEL")
    if any(row.get("hard", True) is not True for row in config["constraints"]["groups"]):
        raise ValueError("OPTIMIZATION_AGENT_REQUIRES_EXPLICIT_HARD_CONSTRAINTS")
    candidate = copy.deepcopy(config)
    candidate["output"].update(render_paper=False, update_state=False)
    candidate["analysis"].update(sensitivity=False, scenarios=[], multiobjective=False)
    baseline = copy.deepcopy(candidate)
    baseline["solver"].update(preferred="baseline", allow_fallback=False)
    return baseline, candidate


def _run(project: Path, config: dict, config_path: Path) -> str:
    return _run_with_context(project, config, config_path, {})


def _run_with_context(project: Path, config: dict, config_path: Path, inputs: dict) -> str:
    recovery_source = None
    source_id = inputs.get("baseline_experiment")
    if source_id:
        if not re.fullmatch(r"EXP-[A-Za-z0-9_-]+", str(source_id)):
            _fail("RECOVERY_INVALID_SOURCE_ID")
        source_report = verify_registered_optimization(project, source_id)
        if source_report.get("scientific_outcome") == "infeasible":
            from .config import build_problem
            source_config = _read(project / "experiments/runs" / source_id / "effective-config.json")
            if asdict(build_problem(source_config)) != asdict(build_problem(config)) or source_config["baseline"] != config["baseline"]:
                _fail("INFEASIBILITY_REUSE_MODEL_CHANGED")
            return source_id
        source_path = project / "experiments/runs" / source_id / "baseline-recovery.json"
        if source_path.exists():
            recovery_source = {"experiment_id": source_id, "sha256": _digest(source_path), "record": _read(source_path)}
    sources = [config_path, *[resolve_project_file(project, path) for path in config["data"]["files"]]]
    frozen_inputs = {path: _digest(path) for path in sources}

    def check_before_adoption(project: Path, experiment_id: str) -> Path:
        if any(_digest(path) != digest for path, digest in frozen_inputs.items()):
            _fail("INPUT_CHANGED_DURING_EXECUTION")
        return _validate_before_adoption(project, experiment_id)

    return run_optimization_pipeline(project=project, config=config, config_path=config_path,
                                     independent_validator=check_before_adoption,
                                     allow_baseline_recovery=True, recovery_source=recovery_source).experiment_id


def _classify_failure(project: Path, exc: Exception, prior_runs: set[Path]) -> str:
    # Only recorded execution failures are repairable, never a failed scientific check.
    text = str(exc)
    if not isinstance(exc, OptimizationPipelineError) or "INDEPENDENT_VALIDATION" in text:
        return "EVIDENCE_OR_DATA_FAILURE"
    if "OPTIMIZATION_CANDIDATE_WORSE_THAN_BASELINE" in text or "OPTIMIZATION_LIMIT_WITHOUT_GAP" in text:
        return "MODEL_EXECUTION_FAILED"
    folder = project / "experiments/runs" / exc.experiment_id
    if folder in prior_runs:
        return "EVIDENCE_OR_DATA_FAILURE"
    detail = _read(folder / "experiment.json")
    if detail.get("solver_status_normalized") in {"infeasible", "unbounded"}:
        return "EVIDENCE_OR_DATA_FAILURE"
    if "independent" in text.lower() or "proven_optimal" in text:
        return "EVIDENCE_OR_DATA_FAILURE"
    if detail.get("solver_status_normalized") in {"failed", "solver_unavailable", "time_limit", "iteration_limit", "unknown", "numerical_issue"}:
        return "MODEL_EXECUTION_FAILED"
    return "EVIDENCE_OR_DATA_FAILURE"


def _summarize(project: Path, detail: dict) -> dict:
    # This solve-only profile deliberately leaves these independent analyses pending.
    deferred = ["sensitivity", "scenarios"]
    certified_infeasible = (detail.get("status") == "succeeded"
                            and detail.get("scientific_outcome") == "infeasible"
                            and detail.get("solver_status_normalized") == "infeasible")
    feasible = (detail.get("status") == "succeeded" and detail.get("feasibility_check") is True
                and detail.get("solver_status_normalized") in {"optimal", "feasible", "time_limit", "iteration_limit"})
    return {"scientific_outcome": "infeasible" if certified_infeasible else "feasible_solution" if feasible else "unresolved",
            "solution_adopted": feasible,
            "selected_model": detail.get("model_name"), "objective_value": detail.get("objective_value"),
            "solution_status": detail.get("solver_status_normalized"), "solver_used": detail.get("solver_used"),
            "proven_optimal": detail.get("proven_optimal", False),
            "verification_scope": "explicit_linear_configuration_not_problem_statement",
            "analysis_deferred": deferred, "sensitivity_completed": False}


def run_optimization_agent(*, project: Path, config_path: Path, run_id: str | None = None,
                           resume: bool = False, max_invocations: int = 3,
                           max_wall_seconds: float | None = None) -> dict[str, Any]:
    """Run a configured feasible baseline before a bounded candidate solve."""
    spec = DomainSpec(name="optimization", provider="qimen-optimization-agent", template="optimization-agent",
                      baseline_capability="optimization.baseline",
                      goal_statement="answer the explicit linear optimization task with independently verified results",
                      load_config=load_optimization_config, prepare=_prepare,
                      input_files=lambda project, config: {f"data-file-{i}": resolve_project_file(project, path)
                          for i, path in enumerate(config["data"]["files"])},
                      run=_run, verify=verify_registered_optimization, classify_failure=_classify_failure,
                      summarize=_summarize, validation_file=VALIDATION_FILE,
                      run_with_context=_run_with_context)
    return run_domain_agent(project=project, config_path=config_path, spec=spec,
                            runtime_type=OptimizationRuntime, run_id=run_id, resume=resume,
                            max_invocations=max_invocations, max_wall_seconds=max_wall_seconds)
