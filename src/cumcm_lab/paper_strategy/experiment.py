"""Paper-quality experiment registration and Artifact Index v2 helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..experiments.registry import ExperimentRegistry
from ..workflows.artifacts import output_record
from ..workflows.evidence import canonical_json_hash
from .config import load_json_object, load_manifest_question, project_state


def artifact_paths(project: Path, question_id: str) -> list[Path]:
    """Return existing paper-quality artifacts for immutable registration."""
    candidates = [
        project / "paper" / "drafts" / f"{question_id}-technical.md",
        project / "paper" / "drafts" / f"{question_id}-author.md",
        project / "paper" / "drafts" / f"{question_id}-refined.md",
        project / "paper" / "drafts" / f"{question_id}-technical-to-author.diff",
        project / "paper" / "drafts" / f"{question_id}-author-to-refined.diff",
        project / "paper" / "strategy" / f"{question_id}-claim-ledger.json",
        project / "analysis" / f"{question_id}-paper-gates.json",
        project / "analysis" / f"{question_id}-reviewed-gates.json",
        project / "analysis" / f"{question_id}-nature-status.json",
        project / "analysis" / f"{question_id}-paper-number-lint.json",
        project / "analysis" / f"{question_id}-paper-language-lint.json",
        project / "review" / "paper-quality-scorecard.json",
        project / "review" / "paper-quality-scorecard.md",
        project / "review" / f"{question_id}-national-first-review.json",
        project / "review" / f"{question_id}-national-first-review.md",
        project / "review" / f"{question_id}-before-after.json",
        project / "review" / f"{question_id}-before-after.md",
        *(project / "defense").glob("*.md"),
    ]
    nature_status = project / "analysis" / f"{question_id}-nature-status.json"
    if nature_status.is_file():
        handoff_id = load_json_object(nature_status).get("handoff_id")
        if isinstance(handoff_id, str):
            handoff_dir = project / "nature-handoffs" / handoff_id
            candidates.extend(path for path in handoff_dir.rglob("*") if path.is_file())
    return [path for path in candidates if path.is_file()]


def _kind(path: Path) -> str:
    if path.suffix.lower() == ".csv":
        return "table"
    if path.suffix.lower() in {".json", ".diff"}:
        return "log"
    if path.suffix.lower() in {".yaml", ".yml"}:
        return "data"
    return "other"


def register_paper_experiment(
    *,
    project: Path,
    question_id: str,
    status: str,
    selected_for_paper: bool,
    metrics: dict[str, Any],
    gate_report: dict[str, Any],
    outputs: list[Path],
    reason: str,
) -> str:
    """Create one immutable paper-quality experiment and its v2 index."""
    registry = ExperimentRegistry(
        project / "experiments" / "experiment-registry.csv",
        project / "experiments" / "runs",
    )
    config_path = project / "analysis" / f"{question_id}-paper-strategy-config.json"
    config = load_json_object(config_path)
    experiment_id, run_directory = registry.create_pending(
        question_id=question_id,
        config=config,
        config_file=config_path.relative_to(project).as_posix(),
        random_seed=0,
        model_name="paper_quality_pipeline",
        code_entry="python -m cumcm_lab.cli paper audit",
        baseline_or_candidate="candidate",
        decision_reason="Paper-quality evidence audit pending.",
    )
    records = [output_record(project, path, _kind(path)) for path in outputs]
    question = load_manifest_question(project, question_id)
    detail = {
        "experiment_id": experiment_id,
        "question_id": question_id,
        "model_name": "paper_quality_pipeline",
        "status": status,
        "metrics": metrics,
        "output_files": records,
        "selected_for_paper": selected_for_paper,
        "decision_reason": reason,
        "notes": "Paper-quality workflow; no mathematical model was trained or changed.",
        "workflow": "paper_strategy",
        "task_type": "paper_quality",
        "configuration_hash": canonical_json_hash(config),
        "paper_mode": config["mode"],
        "source_experiment": question["source_experiment"],
        "technical_draft": f"paper/drafts/{question_id}-technical.md",
        "author_draft": (
            f"paper/drafts/{question_id}-author.md"
            if (project / "paper" / "drafts" / f"{question_id}-author.md").is_file()
            else None
        ),
        "refined_draft": (
            f"paper/drafts/{question_id}-refined.md"
            if (project / "paper" / "drafts" / f"{question_id}-refined.md").is_file()
            else None
        ),
        "human_gate_status": gate_report.get("human_gates", {}),
        "claim_count": gate_report.get("claim_count", 0),
        "unsupported_claim_count": gate_report.get("unsupported_claim_count", 0),
        "untraced_number_count": gate_report.get("untraced_number_count", 0),
        "nature_audit_status": gate_report.get("nature_status"),
        "quality_score": metrics.get("quality_score"),
        "blocking_issue_count": metrics.get("blocking_issue_count"),
        "author_understanding_gap_count": metrics.get("author_understanding_gap_count"),
        "project_state": project_state(project),
    }
    ExperimentRegistry.write_detail(run_directory, detail)
    registry.update(
        experiment_id,
        status=status,
        model_name="paper_quality_pipeline",
        data_version=str(question["source_experiment"]),
        metrics=metrics,
        output_files=records,
        selected_for_paper=selected_for_paper,
        decision_reason=reason,
        notes="Paper-quality evidence and immutable Artifact Index v2 registered.",
    )
    return experiment_id
