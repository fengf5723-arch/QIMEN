"""Load and validate non-executable statistical-workflow configurations."""

from __future__ import annotations

import copy
import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .types import Alternative, HypothesisSpec
from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.evidence import canonical_json_hash


TASK_TYPES = {
    "descriptive",
    "correlation",
    "linear_relationship",
    "binary_relationship",
    "one_sample_comparison",
    "group_comparison",
    "paired_comparison",
    "contingency",
    "proportion_comparison",
}
OBJECTIVES = {"description", "association", "explanation", "prediction", "difference"}
MULTIPLE_TESTING_METHODS = {"none", "bonferroni", "holm", "benjamini_hochberg"}
ROBUST_STANDARD_ERRORS = {"none", "hc0", "hc1", "hc2", "hc3"}
MISSING_STRATEGIES = {
    "report",
    "complete_case",
    "median",
    "mode",
    "group",
    "user_value",
}
ALTERNATIVES = {"two_sided", "greater", "less"}
SUPPORTED_MODELS = {
    "intercept_only",
    "simple_mean",
    "majority_class",
    "zero_difference",
    "linear_regression",
    "ridge",
    "lasso",
    "logistic_regression",
    "pearson",
    "spearman",
    "kendall",
    "one_sample_t",
    "independent_t",
    "paired_t",
    "welch_t",
    "mann_whitney",
    "wilcoxon",
    "one_way_anova",
    "welch_anova",
    "kruskal_wallis",
    "chi_square",
    "fisher_exact",
    "two_proportion",
}


DEFAULT_CONFIG: dict[str, Any] = {
    "task": {
        "question_id": "Q1",
        "type": "linear_relationship",
        "objective": "explanation",
        "research_question": "",
        "sample_unit": "",
        "causal_claim_supported": False,
    },
    "data": {
        "file": "data/raw/statistics.csv",
        "id_column": None,
        "weight_column": None,
        "pair_id_column": None,
        "synthetic": False,
        "source": "",
    },
    "variables": {"metadata_file": "statistics-variables.yaml"},
    "analysis": {
        "outcome": None,
        "predictors": [],
        "controls": [],
        "group": None,
        "population_mean": None,
        "paired_columns": [],
        "interactions": [],
        "polynomial_terms": [],
        "transformations": {},
    },
    "hypotheses": {
        "file": "hypotheses.yaml",
        "alpha": 0.05,
        "alternative": "two_sided",
        "multiple_testing": "holm",
        "family_id": "primary",
    },
    "models": {
        "baseline": ["intercept_only", "simple_mean"],
        "candidates": ["linear_regression", "ridge", "lasso"],
        "selected": None,
        "regularization_alphas": [0.001, 0.01, 0.1, 1.0, 10.0],
        "classification_threshold": 0.5,
    },
    "missing": {
        "strategy": "report",
        "group_column": None,
        "user_values": {},
    },
    "validation": {
        "holdout": True,
        "test_size": 0.25,
        "cross_validation_folds": 5,
        "bootstrap_iterations": 500,
        "robust_standard_errors": "hc3",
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


def load_statistics_config(
    path: Path,
    schema_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Load JSON-compatible YAML and apply schema plus semantic validation."""
    try:
        supplied = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Statistics config must use JSON-compatible YAML 1.2. "
            f"Invalid content at line {exc.lineno}, column {exc.colno}."
        ) from exc
    if not isinstance(supplied, dict):
        raise ValueError("Statistics config root must be an object.")
    assert_supported_version(supplied, DocumentKind.STATISTICS_CONFIG)
    config = _merge(DEFAULT_CONFIG, supplied)
    config["schema_version"] = 1
    validate_statistics_config(config)
    validator = "built-in schema-compatible validation"
    if schema_path is not None:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:
            if schema.get("title") != "CUMCM statistics configuration":
                raise ValueError("Unexpected statistics schema.")
        else:
            jsonschema.validate(config, schema)
            validator = "jsonschema Draft 2020-12"
    return config, validator


def validate_statistics_config(config: dict[str, Any]) -> None:
    """Reject ambiguous, unsafe, or internally inconsistent configurations."""
    unknown = set(config) - set(DEFAULT_CONFIG) - {"schema_version"}
    if unknown:
        raise ValueError(f"Unknown statistics config section(s): {sorted(unknown)}")
    for section in DEFAULT_CONFIG:
        if not isinstance(config.get(section), dict):
            raise ValueError(f"Configuration section {section!r} must be an object.")

    task = config["task"]
    question_id = str(task.get("question_id", ""))
    if not re.fullmatch(r"Q[A-Za-z0-9_-]*", question_id):
        raise ValueError("task.question_id must start with Q and contain safe characters.")
    task_type = task.get("type")
    if task_type not in TASK_TYPES:
        raise ValueError(f"Unsupported statistics task.type: {task_type!r}")
    if task.get("objective") not in OBJECTIVES:
        raise ValueError(f"Unsupported task.objective: {task.get('objective')!r}")
    for key in ("research_question", "sample_unit"):
        if not isinstance(task.get(key), str) or not task[key].strip():
            raise ValueError(f"task.{key} must be a non-empty string.")
    if not isinstance(task.get("causal_claim_supported"), bool):
        raise ValueError("task.causal_claim_supported must be boolean.")

    data = config["data"]
    if not isinstance(data.get("file"), str) or not data["file"].strip():
        raise ValueError("data.file must be a non-empty project-relative path.")
    for key in ("id_column", "weight_column", "pair_id_column"):
        if data.get(key) is not None and (
            not isinstance(data[key], str) or not data[key].strip()
        ):
            raise ValueError(f"data.{key} must be null or a non-empty string.")
    if not isinstance(data.get("synthetic"), bool):
        raise ValueError("data.synthetic must be boolean.")
    if not isinstance(data.get("source"), str):
        raise ValueError("data.source must be a string.")

    metadata_file = config["variables"].get("metadata_file")
    if not isinstance(metadata_file, str) or not metadata_file.strip():
        raise ValueError("variables.metadata_file must be a non-empty path.")

    analysis = config["analysis"]
    outcome = analysis.get("outcome")
    if outcome is not None and (not isinstance(outcome, str) or not outcome.strip()):
        raise ValueError("analysis.outcome must be null or a non-empty string.")
    for key in ("predictors", "controls", "paired_columns"):
        values = analysis.get(key)
        if not isinstance(values, list) or not all(
            isinstance(item, str) and item for item in values
        ):
            raise ValueError(f"analysis.{key} must be an array of variable names.")
        if len(set(values)) != len(values):
            raise ValueError(f"analysis.{key} cannot contain duplicates.")
    overlap = set(analysis["predictors"]) & set(analysis["controls"])
    if overlap:
        raise ValueError(f"Predictors and controls overlap: {sorted(overlap)}")
    if outcome in set(analysis["predictors"]) | set(analysis["controls"]):
        raise ValueError("The outcome cannot also be a predictor or control.")
    if not isinstance(analysis.get("transformations"), dict):
        raise ValueError("analysis.transformations must be an object.")
    allowed_transforms = {"none", "log1p", "sqrt", "standardize"}
    for name, transform in analysis["transformations"].items():
        if not isinstance(name, str) or transform not in allowed_transforms:
            raise ValueError(
                "Transformations must map variable names to none/log1p/sqrt/standardize."
            )
    interactions = analysis.get("interactions")
    if not isinstance(interactions, list):
        raise ValueError("analysis.interactions must be an array.")
    available_terms = set(analysis["predictors"]) | set(analysis["controls"])
    for interaction in interactions:
        if (
            not isinstance(interaction, list)
            or len(interaction) != 2
            or not all(isinstance(item, str) and item for item in interaction)
        ):
            raise ValueError("Each interaction must contain exactly two variable names.")
        if not set(interaction).issubset(available_terms):
            raise ValueError(f"Interaction references unknown analysis terms: {interaction}")
    polynomial_terms = analysis.get("polynomial_terms")
    if not isinstance(polynomial_terms, list):
        raise ValueError("analysis.polynomial_terms must be an array.")
    polynomial_variables: set[str] = set()
    if polynomial_terms and task_type not in {
        "linear_relationship",
        "binary_relationship",
    }:
        raise ValueError(
            "analysis.polynomial_terms is only supported for relationship models."
        )
    for index, term in enumerate(polynomial_terms):
        if not isinstance(term, dict) or set(term) != {"variable", "degree"}:
            raise ValueError(
                "Each polynomial term must contain only variable and degree."
            )
        variable = term["variable"]
        degree = term["degree"]
        if not isinstance(variable, str) or not variable.strip():
            raise ValueError(
                f"analysis.polynomial_terms[{index}].variable must be non-empty."
            )
        if variable not in available_terms:
            raise ValueError(
                f"Polynomial term references unknown analysis variable: {variable!r}"
            )
        if (
            not isinstance(degree, int)
            or isinstance(degree, bool)
            or not 2 <= degree <= 5
        ):
            raise ValueError(
                f"Polynomial degree for {variable!r} must be an integer from 2 to 5."
            )
        if variable in polynomial_variables:
            raise ValueError(
                f"Polynomial variable {variable!r} is declared more than once."
            )
        polynomial_variables.add(variable)

    if task_type in {"linear_relationship", "binary_relationship"}:
        if outcome is None:
            raise ValueError(f"{task_type} requires analysis.outcome.")
        if not analysis["predictors"] and not analysis["controls"]:
            raise ValueError(f"{task_type} requires at least one predictor or control.")
    if task_type == "one_sample_comparison":
        if outcome is None:
            raise ValueError("one_sample_comparison requires analysis.outcome.")
        population_mean = analysis.get("population_mean")
        if (
            not isinstance(population_mean, (int, float))
            or isinstance(population_mean, bool)
            or not math.isfinite(float(population_mean))
        ):
            raise ValueError(
                "one_sample_comparison requires a finite analysis.population_mean."
            )
    elif analysis.get("population_mean") is not None:
        raise ValueError(
            "analysis.population_mean is only valid for one_sample_comparison."
        )
    if task_type == "group_comparison":
        if outcome is None or not isinstance(analysis.get("group"), str):
            raise ValueError("group_comparison requires analysis.outcome and analysis.group.")
    if task_type == "paired_comparison":
        if len(analysis["paired_columns"]) != 2:
            raise ValueError("paired_comparison requires exactly two paired_columns.")
        if not data.get("pair_id_column"):
            raise ValueError("paired_comparison requires data.pair_id_column.")
    if task_type == "correlation" and len(analysis["predictors"]) < 2:
        raise ValueError("correlation requires at least two predictors.")

    hypotheses = config["hypotheses"]
    if not isinstance(hypotheses.get("file"), str) or not hypotheses["file"].strip():
        raise ValueError("hypotheses.file must be a non-empty path.")
    alpha = hypotheses.get("alpha")
    if (
        not isinstance(alpha, (int, float))
        or isinstance(alpha, bool)
        or not 0 < float(alpha) < 1
    ):
        raise ValueError("hypotheses.alpha must be strictly between zero and one.")
    if hypotheses.get("alternative") not in ALTERNATIVES:
        raise ValueError("hypotheses.alternative is invalid.")
    if hypotheses.get("multiple_testing") not in MULTIPLE_TESTING_METHODS:
        raise ValueError("hypotheses.multiple_testing is invalid.")
    if not isinstance(hypotheses.get("family_id"), str) or not hypotheses[
        "family_id"
    ].strip():
        raise ValueError("hypotheses.family_id must be a non-empty string.")

    models = config["models"]
    for key in ("baseline", "candidates"):
        values = models.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"models.{key} must be a non-empty array.")
        unsupported = set(values) - SUPPORTED_MODELS
        if unsupported:
            raise ValueError(f"Unsupported model(s): {sorted(unsupported)}")
    selected = models.get("selected")
    if selected is not None and selected not in models["candidates"]:
        raise ValueError("models.selected must be null or appear in models.candidates.")
    alphas = models.get("regularization_alphas")
    if not isinstance(alphas, list) or not alphas or any(
        not isinstance(item, (int, float))
        or isinstance(item, bool)
        or float(item) <= 0
        for item in alphas
    ):
        raise ValueError("models.regularization_alphas must contain positive numbers.")
    threshold = models.get("classification_threshold")
    if (
        not isinstance(threshold, (int, float))
        or isinstance(threshold, bool)
        or not 0 < float(threshold) < 1
    ):
        raise ValueError("models.classification_threshold must be between zero and one.")
    _validate_models_for_task(task_type, models)

    missing = config["missing"]
    if missing.get("strategy") not in MISSING_STRATEGIES:
        raise ValueError("missing.strategy is invalid.")
    if missing.get("strategy") == "group" and not (
        isinstance(missing.get("group_column"), str) and missing["group_column"].strip()
    ):
        raise ValueError("Group imputation requires missing.group_column.")
    if missing.get("strategy") == "user_value" and not isinstance(
        missing.get("user_values"), dict
    ):
        raise ValueError("User-value imputation requires missing.user_values.")

    validation = config["validation"]
    if not isinstance(validation.get("holdout"), bool):
        raise ValueError("validation.holdout must be boolean.")
    test_size = validation.get("test_size")
    if (
        not isinstance(test_size, (int, float))
        or isinstance(test_size, bool)
        or not 0 < float(test_size) < 0.5
    ):
        raise ValueError("validation.test_size must be between zero and 0.5.")
    for key in ("cross_validation_folds", "bootstrap_iterations"):
        value = validation.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 2:
            raise ValueError(f"validation.{key} must be an integer of at least two.")
    if validation.get("robust_standard_errors") not in ROBUST_STANDARD_ERRORS:
        raise ValueError("validation.robust_standard_errors is invalid.")
    seed = validation.get("random_seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError("validation.random_seed must be a non-negative integer.")

    for key in ("save_tables", "save_figures", "update_manifest"):
        if config["output"].get(key) is not True:
            raise ValueError(f"output.{key} must remain true for the statistics loop.")
    for key in ("render_paper", "update_state"):
        if not isinstance(config["output"].get(key), bool):
            raise ValueError(f"output.{key} must be boolean.")


def _validate_models_for_task(task_type: str, models: dict[str, Any]) -> None:
    allowed_by_task = {
        "descriptive": {"intercept_only", "simple_mean"},
        "correlation": {"intercept_only", "pearson", "spearman", "kendall"},
        "linear_relationship": {
            "intercept_only",
            "simple_mean",
            "linear_regression",
            "ridge",
            "lasso",
        },
        "binary_relationship": {
            "majority_class",
            "logistic_regression",
        },
        "one_sample_comparison": {
            "zero_difference",
            "one_sample_t",
        },
        "group_comparison": {
            "zero_difference",
            "independent_t",
            "welch_t",
            "mann_whitney",
            "one_way_anova",
            "welch_anova",
            "kruskal_wallis",
        },
        "paired_comparison": {"zero_difference", "paired_t", "wilcoxon"},
        "contingency": {"zero_difference", "chi_square", "fisher_exact"},
        "proportion_comparison": {"zero_difference", "two_proportion"},
    }
    configured = set(models["baseline"]) | set(models["candidates"])
    invalid = configured - allowed_by_task[task_type]
    if invalid:
        raise ValueError(
            f"Model(s) {sorted(invalid)} do not match task.type={task_type!r}."
        )
    required_baseline = {
        "linear_relationship": {"intercept_only", "simple_mean"},
        "binary_relationship": {"majority_class"},
        "one_sample_comparison": {"zero_difference"},
        "group_comparison": {"zero_difference"},
        "paired_comparison": {"zero_difference"},
    }.get(task_type, set())
    if required_baseline and not required_baseline.intersection(models["baseline"]):
        raise ValueError(
            f"models.baseline lacks the required simple baseline for {task_type}."
        )


def config_sha256(config: dict[str, Any]) -> str:
    """Return the shared canonical configuration hash."""
    return canonical_json_hash(config)


def resolve_project_file(project: Path, configured: str) -> Path:
    """Resolve a configured path and require it to remain inside the project."""
    candidate = (project / configured).resolve()
    try:
        candidate.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError(f"Configured path escapes the project workspace: {configured}") from exc
    return candidate


def load_hypothesis_specs(
    path: Path,
    *,
    family_config: Mapping[str, Any] | None = None,
) -> list[HypothesisSpec]:
    """Load hypotheses and optionally bind them to one configured test family.

    The top-level ``hypotheses`` configuration is the authoritative source for
    the family identifier, alpha, and multiple-testing method.  Per-hypothesis
    copies remain explicit provenance, but may not override that family
    contract.
    """
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Hypothesis metadata must use JSON-compatible YAML 1.2."
        ) from exc
    rows = payload.get("hypotheses") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows:
        raise ValueError("Hypothesis metadata must contain a non-empty hypotheses array.")
    result: list[HypothesisSpec] = []
    identifiers: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"hypotheses[{index}] must be an object.")
        allowed = {
            "hypothesis_id",
            "null_hypothesis",
            "alternative_hypothesis",
            "alternative",
            "alpha",
            "primary_test",
            "fallback_test",
            "effect_size",
            "multiple_testing",
            "prespecified",
            "term",
            "variables",
        }
        unknown = set(row) - allowed
        if unknown:
            raise ValueError(
                f"hypotheses[{index}] has unknown field(s): {sorted(unknown)}"
            )
        missing_contract_fields = {"alpha", "multiple_testing"} - set(row)
        if missing_contract_fields:
            raise ValueError(
                f"hypotheses[{index}] must explicitly declare family contract "
                f"field(s): {sorted(missing_contract_fields)}"
            )
        identifier = row.get("hypothesis_id")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError(f"hypotheses[{index}].hypothesis_id must be non-empty.")
        if identifier in identifiers:
            raise ValueError(f"Duplicate hypothesis identifier: {identifier}")
        identifiers.add(identifier)
        alternative_text = str(row.get("alternative", "two_sided")).replace("_", "-")
        if alternative_text == "two-sided":
            alternative = Alternative.TWO_SIDED
        elif alternative_text == "greater":
            alternative = Alternative.GREATER
        elif alternative_text == "less":
            alternative = Alternative.LESS
        else:
            raise ValueError(f"Hypothesis {identifier!r} has invalid alternative.")
        test = row.get("primary_test")
        if not isinstance(test, str) or test not in SUPPORTED_MODELS:
            raise ValueError(
                f"Hypothesis {identifier!r} has unsupported primary_test {test!r}."
            )
        fallback = row.get("fallback_test")
        if fallback is not None and (
            not isinstance(fallback, str) or fallback not in SUPPORTED_MODELS
        ):
            raise ValueError(
                f"Hypothesis {identifier!r} has unsupported fallback_test {fallback!r}."
            )
        alpha_value = row.get("alpha", 0.05)
        if (
            not isinstance(alpha_value, (int, float))
            or isinstance(alpha_value, bool)
            or not 0 < float(alpha_value) < 1
        ):
            raise ValueError(
                f"Hypothesis {identifier!r}.alpha must be between zero and one."
            )
        correction = row.get("multiple_testing", "none")
        if correction not in MULTIPLE_TESTING_METHODS:
            raise ValueError(
                f"Hypothesis {identifier!r} has invalid multiple_testing method."
            )
        prespecified = row.get("prespecified", True)
        if not isinstance(prespecified, bool):
            raise ValueError(
                f"Hypothesis {identifier!r}.prespecified must be boolean."
            )
        term = row.get("term")
        if term is not None and (
            not isinstance(term, str) or not term.strip()
        ):
            raise ValueError(
                f"Hypothesis {identifier!r}.term must be null or non-empty."
            )
        variables = row.get("variables", [])
        if not isinstance(variables, list):
            raise ValueError(
                f"Hypothesis {identifier!r}.variables must be an array."
            )
        if variables and (
            len(variables) != 2
            or not all(isinstance(item, str) and item.strip() for item in variables)
            or variables[0] == variables[1]
        ):
            raise ValueError(
                f"Hypothesis {identifier!r}.variables must contain two "
                "distinct variable names."
            )
        if term is not None and variables:
            raise ValueError(
                f"Hypothesis {identifier!r} cannot define both term and variables."
            )
        if test in {"linear_regression", "logistic_regression"} and term is None:
            raise ValueError(
                f"Hypothesis {identifier!r} requires an explicit coefficient term."
            )
        if test in {"pearson", "spearman", "kendall"} and len(variables) != 2:
            raise ValueError(
                f"Hypothesis {identifier!r} requires an explicit variable pair."
            )
        result.append(
            HypothesisSpec(
                hypothesis_id=identifier,
                null_hypothesis=str(row.get("null_hypothesis", "")),
                alternative_hypothesis=str(row.get("alternative_hypothesis", "")),
                alternative=alternative,
                alpha=float(alpha_value),
                primary_test=test,
                fallback_test=fallback,
                effect_size=(
                    None
                    if row.get("effect_size") is None
                    else str(row["effect_size"])
                ),
                multiple_testing=str(correction),
                prespecified=prespecified,
                term=term,
                variables=tuple(variables),
            )
        )
    if family_config is not None:
        validate_hypothesis_family_contract(result, family_config)
    return result


def validate_hypothesis_family_contract(
    hypotheses: Sequence[HypothesisSpec],
    family_config: Mapping[str, Any],
) -> None:
    """Fail closed when a hypothesis disagrees with its configured run family."""
    required = {"family_id", "alpha", "multiple_testing"}
    missing = required - set(family_config)
    if missing:
        raise ValueError(
            "Hypothesis family config is missing required field(s): "
            f"{sorted(missing)}"
        )
    family_id = family_config["family_id"]
    if not isinstance(family_id, str) or not family_id.strip():
        raise ValueError("Hypothesis family_id must be a non-empty string.")
    alpha = family_config["alpha"]
    if (
        not isinstance(alpha, (int, float))
        or isinstance(alpha, bool)
        or not 0 < float(alpha) < 1
    ):
        raise ValueError(
            f"Hypothesis family {family_id!r} alpha must be between zero and one."
        )
    correction = family_config["multiple_testing"]
    if correction not in MULTIPLE_TESTING_METHODS:
        raise ValueError(
            f"Hypothesis family {family_id!r} has invalid multiple_testing method."
        )

    configured_alpha = float(alpha)
    configured_correction = str(correction)
    for hypothesis in hypotheses:
        if float(hypothesis.alpha) != configured_alpha:
            raise ValueError(
                f"Hypothesis family {family_id!r} contract conflict: "
                f"{hypothesis.hypothesis_id!r} declares alpha "
                f"{hypothesis.alpha}, but the top-level config declares "
                f"{configured_alpha}."
            )
        if hypothesis.multiple_testing != configured_correction:
            raise ValueError(
                f"Hypothesis family {family_id!r} contract conflict: "
                f"{hypothesis.hypothesis_id!r} declares multiple_testing "
                f"{hypothesis.multiple_testing!r}, but the top-level config "
                f"declares {configured_correction!r}."
            )


def _merge(default: dict[str, Any], supplied: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(default)
    for key, value in supplied.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result
