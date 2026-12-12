"""Validate result provenance, experiment links, output files, and paper references."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Any

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.validate_results
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.schemas.versioning import (  # noqa: E402
    DocumentKind,
    assert_supported_version,
)
EXPERIMENT_PATTERN = re.compile(r"^EXP-[A-Z0-9_-]+-[0-9]{3,}$")
PAPER_REFERENCE = re.compile(r"\{\{result:([A-Za-z0-9_.-]+)\}\}")
STATISTICS_VALIDATION_GATES = {
    "baseline_present",
    "interval_present",
    "effect_size_present",
    "diagnostics_present",
    "multicollinearity_checked",
    "sample_out_validation",
    "robustness_present",
    "multiple_testing_completed",
    "no_unresolved_high_warnings",
    "artifacts_registered",
}


def load_json_object(path: Path) -> dict[str, Any]:
    """Load a JSON object."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain an object")
    return value


def load_experiments(path: Path | None) -> dict[str, str]:
    """Return experiment IDs mapped to statuses from the registry."""
    if path is None:
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"experiment_id", "status"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError("experiment registry needs experiment_id and status columns")
        return {
            row["experiment_id"].strip(): row["status"].strip()
            for row in reader
            if row.get("experiment_id", "").strip()
        }


def _is_finite_number(value: Any) -> bool:
    """Return True iff value is a finite int/float and not a boolean."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_positive_int(value: Any) -> bool:
    """Return True iff value is a strict positive integer and not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _contains_non_finite_number(value: Any) -> bool:
    """Return True if any nested int/float (excluding bool) is NaN or Inf."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return not math.isfinite(float(value))
    if isinstance(value, dict):
        return any(_contains_non_finite_number(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_non_finite_number(item) for item in value)
    return False


def _has_finite_number(value: Any) -> bool:
    """Return True if value or any nested element is a finite non-boolean number."""
    if _is_finite_number(value):
        return True
    if isinstance(value, dict):
        return any(_has_finite_number(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_finite_number(item) for item in value)
    return False


_NUMERIC_STAT_KEY_TOKENS = (
    "coefficient",
    "p_value",
    "pvalue",
    "statistic",
    "rmse",
    "mae",
    "smape",
    "r2",
    "aic",
    "bic",
    "interval",
    "ci_low",
    "ci_high",
    "std",
    "se",
    "mean",
    "median",
    "variance",
    "effect_size",
    "odds_ratio",
    "risk_ratio",
    "correlation",
)


def _contains_bool_metric(value: Any, key_hint: str = "") -> bool:
    """Return True if a boolean is stored under a numeric statistical metric key."""
    lowered = key_hint.lower()
    if isinstance(value, bool):
        return any(token in lowered for token in _NUMERIC_STAT_KEY_TOKENS)
    if isinstance(value, dict):
        return any(_contains_bool_metric(item, str(k)) for k, item in value.items())
    if isinstance(value, list):
        if any(token in lowered for token in _NUMERIC_STAT_KEY_TOKENS) and any(
            isinstance(item, bool) for item in value
        ):
            return True
        return any(_contains_bool_metric(item, key_hint) for item in value)
    return False


def _is_path_like_validation_item(item: str) -> bool:
    """Return True when a validation entry denotes a file/directory path."""
    if "/" in item or "\\" in item:
        return True
    stripped = item.strip()
    if stripped in {".", ".."}:
        return True
    suffix = Path(stripped).suffix.lower()
    return suffix in {
        ".json",
        ".csv",
        ".tsv",
        ".md",
        ".txt",
        ".yaml",
        ".yml",
        ".png",
        ".pdf",
        ".svg",
        ".tex",
        ".parquet",
        ".xlsx",
    }


def _check_workspace_file(
    workspace: Path | None,
    relative: Any,
    label: str,
) -> list[str]:
    """Verify a relative path stays inside workspace and points to a regular file."""
    if not isinstance(relative, str) or not relative.strip():
        return [f"{label} is required"]
    if workspace is None:
        return [f"{label} cannot be checked without --workspace"]
    candidate = Path(relative)
    if candidate.is_absolute():
        return [f"{label} escapes the workspace: {relative}"]
    workspace_root = workspace.resolve()
    resolved = (workspace / candidate).resolve()
    if not resolved.is_relative_to(workspace_root):
        return [f"{label} escapes the workspace: {relative}"]
    if not resolved.is_file():
        return [f"{label} does not exist: {relative}"]
    return []


def resolve_key(value: dict[str, Any], dotted: str) -> bool:
    """Return whether a dotted manifest reference exists."""
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


def validate_artifacts(
    question_id: str,
    question: dict[str, Any],
    workspace: Path | None,
) -> list[str]:
    """Validate figure and table provenance."""
    errors: list[str] = []
    source = question.get("source_experiment", "")
    for kind, required_key in (("figures", "generated_by"), ("tables", "data_source")):
        artifacts = question.get(kind, [])
        if not isinstance(artifacts, list):
            errors.append(f"{question_id}.{kind} must be an array")
            continue
        for index, artifact in enumerate(artifacts):
            label = f"{question_id}.{kind}[{index}]"
            if not isinstance(artifact, dict):
                errors.append(f"{label} must be an object")
                continue
            for key in ("path", required_key, "experiment_id"):
                if not artifact.get(key):
                    errors.append(f"{label}.{key} is required")
            if artifact.get("experiment_id") != source:
                errors.append(f"{label}.experiment_id must match source_experiment")
            relative_path = artifact.get("path")
            if workspace is None:
                errors.append(f"{label} cannot be checked without --workspace")
                continue
            if isinstance(relative_path, str) and relative_path:
                errors.extend(_check_workspace_file(workspace, relative_path, label))
            provenance_path = artifact.get(required_key)
            if isinstance(provenance_path, str) and provenance_path:
                prov_candidate = Path(provenance_path)
                if prov_candidate.is_absolute():
                    errors.append(
                        f"{label}.{required_key} escapes the workspace: {provenance_path}"
                    )
                else:
                    workspace_root = workspace.resolve()
                    ws_resolved = (workspace / prov_candidate).resolve()
                    ws_valid = ws_resolved.is_relative_to(workspace_root) and ws_resolved.exists()
                    bundle_valid = False
                    if required_key == "generated_by":
                        bundle_root = BUNDLE_ROOT.resolve()
                        bundle_resolved = (BUNDLE_ROOT / prov_candidate).resolve()
                        bundle_valid = (
                            bundle_resolved.is_relative_to(bundle_root)
                            and bundle_resolved.exists()
                        )
                    if not ws_resolved.is_relative_to(workspace_root) and not bundle_valid:
                        errors.append(
                            f"{label}.{required_key} escapes the workspace: {provenance_path}"
                        )
                    elif not (ws_valid or bundle_valid):
                        errors.append(
                            f"{label}.{required_key} does not exist: {provenance_path}"
                        )
    return errors


def validate_optimization_question(
    question_id: str,
    question: dict[str, Any],
    workspace: Path | None,
) -> list[str]:
    """Validate optimization-only claims and required evidence."""
    errors: list[str] = []
    objective = question.get("objective_value")
    if not _is_finite_number(objective):
        errors.append(f"{question_id}.objective_value must be a finite number")
    if question.get("objective_sense") not in {"minimize", "maximize"}:
        errors.append(f"{question_id}.objective_sense is invalid")
    solver = question.get("solver")
    if not isinstance(solver, dict) or not solver.get("used"):
        errors.append(f"{question_id}.solver.used is required")
    solution_status = question.get("solution_status")
    if solution_status not in {
        "optimal",
        "feasible",
        "time_limit",
        "iteration_limit",
        "unknown",
    }:
        errors.append(f"{question_id}.solution_status is not manifest-admissible")
    proven = question.get("proven_optimal")
    if not isinstance(proven, bool):
        errors.append(f"{question_id}.proven_optimal must be boolean")
    elif proven and solution_status != "optimal":
        errors.append(
            f"{question_id} claims proven_optimal outside an optimal solver status"
        )
    if solution_status == "time_limit" and question.get("relative_gap") is None:
        errors.append(f"{question_id} time-limit result must record relative_gap")
    for key in ("best_bound", "absolute_gap", "relative_gap"):
        value = question.get(key)
        if value is not None and not _is_finite_number(value):
            errors.append(f"{question_id}.{key} must be a finite number or null")
    if "runtime_seconds" in question:
        runtime = question.get("runtime_seconds")
        if not _is_finite_number(runtime) or float(runtime) < 0:
            errors.append(f"{question_id}.runtime_seconds must be a non-negative finite number")

    feasibility = question.get("feasibility")
    if not isinstance(feasibility, dict) or feasibility.get("feasible") is not True:
        errors.append(f"{question_id} lacks a passing independent feasibility check")
    else:
        recalculated = feasibility.get("objective_value_recalculated")
        if not _is_finite_number(recalculated):
            errors.append(
                f"{question_id}.feasibility.objective_value_recalculated must be a finite number"
            )
        elif _is_finite_number(objective) and abs(
            float(objective) - float(recalculated)
        ) > 1e-6 * max(
            1.0,
            abs(float(objective)),
        ):
            errors.append(f"{question_id} objective does not match independent recalculation")
        for key in (
            "maximum_bound_violation",
            "maximum_integrality_violation",
            "maximum_constraint_violation",
        ):
            value = feasibility.get(key)
            if not _is_finite_number(value):
                errors.append(f"{question_id}.feasibility.{key} must be a finite number")
            elif float(value) < 0 or float(value) > 1e-6:
                errors.append(f"{question_id}.feasibility.{key} exceeds tolerance")

    for key in ("decision_variables_file", "constraint_check_file"):
        errors.extend(_check_workspace_file(workspace, question.get(key), f"{question_id}.{key}"))
    baseline = question.get("baseline_comparison")
    if not isinstance(baseline, dict) or not baseline:
        errors.append(f"{question_id}.baseline_comparison must be a non-empty object")
    elif _contains_non_finite_number(baseline):
        errors.append(f"{question_id}.baseline_comparison contains non-finite numbers")
    if not isinstance(question.get("formulation_summary"), dict):
        errors.append(f"{question_id}.formulation_summary must be an object")
    elif _contains_non_finite_number(question.get("formulation_summary")):
        errors.append(f"{question_id}.formulation_summary contains non-finite numbers")
    for key in ("key_decisions", "binding_constraints", "sensitivity", "scenarios"):
        items = question.get(key)
        if not isinstance(items, list):
            errors.append(f"{question_id}.{key} must be an array")
        elif key in {"sensitivity", "scenarios"} and workspace is not None:
            for idx, item in enumerate(items):
                if isinstance(item, str) and item:
                    errors.extend(
                        _check_workspace_file(workspace, item, f"{question_id}.{key}[{idx}]")
                    )
    return errors


def validate_evaluation_question(
    question_id: str,
    question: dict[str, Any],
    workspace: Path | None,
) -> list[str]:
    """Validate evaluation weights, stability evidence, warnings, and files."""
    errors: list[str] = []
    if question.get("selected_weight_method") not in {
        "equal",
        "entropy",
        "critic",
        "ahp",
        "combination",
    }:
        errors.append(f"{question_id}.selected_weight_method is invalid")
    if question.get("selected_evaluation_method") not in {
        "weighted_score",
        "topsis",
        "fuzzy",
        "pca",
    }:
        errors.append(f"{question_id}.selected_evaluation_method is invalid")
    if question.get("normalization_method") not in {
        "minmax",
        "range",
        "vector",
        "zscore",
        "robust",
    }:
        errors.append(f"{question_id}.normalization_method is invalid")
    for key in ("object_count", "indicator_count"):
        value = question.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            errors.append(f"{question_id}.{key} must be a positive integer")
    weights = question.get("weights")
    if not isinstance(weights, dict) or not weights:
        errors.append(f"{question_id}.weights must be a non-empty object")
    else:
        converted: list[float] = []
        for key, value in weights.items():
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(float(value))
                or float(value) < 0
            ):
                errors.append(f"{question_id}.weights.{key} is invalid")
            else:
                converted.append(float(value))
        if converted and not math.isclose(
            sum(converted),
            1.0,
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            errors.append(f"{question_id}.weights do not sum to one")
    weight_sum = question.get("weight_sum")
    if not _is_finite_number(weight_sum) or not math.isclose(
        float(weight_sum), 1.0, rel_tol=1e-9, abs_tol=1e-9
    ):
        errors.append(f"{question_id}.weight_sum must equal one")
    baseline = question.get("baseline_comparison")
    if not isinstance(baseline, dict) or not baseline:
        errors.append(f"{question_id}.baseline_comparison must be a non-empty object")
    elif _contains_non_finite_number(baseline):
        errors.append(f"{question_id}.baseline_comparison contains non-finite numbers")
    stability = question.get("rank_stability")
    if not isinstance(stability, dict):
        errors.append(f"{question_id}.rank_stability must be an object")
    else:
        for key, lower, upper in (
            ("spearman", -1.0, 1.0),
            ("kendall", -1.0, 1.0),
            ("top_k_consistency", 0.0, 1.0),
        ):
            value = stability.get(key)
            if not _is_finite_number(value) or not lower <= float(value) <= upper:
                errors.append(f"{question_id}.rank_stability.{key} is invalid")
        iteration_values: list[int] = []
        for key in ("perturbation_iterations", "bootstrap_iterations"):
            value = stability.get(key)
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
            ):
                errors.append(
                    f"{question_id}.rank_stability.{key} must be a "
                    "non-negative integer"
                )
            else:
                iteration_values.append(value)
        if len(iteration_values) == 2 and not any(iteration_values):
            errors.append(
                f"{question_id}.rank_stability must contain executed "
                "perturbation or Bootstrap iterations"
            )
    if not isinstance(question.get("top_objects"), list) or not question["top_objects"]:
        errors.append(f"{question_id}.top_objects must be a non-empty array")
    warnings = question.get("unresolved_warnings")
    manifest_warning_ids: set[str] = set()
    if not isinstance(warnings, list):
        errors.append(f"{question_id}.unresolved_warnings must be an array")
    else:
        for index, warning in enumerate(warnings):
            if not isinstance(warning, dict):
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] must be an object"
                )
                continue
            warning_id = warning.get("warning_id")
            if not isinstance(warning_id, str) or not warning_id:
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] lacks warning_id"
                )
            elif warning_id in manifest_warning_ids:
                errors.append(
                    f"{question_id}.unresolved_warnings repeats {warning_id}"
                )
            else:
                manifest_warning_ids.add(warning_id)
            if warning.get("experiment_id") != question.get("source_experiment"):
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] does not match "
                    "source_experiment"
                )
            if warning.get("question_id") != question_id:
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] does not match "
                    "question_id"
                )
            if warning.get("resolved") is not False:
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] is not unresolved"
                )
            if warning.get("severity") not in {"information", "warning", "high"}:
                errors.append(
                    f"{question_id}.unresolved_warnings[{index}] has invalid severity"
                )
            elif warning.get("severity") == "high":
                errors.append(
                    f"{question_id} contains unresolved high warning "
                    f"{warning.get('code', warning.get('warning_id'))}"
                )
    source_experiment = question.get("source_experiment")
    snapshot_relative = question.get("warning_snapshot_file")
    expected_snapshot = (
        f"experiments/runs/{source_experiment}/warnings-snapshot.json"
        if isinstance(source_experiment, str)
        else ""
    )
    snapshot_warning_ids: set[str] | None = None
    if not isinstance(snapshot_relative, str) or not snapshot_relative:
        errors.append(f"{question_id}.warning_snapshot_file is required")
    elif snapshot_relative != expected_snapshot:
        errors.append(
            f"{question_id}.warning_snapshot_file must be {expected_snapshot}"
        )
    elif workspace is None:
        errors.append(
            f"{question_id}.warning_snapshot_file cannot be checked without --workspace"
        )
    else:
        snapshot_path = (workspace / snapshot_relative).resolve()
        try:
            snapshot_path.relative_to(workspace.resolve())
        except ValueError:
            errors.append(
                f"{question_id}.warning_snapshot_file escapes the workspace"
            )
        else:
            try:
                snapshot = load_json_object(snapshot_path)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                errors.append(
                    f"{question_id}.warning_snapshot_file is invalid: {exc}"
                )
            else:
                records = snapshot.get("warnings")
                if snapshot.get("schema_version") != 1 or not isinstance(records, list):
                    errors.append(
                        f"{question_id}.warning_snapshot_file has an invalid root contract"
                    )
                else:
                    snapshot_warning_ids = set()
                    all_snapshot_ids: set[str] = set()
                    for index, warning in enumerate(records):
                        label = (
                            f"{question_id}.warning_snapshot_file.warnings[{index}]"
                        )
                        if not isinstance(warning, dict):
                            errors.append(f"{label} must be an object")
                            continue
                        warning_id = warning.get("warning_id")
                        if not isinstance(warning_id, str) or not warning_id:
                            errors.append(f"{label} lacks warning_id")
                            continue
                        if warning_id in all_snapshot_ids:
                            errors.append(
                                f"{label} repeats warning_id {warning_id}"
                            )
                        all_snapshot_ids.add(warning_id)
                        if warning.get("experiment_id") != source_experiment:
                            errors.append(
                                f"{label} does not match source_experiment"
                            )
                        if warning.get("question_id") != question_id:
                            errors.append(f"{label} does not match question_id")
                        if warning.get("severity") not in {
                            "information",
                            "warning",
                            "high",
                        }:
                            errors.append(f"{label} has invalid severity")
                        if not isinstance(warning.get("resolved"), bool):
                            errors.append(f"{label} lacks boolean resolved")
                            continue
                        if warning.get("resolved") is False:
                            snapshot_warning_ids.add(warning_id)
                            if warning.get("severity") == "high":
                                errors.append(
                                    f"{question_id} warning snapshot contains "
                                    f"unresolved high warning "
                                    f"{warning.get('code', warning_id)}"
                                )
                    if snapshot_warning_ids != manifest_warning_ids:
                        errors.append(
                            f"{question_id}.unresolved_warnings does not match "
                            "warning_snapshot_file"
                        )
        validation = question.get("validation")
        if (
            isinstance(validation, list)
            and snapshot_relative not in validation
        ):
            errors.append(
                f"{question_id}.warning_snapshot_file is missing from validation evidence"
            )
    consistency = question.get("ahp_consistency_ratio")
    if question.get("selected_weight_method") in {"ahp", "combination"}:
        if (
            not _is_finite_number(consistency)
            or float(consistency) < 0
            or float(consistency) > 0.1
        ):
            errors.append(f"{question_id} selected AHP without acceptable CR")
    elif consistency is not None and (
        not _is_finite_number(consistency) or float(consistency) < 0
    ):
        errors.append(f"{question_id}.ahp_consistency_ratio is invalid")
    for key in ("ranking_file", "score_file", "weight_file", "stability_file"):
        errors.extend(_check_workspace_file(workspace, question.get(key), f"{question_id}.{key}"))
    return errors


def validate_statistics_warning_evidence(
    question_id: str,
    question: dict[str, Any],
    workspace: Path | None,
) -> list[str]:
    """Validate statistics warning records against their immutable snapshot."""
    errors: list[str] = []
    warnings = question.get("unresolved_warnings")
    manifest_warning_ids: set[str] = set()
    if not isinstance(warnings, list):
        errors.append(f"{question_id}.unresolved_warnings must be an array")
    else:
        for index, warning in enumerate(warnings):
            label = f"{question_id}.unresolved_warnings[{index}]"
            if not isinstance(warning, dict):
                errors.append(f"{label} must be an object")
                continue
            warning_id = warning.get("warning_id")
            if not isinstance(warning_id, str) or not warning_id:
                errors.append(f"{label} lacks warning_id")
            elif warning_id in manifest_warning_ids:
                errors.append(
                    f"{question_id}.unresolved_warnings repeats {warning_id}"
                )
            else:
                manifest_warning_ids.add(warning_id)
            if warning.get("experiment_id") != question.get("source_experiment"):
                errors.append(f"{label} does not match source_experiment")
            if warning.get("question_id") != question_id:
                errors.append(f"{label} does not match question_id")
            if warning.get("resolved") is not False:
                errors.append(f"{label} is not unresolved")
            if warning.get("severity") not in {"information", "warning", "high"}:
                errors.append(f"{label} has invalid severity")
            elif warning.get("severity") == "high":
                errors.append(
                    f"{question_id} contains unresolved high warning "
                    f"{warning.get('code', warning_id)}"
                )

    source_experiment = question.get("source_experiment")
    snapshot_relative = question.get("warning_snapshot_file")
    expected_snapshot = (
        f"experiments/runs/{source_experiment}/warnings-snapshot.json"
        if isinstance(source_experiment, str)
        else ""
    )
    if not isinstance(snapshot_relative, str) or not snapshot_relative:
        errors.append(f"{question_id}.warning_snapshot_file is required")
        return errors
    if snapshot_relative != expected_snapshot:
        errors.append(
            f"{question_id}.warning_snapshot_file must be {expected_snapshot}"
        )
        return errors
    if workspace is None:
        errors.append(
            f"{question_id}.warning_snapshot_file cannot be checked without --workspace"
        )
        return errors

    snapshot_path = (workspace / snapshot_relative).resolve()
    try:
        snapshot_path.relative_to(workspace.resolve())
    except ValueError:
        errors.append(f"{question_id}.warning_snapshot_file escapes the workspace")
        return errors
    try:
        snapshot = load_json_object(snapshot_path)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{question_id}.warning_snapshot_file is invalid: {exc}")
        return errors
    records = snapshot.get("warnings")
    if snapshot.get("schema_version") != 1 or not isinstance(records, list):
        errors.append(
            f"{question_id}.warning_snapshot_file has an invalid root contract"
        )
        return errors

    unresolved_snapshot_ids: set[str] = set()
    all_snapshot_ids: set[str] = set()
    for index, warning in enumerate(records):
        label = f"{question_id}.warning_snapshot_file.warnings[{index}]"
        if not isinstance(warning, dict):
            errors.append(f"{label} must be an object")
            continue
        warning_id = warning.get("warning_id")
        if not isinstance(warning_id, str) or not warning_id:
            errors.append(f"{label} lacks warning_id")
            continue
        if warning_id in all_snapshot_ids:
            errors.append(f"{label} repeats warning_id {warning_id}")
        all_snapshot_ids.add(warning_id)
        if warning.get("experiment_id") != source_experiment:
            errors.append(f"{label} does not match source_experiment")
        if warning.get("question_id") != question_id:
            errors.append(f"{label} does not match question_id")
        if warning.get("severity") not in {"information", "warning", "high"}:
            errors.append(f"{label} has invalid severity")
        if not isinstance(warning.get("resolved"), bool):
            errors.append(f"{label} lacks boolean resolved")
            continue
        if warning.get("resolved") is False:
            unresolved_snapshot_ids.add(warning_id)
            if warning.get("severity") == "high":
                errors.append(
                    f"{question_id} warning snapshot contains unresolved high warning "
                    f"{warning.get('code', warning_id)}"
                )
    if unresolved_snapshot_ids != manifest_warning_ids:
        errors.append(
            f"{question_id}.unresolved_warnings does not match warning_snapshot_file"
        )
    return errors


def validate_statistics_question(
    question_id: str,
    question: dict[str, Any],
    workspace: Path | None,
) -> list[str]:
    """Validate statistical result files, evidence objects, and warning gates."""
    errors: list[str] = []
    for key in ("analysis_objective", "model_type", "outcome"):
        value = question.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{question_id}.{key} must be a non-empty string")
    sample_size = question.get("sample_size")
    if (
        not isinstance(sample_size, int)
        or isinstance(sample_size, bool)
        or sample_size < 1
    ):
        errors.append(f"{question_id}.sample_size must be a positive integer")
    for key in ("predictors", "controls"):
        values = question.get(key)
        if not isinstance(values, list) or any(
            not isinstance(item, str) or not item.strip() for item in values
        ):
            errors.append(
                f"{question_id}.{key} must be an array of non-empty strings"
            )
    for key in ("primary_results", "robustness"):
        value = question.get(key)
        if not isinstance(value, dict) or not value:
            errors.append(f"{question_id}.{key} must be a non-empty object")
        else:
            if _contains_non_finite_number(value):
                errors.append(f"{question_id}.{key} contains non-finite numbers")
            if _contains_bool_metric(value):
                errors.append(f"{question_id}.{key} contains boolean in numeric metric field")
            if key == "primary_results" and not _has_finite_number(value):
                errors.append(f"{question_id}.primary_results must contain finite numeric results")
    if "baseline_comparison" in question:
        baseline = question.get("baseline_comparison")
        if not isinstance(baseline, dict) or not baseline:
            errors.append(f"{question_id}.baseline_comparison must be a non-empty object")
        elif _contains_non_finite_number(baseline) or _contains_bool_metric(baseline):
            errors.append(f"{question_id}.baseline_comparison contains invalid numeric values")
    validation = question.get("validation")
    if not isinstance(validation, dict):
        errors.append(f"{question_id}.validation must be an object")
    else:
        if validation.get("status") != "passed":
            errors.append(
                f"{question_id}.validation.status must be 'passed' for a "
                "validated statistics result"
            )
        gates = validation.get("gates")
        if not isinstance(gates, dict):
            errors.append(f"{question_id}.validation.gates must be an object")
        else:
            gate_names = set(gates)
            missing = sorted(STATISTICS_VALIDATION_GATES - gate_names)
            unexpected = sorted(gate_names - STATISTICS_VALIDATION_GATES)
            if missing:
                errors.append(
                    f"{question_id}.validation.gates is missing registered gate(s): "
                    + ", ".join(missing)
                )
            if unexpected:
                errors.append(
                    f"{question_id}.validation.gates has unexpected gate(s): "
                    + ", ".join(unexpected)
                )
            failed = sorted(name for name, passed in gates.items() if passed is not True)
            if failed:
                errors.append(
                    f"{question_id}.validation has failed gate(s): "
                    + ", ".join(failed)
                )
        details = validation.get("details")
        if not isinstance(details, dict):
            errors.append(f"{question_id}.validation.details must be an object")
        elif _contains_non_finite_number(details):
            errors.append(f"{question_id}.validation.details contains non-finite numbers")
    for key in (
        "coefficients_file",
        "diagnostics_file",
        "model_comparison_file",
        "hypothesis_results_file",
        "effect_sizes_file",
    ):
        errors.extend(_check_workspace_file(workspace, question.get(key), f"{question_id}.{key}"))
    errors.extend(
        validate_statistics_warning_evidence(question_id, question, workspace)
    )
    return errors


def validate_manifest(
    manifest: dict[str, Any],
    experiments: dict[str, str],
    workspace: Path | None,
    *,
    allow_empty_questions: bool = False,
) -> tuple[list[str], list[str]]:
    """Return errors and warnings for a manifest."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(manifest.get("project"), dict):
        errors.append("project must be an object")
    questions = manifest.get("questions")
    if not isinstance(questions, dict):
        return ["questions must be an object"], warnings
    if not questions and not allow_empty_questions:
        errors.append("questions must contain at least one validated question")
    if not isinstance(manifest.get("change_log"), list):
        errors.append("change_log must be an array")
    change_log = manifest.get("change_log", [])
    change_sources = {
        event.get("source_experiment")
        for event in change_log
        if isinstance(event, dict)
    }

    for question_id, question in questions.items():
        if not re.fullmatch(r"Q[A-Za-z0-9_-]*", question_id):
            errors.append(f"invalid question key: {question_id}")
        if not isinstance(question, dict):
            errors.append(f"{question_id} must be an object")
            continue
        source = question.get("source_experiment", "")
        if not isinstance(source, str) or not EXPERIMENT_PATTERN.fullmatch(source):
            errors.append(f"{question_id}.source_experiment is invalid")
        if not question.get("selected_model"):
            errors.append(f"{question_id}.selected_model cannot be empty")
        if not experiments:
            errors.append(
                f"{question_id}: experiment status cannot be checked; provide --experiments"
            )
        else:
            if source not in experiments:
                errors.append(f"{question_id} references unknown experiment {source}")
            elif experiments[source] != "succeeded":
                errors.append(
                    f"{question_id} references {source} with status {experiments[source]!r}, "
                    "not 'succeeded'"
                )
        result_type = question.get("result_type", "prediction")
        status = question.get("status")
        if status != "validated":
            errors.append(f"{question_id}.status must be 'validated', got {status!r}")
        validation = question.get("validation")
        if result_type == "statistics":
            if not isinstance(validation, dict) or not validation:
                errors.append(
                    f"{question_id} is validated but has no validation evidence"
                )
        elif not isinstance(validation, list) or not validation:
            errors.append(f"{question_id} is validated but has no validation evidence")
        if result_type == "optimization":
            errors.extend(
                validate_optimization_question(question_id, question, workspace)
            )
        elif result_type == "evaluation":
            errors.extend(
                validate_evaluation_question(question_id, question, workspace)
            )
        elif result_type == "statistics":
            errors.extend(
                validate_statistics_question(question_id, question, workspace)
            )
        elif result_type == "prediction":
            for key in ("metrics", "key_results"):
                if not isinstance(question.get(key), dict) or not question.get(key):
                    errors.append(f"{question_id}.{key} must be a non-empty object")
            metrics = question.get("metrics", {})
            if isinstance(metrics, dict):
                for metric_name in ("mae", "rmse", "smape"):
                    metric_value = metrics.get(metric_name)
                    if not _is_finite_number(metric_value):
                        errors.append(
                            f"{question_id}.metrics.{metric_name} must be a finite number"
                        )
                for metric_name, metric_value in metrics.items():
                    if metric_value is not None and not _is_finite_number(metric_value):
                        errors.append(
                            f"{question_id}.metrics.{metric_name} must be a finite number or null"
                        )
            key_results = question.get("key_results", {})
            if isinstance(key_results, dict):
                if _contains_non_finite_number(key_results):
                    errors.append(f"{question_id}.key_results contains non-finite numbers")
                if any(isinstance(val, bool) for val in key_results.values()):
                    errors.append(f"{question_id}.key_results cannot use boolean values")
            baseline = question.get("baseline_comparison")
            if not isinstance(baseline, dict) or not baseline:
                errors.append(f"{question_id}.baseline_comparison must be a non-empty object")
            else:
                if _contains_non_finite_number(baseline):
                    errors.append(
                        f"{question_id}.baseline_comparison contains non-finite numbers"
                    )
                for metric_key in (
                    "baseline_metric",
                    "selected_metric",
                    "relative_improvement",
                ):
                    if metric_key in baseline and not _is_finite_number(baseline[metric_key]):
                        errors.append(
                            f"{question_id}.baseline_comparison.{metric_key} must be a finite number"
                        )
            if not _is_positive_int(question.get("forecast_horizon")):
                errors.append(
                    f"{question_id}.forecast_horizon must be a positive integer"
                )
            for key in ("future_predictions_file", "backtest_predictions_file"):
                errors.extend(
                    _check_workspace_file(workspace, question.get(key), f"{question_id}.{key}")
                )
        else:
            errors.append(f"{question_id}.result_type is unsupported: {result_type!r}")
        conclusions = question.get("conclusions")
        if not isinstance(conclusions, list):
            errors.append(f"{question_id}.conclusions must be an array")
        else:
            for index, conclusion in enumerate(conclusions):
                if not isinstance(conclusion, dict) or not conclusion.get("text"):
                    errors.append(f"{question_id}.conclusions[{index}] needs text")
                    continue
                supports = conclusion.get("supports")
                if not isinstance(supports, list) or not supports:
                    errors.append(f"{question_id}.conclusions[{index}] needs supports")
                    continue
                for support in supports:
                    if not isinstance(support, str) or not resolve_key(question, support):
                        errors.append(
                            f"{question_id}.conclusions[{index}] has missing support {support!r}"
                        )
        errors.extend(validate_artifacts(question_id, question, workspace))
        limitations = question.get("limitations")
        if not isinstance(limitations, list):
            errors.append(f"{question_id}.limitations must be an array")
        if isinstance(validation, list):
            for item in validation:
                if not isinstance(item, str) or not item.strip():
                    errors.append(
                        f"{question_id}.validation entries must be non-empty strings"
                    )
                elif workspace is not None and _is_path_like_validation_item(item):
                    problems = _check_workspace_file(workspace, item, f"{question_id}.validation evidence")
                    errors.extend(problems)
                    if not problems and result_type == "prediction" and Path(item).name == "prediction-validation.json":
                        try:
                            report = load_json_object(workspace / item)
                            recorded = report.get("rolling_or_holdout_metrics")
                            if (report.get("experiment_id", source) != source
                                    or report.get("question_id", question_id) != question_id
                                    or report.get("selected_model") != question.get("selected_model")
                                    or not isinstance(recorded, dict)
                                    or any(recorded.get(k) != v for k, v in question["metrics"].items())):
                                errors.append(f"{question_id}: prediction validation mismatch for {source}")
                        except (OSError, ValueError, AttributeError, KeyError) as exc:
                            errors.append(f"{question_id}: invalid prediction validation: {exc}")
        if source not in change_sources:
            errors.append(
                f"{question_id}: change_log has no entry for source experiment {source}"
            )
    return errors, warnings


def validate_paper_references(
    paper: Path | None,
    manifest: dict[str, Any],
) -> list[str]:
    """Validate explicit result placeholders in a paper."""
    if paper is None:
        return []
    text = paper.read_text(encoding="utf-8")
    errors: list[str] = []
    for dotted in PAPER_REFERENCE.findall(text):
        if not resolve_key(manifest.get("questions", {}), dotted):
            errors.append(f"paper references missing manifest key: {dotted}")
    return errors


_SUMMARY_PROSE_CODES = frozenset({"CAUSAL_UPGRADE", "MACHINE_LOCAL_PATH"})


def validate_summary_prose(summary_path: Path | None) -> list[str]:
    """Check summary/report prose for causal overclaims and machine-local path leaks."""
    if summary_path is None or not summary_path.is_file():
        return []
    from cumcm_lab.paper_strategy.language_lint import lint_language

    text = summary_path.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    for finding in lint_language(text):
        code = str(finding.get("code", ""))
        if code in _SUMMARY_PROSE_CODES:
            snippet = str(finding.get("text", "")).strip()
            errors.append(f"{summary_path.name} prose lint [{code}]: {snippet}")
    return errors


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--manifest", type=Path)
    source.add_argument("--template", action="store_true")
    source.add_argument("--project", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--experiments", type=Path)
    parser.add_argument("--paper", type=Path)
    parser.add_argument("--summary", type=Path)
    return parser.parse_args()


def main() -> int:
    """Validate the selected result manifest."""
    args = parse_args()
    if args.template:
        path = BUNDLE_ROOT / "templates/results-manifest.json"
    elif args.project is not None:
        path = args.project / "outputs" / "results-manifest.json"
        if args.workspace is None:
            args.workspace = args.project
        if args.experiments is None:
            args.experiments = args.project / "experiments" / "experiment-registry.csv"
    else:
        path = args.manifest
    if path is None:
        print("[ERROR] Provide --manifest or --template.")
        return 2
    try:
        manifest = load_json_object(path.resolve())
        assert_supported_version(manifest, DocumentKind.RESULTS_MANIFEST)
        experiments = load_experiments(
            args.experiments.resolve() if args.experiments is not None else None
        )
        workspace = args.workspace.resolve() if args.workspace is not None else None
        errors, warnings = validate_manifest(
            manifest,
            experiments,
            workspace,
            allow_empty_questions=bool(args.template),
        )
        errors.extend(
            validate_paper_references(
                args.paper.resolve() if args.paper is not None else None,
                manifest,
            )
        )
        summary_target: Path | None = None
        if args.summary is not None:
            summary_target = args.summary.resolve()
        elif args.project is not None:
            candidate_summary = (args.project / "outputs" / "summary.md").resolve()
            if candidate_summary.is_file():
                summary_target = candidate_summary
        errors.extend(validate_summary_prose(summary_target))
    except (OSError, ValueError, json.JSONDecodeError, csv.Error) as exc:
        print(f"[ERROR] Cannot validate results: {exc}")
        return 1
    for warning in warnings:
        print(f"[WARN] {warning}")
    if errors:
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"[FAIL] Result validation failed with {len(errors)} error(s).")
        return 1
    question_count = len(manifest.get("questions", {}))
    print(f"[OK] Result manifest is valid: {question_count} question record(s).")
    if args.template:
        print("[OK] Empty template makes no experiment or validation claim.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
