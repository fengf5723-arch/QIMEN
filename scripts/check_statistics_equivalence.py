"""Run deterministic v0.5.1 statistics fixtures against golden contracts."""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.init_project import create_workspace  # noqa: E402
from src.cumcm_lab.statistics._workflow_context import (  # noqa: E402
    StatisticsPipelineError,
)
from src.cumcm_lab.statistics.config import load_statistics_config  # noqa: E402
from src.cumcm_lab.statistics.pipeline import run_statistics_pipeline  # noqa: E402
from src.cumcm_lab.workflows.artifacts import verify_artifact_index  # noqa: E402


FIXTURES = ROOT / "evals" / "fixtures" / "statistics"
GOLDEN = ROOT / "tests" / "golden" / "statistics"
CASES = {
    "a": "linear-regression-summary.json",
    "c": "logistic-summary.json",
    "d": "group-comparison-summary.json",
    "e": "paired-comparison-summary.json",
    "h": "failure-summary.json",
}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _close(actual: Any, expected: float, label: str) -> list[str]:
    try:
        value = float(actual)
    except (TypeError, ValueError):
        return [f"{label}: not numeric ({actual!r})"]
    tolerance = max(1e-10, abs(expected) * 1e-9)
    return [] if math.isclose(value, expected, rel_tol=1e-9, abs_tol=tolerance) else [
        f"{label}: expected {expected!r}, got {value!r}"
    ]


def _log_close(actual: Any, expected: float, label: str) -> list[str]:
    try:
        value = float(actual)
    except (TypeError, ValueError):
        return [f"{label}: not numeric ({actual!r})"]
    if value <= 0 or expected <= 0:
        return _close(value, expected, label)
    return (
        []
        if math.isclose(
            math.log10(value),
            math.log10(expected),
            rel_tol=1e-9,
            abs_tol=1e-9,
        )
        else [f"{label}: expected {expected!r}, got {value!r}"]
    )


def _copy_case(project: Path, letter: str) -> tuple[Path, dict[str, Any]]:
    destination = project / "data" / "processed"
    for suffix in ("data.csv", "variables.json", "hypotheses.json"):
        source = FIXTURES / f"fixture-{letter}-{suffix}"
        shutil.copy2(source, destination / source.name)
    config_source = FIXTURES / f"fixture-{letter}-config.json"
    config_path = destination / config_source.name
    shutil.copy2(config_source, config_path)
    config, _ = load_statistics_config(
        config_path,
        ROOT / "schemas" / "statistics-config.schema.json",
    )
    return config_path, config


def _warning_codes(detail: dict[str, Any]) -> set[str]:
    return {
        str(item.get("code"))
        for item in detail.get("warning_records", [])
        if isinstance(item, dict) and item.get("code")
    }


def _table(project: Path, experiment_id: str, question_id: str, suffix: str) -> Path:
    return (
        project
        / "outputs"
        / "tables"
        / f"{experiment_id}-{question_id}-{suffix}.csv"
    )


def _compare_success(
    project: Path,
    experiment_id: str,
    golden: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    run = project / "experiments" / "runs" / experiment_id
    detail = json.loads((run / "experiment.json").read_text(encoding="utf-8"))
    question_id = str(detail["question_id"])
    for field, current in (
        ("status", detail.get("status")),
        ("task_type", detail.get("task_type")),
        ("primary_method", detail.get("model_name")),
        ("sample_size", detail.get("sample_size")),
        ("state", detail.get("project_state")),
        ("multiple_testing_method", detail.get("multiple_testing_method")),
    ):
        if golden.get(field) != current:
            errors.append(f"{field}: expected {golden.get(field)!r}, got {current!r}")
    if _warning_codes(detail) != set(golden["warning_codes"]):
        errors.append(
            f"warning_codes: expected {golden['warning_codes']!r}, "
            f"got {sorted(_warning_codes(detail))!r}"
        )
    metrics = detail.get("metrics", {})
    for name, expected in golden.get("metrics", {}).items():
        if name == "estimate":
            continue
        comparator = _log_close if name == "p_value" else _close
        errors.extend(comparator(metrics.get(name), expected, f"metrics.{name}"))

    coefficients = {
        row.get("term"): row
        for row in _rows(
            _table(project, experiment_id, question_id, "coefficients")
        )
    }
    for term, expected in golden.get("coefficients", {}).items():
        errors.extend(
            _close(coefficients.get(term, {}).get("estimate"), expected, f"coef.{term}")
        )
    if "odds_ratios" in golden:
        for term, expected in golden["odds_ratios"].items():
            errors.extend(
                _close(
                    coefficients.get(term, {}).get("odds_ratio"),
                    expected,
                    f"odds_ratio.{term}",
                )
            )
    effects = {
        row.get("effect"): row
        for row in _rows(
            _table(project, experiment_id, question_id, "effect-sizes")
        )
    }
    for name, expected in golden.get("effect_sizes", {}).items():
        errors.extend(
            _close(effects.get(name, {}).get("estimate"), expected, f"effect.{name}")
        )
    if golden["task_type"] == "paired_comparison":
        errors.extend(
            _close(
                coefficients.get("after-before", {}).get("estimate"),
                golden["metrics"]["estimate"],
                "paired.estimate",
            )
        )
    if "posthoc_terms" in golden:
        hypotheses = _rows(
            _table(project, experiment_id, question_id, "hypothesis-results")
        )
        terms = sorted(
            row["term"]
            for row in hypotheses
            if row.get("method_role") == "posthoc"
        )
        if terms != sorted(golden["posthoc_terms"]):
            errors.append(f"posthoc terms differ: {terms!r}")

    manifest = json.loads(
        (project / "outputs" / "results-manifest.json").read_text(encoding="utf-8")
    )
    question = manifest["questions"][question_id]
    if question.get("source_experiment") != experiment_id:
        errors.append("result manifest source_experiment differs")
    index = json.loads((run / "artifact-index.json").read_text(encoding="utf-8"))
    errors.extend(f"artifact:{message}" for message in verify_artifact_index(project, index))
    roles = {item["role"] for item in index["artifacts"]}
    for role in ("experiment_detail", "run_summary", "results_manifest", "project_state"):
        if role not in roles:
            errors.append(f"artifact role missing: {role}")
    summary = json.loads((run / "run-summary.json").read_text(encoding="utf-8"))
    paper_text = "\n".join(
        (project / relative).read_text(encoding="utf-8")
        for relative in summary.get("paper_paths", [])
    )
    if experiment_id not in paper_text or golden["primary_method"] not in paper_text:
        errors.append("paper key facts differ")
    return errors


def _compare_failure(
    project: Path,
    experiment_id: str,
    golden: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    run = project / "experiments" / "runs" / experiment_id
    detail = json.loads((run / "experiment.json").read_text(encoding="utf-8"))
    for field in ("status", "task_type", "error_type", "error_message"):
        if detail.get(field) != golden[field]:
            errors.append(f"{field}: expected {golden[field]!r}, got {detail.get(field)!r}")
    if detail.get("sample_size") != golden["sample_size"]:
        errors.append("failure sample_size differs")
    if _warning_codes(detail) != set(golden["warning_codes"]):
        errors.append("failure warning codes differ")
    summary = json.loads((run / "run-summary.json").read_text(encoding="utf-8"))
    for field in ("manifest_updated", "state_updated", "coefficients_fabricated"):
        if summary.get(field) is not golden[field]:
            errors.append(f"failure {field} differs")
    index = json.loads((run / "artifact-index.json").read_text(encoding="utf-8"))
    errors.extend(f"artifact:{message}" for message in verify_artifact_index(project, index))
    roles = {item["role"] for item in index["artifacts"]}
    if "results_manifest" in roles or "project_state" in roles:
        errors.append("failure index fabricated successful terminal snapshots")
    return errors


def run_equivalence() -> list[str]:
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / "project"
        create_workspace(project, "statistics-equivalence", "learning", "", None)
        for letter, golden_name in CASES.items():
            golden = json.loads((GOLDEN / golden_name).read_text(encoding="utf-8"))
            config_path, config = _copy_case(project, letter)
            try:
                summary = run_statistics_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            except StatisticsPipelineError as exc:
                if golden["status"] != "failed":
                    errors.append(f"{letter}: unexpected failure: {exc}")
                    continue
                errors.extend(
                    f"{letter}:{message}"
                    for message in _compare_failure(
                        project,
                        exc.experiment_id,
                        golden,
                    )
                )
            else:
                if golden["status"] != "succeeded":
                    errors.append(f"{letter}: expected failure but succeeded")
                    continue
                errors.extend(
                    f"{letter}:{message}"
                    for message in _compare_success(
                        project,
                        summary.experiment_id,
                        golden,
                    )
                )
    return errors


def parse_args() -> argparse.Namespace:
    return argparse.ArgumentParser(description=__doc__).parse_args()


def main() -> int:
    parse_args()
    errors = run_equivalence()
    if errors:
        for error in errors:
            print(f"[FAIL] {error}")
        return 1
    print("[OK] Statistics equivalence: 4 success + 1 failure golden contracts.")
    print("[OK] Coefficients/metrics p-values/warnings/manifest/paper/artifacts match.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
