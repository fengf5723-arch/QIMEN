"""Paper-specific PAPER_DRAFTED and REVIEWED hard gates."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..io.tabular import sha256_file
from ..reasoning import reasoning_consumable
from ..semantics import prose_upgrade_findings
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    ledger_counts,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .claim_ledger_validation import audit_claim_promotion
from ..workflows.evidence import canonical_json_hash
from .config import (
    atomic_write_object,
    load_json_object,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
)
from .human_reasoning import assess_all_gates
from .innovation import load_innovations, classify_innovations


REQUIRED_H_GATES = ("H1", "H3", "H4", "H5", "H6")


def paper_fact_paths(project: Path, question_id: str) -> tuple[Path, ...]:
    """Return canonical prose artifacts whose bytes can affect final paper facts."""

    drafts = project / "paper" / "drafts"
    generated = project / "paper" / "generated"
    isolated = (project / "state" / "project-status.json").is_file()
    abstract_prefix = f"{question_id}-" if isolated else ""
    candidates = (
        drafts / f"{question_id}-technical.md",
        drafts / f"{question_id}-author.md",
        drafts / f"{question_id}-refined.md",
        generated / f"{abstract_prefix}abstract-technical.md",
        generated / f"{abstract_prefix}abstract-author.md",
        generated / f"{abstract_prefix}abstract-refined.md",
        project / "paper" / "strategy" / f"{question_id}-result-interpretation.md",
    )
    return tuple(path for path in candidates if path.is_file())


def paper_dependency_paths(project: Path, question_id: str) -> tuple[Path, ...]:
    """Include prose plus structured figure/interpretation inputs in gate freshness."""

    strategy = project / "paper" / "strategy"
    extras = (
        strategy / f"{question_id}-result-interpretation.md",
        strategy / f"{question_id}-critical-reflection.md",
        *tuple(
            sorted(
                (project / "paper" / "figures" / "contracts").glob(
                    f"*{question_id}*.yaml"
                )
            )
        ),
    )
    return tuple(
        dict.fromkeys(
            [*paper_fact_paths(project, question_id), *(p for p in extras if p.is_file())]
        )
    )


def paper_prose_findings(
    project: Path, question_id: str, ledger: dict[str, Any]
) -> list[dict[str, str]]:
    """Apply Level-A Claim realization checks to every canonical final-prose input."""

    claims = [item for item in ledger.get("claims", []) if isinstance(item, dict)]
    findings: list[dict[str, str]] = []
    mandatory_limitations = [
        item
        for item in claims
        if item.get("verification_status") == "verified"
        and isinstance(item.get("epistemic_contract"), dict)
        and item["epistemic_contract"].get("claim_kind") == "LIMITATION"
    ]
    generated = project / "paper" / "generated"
    for path in paper_fact_paths(project, question_id):
        content = path.read_text(encoding="utf-8")
        for code in prose_upgrade_findings(content, claims):
            findings.append(
                {
                    "path": path.relative_to(project).as_posix(),
                    "code": code,
                }
            )
        if generated in path.parents or "abstract-" in path.name:
            continue
        for claim in mandatory_limitations:
            limitation = str(claim.get("claim_text", ""))
            if limitation and limitation not in content:
                findings.append(
                    {
                        "path": path.relative_to(project).as_posix(),
                        "code": "REQUIRED_LIMITATION_MISSING",
                    }
                )
    return findings


def paper_dependency_snapshot_hash(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any] | None = None,
) -> str:
    """Hash live semantic/result and Claim Ledger evidence for cached gate reuse."""

    context = semantic_binding_context(project, question_id, question)
    semantic_managed = semantic_gate_enabled(project)
    current_ledger = ledger
    if current_ledger is None:
        ledger_path = (
            project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
        )
        if ledger_path.is_file():
            current_ledger = load_json_object(ledger_path)
    claim_managed = bool(
        current_ledger is not None
        and claim_semantics_gate_enabled(project, current_ledger)
    )
    if not semantic_managed and not claim_managed:
        return canonical_json_hash(context)
    if current_ledger is None:
        raise ValueError("Managed paper dependency snapshot requires a Claim Ledger")
    current_question = load_manifest_question(project, question_id)
    if current_question != question:
        raise ValueError("Paper dependency snapshot received a stale Result argument")
    question = current_question
    errors = validate_claim_ledger(current_ledger)
    promotion = audit_claim_promotion(project, current_ledger)
    if not promotion["passed"]:
        errors = [*errors, *(str(item.get("code")) for item in promotion["findings"])]
    readiness = semantic_binding_readiness(
        current_ledger,
        semantic_gate_enabled=semantic_managed,
        current_semantic_contract_hash=context.get("semantic_contract_hash"),
        current_source_result_hash=context.get("result_hash"),
        current_evidence_hashes=context.get("evidence_hashes"),
    )
    epistemic = claim_epistemic_readiness(
        current_ledger,
        semantic_gate_enabled=claim_managed,
        question=question,
    )
    if errors or not readiness["passed"] or not epistemic["passed"]:
        raise ValueError("Managed Claim Ledger is not currently consumable")
    payload: dict[str, Any] = {
        "semantic_context": context,
        "current_result_hash": canonical_json_hash(question),
        "source_experiment": question.get("source_experiment"),
        "claim_ledger_document_hash": canonical_json_hash(current_ledger),
    }
    if claim_managed:
        payload["paper_artifact_hashes"] = {
            path.relative_to(project).as_posix(): sha256_file(path)
            for path in paper_dependency_paths(project, question_id)
        }
        nature_path = project / "analysis" / f"{question_id}-nature-status.json"
        if nature_path.is_file():
            nature = load_json_object(nature_path)
            if not _nature_status_current(project, question_id, nature):
                raise ValueError("Managed Nature status is not current")
            payload["nature_status_hash"] = sha256_file(nature_path)
    return canonical_json_hash(payload)


def _unresolved_high(question: dict[str, Any]) -> int:
    records = question.get("warning_records", [])
    if not isinstance(records, list):
        return 0
    return sum(
        isinstance(item, dict)
        and item.get("severity") == "high"
        and item.get("resolved") is not True
        for item in records
    )


def _nature_status_current(
    project: Path, question_id: str, nature: dict[str, Any]
) -> bool:
    status = nature.get("status")
    author = project / "paper" / "drafts" / f"{question_id}-author.md"
    refined = project / "paper" / "drafts" / f"{question_id}-refined.md"
    if status in {"not_invoked", "NATURE_SKILL_UNAVAILABLE"}:
        return not refined.is_file() or (
            author.is_file()
            and refined.read_bytes() == author.read_bytes()
        )
    if status != "audit_passed" or nature.get("audit_passed") is not True:
        return False
    handoff_id = nature.get("handoff_id")
    if not isinstance(handoff_id, str):
        return False
    directory = project / "nature-handoffs" / handoff_id
    try:
        request = load_json_object(directory / "request.json")
        lock = load_json_object(directory / "epistemic-lock.json")
        audit = load_json_object(project / str(nature.get("audit_file")))
    except (OSError, ValueError):
        return False
    lock_hash = canonical_json_hash(lock)
    if not (
        nature.get("question_id") == question_id
        and request.get("handoff_id") == handoff_id
        and request.get("question_id") == question_id
        and lock.get("handoff_id") == handoff_id
        and lock.get("question_id") == question_id
        and request.get("status") == "audit_passed"
        and request.get("claim_epistemic_mode") == lock.get("claim_epistemic_mode")
        and request.get("claim_ledger_hash") == lock.get("claim_ledger_hash")
        and nature.get("claim_ledger_hash") == request.get("claim_ledger_hash")
        and request.get("epistemic_lock_hash") == lock_hash
        and nature.get("epistemic_lock_hash") == lock_hash
        and audit.get("handoff_id") == handoff_id
        and audit.get("question_id") == question_id
        and audit.get("epistemic_lock_hash") == lock_hash
        and audit.get("claim_ledger_hash") == request.get("claim_ledger_hash")
        and audit.get("accepted") is True
        and refined.is_file()
        and audit.get("revised_sha256") == sha256_file(refined)
        and nature.get("refined_sha256") == sha256_file(refined)
    ):
        return False
    locked_files = lock.get("locked_files")
    if not isinstance(locked_files, dict) or not locked_files:
        return False
    for relative, digest in locked_files.items():
        if not isinstance(relative, str) or not isinstance(digest, str):
            return False
        path = (directory / relative).resolve()
        try:
            path.relative_to(directory.resolve())
        except ValueError:
            return False
        if not path.is_file() or sha256_file(path) != digest:
            return False
    try:
        source_map = load_json_object(directory / "source-map.json")
        live_ledger = load_json_object(
            project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
        )
    except (OSError, ValueError):
        return False
    author_relative = source_map.get("author_draft")
    author_digest = source_map.get("author_draft_sha256")
    if not isinstance(author_relative, str) or not isinstance(author_digest, str):
        return False
    live_author = (project / author_relative).resolve()
    try:
        live_author.relative_to(project.resolve())
    except ValueError:
        return False
    if (
        not live_author.is_file()
        or sha256_file(live_author) != author_digest
        or canonical_json_hash(live_ledger) != lock.get("claim_ledger_hash")
    ):
        return False
    return True


def paper_gate_report(
    *,
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any],
    number_report: dict[str, Any],
) -> dict[str, Any]:
    profile = load_json_object(project / "human" / "author-profile.yaml")
    allow_synthetic = bool(profile.get("author", {}).get("synthetic_test_mode", False))
    gates = assess_all_gates(project, question_id, allow_synthetic=allow_synthetic)
    missing = [gate for gate in REQUIRED_H_GATES if not gates[gate].completed]
    h2_payload = load_json_object(project / "human" / "assumptions" / f"{question_id}.yaml")
    h2_critical = h2_payload.get("critical") is True
    if h2_critical and not gates["H2"].completed:
        missing.append("H2")
    counts = ledger_counts(ledger)
    ledger_errors = validate_claim_ledger(ledger)
    innovations, explicit_none = load_innovations(project, question_id)
    accepted, _ = classify_innovations(innovations)
    nature_path = project / "analysis" / f"{question_id}-nature-status.json"
    if nature_path.is_file():
        nature = load_json_object(nature_path)
        nature_ok = _nature_status_current(project, question_id, nature)
    else:
        nature = {"status": "not_invoked", "audit_passed": None}
        nature_ok = True
        atomic_write_object(nature_path, {"schema_version": 1, "question_id": question_id, **nature})
    limitations = [
        item
        for item in ledger.get("claims", [])
        if isinstance(item, dict) and item.get("claim_type") == "limitation"
    ]
    managed = semantic_gate_enabled(project)
    context = semantic_binding_context(project, question_id, question)
    binding_readiness = semantic_binding_readiness(
        ledger,
        semantic_gate_enabled=managed,
        current_semantic_contract_hash=context.get("semantic_contract_hash"),
        current_source_result_hash=context.get("result_hash"),
        current_evidence_hashes=context.get("evidence_hashes"),
    )
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    epistemic_readiness = claim_epistemic_readiness(
        ledger,
        semantic_gate_enabled=claim_managed,
        question=question if claim_managed else None,
    )
    prose_findings = (
        paper_prose_findings(project, question_id, ledger) if claim_managed else []
    )
    dependency_freshness = bool(binding_readiness["passed"])
    checks = {
        "technical_draft": (project / "paper" / "drafts" / f"{question_id}-technical.md").is_file(),
        "author_draft": (project / "paper" / "drafts" / f"{question_id}-author.md").is_file(),
        "human_gates": not missing,
        "claim_ledger": (
            not ledger_errors
            and counts["unsupported_count"] == 0
            and counts["rejected_count"] == 0
        ),
        "claim_epistemics": bool(epistemic_readiness["passed"]),
        "paper_claim_realizations": not prose_findings,
        "dependency_freshness": dependency_freshness,
        "paper_numbers": number_report.get("untraced_number_count") == 0,
        "model_choice": (
            (project / "paper" / "strategy" / f"{question_id}-model-selection.md").is_file()
            and reasoning_consumable(project, question_id, question)
        ),
        "innovation": bool(accepted) or explicit_none,
        "limitations": bool(limitations),
        "nature": nature_ok,
        "high_warnings": _unresolved_high(question) == 0,
    }
    report = {
        "schema_version": 1,
        "question_id": question_id,
        "target_state": "PAPER_DRAFTED",
        "passed": all(checks.values()),
        "checks": checks,
        "human_gates": {key: value.to_dict() for key, value in gates.items()},
        "missing_required_human_gates": missing,
        "claim_count": counts["claim_count"],
        "claim_ledger_error_count": len(ledger_errors),
        "unsupported_claim_count": counts["unsupported_count"],
        "rejected_claim_count": counts["rejected_count"],
        "stale_claim_binding_count": counts["stale_binding_count"],
        "unknown_claim_binding_count": counts["unknown_binding_count"],
        "unbound_claim_count": counts["unbound_count"],
        "semantic_binding_mode": binding_readiness["mode"],
        "claim_epistemic_mode": epistemic_readiness["mode"],
        "claim_epistemic_blocking_count": epistemic_readiness["blocking_count"],
        "paper_claim_realization_finding_count": len(prose_findings),
        "paper_claim_realization_findings": prose_findings,
        "semantic_binding_snapshot_hash": paper_dependency_snapshot_hash(
            project, question_id, question, ledger
        ),
        "claim_binding_mismatch_count": binding_readiness["binding_mismatch_count"],
        "ledger_binding_mismatch_count": binding_readiness[
            "ledger_binding_mismatch_count"
        ],
        "untraced_number_count": number_report.get("untraced_number_count", 0),
        "innovation_candidate_count": len(innovations),
        "supported_innovation_count": len(accepted),
        "explicit_no_innovation": explicit_none,
        "nature_status": nature.get("status"),
        "unresolved_high_warning_count": _unresolved_high(question),
    }
    atomic_write_object(project / "analysis" / f"{question_id}-paper-gates.json", report)
    return report


def reviewed_gate_report(
    project: Path,
    question_id: str,
    review: dict[str, Any],
    understanding_gap_count: int,
) -> dict[str, Any]:
    counts = review.get("counts", {})
    question = load_manifest_question(project, question_id)
    checks = {
        "national_first_review": review.get("level") == "national-first",
        "blocking_zero": counts.get("blocking") == 0,
        "major_tracked": all(
            item.get("status") in {"tracked", "resolved"}
            for item in review.get("issues", [])
            if item.get("level") == "major"
        ),
        "high_warnings": _unresolved_high(question) == 0,
    }
    report = {
        "schema_version": 1,
        "question_id": question_id,
        "target_state": "REVIEWED",
        "passed": all(checks.values()),
        "checks": checks,
        "author_understanding_gap_count": understanding_gap_count,
        "semantic_binding_snapshot_hash": paper_dependency_snapshot_hash(
            project, question_id, question
        ),
    }
    atomic_write_object(project / "analysis" / f"{question_id}-reviewed-gates.json", report)
    return report


def all_question_reports_pass(project: Path, suffix: str) -> bool:
    """Require every manifest question to pass the named paper gate report."""
    manifest = load_json_object(project / "outputs" / "results-manifest.json")
    question_ids = sorted(manifest.get("questions", {}))
    if not question_ids:
        return False
    for question_id in question_ids:
        try:
            question = load_manifest_question(project, question_id)
            current_context_hash = paper_dependency_snapshot_hash(
                project, question_id, question
            )
        except (KeyError, OSError, ValueError):
            return False
        path = project / "analysis" / f"{question_id}-{suffix}.json"
        if not path.is_file():
            return False
        report = load_json_object(path)
        if report.get("passed") is not True:
            return False
        if (
            semantic_gate_enabled(project) or claim_semantics_gate_enabled(project)
        ) and report.get(
            "semantic_binding_snapshot_hash"
        ) != current_context_hash:
            return False
    return True
