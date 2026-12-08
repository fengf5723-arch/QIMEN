"""Validate a JSON-compatible YAML project state and its transitions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

try:
    from _bootstrap import bootstrap_bundle
    from validate_results import (
        EXPERIMENT_PATTERN,
        load_experiments,
        validate_manifest,
    )
except ModuleNotFoundError:  # imported as scripts.validate_state
    from scripts._bootstrap import bootstrap_bundle
    from scripts.validate_results import (
        EXPERIMENT_PATTERN,
        load_experiments,
        validate_manifest,
    )

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.schemas.versioning import (  # noqa: E402
    DocumentKind,
    assert_supported_version,
)
from cumcm_lab.paper_strategy.config import (  # noqa: E402
    load_manifest_question,
    semantic_gate_enabled,
)
from cumcm_lab.paper_strategy.claim_ledger import (  # noqa: E402
    claim_semantics_gate_enabled,
)
from cumcm_lab.paper_strategy.validation import (  # noqa: E402
    paper_dependency_snapshot_hash,
)
from cumcm_lab.reasoning import (  # noqa: E402
    evaluate_modeling_reasoning_gate,
    reasoning_contracts,
)
STATES = (
    "INTAKE",
    "PROBLEM_PARSED",
    "DATA_AUDITED",
    "BASELINE_READY",
    "MODEL_SELECTED",
    "IMPLEMENTED",
    "VALIDATED",
    "PAPER_DRAFTED",
    "REVIEWED",
    "SUBMISSION_READY",
)

REQUIREMENTS = {
    "INTAKE": (),
    "PROBLEM_PARSED": (
        "materials_registered",
        "mode_confirmed",
        "questions_mapped",
        "constraints_recorded",
    ),
    "DATA_AUDITED": ("data_audit_recorded",),
    "BASELINE_READY": ("baseline_defined",),
    "MODEL_SELECTED": ("model_selected", "validation_designed"),
    "IMPLEMENTED": ("code_run", "experiment_registered", "outputs_generated"),
    "VALIDATED": ("validation_completed",),
    "PAPER_DRAFTED": ("paper_traceable",),
    "REVIEWED": ("strict_review_completed",),
    "SUBMISSION_READY": ("submission_checks_completed", "compliance_checked"),
}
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


def cumulative_requirements(state: str) -> list[str]:
    """Return checklist keys required at or before the current state."""
    required: list[str] = []
    for item in STATES[: STATES.index(state) + 1]:
        required.extend(REQUIREMENTS[item])
    return required


def load_state(path: Path) -> dict[str, Any]:
    """Load JSON-compatible YAML using the standard library."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("state must be an object")
    assert_supported_version(value, DocumentKind.PROJECT_STATE)
    return value


def validate_transition(previous: str | None, current: str) -> str | None:
    """Return an error for an illegal transition, or None."""
    if current not in STATES:
        return f"unknown to_state: {current}"
    if previous is None:
        return None if current == "INTAKE" else "initial transition must enter INTAKE"
    if previous not in STATES:
        return f"unknown from_state: {previous}"
    old_index = STATES.index(previous)
    new_index = STATES.index(current)
    if new_index in {old_index, old_index + 1} or new_index < old_index:
        return None
    return (
        f"illegal transition {previous} -> {current}; only one-step advances, "
        "same-state evidence refreshes, or rollback are allowed"
    )


def validate_evaluation_warning_gates(
    workspace_root: Path,
    evidence: list[Any],
) -> list[str]:
    """Validate warning snapshots for warning-gated modeling results."""
    manifest_path = workspace_root / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        return []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot inspect evaluation warning gates: {exc}"]
    questions = manifest.get("questions") if isinstance(manifest, dict) else None
    if not isinstance(questions, dict):
        return []
    errors: list[str] = []
    evidence_paths = {item for item in evidence if isinstance(item, str)}
    for question_id, question in questions.items():
        if (
            not isinstance(question, dict)
            or question.get("result_type") not in {"evaluation", "statistics"}
            or question.get("status") != "validated"
        ):
            continue
        if question.get("result_type") == "statistics":
            validation = question.get("validation")
            if not isinstance(validation, dict):
                errors.append(
                    f"{question_id} validated statistics result lacks validation"
                )
            else:
                if validation.get("status") != "passed":
                    errors.append(
                        f"{question_id} statistics validation.status must be 'passed'"
                    )
                gates = validation.get("gates")
                if not isinstance(gates, dict):
                    errors.append(
                        f"{question_id} statistics validation.gates must be an object"
                    )
                else:
                    missing = sorted(STATISTICS_VALIDATION_GATES - set(gates))
                    unexpected = sorted(set(gates) - STATISTICS_VALIDATION_GATES)
                    if missing:
                        errors.append(
                            f"{question_id} statistics validation.gates is missing: "
                            + ", ".join(missing)
                        )
                    if unexpected:
                        errors.append(
                            f"{question_id} statistics validation.gates is unexpected: "
                            + ", ".join(unexpected)
                        )
                    failed = sorted(
                        name for name, passed in gates.items() if passed is not True
                    )
                    if failed:
                        errors.append(
                            f"{question_id} statistics validation has failed gate(s): "
                            + ", ".join(failed)
                        )
                if not isinstance(validation.get("details"), dict):
                    errors.append(
                        f"{question_id} statistics validation.details must be an object"
                    )
        experiment_id = question.get("source_experiment")
        snapshot_relative = question.get("warning_snapshot_file")
        expected = (
            f"experiments/runs/{experiment_id}/warnings-snapshot.json"
            if isinstance(experiment_id, str)
            else ""
        )
        if not isinstance(snapshot_relative, str) or not snapshot_relative:
            errors.append(
                f"{question_id} validated evaluation lacks warning_snapshot_file"
            )
            continue
        if snapshot_relative != expected:
            errors.append(
                f"{question_id} warning_snapshot_file must be {expected}"
            )
            continue
        if snapshot_relative not in evidence_paths:
            errors.append(
                f"{question_id} warning snapshot is absent from state evidence: "
                f"{snapshot_relative}"
            )
        snapshot_path = (workspace_root / snapshot_relative).resolve()
        try:
            snapshot_path.relative_to(workspace_root.resolve())
        except ValueError:
            errors.append(
                f"{question_id} warning snapshot escapes the workspace"
            )
            continue
        try:
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(
                f"{question_id} warning snapshot cannot be read: {exc}"
            )
            continue
        records = snapshot.get("warnings") if isinstance(snapshot, dict) else None
        if (
            not isinstance(snapshot, dict)
            or snapshot.get("schema_version") != 1
            or not isinstance(records, list)
        ):
            errors.append(
                f"{question_id} warning snapshot has an invalid root contract"
            )
            continue
        for index, warning in enumerate(records):
            label = f"{question_id} warning snapshot record {index}"
            if not isinstance(warning, dict):
                errors.append(f"{label} must be an object")
                continue
            if warning.get("experiment_id") != experiment_id:
                errors.append(f"{label} does not match source_experiment")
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
            elif (
                warning.get("severity") == "high"
                and warning.get("resolved") is not True
            ):
                errors.append(
                    f"{question_id} has unresolved high warning "
                    f"{warning.get('code', warning.get('warning_id'))} "
                    "in its validation snapshot"
                )
    return errors


def validate_paper_quality_gates(workspace_root: Path, current: str) -> list[str]:
    """Require per-question paper and review gate reports at formal states."""
    if STATES.index(current) < STATES.index("PAPER_DRAFTED"):
        return []
    manifest_path = workspace_root / "outputs" / "results-manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot inspect paper quality gates: {exc}"]
    questions = manifest.get("questions", {}) if isinstance(manifest, dict) else {}
    if not isinstance(questions, dict) or not questions:
        return ["PAPER_DRAFTED requires at least one manifest question"]
    errors: list[str] = []
    for question_id in questions:
        current_context_hash: str | None = None
        if semantic_gate_enabled(workspace_root) or claim_semantics_gate_enabled(
            workspace_root
        ):
            try:
                question = load_manifest_question(workspace_root, question_id)
                current_context_hash = paper_dependency_snapshot_hash(
                    workspace_root, question_id, question
                )
            except (KeyError, OSError, ValueError) as exc:
                errors.append(f"{question_id} semantic dependency freshness failed: {exc}")
                continue
        paper_path = workspace_root / "analysis" / f"{question_id}-paper-gates.json"
        try:
            paper = json.loads(paper_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{question_id} paper gate report cannot be read: {exc}")
            continue
        if not isinstance(paper, dict) or paper.get("passed") is not True:
            errors.append(f"{question_id} PAPER_DRAFTED gates did not pass")
        if current_context_hash is not None and paper.get(
            "semantic_binding_snapshot_hash"
        ) != current_context_hash:
            errors.append(f"{question_id} paper gate report is stale")
        if paper.get("unsupported_claim_count") != 0:
            errors.append(f"{question_id} has unsupported claims")
        if paper.get("untraced_number_count") != 0:
            errors.append(f"{question_id} has UNTRACED_NUMBER findings")
        missing = paper.get("missing_required_human_gates")
        if not isinstance(missing, list) or missing:
            errors.append(f"{question_id} lacks required H gates")
        if STATES.index(current) >= STATES.index("REVIEWED"):
            reviewed_path = workspace_root / "analysis" / f"{question_id}-reviewed-gates.json"
            try:
                reviewed = json.loads(reviewed_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"{question_id} reviewed gate report cannot be read: {exc}")
                continue
            if not isinstance(reviewed, dict) or reviewed.get("passed") is not True:
                errors.append(f"{question_id} REVIEWED gates did not pass")
    return errors


def _validate_workspace_evidence_file(
    workspace_root: Path,
    item: Any,
    label: str,
) -> str | None:
    """Verify an evidence reference is a workspace-confined regular file."""
    if not isinstance(item, str) or not item.strip():
        return f"{label} entries must be non-empty strings"
    candidate = Path(item)
    if candidate.is_absolute():
        return f"{label} path escapes workspace: {item}"
    root_resolved = workspace_root.resolve()
    resolved = (workspace_root / candidate).resolve()
    if not resolved.is_relative_to(root_resolved):
        return f"{label} path escapes workspace: {item}"
    if not resolved.is_file():
        return f"{label} file does not exist: {item}"
    return None


def _has_full_manifest_record(question: dict[str, Any]) -> bool:
    """Return True when a manifest question carries domain result fields."""
    return any(
        key in question
        for key in (
            "selected_model",
            "metrics",
            "objective_value",
            "weights",
            "primary_results",
        )
    )


def validate_results_for_state(workspace_root: Path, current: str) -> list[str]:
    """Require validated manifest records and succeeded registry links at >= VALIDATED."""
    if STATES.index(current) < STATES.index("VALIDATED"):
        return []
    manifest_path = workspace_root / "outputs" / "results-manifest.json"
    if not manifest_path.is_file():
        return [f"{current} requires outputs/results-manifest.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot read outputs/results-manifest.json: {exc}"]
    if not isinstance(manifest, dict):
        return ["outputs/results-manifest.json must contain an object"]
    questions = manifest.get("questions")
    if not isinstance(questions, dict) or not questions:
        return [f"{current} requires at least one validated question in outputs/results-manifest.json"]

    errors: list[str] = []
    registry_path = workspace_root / "experiments" / "experiment-registry.csv"
    has_registry = registry_path.is_file()
    experiments: dict[str, str] = {}
    if has_registry:
        try:
            experiments = load_experiments(registry_path)
        except (OSError, ValueError) as exc:
            errors.append(f"cannot read experiment registry: {exc}")
            return errors
    elif (workspace_root / "project.yaml").is_file():
        errors.append(f"{current} requires experiments/experiment-registry.csv")

    any_full_record = False
    for question_id, question in questions.items():
        if not isinstance(question_id, str) or not isinstance(question, dict):
            errors.append(f"{question_id} in outputs/results-manifest.json must be an object")
            continue
        status = question.get("status")
        if status != "validated":
            errors.append(
                f"{question_id} has status {status!r} in outputs/results-manifest.json; "
                f"{current} requires 'validated'"
            )
        source = question.get("source_experiment", "")
        if not isinstance(source, str) or not EXPERIMENT_PATTERN.fullmatch(source):
            errors.append(f"{question_id}.source_experiment is invalid: {source!r}")
        elif has_registry:
            if source not in experiments:
                errors.append(
                    f"{question_id} references unknown experiment {source} in experiment-registry.csv"
                )
            elif experiments[source] != "succeeded":
                errors.append(
                    f"{question_id} references {source} with status {experiments[source]!r}, "
                    "not 'succeeded'"
                )
        if _has_full_manifest_record(question):
            any_full_record = True

    if any_full_record or (has_registry and "manifest_version" in manifest):
        effective_experiments = (
            experiments
            if has_registry
            else {
                str(q.get("source_experiment")): "succeeded"
                for q in questions.values()
                if isinstance(q, dict) and isinstance(q.get("source_experiment"), str)
            }
        )
        manifest_errors, _ = validate_manifest(
            manifest,
            effective_experiments,
            workspace_root,
            allow_empty_questions=False,
        )
        for item in manifest_errors:
            if item not in errors:
                errors.append(item)
    return errors


def validate_modeling_reasoning(
    workspace_root: Path,
    *,
    require_independent_validation: bool = False,
) -> list[str]:
    """Require canonical publication permission for every validated question."""
    contracts = reasoning_contracts(workspace_root)
    questions: dict[str, dict[str, Any] | None] = {}
    manifest_path = workspace_root / "outputs" / "results-manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        manifest = None
    manifest_questions = manifest.get("questions") if isinstance(manifest, dict) else None
    if isinstance(manifest_questions, dict):
        for question_id, question in manifest_questions.items():
            if (
                isinstance(question_id, str)
                and isinstance(question, dict)
                and (
                    question.get("status") == "validated"
                    or require_independent_validation
                )
            ):
                questions[question_id] = question
    for path in contracts:
        suffix = "-contract.json"
        question_id = path.name[: -len(suffix)] if path.name.endswith(suffix) else path.stem
        if question_id not in questions:
            candidate = (
                manifest_questions.get(question_id)
                if isinstance(manifest_questions, dict)
                and isinstance(manifest_questions.get(question_id), dict)
                else None
            )
            questions[question_id] = candidate
    if not questions:
        return ["Modeling Reasoning contract is missing for a managed project"]
    errors: list[str] = []
    for question_id, question in sorted(questions.items()):
        report = evaluate_modeling_reasoning_gate(
            workspace_root,
            question_id,
            question,
            require_independent_validation=require_independent_validation,
        )
        if not report["can_publish"]:
            codes = sorted({finding["code"] for finding in report.get("findings", [])})
            errors.append(
                f"Modeling Reasoning gate {question_id} did not permit publication: "
                + ", ".join(codes)
            )
    return errors


def validate_state(
    value: dict[str, Any],
    state_path: Path,
    check_files: bool,
) -> tuple[list[str], list[str]]:
    """Return errors and warnings for a state document."""
    errors: list[str] = []
    warnings: list[str] = []
    current = value.get("current_state")
    if current not in STATES:
        return [f"current_state must be one of: {', '.join(STATES)}"], warnings
    if not isinstance(value.get("project_name"), str):
        errors.append("project_name must be a string")
    if not isinstance(value.get("history"), list):
        errors.append("history must be an array")
    if not isinstance(value.get("evidence"), list):
        errors.append("evidence must be an array")
    if not isinstance(value.get("completion"), dict):
        errors.append("completion must be an object")
        return errors, warnings

    completion = value["completion"]
    for requirement in cumulative_requirements(current):
        if completion.get(requirement) is not True:
            errors.append(f"{current} requires completion.{requirement}=true")

    evidence = value.get("evidence", [])
    if current != "INTAKE" and not evidence:
        errors.append(f"{current} requires at least one current evidence file")
    workspace_root = state_path.parent.parent
    if check_files and isinstance(evidence, list):
        for item in evidence:
            ev_error = _validate_workspace_evidence_file(workspace_root, item, "evidence")
            if ev_error is not None:
                errors.append(ev_error)
        if STATES.index(current) >= STATES.index("MODEL_SELECTED"):
            errors.extend(
                validate_modeling_reasoning(
                    workspace_root,
                    require_independent_validation=(
                        STATES.index(current) >= STATES.index("VALIDATED")
                    ),
                )
            )
        if STATES.index(current) >= STATES.index("VALIDATED"):
            errors.extend(validate_results_for_state(workspace_root, current))
            errors.extend(
                validate_evaluation_warning_gates(workspace_root, evidence)
            )
        errors.extend(validate_paper_quality_gates(workspace_root, current))

    history = value.get("history", [])
    if isinstance(history, list):
        for index, event in enumerate(history):
            if not isinstance(event, dict):
                errors.append(f"history[{index}] must be an object")
                continue
            transition_error = validate_transition(
                event.get("from_state"),
                event.get("to_state", ""),
            )
            if transition_error:
                errors.append(f"history[{index}]: {transition_error}")
            if index > 0 and isinstance(history[index - 1], dict):
                expected_from = history[index - 1].get("to_state")
                if event.get("from_state") != expected_from:
                    errors.append(
                        f"history[{index}]: from_state must equal the prior to_state "
                        f"({expected_from})"
                    )
            if not event.get("timestamp"):
                errors.append(f"history[{index}]: timestamp is required")
            if not event.get("reason"):
                errors.append(f"history[{index}]: reason is required")
            if not isinstance(event.get("evidence"), list):
                errors.append(f"history[{index}]: evidence must be an array")
            else:
                if event.get("from_state") is not None and not event["evidence"]:
                    errors.append(f"history[{index}]: transition evidence cannot be empty")
                if check_files:
                    for item in event["evidence"]:
                        hist_error = _validate_workspace_evidence_file(
                            workspace_root,
                            item,
                            f"history[{index}].evidence",
                        )
                        if hist_error is not None:
                            errors.append(hist_error)
        if history and isinstance(history[-1], dict):
            if history[-1].get("to_state") != current:
                errors.append("current_state must match the last history to_state")
        elif current != "INTAKE":
            errors.append("advanced state must have transition history")

    if current == "SUBMISSION_READY" and value.get("reason", "").strip() == "":
        errors.append("SUBMISSION_READY requires a non-empty reason")
    return errors, warnings


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state_file", type=Path, nargs="?")
    parser.add_argument("--template", action="store_true", help="Validate the bundled template.")
    parser.add_argument("--project", type=Path, help="Validate <project>/state/project-state.yaml.")
    parser.add_argument(
        "--no-file-check",
        action="store_true",
        help="Do not verify evidence paths relative to the workspace.",
    )
    return parser.parse_args()


def main() -> int:
    """Validate the requested state file."""
    args = parse_args()
    selected = sum(
        item is not None and item is not False
        for item in (args.state_file, args.template, args.project)
    )
    if selected > 1:
        print("[ERROR] Choose one of a state file, --project, or --template.")
        return 2
    if args.template:
        path = BUNDLE_ROOT / "templates/project-state.yaml"
    elif args.project is not None:
        path = args.project / "state" / "project-state.yaml"
    else:
        path = args.state_file
    if path is None:
        print("[ERROR] Provide a state file or --template.")
        return 2
    try:
        path = path.resolve()
        state = load_state(path)
        errors, warnings = validate_state(
            state,
            path,
            check_files=not args.no_file_check and not args.template,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"[ERROR] Cannot read JSON-compatible YAML state: {exc}")
        return 1
    for warning in warnings:
        print(f"[WARN] {warning}")
    if errors:
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"[FAIL] State validation failed with {len(errors)} error(s).")
        return 1
    print(f"[OK] State is valid at {state['current_state']}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
