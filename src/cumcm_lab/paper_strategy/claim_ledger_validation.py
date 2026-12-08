"""Structural and cross-field validation for Claim Ledger v1 documents."""

from __future__ import annotations

import math
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence

from ..schemas.versioning import DocumentKind, assert_supported_version
from ..semantics import claim_epistemic_findings, epistemic_contract_evidence_findings
from .types import CLAIM_STATUSES, CLAIM_TYPES


_LEDGER_FIELDS = {"schema_version", "question_id", "claims", "binding_hash"}
_CLAIM_FIELDS = {
    "claim_id", "question_id", "section", "claim_text", "claim_type",
    "claim_strength", "source_experiment", "source_table", "source_figure",
    "source_data", "source_artifact", "source_human_gate",
    "hard_constraint_ids",
    "semantic_contract_hash", "source_result_hash", "evidence_hashes",
    "evidence_strength", "binding_status", "claim_binding_hash",
    "numeric_values", "limitation", "human_reasoning_entry", "citation_ids",
    "verification_status", "allowed_wording", "forbidden_wording",
    "number_evidence", "epistemic_contract",
}


_MISSING = object()
_FEASIBILITY_EVIDENCE_TYPES = {
    "physical_feasibility",
    "hard_constraint_validation",
    "constraint_residual",
    "feasibility_residual",
}


def _project_file(project: Path, relative: str) -> Path | None:
    if not isinstance(relative, str) or not relative or "\\" in relative:
        return None
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    root = project.resolve()
    candidate = root.joinpath(*pure.parts).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _json_pointer(document: Any, pointer: str) -> Any:
    if pointer == "":
        return document
    if not pointer.startswith("/"):
        return _MISSING
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(current, list):
                if not token.isdigit():
                    return _MISSING
                current = current[int(token)]
            elif isinstance(current, Mapping):
                current = current[token]
            else:
                return _MISSING
        except (KeyError, IndexError, TypeError, ValueError):
            return _MISSING
    return current


def _same_number(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=0.0, abs_tol=1e-12)
    return left == right


def audit_claim_promotion(
    project: Path,
    ledger: dict[str, Any],
    *,
    figure_specs: Sequence[Mapping[str, Any]] = (),
    failed_hard_constraint_ids: Iterable[str] = (),
    enforce_project_gate: bool = True,
) -> dict[str, Any]:
    """Fail-closed audit for live Claim, JSON-pointer and Figure bindings.

    This extends the existing Claim Ledger validator. It does not grant new
    evidence strength; it only blocks promotion when registered evidence is
    missing, stale, incorrectly addressed, or contradicted by a failed hard
    constraint.
    """

    findings: list[dict[str, Any]] = []
    structural = validate_claim_ledger(ledger)
    findings.extend(
        {"code": "CLAIM_LEDGER_INVALID", "claim_id": None, "detail": item}
        for item in structural
    )
    claims = [item for item in ledger.get("claims", []) if isinstance(item, dict)]
    claims_by_id = {str(item.get("claim_id")): item for item in claims}
    failed = {str(item) for item in failed_hard_constraint_ids}
    production_report: dict[str, Any] | None = None
    if enforce_project_gate:
        question_id = ledger.get("question_id")
        if not isinstance(question_id, str) or not question_id:
            findings.append(
                {"code": "CLAIM_PRODUCTION_QUESTION_MISSING", "claim_id": None}
            )
        else:
            # Lazy import avoids a module cycle: the compatibility repair helper
            # imports this audit, while the real Claim path enters here first.
            from ..reasoning.gate import evaluate_modeling_reasoning_gate

            production_report = evaluate_modeling_reasoning_gate(
                project,
                question_id,
                require_independent_validation=True,
            )
            failed.update(
                str(item)
                for item in production_report.get("failed_hard_constraint_ids", [])
            )
            if not production_report.get("can_publish"):
                findings.append(
                    {
                        "code": "CLAIM_PRODUCTION_HARD_CONSTRAINT_GATE_BLOCKED",
                        "claim_id": None,
                        "reasoning_codes": sorted(
                            {
                                str(item.get("code"))
                                for item in production_report.get("findings", [])
                                if isinstance(item, Mapping)
                            }
                        ),
                    }
                )

    for claim in claims:
        claim_id = str(claim.get("claim_id", ""))
        contract = claim.get("epistemic_contract")
        is_feasibility = isinstance(contract, Mapping) and contract.get("claim_kind") == "FEASIBILITY"
        constraint_ids = claim.get("hard_constraint_ids")
        if is_feasibility and (not isinstance(constraint_ids, list) or not constraint_ids):
            findings.append(
                {
                    "code": "FEASIBILITY_CLAIM_HARD_CONSTRAINTS_UNBOUND",
                    "claim_id": claim_id,
                }
            )
        if isinstance(constraint_ids, list):
            violated = sorted(failed.intersection(str(item) for item in constraint_ids))
            if violated:
                findings.append(
                    {
                        "code": "CLAIM_DEPENDS_ON_FAILED_HARD_CONSTRAINT",
                        "claim_id": claim_id,
                        "hard_constraint_ids": violated,
                    }
                )
        if is_feasibility and claim.get("evidence_strength") not in {"VALIDATED", "ROBUST", "PROVEN"}:
            findings.append(
                {
                    "code": "FEASIBILITY_CLAIM_EVIDENCE_STRENGTH_INSUFFICIENT",
                    "claim_id": claim_id,
                }
            )

        seen_references: set[str] = set()
        for field in ("number_evidence", "numeric_values"):
            for item in claim.get(field, []) or []:
                if not isinstance(item, Mapping):
                    continue
                reference = str(item.get("source_path", ""))
                if reference in seen_references or "#" not in reference:
                    continue
                seen_references.add(reference)
                relative, pointer = reference.split("#", 1)
                source = _project_file(project, relative)
                if source is None:
                    findings.append(
                        {"code": "CLAIM_EVIDENCE_FILE_MISSING", "claim_id": claim_id, "source_path": reference}
                    )
                    continue
                try:
                    document = json.loads(source.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    findings.append(
                        {"code": "CLAIM_EVIDENCE_JSON_INVALID", "claim_id": claim_id, "source_path": reference}
                    )
                    continue
                live = _json_pointer(document, pointer)
                if live is _MISSING:
                    findings.append(
                        {"code": "CLAIM_EVIDENCE_POINTER_INVALID", "claim_id": claim_id, "source_path": reference}
                    )
                elif not _same_number(live, item.get("source_value")):
                    findings.append(
                        {"code": "CLAIM_EVIDENCE_VALUE_MISMATCH", "claim_id": claim_id, "source_path": reference}
                    )

    for spec in figure_specs:
        figure_id = str(spec.get("figure_id", ""))
        figure_claim_ids = spec.get("claim_ids", [])
        if not isinstance(figure_claim_ids, list):
            figure_claim_ids = []
        for claim_id in (str(item) for item in figure_claim_ids):
            if claim_id not in claims_by_id:
                findings.append(
                    {"code": "FIGURE_CLAIM_ID_UNKNOWN", "claim_id": claim_id, "figure_id": figure_id}
                )
                continue
            claim = claims_by_id[claim_id]
            contract = claim.get("epistemic_contract")
            if not isinstance(contract, Mapping) or contract.get("claim_kind") != "FEASIBILITY":
                continue
            source_ids = {
                str(item.get("source_id"))
                for item in spec.get("source_evidence", [])
                if isinstance(item, Mapping)
                and str(item.get("evidence_type")) in _FEASIBILITY_EVIDENCE_TYPES
            }
            used_source_ids = {
                str(source_id)
                for panel in spec.get("panels", [])
                if isinstance(panel, Mapping)
                for source_id in panel.get("source_ids", [])
            }
            if not source_ids.intersection(used_source_ids):
                findings.append(
                    {
                        "code": "FEASIBILITY_FIGURE_OMITS_DECISIVE_VARIABLE",
                        "claim_id": claim_id,
                        "figure_id": figure_id,
                    }
                )

    return {
        "passed": not findings,
        "promotion_allowed": not findings,
        "checked_claim_count": len(claims),
        "checked_figure_count": len(figure_specs),
        "production_gate_checked": enforce_project_gate,
        "production_gate_passed": (
            None if production_report is None else bool(production_report.get("can_publish"))
        ),
        "findings": findings,
    }


def validate_claim_ledger(ledger: dict[str, Any]) -> list[str]:
    """Return deterministic structural and epistemic validation errors."""

    errors: list[str] = []
    if set(ledger) - _LEDGER_FIELDS:
        errors.append("unexpected ledger fields")
    try:
        assert_supported_version(ledger, DocumentKind.CLAIM_LEDGER)
    except ValueError as exc:
        errors.append(str(exc))
    binding_digest = ledger.get("binding_hash")
    if binding_digest is not None and (
        not isinstance(binding_digest, str)
        or len(binding_digest) != 64
        or any(character not in "0123456789abcdef" for character in binding_digest)
    ):
        errors.append("binding_hash")
    claims = ledger.get("claims")
    if not isinstance(claims, list):
        return ["claims must be an array"]
    required = {
        "claim_id",
        "question_id",
        "section",
        "claim_text",
        "claim_type",
        "claim_strength",
        "source_experiment",
        "source_table",
        "source_figure",
        "source_data",
        "human_reasoning_entry",
        "citation_ids",
        "verification_status",
        "allowed_wording",
        "forbidden_wording",
    }
    ledger_question = ledger.get("question_id")
    if not isinstance(ledger_question, str) or not ledger_question.strip():
        errors.append("question_id")
    claim_questions = {
        claim.get("question_id")
        for claim in claims
        if isinstance(claim, dict) and isinstance(claim.get("question_id"), str)
    }
    aggregate_match = (
        re.fullmatch(r"Q(\d+)-Q(\d+)", ledger_question)
        if isinstance(ledger_question, str)
        else None
    )
    aggregate_questions: set[str] = set()
    if aggregate_match is not None:
        start, stop = (int(value) for value in aggregate_match.groups())
        if 1 <= start <= stop:
            aggregate_questions = {f"Q{index}" for index in range(start, stop + 1)}
    aggregate_scope_valid = bool(
        aggregate_questions
        and claim_questions in (
            aggregate_questions,
            aggregate_questions | {ledger_question},
        )
    )
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            errors.append(f"claims[{index}] is not an object")
            continue
        missing = required - set(claim)
        if missing:
            errors.append(f"claims[{index}] lacks {sorted(missing)}")
        if set(claim) - _CLAIM_FIELDS:
            errors.append(f"claims[{index}] unexpected fields")
        for field in (
            "claim_id", "question_id", "section", "claim_text", "claim_strength",
            "allowed_wording", "forbidden_wording",
        ):
            value = claim.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"claims[{index}] {field}")
        if claim.get("question_id") != ledger_question and not aggregate_scope_valid:
            errors.append(f"claims[{index}] question_id mismatch")
        for field in (
            "source_experiment", "source_table", "source_figure", "source_data",
            "source_artifact", "source_human_gate", "human_reasoning_entry", "limitation",
        ):
            value = claim.get(field)
            if value is not None and not isinstance(value, str):
                errors.append(f"claims[{index}] {field}")
        citations = claim.get("citation_ids")
        if not isinstance(citations, list) or any(
            not isinstance(value, str) for value in citations
        ):
            errors.append(f"claims[{index}] citation_ids")
        constraint_ids = claim.get("hard_constraint_ids")
        if constraint_ids is not None and (
            not isinstance(constraint_ids, list)
            or any(not isinstance(value, str) or not value.strip() for value in constraint_ids)
            or len(constraint_ids) != len(set(constraint_ids))
        ):
            errors.append(f"claims[{index}] hard_constraint_ids")
        if claim.get("claim_type") not in CLAIM_TYPES:
            errors.append(f"claims[{index}] claim_type")
        if claim.get("verification_status") not in CLAIM_STATUSES:
            errors.append(f"claims[{index}] verification_status")
        if claim.get("verification_status") == "author_judgment" and not claim.get(
            "human_reasoning_entry"
        ):
            errors.append(f"claims[{index}] author_judgment lacks human entry")
        for field in ("numeric_values", "number_evidence"):
            numeric = claim.get(field)
            if numeric is not None and not isinstance(numeric, list):
                errors.append(f"claims[{index}] {field}")
            elif isinstance(numeric, list):
                for number_index, item in enumerate(numeric):
                    if not isinstance(item, dict) or set(item) != {
                        "source_path", "source_value", "display_value", "rounding_rule"
                    }:
                        errors.append(f"claims[{index}] {field}[{number_index}]")
                        continue
                    if (
                        not isinstance(item["source_path"], str)
                        or isinstance(item["source_value"], bool)
                        or not isinstance(item["source_value"], (int, float))
                        or not math.isfinite(float(item["source_value"]))
                        or not isinstance(item["display_value"], str)
                        or not isinstance(item["rounding_rule"], str)
                    ):
                        errors.append(f"claims[{index}] {field}[{number_index}]")
        for field in ("semantic_contract_hash", "source_result_hash"):
            value = claim.get(field)
            if value is not None and (
                not isinstance(value, str)
                or len(value) != 64
                or any(character not in "0123456789abcdef" for character in value)
            ):
                errors.append(f"claims[{index}] {field}")
        claim_digest = claim.get("claim_binding_hash")
        if claim_digest is not None and (
            not isinstance(claim_digest, str)
            or len(claim_digest) != 64
            or any(character not in "0123456789abcdef" for character in claim_digest)
        ):
            errors.append(f"claims[{index}] claim_binding_hash")
        evidence_hashes = claim.get("evidence_hashes")
        if evidence_hashes is not None and (
            not isinstance(evidence_hashes, list)
            or any(
                not isinstance(value, str)
                or len(value) != 64
                or any(character not in "0123456789abcdef" for character in value)
                for value in evidence_hashes
            )
        ):
            errors.append(f"claims[{index}] evidence_hashes")
        elif isinstance(evidence_hashes, list) and len(evidence_hashes) != len(
            set(evidence_hashes)
        ):
            errors.append(f"claims[{index}] evidence_hashes not unique")
        if claim.get("evidence_strength") is not None and claim.get(
            "evidence_strength"
        ) not in {"HEURISTIC", "EMPIRICAL", "VALIDATED", "ROBUST", "PROVEN"}:
            errors.append(f"claims[{index}] evidence_strength")
        if claim.get("binding_status") is not None and claim.get(
            "binding_status"
        ) not in {"CURRENT", "STALE", "UNKNOWN", "BLOCKED"}:
            errors.append(f"claims[{index}] binding_status")
        contract = claim.get("epistemic_contract")
        if isinstance(contract, dict):
            verification = claim.get("verification_status")
            claim_type = claim.get("claim_type")
            if contract.get("claim_kind") == "AUTHOR_JUDGMENT" and verification != "author_judgment":
                errors.append(f"claims[{index}] author contract status mismatch")
            if verification == "author_judgment" and (
                contract.get("claim_kind") != "AUTHOR_JUDGMENT"
                or contract.get("evidence_mode") != "ASSUMED"
                or contract.get("validation_status") != "UNVALIDATED"
            ):
                errors.append(f"claims[{index}] author judgment contract mismatch")
            if contract.get("claim_kind") == "LIMITATION" and claim_type != "limitation":
                errors.append(f"claims[{index}] limitation contract type mismatch")
            if claim_type == "limitation" and contract.get("claim_kind") != "LIMITATION":
                errors.append(f"claims[{index}] limitation type contract mismatch")
            if claim_type == "numerical_result" and contract.get("claim_kind") in {
                "AUTHOR_JUDGMENT", "LIMITATION"
            }:
                errors.append(f"claims[{index}] numerical result authority mismatch")
            evidence_strength = claim.get("evidence_strength")
            if isinstance(evidence_strength, str):
                for code in epistemic_contract_evidence_findings(
                    contract, evidence_strength
                ):
                    errors.append(f"claims[{index}] epistemic:{code}")
        for code in claim_epistemic_findings(claim):
            errors.append(f"claims[{index}] epistemic:{code}")
    ids = [claim.get("claim_id") for claim in claims if isinstance(claim, dict)]
    if len(ids) != len(set(ids)):
        errors.append("claim_id values must be unique")
    return errors
