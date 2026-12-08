"""Load and manually validate JSON-compatible YAML evaluation configurations."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.evidence import canonical_json_hash

TASK_TYPES = {
    "comprehensive_ranking",
    "scheme_selection",
    "development_evaluation",
    "performance_evaluation",
    "risk_grading",
    "service_quality",
    "ecological_evaluation",
    "competitiveness",
    "policy_comparison",
    "grading",
    "indicator_screening",
    "indicator_system_design",
}
OUTPUT_TYPES = {"ranking", "grading", "selection", "indicator_system"}
NORMALIZATIONS = {"minmax", "range", "vector", "zscore", "robust"}
WEIGHT_METHODS = {"equal", "entropy", "critic", "ahp", "combination"}
EVALUATION_METHODS = {"weighted_score", "topsis", "fuzzy", "pca"}


DEFAULT_CONFIG: dict[str, Any] = {
    "task": {
        "question_id": "Q1",
        "type": "comprehensive_ranking",
        "output": "ranking",
        "purpose": "",
    },
    "data": {
        "file": "data/raw/evaluation.csv",
        "object_id_column": "object_id",
        "object_name_column": "object_name",
        "group_columns": [],
    },
    "indicators": {"metadata_file": "evaluation-indicators.yaml"},
    "preprocessing": {
        "missing_strategy": "report",
        "outlier_strategy": "report",
        "default_normalization": "minmax",
        "constant_column_strategy": "reject",
    },
    "weighting": {
        "methods": ["equal"],
        "selected_method": "equal",
        "combination": None,
        "ahp": None,
    },
    "evaluation": {
        "methods": ["weighted_score"],
        "selected_method": "weighted_score",
        "fuzzy": None,
        "pca": None,
    },
    "stability": {
        "normalization_comparison": True,
        "weight_perturbation": True,
        "perturbation_iterations": 200,
        "perturbation_scale": 0.1,
        "bootstrap": True,
        "bootstrap_iterations": 500,
        "top_k": 3,
        "random_seed": 20260726,
    },
    "output": {
        "save_tables": True,
        "save_figures": True,
        "update_manifest": True,
        "render_paper": True,
        "update_state": True,
    },
}


def load_evaluation_config(
    path: Path,
    schema_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Load a non-executable JSON-compatible YAML configuration."""
    try:
        supplied = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Evaluation config must use JSON-compatible YAML 1.2. "
            f"Invalid content at line {exc.lineno}, column {exc.colno}."
        ) from exc
    if not isinstance(supplied, dict):
        raise ValueError("Evaluation config root must be an object.")
    assert_supported_version(supplied, DocumentKind.EVALUATION_CONFIG)
    config = _merge(DEFAULT_CONFIG, supplied)
    config["schema_version"] = 1
    validate_evaluation_config(config)
    validator = "built-in schema-compatible validation"
    if schema_path is not None:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:
            if schema.get("title") != "CUMCM evaluation configuration":
                raise ValueError("Unexpected evaluation schema.")
        else:
            jsonschema.validate(config, schema)
            validator = "jsonschema Draft 2020-12"
    return config, validator


def validate_evaluation_config(config: dict[str, Any]) -> None:
    """Apply closed-loop invariants that JSON Schema alone cannot express."""
    unknown = set(config) - set(DEFAULT_CONFIG) - {"schema_version"}
    if unknown:
        raise ValueError(f"Unknown evaluation config section(s): {sorted(unknown)}")
    for section in DEFAULT_CONFIG:
        if not isinstance(config.get(section), dict):
            raise ValueError(f"Configuration section {section!r} must be an object.")
    task = config["task"]
    question_id = str(task.get("question_id", ""))
    if not re.fullmatch(r"Q[A-Za-z0-9_-]*", question_id):
        raise ValueError("task.question_id must start with Q and contain safe characters.")
    if task.get("type") not in TASK_TYPES:
        raise ValueError(f"Unsupported evaluation task.type: {task.get('type')!r}")
    if task.get("output") not in OUTPUT_TYPES:
        raise ValueError(f"Unsupported task.output: {task.get('output')!r}")
    if not isinstance(task.get("purpose"), str) or not task["purpose"].strip():
        raise ValueError(
            "task.purpose must explicitly state why the objects are being evaluated."
        )
    data = config["data"]
    for key in ("file", "object_id_column", "object_name_column"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"data.{key} must be a non-empty string.")
    if not isinstance(data.get("group_columns"), list) or not all(
        isinstance(item, str) and item for item in data["group_columns"]
    ):
        raise ValueError("data.group_columns must be an array of non-empty strings.")
    metadata_file = config["indicators"].get("metadata_file")
    if not isinstance(metadata_file, str) or not metadata_file.strip():
        raise ValueError("indicators.metadata_file must be a non-empty path.")
    preprocessing = config["preprocessing"]
    if preprocessing.get("missing_strategy") not in {"report"}:
        raise ValueError(
            "preprocessing.missing_strategy must be 'report'; missing values are not "
            "silently imputed in the evaluation core."
        )
    if preprocessing.get("outlier_strategy") not in {"report"}:
        raise ValueError(
            "preprocessing.outlier_strategy must be 'report'; outliers are not "
            "silently removed."
        )
    if preprocessing.get("default_normalization") not in NORMALIZATIONS:
        raise ValueError("Unsupported preprocessing.default_normalization.")
    if preprocessing.get("constant_column_strategy") not in {"reject", "zeros"}:
        raise ValueError("constant_column_strategy must be reject or zeros.")
    weighting = config["weighting"]
    methods = weighting.get("methods")
    if not isinstance(methods, list) or not methods:
        raise ValueError("weighting.methods must be a non-empty array.")
    if set(methods) - WEIGHT_METHODS:
        raise ValueError(f"Unsupported weighting method(s): {sorted(set(methods)-WEIGHT_METHODS)}")
    if "equal" not in methods:
        raise ValueError("weighting.methods must include the mandatory equal baseline.")
    if weighting.get("selected_method") not in methods:
        raise ValueError("weighting.selected_method must appear in weighting.methods.")
    combination = weighting.get("combination")
    if weighting.get("selected_method") == "combination" and combination is None:
        raise ValueError(
            "weighting.selected_method='combination' requires weighting.combination."
        )
    if combination is not None:
        if not isinstance(combination, dict):
            raise ValueError("weighting.combination must be null or an object.")
        if "combination" not in methods:
            raise ValueError(
                "weighting.combination is configured but 'combination' is absent "
                "from weighting.methods."
            )
        alpha = combination.get("alpha")
        if (
            not isinstance(alpha, (int, float))
            or isinstance(alpha, bool)
            or not 0 <= float(alpha) <= 1
        ):
            raise ValueError("weighting.combination.alpha must be between zero and one.")
        if not str(combination.get("alpha_source", "")).strip():
            raise ValueError("Combination weights require an explicit alpha_source.")
    needs_ahp = "ahp" in methods or (
        isinstance(combination, dict)
        and combination.get("subjective_method") == "ahp"
    )
    if needs_ahp:
        ahp = weighting.get("ahp")
        if not isinstance(ahp, dict):
            raise ValueError("AHP requires weighting.ahp configuration.")
        if not str(ahp.get("matrix_file", "")).strip():
            raise ValueError("AHP requires weighting.ahp.matrix_file.")
        if not str(ahp.get("source", "")).strip():
            raise ValueError("AHP requires a recorded judgment-matrix source.")
        if ahp.get("confirmed_by_human") is not True:
            raise ValueError(
                "AHP requires confirmed_by_human=true after a person verifies "
                "the supplied judgment source; the system never invents expert input."
            )
    evaluation = config["evaluation"]
    evaluation_methods = evaluation.get("methods")
    if not isinstance(evaluation_methods, list) or not evaluation_methods:
        raise ValueError("evaluation.methods must be a non-empty array.")
    if set(evaluation_methods) - EVALUATION_METHODS:
        raise ValueError(
            "Unsupported evaluation method(s): "
            f"{sorted(set(evaluation_methods)-EVALUATION_METHODS)}"
        )
    if evaluation.get("selected_method") not in evaluation_methods:
        raise ValueError("evaluation.selected_method must appear in evaluation.methods.")
    if "fuzzy" in evaluation_methods:
        fuzzy = evaluation.get("fuzzy")
        if not isinstance(fuzzy, dict):
            raise ValueError("Fuzzy evaluation requires evaluation.fuzzy configuration.")
        grades = fuzzy.get("grades")
        if not isinstance(grades, list) or len(grades) < 2:
            raise ValueError("Fuzzy evaluation requires at least two explicit grades.")
        if not (
            str(fuzzy.get("membership_file", "")).strip()
            or isinstance(fuzzy.get("relation_matrix"), list)
        ):
            raise ValueError(
                "Fuzzy evaluation requires membership_file or relation_matrix; "
                "membership is never invented."
            )
    stability = config["stability"]
    for key in ("perturbation_iterations", "bootstrap_iterations", "top_k"):
        value = stability.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"stability.{key} must be a positive integer.")
    scale = stability.get("perturbation_scale")
    if (
        not isinstance(scale, (int, float))
        or isinstance(scale, bool)
        or not 0 < float(scale) < 1
    ):
        raise ValueError("stability.perturbation_scale must be between zero and one.")
    if stability.get("normalization_comparison") is not True:
        raise ValueError("VALIDATED evaluation requires normalization comparison.")
    if stability.get("weight_perturbation") is not True and stability.get("bootstrap") is not True:
        raise ValueError("Enable weight perturbation or bootstrap stability analysis.")
    for key in ("save_tables", "save_figures", "update_manifest"):
        if config["output"].get(key) is not True:
            raise ValueError(f"output.{key} must remain true for the evaluation loop.")


def config_sha256(config: dict[str, Any]) -> str:
    """Return the shared canonical configuration hash."""
    return canonical_json_hash(config)


def resolve_project_file(project: Path, configured: str) -> Path:
    """Resolve a configured path and require it to remain in the project."""
    candidate = (project / configured).resolve()
    try:
        candidate.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError(f"Configured path escapes the project workspace: {configured}") from exc
    return candidate


def _merge(default: dict[str, Any], supplied: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(default)
    for key, value in supplied.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result
