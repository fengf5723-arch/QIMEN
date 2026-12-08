"""Reuse unchanged paper-generation outputs after hash/integrity checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..io.tabular import sha256_file
from ..workflows.evidence import canonical_json_hash
from .config import atomic_write_object, atomic_write_text, load_json_object, project_state
from .contribution_synthesis import CONFIRMATION_PATH
from .human_reasoning import GATE_PROMPTS, gate_file
from .types import PaperStrategySummary
from .validation import paper_gate_report


def _insight_consumption_inputs(project: Path, question_id: str) -> list[dict[str, Any]]:
    """Hash Insight artifacts actually available for Paper Strategy consumption."""

    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    roots = (
        project / "analysis" / "math-intuition" / question_id,
        project / "analysis" / "math-intuition",
    )
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.json")):
            relative = path.relative_to(project).as_posix()
            if relative in seen:
                continue
            seen.add(relative)
            try:
                payload = load_json_object(path)
            except (OSError, ValueError):
                payload = {}
            reasoning = payload.get("rigorous_reasoning") if isinstance(payload, dict) else None
            records.append(
                {
                    "path": relative,
                    "sha256": sha256_file(path),
                    "status": payload.get("status") if isinstance(payload, dict) else None,
                    "derivation_status": (
                        payload.get("derivation_status") if isinstance(payload, dict) else None
                    ),
                    "proof_status": (
                        reasoning.get("PROOF_STATUS") if isinstance(reasoning, dict) else None
                    ),
                }
            )
    synthesis = project / "paper" / "strategy" / "contribution-synthesis.json"
    if synthesis.is_file():
        try:
            payload = load_json_object(synthesis)
        except (OSError, ValueError):
            payload = {}
        story = payload.get("primary_insight_story") if isinstance(payload, dict) else None
        confirmation = (
            payload.get("contribution_confirmation") if isinstance(payload, dict) else None
        )
        records.append(
            {
                "path": synthesis.relative_to(project).as_posix(),
                "sha256": sha256_file(synthesis),
                "story_status": story.get("status") if isinstance(story, dict) else None,
                "proof_status": story.get("PROOF_STATUS") if isinstance(story, dict) else None,
                "confirmation_status": (
                    confirmation.get("status") if isinstance(confirmation, dict) else None
                ),
            }
        )
    return records


def input_fingerprint_path(project: Path, question_id: str) -> Path:
    return project / "analysis" / f"{question_id}-paper-input-fingerprint.json"


def paper_input_fingerprint(
    project: Path, question_id: str, question: dict[str, Any], mode: str
) -> str:
    human = {
        gate_id: sha256_file(gate_file(project, question_id, gate_id))
        if gate_file(project, question_id, gate_id).is_file()
        else None
        for gate_id in GATE_PROMPTS
    }
    confirmation = project / CONFIRMATION_PATH
    innovations = project / "human" / "innovations" / f"{question_id}.yaml"
    manifest = project / "outputs" / "results-manifest.json"
    return canonical_json_hash(
        {
            "mode": mode,
            "source_experiment": question.get("source_experiment"),
            "manifest": sha256_file(manifest) if manifest.is_file() else None,
            "human": human,
            "confirmation": (
                sha256_file(confirmation) if confirmation.is_file() else None
            ),
            "innovations": sha256_file(innovations) if innovations.is_file() else None,
            "insights": _insight_consumption_inputs(project, question_id),
        }
    )


def prepare_output_paths(project: Path, question_id: str) -> tuple[Path, ...]:
    isolated = (project / "state" / "project-status.json").is_file()
    prefix = f"{question_id}-" if isolated else ""
    return (
        project / "paper" / "drafts" / f"{question_id}-technical.md",
        project / "paper" / "strategy" / f"{question_id}-claim-ledger.json",
        project / "paper" / "generated" / f"{prefix}abstract-technical.md",
        project / "analysis" / f"{question_id}-paper-gates.json",
        project / "analysis" / f"{question_id}-paper-number-lint.json",
    )


def store_input_fingerprint(
    project: Path,
    question_id: str,
    fingerprint: str,
    *,
    outputs: tuple[Path, ...],
    metrics: dict[str, Any],
    action: str,
) -> None:
    atomic_write_object(
        input_fingerprint_path(project, question_id),
        {
            "fingerprint": fingerprint,
            "action": action,
            "output_hashes": {
                path.relative_to(project).as_posix(): sha256_file(path)
                for path in outputs
                if path.is_file()
            },
            "metrics": metrics,
        },
    )


def _reuse_summary(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    stored: dict[str, Any],
    *,
    action: str,
    reuse_flag: str,
    passed_status: str,
    blocked_status: str,
) -> PaperStrategySummary:
    ledger = load_json_object(
        project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    )
    number_report = load_json_object(
        project / "analysis" / f"{question_id}-paper-number-lint.json"
    )
    gate_report = paper_gate_report(
        project=project,
        question_id=question_id,
        question=question,
        ledger=ledger,
        number_report=number_report,
    )
    outputs = tuple(
        project / relative
        for relative in stored.get("output_hashes", {})
        if (project / relative).is_file()
    )
    metrics = dict(stored.get("metrics") or {})
    metrics[reuse_flag] = True
    return PaperStrategySummary(
        action=action,
        question_id=question_id,
        status=passed_status if gate_report["passed"] else blocked_status,
        project_state=project_state(project),
        outputs=outputs,
        warnings=tuple(
            f"AUTHOR_INPUT_REQUIRED:{gate}"
            for gate in gate_report["missing_required_human_gates"]
        ),
        metrics=metrics,
    )


def write_author_evidence_index(
    project: Path,
    question_id: str,
    responses: list[dict[str, Any]],
) -> Path:
    """Keep H-gate evidence internally; competition drafts do not consume this file."""

    evidence_paths: list[str] = []
    for item in responses:
        section = str(item.get("section", ""))
        if section not in GATE_PROMPTS:
            continue
        if section == "H5":
            decision = project / "human" / "innovations" / "H5-decision.yaml"
            source = decision if decision.is_file() else gate_file(project, question_id, section)
        else:
            source = gate_file(project, question_id, section)
        rendered = source.relative_to(project).as_posix()
        if rendered not in evidence_paths:
            evidence_paths.append(rendered)
    path = project / "analysis" / f"{question_id}-author-evidence-index.md"
    lines = [
        f"# {question_id} 作者证据索引",
        "",
        "内部记录，不进入竞赛论文正文。",
        "",
        *(f"- 受控作者证据：`{item}`" for item in evidence_paths),
        "",
    ]
    atomic_write_text(path, "\n".join(lines) + "\n")
    return path


def try_reuse_prepare(
    project: Path, question_id: str, question: dict[str, Any], mode: str
) -> PaperStrategySummary | None:
    stored_path = input_fingerprint_path(project, question_id)
    if not stored_path.is_file():
        return None
    stored = load_json_object(stored_path)
    fingerprint = paper_input_fingerprint(project, question_id, question, mode)
    if stored.get("fingerprint") != fingerprint:
        return None
    if not all(path.is_file() for path in prepare_output_paths(project, question_id)):
        return None
    return _reuse_summary(
        project,
        question_id,
        question,
        stored,
        action="prepare",
        reuse_flag="reused_prepare",
        passed_status="prepared",
        blocked_status="author_input_required",
    )


def try_reuse_enhance(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    mode: str,
    *,
    defer_refined: bool,
) -> PaperStrategySummary | None:
    if defer_refined:
        return None
    stored_path = input_fingerprint_path(project, question_id)
    author_path = project / "paper" / "drafts" / f"{question_id}-author.md"
    refined_path = project / "paper" / "drafts" / f"{question_id}-refined.md"
    if not stored_path.is_file() or not author_path.is_file() or not refined_path.is_file():
        return None
    stored = load_json_object(stored_path)
    fingerprint = paper_input_fingerprint(project, question_id, question, mode)
    if stored.get("fingerprint") != fingerprint or stored.get("action") != "enhance":
        return None
    return _reuse_summary(
        project,
        question_id,
        question,
        stored,
        action="enhance",
        reuse_flag="reused_enhance",
        passed_status="enhanced",
        blocked_status="blocked",
    )
