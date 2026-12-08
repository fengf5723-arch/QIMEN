"""Review/defense flow extracted from the public paper pipeline facade."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..experiments.state import advance_state
from .config import (
    load_json_object,
    load_manifest_question,
    project_state,
    synthetic_test_allowed,
)
from .defense import generate_defense
from .experiment import artifact_paths, register_paper_experiment
from .human_reasoning import assess_all_gates
from .reviewer import quality_evidence, write_review_outputs
from .types import PaperStrategySummary
from .validation import all_question_reports_pass, paper_gate_report, reviewed_gate_report


def audit_paper_impl(
    *,
    project: Path,
    question_id: str | None = None,
    level: str = "national-first",
    enhance: Callable[..., PaperStrategySummary],
) -> list[PaperStrategySummary]:
    if level != "national-first":
        raise ValueError("Only the national-first internal audit level is implemented.")
    project = project.resolve()
    manifest = load_json_object(project / "outputs" / "results-manifest.json")
    question_ids = [question_id] if question_id else sorted(manifest.get("questions", {}))
    summaries: list[PaperStrategySummary] = []
    for current_question in question_ids:
        enhanced = enhance(project=project, question_id=current_question)
        question = load_manifest_question(project, current_question)
        ledger = load_json_object(
            project / "paper" / "strategy" / f"{current_question}-claim-ledger.json"
        )
        number_report = load_json_object(
            project / "analysis" / f"{current_question}-paper-number-lint.json"
        )
        gate_report = paper_gate_report(
            project=project,
            question_id=current_question,
            question=question,
            ledger=ledger,
            number_report=number_report,
        )
        evidence = quality_evidence(project, current_question, question, gate_report)
        score_json, score_md, review_json, review_md, review = write_review_outputs(
            project, current_question, evidence, gate_report, include_scorecard=False
        )
        defense_paths: list[Path] = []
        gap_count = 0
        reviewed = reviewed_gate_report(
            project, current_question, review, gap_count
        )
        state = project_state(project)
        if (
            gate_report["passed"]
            and all_question_reports_pass(project, "paper-gates")
            and state == "VALIDATED"
        ):
            state = advance_state(
                project=project,
                target="PAPER_DRAFTED",
                evidence={
                    "PAPER_DRAFTED": [
                        f"paper/drafts/{current_question}-technical.md",
                        f"paper/drafts/{current_question}-author.md",
                        f"analysis/{current_question}-paper-gates.json",
                    ]
                },
                actor="qimen-argument",
                reason="Human reasoning, claim, number, limitation and Nature gates passed.",
            )
        if (
            reviewed["passed"]
            and all_question_reports_pass(project, "reviewed-gates")
            and state == "PAPER_DRAFTED"
        ):
            state = advance_state(
                project=project,
                target="REVIEWED",
                evidence={
                    "REVIEWED": [
                        f"review/{current_question}-national-first-review.json",
                        f"analysis/{current_question}-reviewed-gates.json",
                    ]
                },
                actor="qimen-argument",
                reason="National-first internal review completed.",
            )
        metrics = {
            "blocking_issue_count": review["counts"]["blocking"],
            "major_issue_count": review["counts"]["major"],
            "author_understanding_gap_count": gap_count,
            "claim_count": gate_report["claim_count"],
            "unsupported_claim_count": gate_report["unsupported_claim_count"],
            "untraced_number_count": gate_report["untraced_number_count"],
            "innovation_candidate_count": gate_report["innovation_candidate_count"],
            "supported_innovation_count": gate_report["supported_innovation_count"],
        }
        nature_path = project / "analysis" / f"{current_question}-nature-status.json"
        nature_metrics = load_json_object(nature_path) if nature_path.is_file() else {}
        metrics.update(
            {
                "nature_safe_change_count": nature_metrics.get("safe_change_count", 0),
                "nature_rejected_change_count": nature_metrics.get(
                    "rejected_change_count", 0
                ),
            }
        )
        outputs = [
            *enhanced.outputs,
            *((score_json, score_md) if score_json.is_file() else ()),
            review_json,
            review_md,
            *defense_paths,
            project / "analysis" / f"{current_question}-paper-gates.json",
            project / "analysis" / f"{current_question}-reviewed-gates.json",
            *artifact_paths(project, current_question),
        ]
        experiment_id = register_paper_experiment(
            project=project,
            question_id=current_question,
            status="succeeded" if gate_report["passed"] else "failed",
            selected_for_paper=gate_report["passed"],
            metrics=metrics,
            gate_report=gate_report,
            outputs=list(dict.fromkeys(path for path in outputs if path.is_file())),
            reason=(
                "Paper quality audit passed."
                if gate_report["passed"]
                else "Technical paper preparation completed; formal state blocked by gates."
            ),
        )
        summaries.append(
            PaperStrategySummary(
                action="audit",
                question_id=current_question,
                status="reviewed" if state == "REVIEWED" else "blocked",
                project_state=state,
                experiment_id=experiment_id,
                outputs=tuple(outputs),
                warnings=tuple(
                    f"AUTHOR_INPUT_REQUIRED:{gate}"
                    for gate in gate_report["missing_required_human_gates"]
                ),
                metrics=metrics,
            )
        )
    return summaries


def defense_paper_impl(*, project: Path) -> list[PaperStrategySummary]:
    project = project.resolve()
    manifest = load_json_object(project / "outputs" / "results-manifest.json")
    summaries = []
    for question_id in sorted(manifest.get("questions", {})):
        question = load_manifest_question(project, question_id)
        gates = assess_all_gates(
            project, question_id, allow_synthetic=synthetic_test_allowed(project)
        )
        gate_report_path = project / "analysis" / f"{question_id}-paper-gates.json"
        gate_report = load_json_object(gate_report_path) if gate_report_path.is_file() else {}
        paths, gap_count = generate_defense(
            project,
            question_id,
            question,
            gates,
            {
                "candidate_count": gate_report.get("innovation_candidate_count", 0),
                "supported_count": gate_report.get("supported_innovation_count", 0),
            },
        )
        summaries.append(
            PaperStrategySummary(
                action="defense",
                question_id=question_id,
                status="generated",
                project_state=project_state(project),
                outputs=paths,
                warnings=("AUTHOR_UNDERSTANDING_GAP",) if gap_count else (),
                metrics={"author_understanding_gap_count": gap_count},
            )
        )
    return summaries
