"""Lightweight claim-to-code/trace/result consistency checks."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


EVIDENCE_RULES = ("positive_event_count", "exact_value", "true", "nonempty")


@dataclass(frozen=True, slots=True)
class ClaimEvidenceBinding:
    claim_key: str
    claim_text: str
    code_path: str
    code_symbol: str
    experiment_trace: str
    result_field: str
    evidence_rule: str
    paper_value: Any = None
    downgrade_text: str | None = None

    def __post_init__(self) -> None:
        text_fields = (
            self.claim_key,
            self.claim_text,
            self.code_path,
            self.code_symbol,
            self.experiment_trace,
            self.result_field,
        )
        if not all(isinstance(item, str) and item.strip() for item in text_fields):
            raise ValueError("claim evidence bindings require non-empty identity fields")
        if self.evidence_rule not in EVIDENCE_RULES:
            raise ValueError(f"unsupported claim evidence rule: {self.evidence_rule}")


@dataclass(frozen=True, slots=True)
class ConsistencyFinding:
    code: str
    claim_key: str
    message: str
    suggested_wording: str | None = None


@dataclass(frozen=True, slots=True)
class ClaimConsistencyReport:
    passed: bool
    checked_claims: int
    findings: tuple[ConsistencyFinding, ...]


_MISSING = object()


def _project_file(project: Path, relative: str) -> Path | None:
    root = project.resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _field(payload: Any, dotted_path: str) -> Any:
    current = payload
    for part in dotted_path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return _MISSING
        current = current[part]
    return current


def _recursive_key(payload: Any, key: str) -> Any:
    if isinstance(payload, Mapping):
        if key in payload:
            return payload[key]
        for child in payload.values():
            found = _recursive_key(child, key)
            if found is not _MISSING:
                return found
    elif isinstance(payload, list):
        for child in payload:
            found = _recursive_key(child, key)
            if found is not _MISSING:
                return found
    return _MISSING


def _equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-12, abs_tol=1e-12)
    return left == right


def audit_claim_evidence(
    project: Path,
    results_manifest: Mapping[str, Any],
    bindings: Sequence[ClaimEvidenceBinding],
) -> ClaimConsistencyReport:
    """Check only declared high-value claims; this is a linter, not a new state gate."""

    findings: list[ConsistencyFinding] = []
    for binding in bindings:
        code = _project_file(project, binding.code_path)
        if code is None:
            findings.append(
                ConsistencyFinding(
                    "CLAIM_CODE_PATH_MISSING",
                    binding.claim_key,
                    f"Claim code path is unavailable: {binding.code_path}",
                    binding.downgrade_text,
                )
            )
            continue
        if binding.code_symbol not in code.read_text(encoding="utf-8"):
            findings.append(
                ConsistencyFinding(
                    "CLAIM_CODE_SYMBOL_MISSING",
                    binding.claim_key,
                    f"Claim symbol is absent from {binding.code_path}",
                    binding.downgrade_text,
                )
            )
            continue

        trace_path = _project_file(project, binding.experiment_trace)
        if trace_path is None:
            findings.append(
                ConsistencyFinding(
                    "CLAIM_TRACE_MISSING",
                    binding.claim_key,
                    f"Experiment trace is unavailable: {binding.experiment_trace}",
                    binding.downgrade_text,
                )
            )
            continue
        try:
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            findings.append(
                ConsistencyFinding(
                    "CLAIM_TRACE_INVALID",
                    binding.claim_key,
                    f"Experiment trace is not valid JSON: {binding.experiment_trace}",
                    binding.downgrade_text,
                )
            )
            continue

        observed = _field(results_manifest, binding.result_field)
        if observed is _MISSING:
            findings.append(
                ConsistencyFinding(
                    "CLAIM_RESULT_FIELD_MISSING",
                    binding.claim_key,
                    f"Result field is unavailable: {binding.result_field}",
                    binding.downgrade_text,
                )
            )
            continue

        if binding.evidence_rule == "positive_event_count":
            leaf = binding.result_field.rsplit(".", 1)[-1]
            traced = _recursive_key(trace, leaf)
            positive = (
                isinstance(observed, (int, float))
                and not isinstance(observed, bool)
                and float(observed) > 0.0
            )
            trace_matches = traced is not _MISSING and _equal(traced, observed)
            if not positive or not trace_matches:
                findings.append(
                    ConsistencyFinding(
                        "CLAIM_EVENT_NOT_OBSERVED",
                        binding.claim_key,
                        "Implemented-event claim lacks a matching positive trace/result count.",
                        binding.downgrade_text,
                    )
                )
        elif binding.evidence_rule == "exact_value" and not _equal(
            observed, binding.paper_value
        ):
            findings.append(
                ConsistencyFinding(
                    "PAPER_RESULT_MISMATCH",
                    binding.claim_key,
                    "Paper value differs from the declared results-manifest field.",
                    binding.downgrade_text,
                )
            )
        elif binding.evidence_rule == "true" and observed is not True:
            findings.append(
                ConsistencyFinding(
                    "CLAIM_BOOLEAN_NOT_SUPPORTED",
                    binding.claim_key,
                    "Claim requires a true result field.",
                    binding.downgrade_text,
                )
            )
        elif binding.evidence_rule == "nonempty" and observed in (None, "", [], {}):
            findings.append(
                ConsistencyFinding(
                    "CLAIM_EVIDENCE_EMPTY",
                    binding.claim_key,
                    "Claim result evidence is empty.",
                    binding.downgrade_text,
                )
            )

    return ClaimConsistencyReport(not findings, len(bindings), tuple(findings))
