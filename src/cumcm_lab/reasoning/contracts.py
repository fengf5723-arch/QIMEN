"""Minimal P0 Modeling Reasoning contracts for formal workflow producers.

This module serializes already-made, evidence-backed workflow decisions.  It
does not select models, judge domain quality, bind live hashes, or implement
P0.5 validators.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from ..io.tabular import atomic_write_json
from .evaluator import evaluate_reasoning_contract
from .gate import reasoning_contract_path


#: Interpretation states the contract may report.  ``AMBIGUOUS`` is emitted only
#: when a registered ambiguity registry says so; with no registry the contract
#: keeps its original single-interpretation default.
INTERPRETATION_UNAMBIGUOUS = "UNAMBIGUOUS"
INTERPRETATION_AMBIGUOUS = "AMBIGUOUS"
UNRESOLVED_INTERPRETATION_ID = "UNRESOLVED"


def _ambiguity_entries_for(registry: Any, question_id: str) -> list[dict[str, Any]]:
    if not isinstance(registry, dict):
        return []
    matched: list[dict[str, Any]] = []
    for entry in registry.get("entries", []) or []:
        if not isinstance(entry, dict):
            continue
        question = str(entry.get("question") or "")
        affected = [str(item) for item in entry.get("affected_artifact_ids", []) or []]
        if (
            question == question_id
            or "*" in affected
            or any(question_id in item for item in affected)
        ):
            matched.append(entry)
    return matched


_AMBIGUITY_SEVERITY_RANK: dict[str, int] = {"P0": 4, "P1": 3, "P2": 2, "P3": 1}
_AMBIGUITY_IMPACT_RANK: dict[str, int] = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}


def _ambiguity_sort_key(entry: dict[str, Any]) -> tuple[int, int, int]:
    invariant = entry.get("outcome_invariant_across_interpretations") is True
    severity = _AMBIGUITY_SEVERITY_RANK.get(str(entry.get("severity") or "").upper(), 0)
    impact = _AMBIGUITY_IMPACT_RANK.get(str(entry.get("impact") or "").upper(), 0)
    return (1 if invariant else 0, -severity, -impact)


def registered_ambiguity_interpretation(
    registry: Any, question_id: str
) -> dict[str, Any] | None:
    """Derive the interpretation block from registered ambiguity evidence.

    Returns ``None`` when nothing relevant is registered, when every registered
    entry is already resolved, or when no alternative is enumerated — in those
    cases the caller keeps its previous behaviour.  Previously the interpretation
    state and the outcome-invariance flag were constants, so the contract could
    report ``UNAMBIGUOUS`` while the project had an open, high-impact ambiguity.
    """

    open_entries = [
        entry for entry in _ambiguity_entries_for(registry, question_id)
        if str(entry.get("status") or "") == "OPEN"
    ]
    if not open_entries:
        return None
    valid_entries: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for candidate_entry in sorted(open_entries, key=_ambiguity_sort_key):
        entry_alts: list[dict[str, Any]] = []
        for index, statement in enumerate(candidate_entry.get("allowed_interpretations") or []):
            text = str(statement).strip()
            if not text:
                continue
            entry_alts.append(
                {
                    "interpretation_id": f"{candidate_entry.get('ambiguity_id')}-ALT-{index + 1}",
                    "statement": text,
                    "plausible": True,
                    "outcome_signature": f"{candidate_entry.get('ambiguity_id')}-alt-{index + 1}"
                    if len(open_entries) > 1
                    else f"alt-{index + 1}",
                }
            )
        if entry_alts:
            valid_entries.append((candidate_entry, entry_alts))
    if not valid_entries:
        return None
    entry = valid_entries[0][0]
    alternatives = [alt for _, alts in valid_entries for alt in alts]
    evidence_refs: list[str] = []
    for item_entry, _ in valid_entries:
        for ref in item_entry.get("evidence_refs", []) or []:
            ref_str = str(ref)
            if ref_str not in evidence_refs:
                evidence_refs.append(ref_str)
    all_invariant = all(
        item_entry.get("outcome_invariant_across_interpretations") is True
        for item_entry, _ in valid_entries
    )
    summary: dict[str, Any] = {
        "state": INTERPRETATION_AMBIGUOUS,
        "alternatives": alternatives,
        "selected_interpretation_id": UNRESOLVED_INTERPRETATION_ID,
        "resolution_method": str(entry.get("resolution_rule") or "UNRESOLVED"),
        "resolution_evidence_refs": evidence_refs,
        "outcome_invariant_across_interpretations": all_invariant,
        "ambiguity_ids": [str(item_entry.get("ambiguity_id")) for item_entry, _ in valid_entries],
        "ambiguity_severity": str(entry.get("severity") or ""),
        "ambiguity_impact": str(entry.get("impact") or ""),
    }
    if isinstance(registry, dict) and registry.get("registry_hash"):
        summary["ambiguity_registry_hash"] = str(registry["registry_hash"])
    return summary


def _interpretation_block(
    *,
    question_id: str,
    interpretation_statement: str,
    interpretation_evidence_refs: Sequence[str],
    ambiguity_registry: dict[str, Any] | None,
) -> dict[str, Any]:
    """Single-interpretation default, overridden by registered ambiguity evidence."""

    block: dict[str, Any] = {
        "state": INTERPRETATION_UNAMBIGUOUS,
        "alternatives": [
            {
                "interpretation_id": "REGISTERED-TASK",
                "statement": interpretation_statement,
                "plausible": True,
                "outcome_signature": "registered-workflow-output",
            }
        ],
        "selected_interpretation_id": "REGISTERED-TASK",
        "resolution_method": "SOURCE",
        "resolution_evidence_refs": list(interpretation_evidence_refs),
        "outcome_invariant_across_interpretations": True,
    }
    registered = registered_ambiguity_interpretation(ambiguity_registry, question_id)
    if registered is not None:
        block.update(registered)
    return block


def build_minimal_reasoning_contract(
    *,
    question_id: str,
    source_experiment: str,
    problem_type: str,
    required_capability: str,
    objective_statement: str,
    objective_source_ref: str,
    objective_model_mapping: str,
    selected_model_id: str,
    model_class: str,
    candidate_model_ids: Sequence[str],
    baseline_model_id: str | None,
    selection_evidence_refs: Sequence[str],
    validation_methods: Sequence[str],
    validation_evidence_refs: Sequence[str],
    interpretation_statement: str,
    interpretation_evidence_refs: Sequence[str],
    data_requirements: Sequence[str] = (),
    hard_constraints: Sequence[dict[str, Any]] = (),
    optimization: dict[str, Any] | None = None,
    units: dict[str, Any] | None = None,
    assumptions: Sequence[dict[str, Any]] = (),
    selected_assumption_ids: Sequence[str] = (),
    ambiguity_registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the common integrity/authority subset required by P0."""
    candidates = list(candidate_model_ids)
    if selected_model_id not in candidates:
        candidates.append(selected_model_id)
    if baseline_model_id and baseline_model_id not in candidates:
        candidates.append(baseline_model_id)
    if len(candidates) != len(set(candidates)):
        raise ValueError("Modeling Reasoning candidate_model_ids must be unique")
    if not candidates:
        raise ValueError("Modeling Reasoning requires at least one candidate")

    candidate_contracts: list[dict[str, Any]] = []
    for model_id in candidates:
        if model_id == selected_model_id:
            status = "SELECTED"
            rejection_reason = None
        elif model_id == baseline_model_id:
            status = "BASELINE"
            rejection_reason = "not selected by the registered comparison"
        else:
            status = "REJECTED"
            rejection_reason = "not selected by the registered comparison"
        candidate_contracts.append(
            {
                "model_id": model_id,
                "model_class": model_class,
                "capabilities": [required_capability],
                "capability_evidence_refs": list(selection_evidence_refs),
                "assumption_ids": [],
                "data_requirements": list(data_requirements),
                "complexity": "REGISTERED_PIPELINE",
                "status": status,
                "rejection_reason": rejection_reason,
            }
        )

    contract: dict[str, Any] = {
        "schema_version": 1,
        "contract_id": f"MR-{question_id}-{source_experiment}",
        "question_id": question_id,
        "source_experiment": source_experiment,
        "problem": {
            "problem_types": [problem_type],
            "required_capabilities": [required_capability],
            "target_status": "DIRECT",
            "target_alignment": "DIRECT",
            "objectives": [
                {
                    "objective_id": f"OBJ-{question_id}",
                    "statement": objective_statement,
                    "priority": "PRIMARY",
                    "source_ref": objective_source_ref,
                    "model_mapping": objective_model_mapping,
                }
            ],
            "hard_constraints": [dict(item) for item in hard_constraints],
        },
        "interpretation": _interpretation_block(
            question_id=question_id,
            interpretation_statement=interpretation_statement,
            interpretation_evidence_refs=interpretation_evidence_refs,
            ambiguity_registry=ambiguity_registry,
        ),
        "assumptions": [],
        "candidate_models": candidate_contracts,
        "selection": {
            "selected_model_id": selected_model_id,
            "criteria": [
                "QUESTION_ALIGNMENT",
                "VALIDATION_PERFORMANCE",
                "BASELINE_COMPARISON",
            ],
            "rationale": "selected by the registered formal workflow and its validation evidence",
            "alternatives_unnecessary_reason": (
                "the registered workflow had one applicable model"
                if len(candidates) == 1
                else None
            ),
            "evidence_refs": list(selection_evidence_refs),
        },
        "validation": {
            "methods": list(validation_methods),
            "fit_only": False,
            "evidence_refs": list(validation_evidence_refs),
            "falsification_paths": [],
        },
        "optimization": optimization
        or {
            "applicable": False,
            "objective_alignment": "NOT_APPLICABLE",
            "implemented_constraint_ids": [],
            "method_class": "NOT_APPLICABLE",
            "certificate": "NOT_APPLICABLE",
            "solver_converged": False,
            "engineering_feasibility": "NOT_APPLICABLE",
            "evidence_refs": [],
        },
        "units": units
        or {"applicable": False, "status": "NOT_APPLICABLE", "checks": []},
    }
    contract['assumptions'] = [dict(item) for item in assumptions]
    for candidate in contract['candidate_models']:
        if candidate['status'] == 'SELECTED':
            candidate['assumption_ids'] = list(selected_assumption_ids)
        candidate['structural_family'] = candidate['model_id']
        candidate['rejection_basis_status'] = (
            'NOT_APPLICABLE'
            if candidate['status'] == 'SELECTED'
            else 'EVIDENCE_BACKED'
        )
    contract['candidate_competition'] = {
        'status': (
            'STRUCTURALLY_DISTINCT'
            if len(contract['candidate_models']) > 1
            else 'NOT_APPLICABLE'
        ),
        'evidence_refs': list(selection_evidence_refs),
    }
    contract['experiment_binding'] = {
        'status': 'BOUND',
        'source_experiment': source_experiment,
        'evidence_refs': list(validation_evidence_refs),
    }
    if validation_evidence_refs:
        contract['validation']['falsification_paths'] = [
            {
                'test': 'registered validation failure invalidates model selection',
                'evidence_ref': validation_evidence_refs[0],
            }
        ]
    report = evaluate_reasoning_contract(contract)
    blocking_findings = [
        item
        for item in report["findings"]
        if not (
            ambiguity_registry is not None
            and contract["interpretation"].get("state") == INTERPRETATION_AMBIGUOUS
            and item["code"] == "MR_UNRESOLVED_INTERPRETATION_FLIP"
        )
    ]
    if blocking_findings:
        codes = sorted({item["code"] for item in blocking_findings})
        raise ValueError(
            "Generated Modeling Reasoning contract is not P0-publishable: "
            + ", ".join(codes)
        )
    return contract


def write_reasoning_contract(project: Path, contract: dict[str, Any]) -> Path:
    """Atomically write an evaluator-approved contract to its canonical path."""
    report = evaluate_reasoning_contract(contract)
    if not report["can_publish"]:
        codes = sorted({item["code"] for item in report["findings"]})
        raise ValueError(
            "Refusing to write non-publishable Modeling Reasoning contract: "
            + ", ".join(codes)
        )
    path = reasoning_contract_path(project, str(contract["question_id"]))
    atomic_write_json(path, contract)
    return path


def snapshot_reasoning_contract(project: Path, question_id: str) -> bytes | None:
    """Capture the prior canonical contract for exact workflow rollback."""
    path = reasoning_contract_path(project, question_id)
    return path.read_bytes() if path.is_file() else None


def restore_reasoning_contract(
    project: Path,
    question_id: str,
    snapshot: bytes | None,
) -> None:
    """Restore a known prior contract or remove only this run's new contract."""
    path = reasoning_contract_path(project, question_id)
    if snapshot is None:
        if path.is_file():
            path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(snapshot)
