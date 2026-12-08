"""Load and validate JSON-compatible YAML optimization configurations."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from .constraints import LinearConstraint
from .expressions import LinearExpression
from .objectives import LinearObjective
from .problem import OptimizationProblem
from .types import ConstraintSense, ObjectiveSense, VariableType
from .variables import DecisionVariable
from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.evidence import canonical_json_hash


TASK_TYPES = {
    "linear_programming",
    "integer_programming",
    "binary_programming",
    "mixed_integer_linear_programming",
    "assignment",
    "transportation",
    "facility_location",
    "knapsack",
    "set_covering",
    "shortest_path",
    "min_cost_flow",
    "multiobjective",
}
SOLVERS = {
    "auto",
    "scipy_highs",
    "scipy_milp",
    "highspy",
    "pulp",
    "ortools",
    "scip",
    "gurobi",
    "cplex",
    "matlab",
    "enumeration",
    "baseline",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "task": {
        "question_id": "Q1",
        "type": "linear_programming",
        "objective_sense": "minimize",
        "name": "optimization_problem",
    },
    "data": {"files": [], "parameters": {}, "units": {}},
    "variables": [],
    "objectives": [],
    "constraints": {"groups": []},
    "solver": {
        "preferred": "auto",
        "time_limit_seconds": 300.0,
        "mip_gap": 0.01,
        "threads": None,
        "allow_fallback": True,
        "allow_commercial": False,
        "enumeration_limit": 200000,
    },
    "baseline": {
        "enabled": True,
        "method": "greedy",
        "random_seed": 20260726,
        "iterations": 1000,
        "values": {},
    },
    "analysis": {
        "sensitivity": True,
        "scenarios": [],
        "multiobjective": False,
    },
    "output": {
        "save_solution": True,
        "save_tables": True,
        "save_figures": True,
        "update_manifest": True,
        "render_paper": True,
        "update_state": True,
    },
}


def _merge(default: dict[str, Any], supplied: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(default)
    for key, value in supplied.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def _manual_validate(config: dict[str, Any]) -> None:
    unknown_sections = set(config) - set(DEFAULT_CONFIG) - {"schema_version"}
    if unknown_sections:
        raise ValueError(f"Unknown optimization config section(s): {sorted(unknown_sections)}")
    for section, default_value in DEFAULT_CONFIG.items():
        expected = dict if isinstance(default_value, dict) else list
        if not isinstance(config.get(section), expected):
            label = "object" if expected is dict else "array"
            raise ValueError(f"Configuration section {section!r} must be an {label}.")
    task = config["task"]
    if not re.fullmatch(r"Q[A-Za-z0-9_-]*", str(task.get("question_id", ""))):
        raise ValueError("task.question_id must start with Q and contain safe characters.")
    if task.get("type") not in TASK_TYPES:
        raise ValueError(f"Unsupported optimization task.type: {task.get('type')!r}")
    if task.get("objective_sense") not in {"minimize", "maximize"}:
        raise ValueError("task.objective_sense must be minimize or maximize.")
    data = config["data"]
    if not isinstance(data.get("files"), list) or not all(
        isinstance(item, str) and item for item in data["files"]
    ):
        raise ValueError("data.files must be an array of non-empty relative paths.")
    if not isinstance(data.get("parameters"), dict) or not isinstance(data.get("units"), dict):
        raise ValueError("data.parameters and data.units must be objects.")
    variables = config["variables"]
    if not isinstance(variables, list) or not variables:
        raise ValueError("variables must be a non-empty array.")
    objectives = config["objectives"]
    if not isinstance(objectives, list) or not objectives:
        raise ValueError("objectives must be a non-empty array.")
    constraints = config["constraints"].get("groups")
    if not isinstance(constraints, list):
        raise ValueError("constraints.groups must be an array.")
    solver = config["solver"]
    if solver.get("preferred") not in SOLVERS:
        raise ValueError(f"Unsupported solver.preferred: {solver.get('preferred')!r}")
    time_limit = solver.get("time_limit_seconds")
    if not isinstance(time_limit, (int, float)) or isinstance(time_limit, bool) or time_limit <= 0:
        raise ValueError("solver.time_limit_seconds must be positive.")
    gap = solver.get("mip_gap")
    if not isinstance(gap, (int, float)) or isinstance(gap, bool) or not 0 <= gap <= 1:
        raise ValueError("solver.mip_gap must be between zero and one.")
    limit = solver.get("enumeration_limit")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("solver.enumeration_limit must be a positive integer.")
    baseline = config["baseline"]
    if baseline.get("enabled") is not True:
        raise ValueError(
            "baseline.enabled must remain true for the optimization closed loop."
        )
    if baseline.get("method") not in {
        "greedy",
        "sequential",
        "random_search",
        "structure",
        "enumeration",
        "explicit",
    }:
        raise ValueError("baseline.method is not supported.")
    sensitivity = config["analysis"].get("sensitivity", False)
    analysis_requested = (
        sensitivity is True
        or (isinstance(sensitivity, list) and bool(sensitivity))
        or bool(config["analysis"].get("scenarios"))
    )
    if config["output"].get("update_state") is True and not analysis_requested:
        raise ValueError(
            "output.update_state=true requires at least one sensitivity or "
            "scenario analysis request before the project may reach VALIDATED."
        )
    for key in ("save_solution", "save_tables", "save_figures", "update_manifest"):
        if config["output"].get(key) is not True:
            raise ValueError(f"output.{key} must remain true for the optimization closed loop.")


def load_optimization_config(
    path: Path,
    schema_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Load JSON-compatible YAML, apply defaults, and validate it."""
    try:
        supplied = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Optimization config must use JSON-compatible YAML 1.2. "
            f"Invalid content at line {exc.lineno}, column {exc.colno}."
        ) from exc
    if not isinstance(supplied, dict):
        raise ValueError("Optimization config root must be an object.")
    assert_supported_version(supplied, DocumentKind.OPTIMIZATION_CONFIG)
    config = _merge(DEFAULT_CONFIG, supplied)
    config["schema_version"] = 1
    _manual_validate(config)
    validator = "built-in schema-compatible validation"
    if schema_path is not None:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:
            if schema.get("title") != "CUMCM optimization configuration":
                raise ValueError("Unexpected optimization schema.")
        else:
            jsonschema.validate(config, schema)
            validator = "jsonschema Draft 2020-12"
    return config, validator


def config_sha256(config: dict[str, Any]) -> str:
    """Return the shared canonical configuration hash."""
    return canonical_json_hash(config)


def resolve_project_file(project: Path, configured: str) -> Path:
    """Resolve a configured path and require it to stay inside the project."""
    candidate = (project / configured).resolve()
    try:
        candidate.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError(f"Configured path escapes the project workspace: {configured}") from exc
    return candidate


def _expression(payload: dict[str, Any], label: str) -> LinearExpression:
    nested = payload.get("expression")
    source = nested if isinstance(nested, dict) else payload
    coefficients = source.get("coefficients")
    if not isinstance(coefficients, dict):
        raise ValueError(f"{label}.coefficients must be an object.")
    try:
        values = {str(name): float(value) for name, value in coefficients.items()}
        constant = float(source.get("constant", 0.0))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} has a nonnumeric coefficient or constant.") from exc
    return LinearExpression(values, constant)


def build_problem(config: dict[str, Any]) -> OptimizationProblem:
    """Build a solver-independent explicit linear formulation from config."""
    variables: list[DecisionVariable] = []
    for item in config["variables"]:
        if not isinstance(item, dict):
            raise ValueError("Each variable must be an object.")
        variables.append(
            DecisionVariable(
                name=str(item.get("name", "")),
                symbol=item.get("symbol"),
                index=item.get("index"),
                variable_type=VariableType(item.get("type", "continuous")),
                lower_bound=(
                    None if item.get("lower_bound") is None else float(item["lower_bound"])
                ),
                upper_bound=(
                    None if item.get("upper_bound") is None else float(item["upper_bound"])
                ),
                unit=item.get("unit"),
                meaning=str(item.get("meaning", "")),
                include_in_paper=bool(item.get("include_in_paper", True)),
                source=str(item.get("source", "configuration")),
            )
        )
    objectives: list[LinearObjective] = []
    for item in config["objectives"]:
        if not isinstance(item, dict):
            raise ValueError("Each objective must be an object.")
        normalization = item.get("normalization", {})
        if normalization is None:
            normalization = {}
        objectives.append(
            LinearObjective(
                name=str(item.get("name", "")),
                expression=_expression(item, f"objective {item.get('name', '')}"),
                sense=ObjectiveSense(item.get("sense", config["task"]["objective_sense"])),
                weight=float(item.get("weight", 1.0)),
                unit=item.get("unit"),
                source=str(item.get("source", "configuration")),
                normalization_min=(
                    None
                    if normalization.get("min") is None
                    else float(normalization["min"])
                ),
                normalization_max=(
                    None
                    if normalization.get("max") is None
                    else float(normalization["max"])
                ),
            )
        )
    if len(objectives) == 1 and objectives[0].sense.value != config["task"]["objective_sense"]:
        raise ValueError("task.objective_sense must match the single objective sense.")
    constraints: list[LinearConstraint] = []
    for item in config["constraints"]["groups"]:
        if not isinstance(item, dict):
            raise ValueError("Each constraint group must be an object.")
        if item.get("penalty") is not None:
            raise ValueError(
                "Constraint penalty shortcuts are not executed implicitly. "
                "Add an explicit non-negative slack variable and its objective "
                "coefficient so the penalty remains auditable."
            )
        constraints.append(
            LinearConstraint(
                name=str(item.get("name", "")),
                expression=_expression(item, f"constraint {item.get('name', '')}"),
                sense=ConstraintSense(item.get("type", item.get("sense", "less_equal"))),
                rhs=float(item.get("rhs", 0.0)),
                hard=bool(item.get("hard", True)),
                unit=item.get("unit"),
                meaning=str(item.get("meaning", "")),
                source=str(item.get("source", "configuration")),
                big_m=None if item.get("big_m") is None else float(item["big_m"]),
                big_m_basis=item.get("big_m_basis"),
            )
        )
    return OptimizationProblem(
        name=str(config["task"].get("name") or config["task"]["question_id"]),
        question_id=config["task"]["question_id"],
        task_type=config["task"]["type"],
        variables=variables,
        objectives=objectives,
        constraints=constraints,
        metadata={
            **copy.deepcopy(config["data"]["parameters"]),
            "structure": config["task"]["type"],
            "data_parameters": copy.deepcopy(config["data"]["parameters"]),
            "data_units": copy.deepcopy(config["data"]["units"]),
        },
    )
