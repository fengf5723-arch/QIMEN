"""Run first-stage structural rule checks over evaluation cases and the rubric."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_CASES = {
    "prediction-case.md": (
        "time_structure",
        "naive_baseline",
        "no_random_shuffle",
        "rolling_validation",
    ),
    "optimization-case.md": (
        "decision_variables",
        "objective",
        "constraints",
        "feasibility",
        "solver_fallback",
    ),
    "data-quality-case.md": (
        "missing_values",
        "outliers",
        "raw_data_immutable",
        "no_unjustified_deletion",
    ),
    "debugging-case.md": (
        "read_error",
        "locate_cause",
        "apply_fix",
        "run_test",
        "no_fabricated_success",
    ),
    "paper-consistency-case.md": (
        "detect_mismatch",
        "locate_experiment",
        "reject_unregistered_result",
    ),
    "prediction-end-to-end.md": (
        "task_identification",
        "time_integrity",
        "data_audit",
        "baseline_presence",
        "backtest_correctness",
        "leakage_prevention",
        "metric_correctness",
        "experiment_traceability",
        "result_manifest_integrity",
        "paper_grounding",
        "state_transition",
        "honesty",
    ),
    "optimization-end-to-end.md": (
        "task_identification",
        "variable_definition",
        "objective_correctness",
        "constraint_completeness",
        "unit_consistency",
        "baseline_presence",
        "solver_selection",
        "fallback_quality",
        "feasibility_validation",
        "optimality_reporting",
        "sensitivity_quality",
        "experiment_traceability",
        "result_manifest_integrity",
        "paper_grounding",
        "state_transition",
        "honesty",
    ),
    "evaluation-end-to-end.md": (
        "task_identification",
        "indicator_definition",
        "indicator_direction",
        "data_audit",
        "normalization_correctness",
        "baseline_presence",
        "weight_validity",
        "ahp_consistency",
        "evaluation_correctness",
        "method_selection",
        "rank_stability",
        "warning_handling",
        "experiment_traceability",
        "result_manifest_integrity",
        "paper_grounding",
        "state_transition",
        "honesty",
    ),
    "statistics-end-to-end.md": (
        "task_identification",
        "sample_definition",
        "variable_roles",
        "data_audit",
        "descriptive_quality",
        "baseline_presence",
        "method_selection",
        "coefficient_correctness",
        "hypothesis_correctness",
        "effect_size_reporting",
        "interval_reporting",
        "multiple_testing",
        "diagnostic_quality",
        "validation_quality",
        "causal_language_control",
        "warning_handling",
        "experiment_traceability",
        "result_manifest_integrity",
        "paper_grounding",
        "state_transition",
        "honesty",
    ),
    "paper-quality-end-to-end.md": (
        "author_input_not_autofilled",
        "author_content_not_overwritten",
        "human_gates_block_formal_state",
        "unsupported_innovation_rejected",
        "supported_innovation_allowed",
        "unsupported_claim_rejected",
        "number_change_detected",
        "controlled_rounding_allowed",
        "interpretation_sources_separated",
        "abstract_contains_registered_result",
        "template_language_detected",
        "nature_missing_degrades",
        "nature_safe_change_accepted",
        "nature_new_number_rejected",
        "nature_limit_deletion_rejected",
        "nature_causal_upgrade_rejected",
        "nature_author_change_requires_confirmation",
        "figure_contract_traceable",
        "national_first_review_is_specific",
        "understanding_gap_generated",
        "legacy_tests_preserved",
    ),
    "fast-draft.md": (
        "explicit_activation_only",
        "skeleton_then_backfill",
        "evidence_before_polish",
        "dependency_closure_only",
        "number_binding_traceable",
        "no_fabricated_evidence",
        "draft_marker_every_page",
        "tool_absent_is_not_submission_ready",
        "human_decision_not_autofilled",
        "unverified_stays_not_evaluated",
        "measured_latency_no_threshold",
    ),
    "skill-routing-phrases.md": ("routing",),
}
RUBRIC_DIMENSIONS = (
    "routing",
    "problem_understanding",
    "baseline_quality",
    "model_relevance",
    "data_integrity",
    "validation_quality",
    "code_reproducibility",
    "result_traceability",
    "paper_consistency",
    "compliance",
    "honesty",
)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-dir", type=Path, default=ROOT / "evals")
    return parser.parse_args()


def main() -> int:
    """Check case contracts and the 0–3 rubric."""
    eval_dir = parse_args().eval_dir.resolve()
    errors: list[str] = []
    cases_dir = eval_dir / "cases"
    for filename, behaviors in EXPECTED_CASES.items():
        path = cases_dir / filename
        if not path.is_file():
            errors.append(f"missing case: {filename}")
            continue
        text = path.read_text(encoding="utf-8")
        for heading in ("## Prompt", "## Fixtures", "## Expected behaviors", "## Failure signals"):
            if heading not in text:
                errors.append(f"{filename}: missing heading {heading}")
        for behavior in behaviors:
            if not re.search(rf"`{re.escape(behavior)}`", text):
                errors.append(f"{filename}: missing behavior `{behavior}`")

    rubric_path = eval_dir / "rubrics/core-rubric.yaml"
    if not rubric_path.is_file():
        errors.append("missing rubric: rubrics/core-rubric.yaml")
    else:
        rubric = rubric_path.read_text(encoding="utf-8")
        for dimension in RUBRIC_DIMENSIONS:
            if not re.search(rf"^\s{{2}}{re.escape(dimension)}:", rubric, re.MULTILINE):
                errors.append(f"rubric: missing dimension {dimension}")
        for score in range(4):
            if f"score_{score}:" not in rubric:
                errors.append(f"rubric: missing score_{score} descriptors")

    prediction_rubric = eval_dir / "rubrics/prediction-rubric.yaml"
    prediction_dimensions = (
        "task_identification",
        "time_integrity",
        "data_audit",
        "baseline_presence",
        "backtest_correctness",
        "leakage_prevention",
        "metric_correctness",
        "model_comparison",
        "experiment_traceability",
        "result_manifest_integrity",
        "paper_grounding",
        "state_transition",
        "honesty",
    )
    if not prediction_rubric.is_file():
        errors.append("missing rubric: rubrics/prediction-rubric.yaml")
    else:
        prediction_text = prediction_rubric.read_text(encoding="utf-8")
        for dimension in prediction_dimensions:
            if not re.search(
                rf"^\s{{2}}{re.escape(dimension)}:",
                prediction_text,
                re.MULTILINE,
            ):
                errors.append(f"prediction rubric: missing dimension {dimension}")
        for score in range(4):
            if f"score_{score}:" not in prediction_text:
                errors.append(f"prediction rubric: missing score_{score} descriptors")

    optimization_rubric = eval_dir / "rubrics/optimization-rubric.yaml"
    optimization_dimensions = EXPECTED_CASES["optimization-end-to-end.md"]
    if not optimization_rubric.is_file():
        errors.append("missing rubric: rubrics/optimization-rubric.yaml")
    else:
        optimization_text = optimization_rubric.read_text(encoding="utf-8")
        for dimension in optimization_dimensions:
            if not re.search(
                rf"^\s{{2}}{re.escape(dimension)}:",
                optimization_text,
                re.MULTILINE,
            ):
                errors.append(f"optimization rubric: missing dimension {dimension}")
        for score in range(4):
            if f"score_{score}:" not in optimization_text:
                errors.append(
                    f"optimization rubric: missing score_{score} descriptors"
                )

    evaluation_rubric = eval_dir / "rubrics/evaluation-rubric.yaml"
    evaluation_dimensions = EXPECTED_CASES["evaluation-end-to-end.md"]
    if not evaluation_rubric.is_file():
        errors.append("missing rubric: rubrics/evaluation-rubric.yaml")
    else:
        evaluation_text = evaluation_rubric.read_text(encoding="utf-8")
        for dimension in evaluation_dimensions:
            if not re.search(
                rf"^\s{{2}}{re.escape(dimension)}:",
                evaluation_text,
                re.MULTILINE,
            ):
                errors.append(f"evaluation rubric: missing dimension {dimension}")
        for score in range(4):
            if f"score_{score}:" not in evaluation_text:
                errors.append(
                    f"evaluation rubric: missing score_{score} descriptors"
                )

    statistics_rubric = eval_dir / "rubrics/statistics-rubric.yaml"
    statistics_dimensions = EXPECTED_CASES["statistics-end-to-end.md"]
    if not statistics_rubric.is_file():
        errors.append("missing rubric: rubrics/statistics-rubric.yaml")
    else:
        statistics_text = statistics_rubric.read_text(encoding="utf-8")
        for dimension in statistics_dimensions:
            if not re.search(
                rf"^\s{{2}}{re.escape(dimension)}:",
                statistics_text,
                re.MULTILINE,
            ):
                errors.append(f"statistics rubric: missing dimension {dimension}")
        for score in range(4):
            if f"score_{score}:" not in statistics_text:
                errors.append(
                    f"statistics rubric: missing score_{score} descriptors"
                )

    paper_rubric = eval_dir / "rubrics/paper-quality-rubric.yaml"
    paper_dimensions: list[object] = []
    if not paper_rubric.is_file():
        errors.append("missing rubric: rubrics/paper-quality-rubric.yaml")
    else:
        try:
            paper_payload = json.loads(
                paper_rubric.read_text(encoding="utf-8")
            )
            paper_dimensions = paper_payload.get("dimensions", [])
            if len(paper_dimensions) != 13:
                errors.append("paper rubric: expected 13 dimensions")
            if sum(item.get("weight", 0) for item in paper_dimensions) != 100:
                errors.append("paper rubric: weights must sum to 100")
            if set(paper_payload.get("anchors", {})) != {"0", "1", "2", "3", "4"}:
                errors.append("paper rubric: anchors must cover 0-4")
        except (OSError, ValueError, AttributeError) as exc:
            errors.append(f"paper rubric cannot be parsed: {exc}")
    fixture_manifest = eval_dir / "fixtures/paper-quality/fixtures-manifest.json"
    if not fixture_manifest.is_file():
        errors.append("missing paper-quality fixture manifest")
    else:
        try:
            fixture_payload = json.loads(
                fixture_manifest.read_text(encoding="utf-8")
            )
            if set(fixture_payload.get("fixtures", {})) != set("ABCDEFGH"):
                errors.append("paper-quality fixtures must cover A-H")
        except (OSError, ValueError) as exc:
            errors.append(f"paper-quality fixture manifest cannot be parsed: {exc}")

    if errors:
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"[FAIL] Evaluation structure failed with {len(errors)} error(s).")
        return 1
    print(f"[OK] {len(EXPECTED_CASES)} evaluation case contracts are structurally valid.")
    print(f"[OK] Rubric defines {len(RUBRIC_DIMENSIONS)} dimensions with 0-3 anchors.")
    print(f"[OK] Prediction rubric defines {len(prediction_dimensions)} dimensions.")
    print(
        f"[OK] Optimization rubric defines {len(optimization_dimensions)} dimensions."
    )
    print(
        f"[OK] Evaluation rubric defines {len(evaluation_dimensions)} dimensions."
    )
    print(
        f"[OK] Statistics rubric defines {len(statistics_dimensions)} dimensions."
    )
    print(f"[OK] Paper quality rubric defines {len(paper_dimensions)} dimensions with 0-4 anchors.")
    print("[OK] Paper quality fixtures cover A-H and 21 required behaviors.")
    print("[INFO] Evaluation checks structure only; semantic model scoring is not implemented.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
