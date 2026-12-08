"""Audited import of returned Nature-style revisions."""

from __future__ import annotations

from pathlib import Path

from .config import (
    load_json_object,
    load_manifest_question,
    project_state,
    record_ai_assistance,
)
from .experiment import artifact_paths, register_paper_experiment
from .nature_adapter import load_handoff
from .revision_audit import import_nature_result
from .types import PaperStrategySummary
from .validation import paper_gate_report


def import_nature_revision(
    *, project: Path, handoff_id: str, result_path: Path
) -> PaperStrategySummary:
    project = project.resolve()
    _, request = load_handoff(project, handoff_id)
    question_id = str(request["question_id"])
    audit_path, refined, audit = import_nature_result(
        project=project,
        handoff_id=handoff_id,
        result_path=result_path.resolve(),
    )
    record_ai_assistance(
        project,
        {
            "tool": str(request["skill_name"]),
            "stage": "Nature revision import",
            "purpose": "Audit returned prose against locked facts and author input.",
            "raw_output": result_path.resolve().as_posix(),
            "adopted_content": (
                "Audited style/structure revision."
                if audit.accepted
                else "None; revision rejected."
            ),
            "human_changes": "Not inferred by the automated audit.",
            "human_confirmation": "Required separately; not claimed.",
        },
    )
    experiment_id = None
    if not audit.accepted:
        ledger = load_json_object(
            project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
        )
        number_report = load_json_object(
            project / "analysis" / f"{question_id}-paper-number-lint.json"
        )
        question = load_manifest_question(project, question_id)
        gate_report = paper_gate_report(
            project=project,
            question_id=question_id,
            question=question,
            ledger=ledger,
            number_report=number_report,
        )
        experiment_id = register_paper_experiment(
            project=project,
            question_id=question_id,
            status="rejected",
            selected_for_paper=False,
            metrics={
                "safe_change_count": audit.safe_change_count,
                "rejected_change_count": audit.rejected_change_count,
                "blocking_issue_count": audit.rejected_change_count,
            },
            gate_report=gate_report,
            outputs=artifact_paths(project, question_id),
            reason="Nature revision crossed locked technical or author boundaries.",
        )
    return PaperStrategySummary(
        action="import-nature-result",
        question_id=question_id,
        status="accepted" if audit.accepted else "rejected",
        project_state=project_state(project),
        experiment_id=experiment_id,
        outputs=tuple(path for path in (audit_path, refined) if path is not None),
        warnings=tuple(item["code"] for item in audit.findings),
        metrics={
            "safe_change_count": audit.safe_change_count,
            "rejected_change_count": audit.rejected_change_count,
        },
    )
