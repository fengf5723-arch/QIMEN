"""Validate v1/v2 artifact indexes without modifying a project."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.validate_artifacts
    from scripts._bootstrap import bootstrap_bundle

BUNDLE_ROOT = bootstrap_bundle(__file__)

from cumcm_lab.workflows.artifacts import (  # noqa: E402
    artifact_index_version,
    verify_artifact_index,
)


def _question_map(manifest: dict[str, object]) -> dict[str, dict[str, object]]:
    """Return question records from current or immutable legacy manifests."""
    questions = manifest.get("questions", {})
    if isinstance(questions, dict):
        return {
            str(question_id): record
            for question_id, record in questions.items()
            if isinstance(record, dict)
        }
    if isinstance(questions, list):
        return {
            str(record.get("question_id")): record
            for record in questions
            if isinstance(record, dict) and record.get("question_id")
        }
    return {}


def _is_legacy_real_problem_manifest(document: object) -> bool:
    """Identify the pre-shared-schema real-problem manifest snapshot."""
    return (
        isinstance(document, dict)
        and document.get("schema_version") == 1
        and isinstance(document.get("problem_id"), str)
        and isinstance(document.get("questions"), list)
        and bool(_question_map(document))
    )


def _source_experiment_matches(
    question: object,
    detail: dict[str, object],
    experiment_id: object,
) -> bool:
    """Check terminal ownership while allowing immutable, unselected baselines."""
    if not isinstance(question, dict):
        return False
    expected_source = experiment_id
    if detail.get("workflow") == "paper_strategy":
        expected_source = detail.get("source_experiment")
    if question.get("source_experiment") == expected_source:
        return True
    return (
        question.get("selected_as_final_model") is False
        and detail.get("selected_for_paper") is False
    )


def _schema_errors(payload: dict[str, object]) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return []
    schema = json.loads(
        (BUNDLE_ROOT / "schemas" / "artifact-index.schema.json").read_text(
            encoding="utf-8"
        )
    )
    try:
        jsonschema.Draft202012Validator(
            schema,
            format_checker=jsonschema.FormatChecker(),
        ).validate(payload)
    except jsonschema.ValidationError as exc:
        location = "/".join(str(part) for part in exc.absolute_path)
        return [f"schema:{location}:{exc.message}"]
    return []


def _terminal_snapshot_errors(
    project: Path,
    payload: dict[str, object],
) -> list[str]:
    if payload.get("artifact_index_version") != 2:
        return []
    try:
        import jsonschema
    except ImportError:
        return []
    errors: list[str] = []
    artifacts = payload.get("artifacts", [])
    if not isinstance(artifacts, list):
        return errors
    by_role = {
        item.get("role"): item
        for item in artifacts
        if isinstance(item, dict)
    }
    for role, schema_name in (
        ("results_manifest", "result-manifest.schema.json"),
        ("project_state", "project-state.schema.json"),
    ):
        item = by_role.get(role)
        if not isinstance(item, dict):
            continue
        snapshot_relative = item.get("snapshot_path")
        if not isinstance(snapshot_relative, str):
            errors.append(f"{role}:missing snapshot")
            continue
        try:
            document = json.loads(
                (project / snapshot_relative).read_text(encoding="utf-8")
            )
            schema = json.loads(
                (BUNDLE_ROOT / "schemas" / schema_name).read_text(encoding="utf-8")
            )
            # Real-problem runs created before the shared result-manifest
            # migration contain an immutable list-based snapshot.  Its hash is
            # still verified by the artifact index, so validate its minimal
            # legacy contract here instead of rewriting history to the current
            # object-based schema.
            if not (
                role == "results_manifest"
                and _is_legacy_real_problem_manifest(document)
            ):
                jsonschema.Draft202012Validator(schema).validate(document)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{role}:{exc}")
        except jsonschema.ValidationError as exc:
            errors.append(f"{role}:schema:{exc.message}")
    manifest_item = by_role.get("results_manifest")
    if isinstance(manifest_item, dict) and payload.get("status") == "succeeded":
        snapshot_relative = manifest_item.get("snapshot_path")
        if isinstance(snapshot_relative, str):
            manifest = json.loads(
                (project / snapshot_relative).read_text(encoding="utf-8")
            )
            question = _question_map(manifest).get(str(payload.get("question_id")))
            detail: dict[str, object] = {}
            detail_path = (
                project
                / "experiments"
                / "runs"
                / str(payload.get("experiment_id"))
                / "experiment.json"
            )
            if detail_path.is_file():
                detail = json.loads(detail_path.read_text(encoding="utf-8"))
            if not _source_experiment_matches(
                question,
                detail,
                payload.get("experiment_id"),
            ):
                errors.append("results_manifest:source_experiment mismatch")
    return errors


def validate_project(project: Path, experiment: str | None = None) -> int:
    project = project.resolve()
    runs = project / "experiments" / "runs"
    if not runs.is_dir():
        print(f"[FAIL] {runs}: directory does not exist")
        print("[INFO] validated=0 failed=1")
        return 1
    selected = [runs / experiment] if experiment else sorted(
        path for path in runs.iterdir() if path.is_dir()
    )
    failures = 0
    validated = 0
    for run in selected:
        if not run.is_dir():
            failures += 1
            print(f"[FAIL] {run.name}: run directory does not exist")
            continue
        index_path = run / "artifact-index.json"
        if not index_path.is_file():
            if experiment is not None:
                failures += 1
                print(f"[FAIL] {run.name}: no artifact-index.json")
            else:
                print(f"[SKIP] {run.name}: no artifact-index.json")
            continue
        try:
            payload = json.loads(index_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("artifact index must be an object")
            version = artifact_index_version(payload)
            errors = [
                *_schema_errors(payload),
                *verify_artifact_index(project, payload),
                *_terminal_snapshot_errors(project, payload),
            ]
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors = [str(exc)]
            version = "unknown"
        validated += 1
        if errors:
            failures += 1
            print(f"[FAIL] {run.name}: v{version}: {errors[0]}")
        else:
            suffix = " legacy v1" if version == 1 else ""
            print(f"[OK] {run.name}: artifact index v{version}{suffix}")
    if validated == 0 and failures == 0:
        failures += 1
        print("[FAIL] no artifact-index.json validated")
    print(f"[INFO] validated={validated} failed={failures}")
    return 1 if (failures or validated == 0) else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--experiment")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return validate_project(args.project, args.experiment)


if __name__ == "__main__":
    raise SystemExit(main())
