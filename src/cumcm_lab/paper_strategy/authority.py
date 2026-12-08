"""Canonical paper authority and backend-boundary checks.

This is a small executable policy, not a new paper workflow or schema.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


CANONICAL_PAPER_AUTHORITY = "paper_strategy"
PAPER_AUTHORITY_MATRIX = {
    "FACT_SOURCE": "results_manifest_and_frozen_evidence",
    "CLAIM_AUTHORITY": "paper_strategy_claim_ledger",
    "FINAL_CONTENT_AUTHORITY": "paper_strategy_technical_author_refined",
    "REALIZATION_BACKEND": "paper_realization_or_optional_math_paper_cn",
    "DELIVERY_INTEGRITY": "paper_delivery",
    "EXTERNAL_POLISH": "optional_nature_adapter",
    "REVIEW_SIGNAL": "paper_review_and_reviewer_trust",
}


def _candidate_status_token(candidate: Any) -> str:
    claim = getattr(candidate, "claim", None)
    status = getattr(claim, "status", None)
    return str(getattr(status, "value", status) or "").strip().upper()


def _candidate_origin_token(candidate: Any) -> str:
    provenance = getattr(candidate, "provenance", None)
    if isinstance(provenance, Mapping):
        origin = provenance.get("origin")
        return str(getattr(origin, "value", origin) or "").strip().upper()
    if provenance is not None:
        origin = getattr(provenance, "origin", None)
        return str(getattr(origin, "value", origin) or "").strip().upper()
    return ""


def _candidate_attribution_tokens(candidate: Any) -> tuple[str, ...]:
    attribution = getattr(candidate, "attribution", ())
    tokens: list[str] = []
    for item in attribution or ():
        tokens.append(str(getattr(item, "value", item) or "").strip().upper())
    return tuple(tokens)


def evaluate_claim_candidate(
    candidate: Any,
    *,
    registered_result_ids: set[str] | frozenset[str],
    evidence_identity_aligned: bool | None = None,
) -> dict[str, Any]:
    """Paper Strategy eligibility check; it does not insert into the Claim Ledger."""

    claim = getattr(candidate, "claim", None)
    source_ids = set(getattr(claim, "source_result_ids", ()))
    canonical_written = bool(getattr(candidate, "canonical_ledger_written", True))
    status_token = _candidate_status_token(candidate)
    origin = _candidate_origin_token(candidate)
    attribution = _candidate_attribution_tokens(candidate)
    raw_insight = str(getattr(candidate, "raw_user_insight", "") or "")
    misattributed = origin == "AGENT_ORIGINATED" and "USER_ORIGINATED" in attribution
    user_origin_without_raw = "USER_ORIGINATED" in attribution and not raw_insight.strip()
    rejected_status = status_token in {"REJECTED", "UNSUPPORTED", "RAW"}
    identity_blocked = evidence_identity_aligned is False
    eligible = bool(
        claim is not None
        and source_ids
        and source_ids.issubset(registered_result_ids)
        and not canonical_written
        and not rejected_status
        and not misattributed
        and not user_origin_without_raw
        and not identity_blocked
    )
    return {
        "status": (
            "ELIGIBLE_FOR_LEDGER_REVIEW"
            if eligible
            else "REJECTED_BEFORE_LEDGER_REVIEW"
        ),
        "canonical_ledger_written": False,
        "decision_authority": CANONICAL_PAPER_AUTHORITY,
        "source_results_registered": bool(
            source_ids and source_ids.issubset(registered_result_ids)
        ),
        "origin_preserved": not misattributed,
        "evidence_identity_aligned": evidence_identity_aligned,
    }


def assert_realization_backend_config(config: Mapping[str, Any]) -> None:
    """Refuse any realization configuration that tries to seize authority."""

    expected = {
        "canonical_paper_authority": CANONICAL_PAPER_AUTHORITY,
        "claim_authority": "paper_strategy_claim_ledger",
        "final_content_authority": "paper_strategy_technical_author_refined",
        "submission_authority": CANONICAL_PAPER_AUTHORITY,
    }
    for key, allowed in expected.items():
        if key in config and config[key] != allowed:
            raise ValueError(f"PAPER_AUTHORITY_VIOLATION: {key} must be {allowed}")
    forbidden_grants = (
        "can_create_claims",
        "can_change_frozen_results",
        "can_set_submission_ready",
        "final_authority",
        "submission_ready",
    )
    granted = [key for key in forbidden_grants if config.get(key) not in (None, False, "")]
    if granted:
        raise ValueError(
            "PAPER_AUTHORITY_VIOLATION: realization backend cannot grant "
            + ", ".join(granted)
        )


def validate_paper_strategy_approval(approval: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a post-freeze delivery approval without introducing a schema."""

    required = {
        "canonical_paper_authority": CANONICAL_PAPER_AUTHORITY,
        "paper_strategy_audit_passed": True,
        "final_candidate_frozen": True,
        "results_manifest_frozen": True,
        "claim_ledger_frozen": True,
    }
    invalid = [key for key, value in required.items() if approval.get(key) != value]
    if invalid:
        raise ValueError(
            "PAPER_DELIVERY_NOT_APPROVED: missing or invalid " + ", ".join(invalid)
        )
    candidate_id = str(approval.get("candidate_id", "")).strip()
    approved_by = str(approval.get("approved_by", "")).strip()
    if not candidate_id or not approved_by:
        raise ValueError(
            "PAPER_DELIVERY_NOT_APPROVED: candidate_id and approved_by are required"
        )
    approved_artifacts = approval.get("approved_artifacts")
    if not isinstance(approved_artifacts, Mapping) or not approved_artifacts:
        raise ValueError(
            "PAPER_DELIVERY_NOT_APPROVED: approved_artifacts hash mapping is required"
        )
    invalid_hashes = [
        str(path)
        for path, digest in approved_artifacts.items()
        if not isinstance(path, str)
        or not path.strip()
        or not isinstance(digest, str)
        or len(digest) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in digest)
    ]
    if invalid_hashes:
        raise ValueError(
            "PAPER_DELIVERY_NOT_APPROVED: invalid approved artifact hashes: "
            + ", ".join(invalid_hashes)
        )
    return {
        "canonical_paper_authority": CANONICAL_PAPER_AUTHORITY,
        "candidate_id": candidate_id,
        "approved_by": approved_by,
        "approved_artifact_count": len(approved_artifacts),
        "delivery_permission": "POST_FREEZE_STAGING_ONLY",
    }


def validate_approved_artifact_hashes(
    approval: Mapping[str, Any],
    *,
    actual_sha256: Mapping[str, str],
) -> None:
    """Bind the approval to the exact frozen inputs consumed by Delivery."""

    approved = approval.get("approved_artifacts")
    if not isinstance(approved, Mapping):
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: approved_artifacts is required")
    mismatches = [
        path
        for path, digest in actual_sha256.items()
        if approved.get(path) != digest
    ]
    if mismatches:
        raise ValueError(
            "PAPER_DELIVERY_NOT_APPROVED: artifact hash mismatch for "
            + ", ".join(sorted(mismatches))
        )


def validate_delivery_candidate(
    project: Path, *, require_ready: bool = False,
) -> dict[str, Any]:
    """Recheck the existing Delivery handoff against its frozen Strategy approval."""

    project = project.resolve()

    def candidate_file(relative: str) -> Path:
        path = (project / relative).resolve()
        if Path(relative).is_absolute() or not path.is_relative_to(project) or not path.is_file():
            raise ValueError(f"PAPER_DELIVERY_NOT_APPROVED: invalid candidate file {relative}")
        return path

    handoff = json.loads(candidate_file("delivery/handoff-manifest.json").read_text(encoding="utf-8"))
    if handoff.get("schema_version") != 1 or handoff.get("adapter") != "qimen-delivery":
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: unsupported handoff")
    approval = handoff.get("paper_strategy_approval", {})
    validate_paper_strategy_approval(approval)
    realization = handoff.get("realization", {})
    assert_realization_backend_config(realization)
    if realization.get("backend") != "paper_realization":
        raise ValueError("PAPER_AUTHORITY_VIOLATION: unrecognized realization backend")
    rows = handoff.get("artifacts", [])
    roles = {row.get("role") for row in rows}
    if not {"result", "claim_ledger", "manifest", "source_fact", "model", "assumption", "paper_content"} <= roles:
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: missing frozen input roles")
    actual: dict[str, str] = {}
    for row in rows:
        digest = hashlib.sha256(candidate_file(row["snapshot"]).read_bytes()).hexdigest()
        if digest != row.get("sha256") or digest != row.get("snapshot_sha256"):
            raise ValueError("PAPER_DELIVERY_NOT_APPROVED: snapshot hash mismatch")
        actual[row["source"]] = digest
    validate_approved_artifact_hashes(approval, actual_sha256=actual)
    content_rows = [row for row in rows if row["role"] == "paper_content"]
    if len(content_rows) != 1 or realization.get("source") != content_rows[0]["source"]:
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: approved paper content is required")
    if realization.get("output") != "论文/main.tex":
        raise ValueError("PAPER_AUTHORITY_VIOLATION: unexpected realization output")
    output_hash = hashlib.sha256(candidate_file(realization["output"]).read_bytes()).hexdigest()
    if output_hash != content_rows[0]["sha256"] or output_hash != realization.get("sha256"):
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: realized content changed")
    projection = json.loads(candidate_file("results/final_results.json").read_text(encoding="utf-8"))
    result_rows = [row for row in rows if row["role"] == "result"]
    if len(result_rows) != 1:
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: ambiguous source result")
    source_result = json.loads(candidate_file(result_rows[0]["snapshot"]).read_text(encoding="utf-8"))
    pointers = handoff.get("key_result_pointers", {})
    expected_results: dict[str, Any] = {}
    for name, pointer in pointers.items():
        if not isinstance(pointer, str) or not pointer.startswith("/"):
            raise ValueError("PAPER_DELIVERY_NOT_APPROVED: invalid result pointer")
        value = source_result
        for token in pointer[1:].split("/"):
            key = token.replace("~1", "/").replace("~0", "~")
            value = value[int(key)] if isinstance(value, list) else value[key]
        expected_results[name] = value
    if not pointers or projection.get("source_pointers") != pointers or projection.get("results") != expected_results:
        raise ValueError("PAPER_DELIVERY_NOT_APPROVED: result projection changed")
    if require_ready:
        proof = json.loads(candidate_file("delivery/integrity-proof.json").read_text(encoding="utf-8"))
        if proof.get("schema_version") != 1 or any(proof.get(key) is not True for key in (
            "delivery_candidate_ready", "paper_strategy_approval_bound",
            "model_definition_unchanged", "assumptions_unchanged", "key_results_unchanged",
            "claim_ledger_unchanged", "manifest_unchanged", "upstream_frozen_files_unchanged",
            "source_snapshots_byte_identical", "math_paper_cn_consumed",
        )):
            raise ValueError("PAPER_DELIVERY_NOT_APPROVED: staging integrity is incomplete")
        if proof.get("realization") != realization or proof.get("submission_ready") is not False:
            raise ValueError("PAPER_AUTHORITY_VIOLATION: invalid staging realization")
    return handoff
