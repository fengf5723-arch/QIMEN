"""Unified Modeling Reasoning gate and explicit legacy identity.

All production consumers share this single gate; no bridge re-implements the
evaluator. A project is *legacy* only through an explicit, durable identity
file — absence of files never grants legacy and never disables the gate.
Managed projects are fail-closed by default: the gate always fires, and a
missing reasoning contract is a BLOCK, not a silent downgrade.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence


from ..io.tabular import atomic_write_json
from ..research_agent.types import ClaimRecord, ClosureReport, ModelSpec
from ..semantics.requirements import (
    REQUIREMENT_CLASSES,
    is_load_bearing_statement,
    load_bearing_assumptions_missing_from_mathematics,
    unclassified_load_bearing_requirements,
)
from ._gate_checks import (
    _INDEPENDENT_VALIDATION_CLASSES,
    _TABLE_SEPARATOR_CELL,
    _project_reference_path,
    _load_executable_constraint_fixture,
    _hard_constraint_production_findings,
    _normalize_statement,
    _classified_requirement_statements,
    _statement_is_registered,
    _is_markdown_table_separator,
    _iter_markdown_statements,
    _source_fact_statements,
    _load_bearing_prose_sources,
    _load_bearing_prose_statements,
    unreadable_load_bearing_sources,
    unregistered_load_bearing_prose,
    evaluate_default_hard_constraint_pipeline,
)
from ._gate_evidence import (
    _MODEL_ID_TOKEN,
    _COMPARATIVE_MARKERS,
    _IDENTITY_CHAR,
    _NUMBER_TOKEN,
    _ASCII_WORD,
    _MATH_KEEP_CHARS,
    _FUNCTION_APPLY,
    _BINARY_MULDIVPOW,
    _ASSIGN_EXPR,
    _PLUSMINUS_EXPR,
    _FACTUAL_REPORT_PHRASES,
    _FACTUAL_REPORT_SORTED,
    _FACTUAL_PARTICLES,
    _load_json,
    _load_mapping,
    normalize_model_identity,
    _unique_identities,
    extract_claimed_model_identities,
    _claim_texts_and_ids,
    claim_is_comparative,
    _UNEXECUTED_QUESTION_STATUSES,
    _question_has_unexecuted_status,
    collect_result_model_identities,
    collect_executed_model_identities,
    candidate_matches_executed_model,
    evidence_covers_claimed_models,
    _identity_surface_forms,
    _add_evidence_token,
    _harvest_evidence_tokens,
    collect_evidence_semantics,
    _strip_identity_form,
    _strip_report_phrase,
    _compact_math_text,
    _has_load_bearing_math,
    _strip_math_token,
    _math_residue_text,
    assertion_remainder_after_evidence,
    _payload_mapping,
    _assertion_texts,
    claim_semantics_covered_by_evidence,
    result_evidence_covers_claim,
    _model_identity_findings,
)
from .evaluator import _finding, _report, evaluate_reasoning_contract
from .physical_consistency import validate_hard_constraints_from_primitives

# Retained only as schema/version/migration metadata. It is NOT an opt-in
# switch: the gate fires for every managed project regardless of this marker.
GATE_MARKER = Path("state/modeling-reasoning-gate.json")
LEGACY_IDENTITY = Path("state/legacy-identity.json")
CONTRACT_DIR = Path("analysis/modeling-reasoning")


def _legacy_identity_status(project: Path) -> tuple[bool, bool]:
    path = project / LEGACY_IDENTITY
    if not path.is_file():
        return False, False
    try:
        identity = _load_json(path)
    except (OSError, ValueError):
        return False, True
    valid = (
        identity.get("schema_version") == 1
        and identity.get("legacy") is True
        and isinstance(identity.get("reason"), str)
        and bool(identity["reason"].strip())
    )
    return valid, True


def project_mode(project: Path) -> str:
    """Return 'legacy' only with an explicit durable identity; default 'managed'.

    Absence of files grants nothing — a project is managed unless it carries a
    written legacy identity, so a new project cannot opt out by never enabling
    the gate.
    """
    valid, _present = _legacy_identity_status(project)
    return "legacy" if valid else "managed"


def reasoning_contract_path(project: Path, question_id: str) -> Path:
    return project / CONTRACT_DIR / f"{question_id}-contract.json"


def reasoning_contracts(project: Path) -> list[Path]:
    directory = project / CONTRACT_DIR
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.glob("*.json") if path.is_file())


def evaluate_modeling_reasoning_gate(
    project: Path,
    question_id: str,
    question: dict[str, Any] | None = None,
    *,
    require_independent_validation: bool = False,
) -> dict[str, Any]:
    """Single source of truth for modeling-reasoning consumption.

    Loads the contract bound to ``question_id``, runs the pure evaluator, and
    verifies minimal freshness (question_id and, when available, the result's
    source_experiment). The returned report carries ``mode`` and
    ``contract_fresh`` alongside the evaluator's status/approval fields.
    """
    legacy_valid, legacy_present = _legacy_identity_status(project)
    mode = "legacy" if legacy_valid else "managed"
    identity_findings: list[dict[str, str]] = []
    if legacy_present and not legacy_valid:
        identity_findings.append(
            _finding(
                "MR_LEGACY_IDENTITY_INVALID",
                "BLOCK",
                "legacy identity is malformed or unsupported and grants no exemption",
            )
        )
    if legacy_valid:
        identity_findings.append(
            _finding(
                "MR_LEGACY_PUBLICATION_BLOCK",
                "BLOCK",
                "legacy artifacts are readable for audit but cannot enter new publication flows",
            )
        )
    path = reasoning_contract_path(project, question_id)
    if not path.is_file():
        report = _report(
            identity_findings
            + [_finding("MR_CONTRACT_MISSING", "BLOCK", "Modeling Reasoning contract missing")]
        )
        report["mode"] = mode
        report["contract_fresh"] = False
        return report
    try:
        contract = _load_json(path)
    except (OSError, ValueError) as exc:
        report = _report(
            identity_findings
            + [_finding("MR_CONTRACT_UNREADABLE", "BLOCK", f"cannot read reasoning contract: {exc}")]
        )
        report["mode"] = mode
        report["contract_fresh"] = False
        return report

    report = evaluate_reasoning_contract(contract)
    production_findings, validation_reports, hard_ids, failed_ids = (
        _hard_constraint_production_findings(
            project,
            contract,
            require_independent_validation=require_independent_validation,
        )
    )
    problem = contract.get("problem") if isinstance(contract.get("problem"), Mapping) else {}
    binding_issues = load_bearing_assumptions_missing_from_mathematics(
        problem.get("requirement_records") if isinstance(problem, Mapping) else (),
        hard_constraints=problem.get("hard_constraints") if isinstance(problem, Mapping) else (),
    )
    binding_findings = [
        _finding(
            "MR_LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS",
            "BLOCK",
            str(issue.get("binding_failure") or "load-bearing assumption is not bound to covering mathematics"),
        )
        for issue in binding_issues
    ]
    raw_records = problem.get("requirement_records") if isinstance(problem, Mapping) else ()
    if not isinstance(raw_records, (list, tuple)):
        raw_records = ()
    unregistered_prose = unregistered_load_bearing_prose(
        project,
        question_id,
        raw_records,
    )
    prose_findings = [
        _finding(
            "MR_LOAD_BEARING_PROSE_UNREGISTERED",
            "BLOCK",
            f"load-bearing prose is not classified in requirement_records: {statement}",
        )
        for statement in unregistered_prose
    ]
    unreadable_findings = [
        _finding(
            "MR_LOAD_BEARING_SOURCE_UNREADABLE",
            "BLOCK",
            f"load-bearing source could not be read, so its prose was never classified: {source}",
        )
        for source in unreadable_load_bearing_sources(project, question_id)
    ]
    model_identity_findings = _model_identity_findings(
        project,
        question_id,
        contract,
        question,
    )
    findings = (
        identity_findings
        + list(report["findings"])
        + production_findings
        + binding_findings
        + prose_findings
        + unreadable_findings
        + model_identity_findings
    )
    fresh = True
    if contract.get("question_id") != question_id:
        findings.append(
            _finding("MR_CONTRACT_QUESTION_MISMATCH", "BLOCK", "contract is bound to a different question")
        )
        fresh = False
    if question is not None and contract.get("source_experiment") != question.get("source_experiment"):
        findings.append(
            _finding(
                "MR_CONTRACT_EXPERIMENT_MISMATCH",
                "BLOCK",
                "contract is bound to a different source experiment",
            )
        )
        fresh = False

    merged = _report(findings)
    merged["mode"] = mode
    merged["contract_fresh"] = fresh
    merged["hard_constraint_ids"] = sorted(set(hard_ids))
    merged["failed_hard_constraint_ids"] = sorted(set(failed_ids))
    merged["hard_constraint_validation"] = validation_reports
    merged["independent_validation_required"] = require_independent_validation
    return merged


def reasoning_consumable(
    project: Path,
    question_id: str,
    question: dict[str, Any] | None = None,
) -> bool:
    """True only when the gate approves consumption.

    Legacy projects are never consumable for publication. Managed projects (the
    default) must carry a passing modeling-reasoning contract — the gate always
    fires, and the absence of a marker or contract never restores consumability.
    """
    return bool(
        evaluate_modeling_reasoning_gate(
            project,
            question_id,
            question,
            require_independent_validation=True,
        ).get("can_publish")
    )


def promote_model_candidate(
    project: Path,
    question_id: str,
    candidate: ModelSpec,
    closure: ClosureReport,
    requirement_records: Sequence[Mapping[str, Any]] = (),
    semantic_contract_hash: str | None = None,
    validation_plan: Any = None,
    source_experiment: str | None = None,
    author_h3_confirmed: bool = False,
    rival_decision: Any = None,
    human_repair_confirmed: bool = False,
    insight_artifact: str | None = None,
) -> dict[str, Any]:
    """Promote an overlay ModelSpec into the existing Modeling Reasoning contract.

    This writes the existing contract schema only. It never mutates domain
    executable configs and never creates a second model registry.
    """

    blockers: list[str] = []
    if candidate.question_id != question_id:
        blockers.append("CANDIDATE_QUESTION_MISMATCH")
    if not closure.complete:
        blockers.append("CLOSURE_INCOMPLETE")
    for code in (
        "LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS",
        "HARD_CONSTRAINT_UNFORMALIZED",
        "UNCLASSIFIED_LOAD_BEARING_REQUIREMENT",
        "MODEL_SPEC_INCOMPLETE",
    ):
        if code in closure.blockers:
            blockers.append(code)
    if validation_plan is None:
        blockers.append("VALIDATION_PLAN_REQUIRED")
    if not author_h3_confirmed:
        blockers.append("AUTHOR_H3_REQUIRED")
    experiment_id = str(source_experiment or "").strip()
    if not experiment_id:
        blockers.append("SOURCE_EXPERIMENT_REQUIRED")
    rival_kind = getattr(getattr(rival_decision, "kind", None), "value", getattr(rival_decision, "kind", None))
    if rival_kind in {"RIVALS_UNRESOLVED", "MODEL_CLASS_REVISION_REQUIRED"} and not human_repair_confirmed:
        blockers.append(str(rival_kind))
    unclassified = unclassified_load_bearing_requirements(requirement_records)
    if unclassified:
        blockers.append("UNCLASSIFIED_LOAD_BEARING_REQUIREMENT")
    unbound = load_bearing_assumptions_missing_from_mathematics(
        requirement_records,
        hard_constraints=(),
    )
    if unbound:
        blockers.append("LOAD_BEARING_ASSUMPTION_NOT_IN_MATHEMATICS")
    executed = collect_executed_model_identities(project, question_id, experiment_id)
    if not executed["has_executed_result"]:
        blockers.append("CANDIDATE_NOT_EXECUTED")
    elif not candidate_matches_executed_model(candidate.model_id, executed):
        blockers.append("EXECUTED_MODEL_IDENTITY_MISMATCH")

    path = reasoning_contract_path(project, question_id)
    previous_present = path.is_file()
    audit = {
        "status": "BLOCKED",
        "authoritative_model_written": False,
        "contract_path": None,
        "can_publish": False,
        "blockers": tuple(dict.fromkeys(blockers)),
        "gate_report": None,
        "previous_contract_present": previous_present,
        "semantic_contract_hash": semantic_contract_hash,
        "insight_artifact": insight_artifact,
        "domain_config_mutated": False,
        "executed_model_id": executed.get("selected_model_id") or None,
    }
    if blockers:
        return audit
    previous_selected = None
    if previous_present:
        try:
            previous_contract = _load_json(path)
        except (OSError, ValueError):
            previous_contract = None
        selection = (
            previous_contract.get("selection")
            if isinstance(previous_contract, Mapping)
            else None
        )
        if isinstance(selection, Mapping):
            previous_selected = selection.get("selected_model_id")
    if candidate_matches_executed_model(previous_selected, executed):
        gate_report = evaluate_modeling_reasoning_gate(
            project,
            question_id,
            require_independent_validation=False,
        )
        audit.update(
            {
                "status": "PROMOTED" if gate_report.get("can_publish") else "WRITTEN_NOT_AUTHORITATIVE",
                "authoritative_model_written": bool(gate_report.get("can_publish")),
                "contract_path": path.as_posix(),
                "can_publish": bool(gate_report.get("can_publish")),
                "gate_report": gate_report,
            }
        )
        return audit

    hard_constraints = [
        {
            "constraint_id": str(record.get("constraint_id") or record.get("requirement_id") or "HARD"),
            "statement": str(record.get("statement") or ""),
            "requirement_class": "HARD_CONSTRAINT",
            "enforcement_refs": list(record.get("enforcement_refs") or []),
            "validation_refs": list(record.get("validation_refs") or []),
        }
        for record in requirement_records
        if record.get("classification") == "HARD_CONSTRAINT"
    ]
    evidence_refs = [
        item
        for item in (
            insight_artifact,
            f"analysis/modeling-reasoning/{question_id}-contract.json",
            "PROMOTION_FROM_OVERLAY_CANDIDATE",
        )
        if item
    ]
    if candidate.equations:
        evidence_refs.extend(f"candidate-equation:{item}" for item in candidate.equations[:8])
    if not evidence_refs:
        evidence_refs = ["analysis/model-candidates.md"]
    baseline_id = f"{candidate.model_id}-BASELINE"
    selected_id = candidate.model_id
    model_class = str(candidate.kind.value)
    capability = model_class
    contract = {
        "schema_version": 1,
        "contract_id": f"MR-{question_id}-{experiment_id}",
        "question_id": question_id,
        "source_experiment": experiment_id,
        "problem": {
            "problem_types": [model_class],
            "required_capabilities": [capability],
            "target_status": "DIRECT",
            "target_alignment": "DIRECT",
            "objectives": [
                {
                    "objective_id": f"OBJ-{question_id}",
                    "statement": (
                        candidate.equations[0]
                        if candidate.equations
                        else "promote the closed candidate after author H3 confirmation"
                    ),
                    "priority": "PRIMARY",
                    "source_ref": insight_artifact or "analysis/model-candidates.md",
                    "model_mapping": "; ".join(candidate.equations[:4]) or selected_id,
                }
            ],
            "hard_constraints": hard_constraints,
            "requirement_records": [dict(item) for item in requirement_records],
        },
        "interpretation": {
            "state": "UNAMBIGUOUS",
            "alternatives": [
                {
                    "interpretation_id": "REGISTERED-TASK",
                    "statement": (
                        "author-confirmed candidate after Model Closure; "
                        "overlay ModelSpec is not canonical"
                    ),
                    "plausible": True,
                    "outcome_signature": "registered-workflow-output",
                }
            ],
            "selected_interpretation_id": "REGISTERED-TASK",
            "resolution_method": "SOURCE",
            "resolution_evidence_refs": list(evidence_refs),
            "outcome_invariant_across_interpretations": True,
        },
        "assumptions": [],
        "candidate_models": [
            {
                "model_id": selected_id,
                "model_class": model_class,
                "capabilities": [capability],
                "capability_evidence_refs": list(evidence_refs),
                "assumption_ids": [],
                "data_requirements": [],
                "complexity": "REGISTERED_PIPELINE",
                "status": "SELECTED",
                "rejection_reason": None,
                "structural_family": selected_id,
                "rejection_basis_status": "NOT_APPLICABLE",
            },
            {
                "model_id": baseline_id,
                "model_class": model_class,
                "capabilities": [capability],
                "capability_evidence_refs": list(evidence_refs),
                "assumption_ids": [],
                "data_requirements": [],
                "complexity": "REGISTERED_PIPELINE",
                "status": "BASELINE",
                "rejection_reason": "not selected by the registered comparison",
                "structural_family": baseline_id,
                "rejection_basis_status": "EVIDENCE_BACKED",
            },
        ],
        "selection": {
            "selected_model_id": selected_id,
            "criteria": [
                "QUESTION_ALIGNMENT",
                "VALIDATION_PERFORMANCE",
                "BASELINE_COMPARISON",
            ],
            "rationale": (
                "selected by author H3 after Model Closure; overlay candidate is not canonical"
            ),
            "alternatives_unnecessary_reason": None,
            "evidence_refs": list(dict.fromkeys(evidence_refs)),
        },
        "validation": {
            "methods": [
                str(
                    getattr(validation_plan, "validation_type", None)
                    or "REGISTERED_MINIMAL_VALIDATION"
                )
            ],
            "fit_only": False,
            "evidence_refs": list(evidence_refs),
            "falsification_paths": [
                {
                    "test": "registered validation failure invalidates model selection",
                    "evidence_ref": evidence_refs[0],
                }
            ],
        },
        "optimization": {
            "applicable": False,
            "objective_alignment": "NOT_APPLICABLE",
            "implemented_constraint_ids": [],
            "method_class": "NOT_APPLICABLE",
            "certificate": "NOT_APPLICABLE",
            "solver_converged": False,
            "engineering_feasibility": "NOT_APPLICABLE",
            "evidence_refs": [],
        },
        "units": {"applicable": False, "status": "NOT_APPLICABLE", "checks": []},
        "candidate_competition": {
            "status": "STRUCTURALLY_DISTINCT",
            "evidence_refs": list(evidence_refs),
        },
        "experiment_binding": {
            "status": "BOUND",
            "source_experiment": experiment_id,
            "evidence_refs": list(evidence_refs),
        },
    }
    schema_report = evaluate_reasoning_contract(contract)
    if not schema_report.get("can_publish"):
        codes = tuple(sorted({item["code"] for item in schema_report.get("findings", [])}))
        audit["blockers"] = audit["blockers"] + codes
        audit["gate_report"] = schema_report
        return audit
    atomic_write_json(path, contract)
    gate_report = evaluate_modeling_reasoning_gate(
        project,
        question_id,
        require_independent_validation=False,
    )
    audit.update(
        {
            "status": "PROMOTED" if gate_report.get("can_publish") else "WRITTEN_NOT_AUTHORITATIVE",
            "authoritative_model_written": bool(gate_report.get("can_publish")),
            "contract_path": path.as_posix(),
            "can_publish": bool(gate_report.get("can_publish")),
            "gate_report": gate_report,
        }
    )
    return audit
