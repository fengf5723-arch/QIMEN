"""Reject Nature revisions that cross locked technical or author boundaries."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from pathlib import Path
from typing import Any

from ..io.tabular import sha256_file
from ..semantics import prose_upgrade_findings
from ..workflows.evidence import canonical_json_hash
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .config import (
    atomic_write_object,
    atomic_write_text,
    load_json_object,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
    utc_now,
)
from .nature_adapter import load_handoff
from .types import RevisionAuditResult
from .number_lint import extract_numbers, normalize_unit, NUMBER_PATTERN, NUMBER_TRANSLATION, UNIT_SUFFIX


NUMBER = re.compile(r"(?<![A-Za-z0-9_-])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?")
EXPERIMENT = re.compile(r"EXP-[A-Z0-9_-]+-\d{3,}")
CITATION = re.compile(r"\[[0-9,; -]+\]|\([A-Z][A-Za-z-]+(?: et al\.)?,\s*\d{4}\)")
CAUSAL = re.compile(r"导致|造成|必然引起|决定了|causes?|leads? to", re.IGNORECASE)
OPTIMAL = re.compile(r"全局最优|绝对最优|必然最优|globally optimal", re.IGNORECASE)
PROOF = re.compile(r"严格证明|已证明|已经证明|由此证明|formal proof|theorem", re.IGNORECASE)
IMPOSSIBLE = re.compile(
    r"不可能|不存在(?:反例|更优|失效|失败)|永远不会|impossible|cannot occur",
    re.IGNORECASE,
)
ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*)\s*=\s*"
    rf"({NUMBER_PATTERN.pattern})\s*"
    r"([A-Za-zµμ%][A-Za-z0-9µμ%/^*·.²³-]*)?"
)
NUMBER_UNIT = re.compile(rf"({NUMBER_PATTERN.pattern}){UNIT_SUFFIX.pattern}", re.IGNORECASE)

LOCK_NEGATION = re.compile(
    r"不再适用|不再成立|已不成立|已不适用|不再有效|仅作参考|无需保留|可以忽略|予以取消|不构成限制",
    re.IGNORECASE,
)
NEGATED_GUARDRAIL = re.compile(
    r"(?:未|没有|不能|不应|不得|不构成|并非|不是|无法|不保证)"
    r"(?:(?![，,。；;：:！？!?\n]|但|但是|然而|却|不过|仍|而(?:本文|本模型|我们|该|此)).){0,40}?"
    r"(?:证明|全局最优|绝对最优|必然最优|因果|导致|造成|必然引起|决定了|保证|不可能|不存在(?:反例|更优|失效|失败)|永远不会)",
    re.IGNORECASE,
)
_SECTION_HEADING_RE = re.compile(r"(?m)^#{1,6}[ \t]+(.+?)[ \t]*$")
_QUESTION_MARKER_RE = re.compile(
    r"(?:问题\s*[一二三四五六七八九十0-9]+|\bQ[0-9]+\b)",
    re.IGNORECASE,
)


def _tokens(pattern: re.Pattern[str], text: str) -> set[str]:
    return {match.group(0) for match in pattern.finditer(text)}


def _number_counts(text: str) -> Counter[str]:
    return Counter(token for token, _ in extract_numbers(text, equivalent=True))


def _assignment_bindings(text: str) -> Counter[tuple[str, str, str]]:
    counts: Counter[tuple[str, str, str]] = Counter()
    for match in ASSIGNMENT.finditer(text.translate(NUMBER_TRANSLATION)):
        nums = extract_numbers(match.group(2), equivalent=True)
        if nums:
            counts[(match.group(1), nums[0][0], normalize_unit(match.group(3) or ""))] += 1
    return counts


def _number_unit_bindings(text: str) -> Counter[tuple[str, str]]:
    translated = text.translate(NUMBER_TRANSLATION)
    counts: Counter[tuple[str, str]] = Counter()
    for token, offset in extract_numbers(translated):
        unit = UNIT_SUFFIX.match(translated, offset + len(token))
        if unit:
            nums = extract_numbers(token, equivalent=True)
            if nums:
                counts[(nums[0][0], normalize_unit(unit[1]))] += 1
    return counts


def _locked_statement_negated(text: str, statement: str) -> bool:
    if not statement:
        return False
    for match in re.finditer(re.escape(statement), text):
        start, end = match.span()
        window = text[max(0, start - 45) : end + 45]
        if LOCK_NEGATION.search(window) is not None:
            return True
    return False


def _asserted(text: str) -> str:
    return NEGATED_GUARDRAIL.sub("", text)


def _section_blocks(text: str) -> dict[str, str]:
    blocks: dict[str, list[str]] = {"__root__": []}
    current = "__root__"
    for line in text.splitlines():
        m_head = _SECTION_HEADING_RE.match(line)
        if m_head:
            current = re.sub(r"\s+", " ", m_head.group(1).strip()).casefold()
            blocks.setdefault(current, [])
        else:
            blocks[current].append(line)
    return {key: "\n".join(lines) for key, lines in blocks.items()}


def _question_blocks(text: str) -> dict[str, str]:
    matches = list(_QUESTION_MARKER_RE.finditer(text))
    if not matches:
        return {}
    blocks: dict[str, list[str]] = {}
    if matches[0].start() > 0:
        blocks["__pre__"] = [text[: matches[0].start()]]
    for idx, match in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        key = re.sub(r"\s+", "", match.group(0)).upper()
        blocks.setdefault(key, []).append(text[match.start() : end])
    return {key: "\n".join(parts) for key, parts in blocks.items()}


def _has_epistemic_upgrade(pattern: re.Pattern[str], original: str, revised: str) -> bool:
    orig_asserted = _asserted(original)
    rev_asserted = _asserted(revised)
    if len(pattern.findall(rev_asserted)) > len(pattern.findall(orig_asserted)):
        return True
    orig_sections = _section_blocks(original)
    rev_sections = _section_blocks(revised)
    if len(orig_sections) > 1 or len(rev_sections) > 1:
        if set(rev_sections) == set(orig_sections):
            for key, rev_chunk in rev_sections.items():
                if len(pattern.findall(_asserted(rev_chunk))) > len(
                    pattern.findall(_asserted(orig_sections.get(key, "")))
                ):
                    return True
    orig_questions = _question_blocks(original)
    rev_questions = _question_blocks(revised)
    if orig_questions and rev_questions:
        for key, rev_chunk in rev_questions.items():
            if len(pattern.findall(_asserted(rev_chunk))) > len(
                pattern.findall(_asserted(orig_questions.get(key, "")))
            ):
                return True
    return False


def _locked_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [
        line[2:].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("- ") and line[2:].strip()
    ]


def audit_revision(
    original: str,
    revised: str,
    *,
    locked_limitations: list[str],
    locked_author_views: list[str],
) -> RevisionAuditResult:
    findings: list[dict[str, Any]] = []

    def reject(code: str, detail: str, classification: str) -> None:
        findings.append(
            {"code": code, "detail": detail, "classification": classification}
        )

    original_numbers = _number_counts(original)
    revised_numbers = _number_counts(revised)
    if revised_numbers - original_numbers:
        reject(
            "NEW_NUMBER",
            ", ".join(sorted((revised_numbers - original_numbers).elements())),
            "technical_change_rejected",
        )
    if original_numbers - revised_numbers:
        reject(
            "DELETED_NUMBER",
            ", ".join(sorted((original_numbers - revised_numbers).elements())),
            "technical_change_rejected",
        )
    if _assignment_bindings(original) != _assignment_bindings(revised):
        reject(
            "VARIABLE_VALUE_OR_UNIT_CHANGE",
            "A numeric assignment changed its variable, value, multiplicity, or unit.",
            "technical_change_rejected",
        )
    if _number_unit_bindings(original) != _number_unit_bindings(revised):
        reject(
            "NUMBER_UNIT_CHANGE",
            "A number-to-unit binding changed.",
            "technical_change_rejected",
        )
    original_experiments = _tokens(EXPERIMENT, original)
    revised_experiments = _tokens(EXPERIMENT, revised)
    if original_experiments != revised_experiments:
        reject("EXPERIMENT_ID_CHANGE", "Experiment IDs changed.", "technical_change_rejected")
    if _tokens(CITATION, original) != _tokens(CITATION, revised):
        reject("CITATION_CHANGE", "Citation set changed.", "unsupported_content_rejected")
    for limitation in locked_limitations:
        if limitation not in revised:
            reject("LIMITATION_DELETED", limitation, "technical_change_rejected")
        elif _locked_statement_negated(revised, limitation):
            reject("LIMITATION_NEGATED", limitation, "technical_change_rejected")
    for view in locked_author_views:
        if view not in revised:
            reject("AUTHOR_VIEW_CHANGED", view, "author_confirmation_required")
        elif _locked_statement_negated(revised, view):
            reject("AUTHOR_VIEW_NEGATED", view, "author_confirmation_required")
    if _has_epistemic_upgrade(CAUSAL, original, revised):
        reject("CAUSALITY_UPGRADE", "Causal language was introduced.", "technical_change_rejected")
    if _has_epistemic_upgrade(OPTIMAL, original, revised):
        reject("OPTIMALITY_UPGRADE", "Optimality language was strengthened.", "technical_change_rejected")
    if _has_epistemic_upgrade(PROOF, original, revised):
        reject("PROOF_UPGRADE", "Proof language was introduced.", "technical_change_rejected")
    if _has_epistemic_upgrade(IMPOSSIBLE, original, revised):
        reject(
            "IMPOSSIBILITY_UPGRADE",
            "An observed absence was upgraded to impossibility.",
            "technical_change_rejected",
        )
    changed = original != revised
    accepted = not findings
    classifications = (
        ("safe_style_change", "structural_improvement")
        if accepted and changed
        else (("safe_style_change",) if accepted else tuple(dict.fromkeys(item["classification"] for item in findings)))
    )
    return RevisionAuditResult(
        accepted=accepted,
        classifications=classifications,
        findings=tuple(findings),
        safe_change_count=1 if accepted and changed else 0,
        rejected_change_count=len(findings),
    )


def _verify_handoff_lock(
    *, project: Path, directory: Path, request: dict[str, Any]
) -> dict[str, Any]:
    lock_path = directory / "epistemic-lock.json"
    lock = load_json_object(lock_path)
    lock_hash = canonical_json_hash(lock)
    if request.get("epistemic_lock_hash") != lock_hash:
        raise ValueError("Nature epistemic lock hash does not match request")
    question_id = str(request.get("question_id"))
    if (
        request.get("handoff_id") != directory.name
        or lock.get("handoff_id") != directory.name
        or lock.get("question_id") != question_id
        or lock.get("claim_ledger_hash") != request.get("claim_ledger_hash")
    ):
        raise ValueError("Nature request and epistemic lock identities differ")
    status_path = project / "analysis" / f"{question_id}-nature-status.json"
    status = load_json_object(status_path)
    if (
        status.get("question_id") != question_id
        or status.get("handoff_id") != request.get("handoff_id")
        or status.get("epistemic_lock_hash") != lock_hash
        or status.get("claim_ledger_hash") != request.get("claim_ledger_hash")
    ):
        raise ValueError("Nature epistemic lock is not bound to live project state")
    locked_files = lock.get("locked_files")
    if not isinstance(locked_files, dict) or not locked_files:
        raise ValueError("Nature epistemic lock has no locked file manifest")
    for relative, expected in locked_files.items():
        if not isinstance(relative, str) or not isinstance(expected, str):
            raise ValueError("Nature locked file manifest is invalid")
        candidate = (directory / relative).resolve()
        try:
            candidate.relative_to(directory.resolve())
        except ValueError as exc:
            raise ValueError("Nature locked file escapes handoff directory") from exc
        if not candidate.is_file() or sha256_file(candidate) != expected:
            raise ValueError(f"Nature locked file changed: {relative}")
    source_map = load_json_object(directory / "source-map.json")
    author_relative = source_map.get("author_draft")
    author_hash = source_map.get("author_draft_sha256")
    if not isinstance(author_relative, str) or not isinstance(author_hash, str):
        raise ValueError("Nature source map lacks Author draft integrity binding")
    live_author = (project / author_relative).resolve()
    try:
        live_author.relative_to(project.resolve())
    except ValueError as exc:
        raise ValueError("Nature Author draft source escapes project") from exc
    if not live_author.is_file() or sha256_file(live_author) != author_hash:
        raise ValueError("Nature handoff is stale relative to the live Author draft")
    return lock


def import_nature_result(
    *, project: Path, handoff_id: str, result_path: Path, additional_findings: list[dict[str, Any]] | None = None
) -> tuple[Path, Path | None, RevisionAuditResult]:
    directory, request = load_handoff(project, handoff_id)
    handoff_ledger = load_json_object(directory / "claims.json")
    claims = [
        item for item in handoff_ledger.get("claims", []) if isinstance(item, dict)
    ]
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, handoff_ledger)
    managed_handoff = semantic_managed or claim_managed
    if managed_handoff:
        if (
            claim_managed
            and request.get("claim_epistemic_mode") != "epistemic_managed"
        ):
            raise ValueError("Managed Nature handoff cannot downgrade to legacy mode")
        lock = _verify_handoff_lock(
            project=project, directory=directory, request=request
        )
        if (
            claim_managed
            and lock.get("claim_epistemic_mode") != "epistemic_managed"
        ):
            raise ValueError("Nature epistemic lock has a downgraded mode")
        stored_hash = request.get("claim_ledger_hash")
        if (
            stored_hash != canonical_json_hash(handoff_ledger)
            or lock.get("claim_ledger_hash") != stored_hash
        ):
            raise ValueError("Nature handoff Claim Ledger integrity check failed")
        live_path = (
            project
            / "paper"
            / "strategy"
            / f"{request['question_id']}-claim-ledger.json"
        )
        live_ledger = load_json_object(live_path)
        if canonical_json_hash(live_ledger) != stored_hash:
            raise ValueError("Nature handoff is stale relative to the live Claim Ledger")
        question_id = str(request["question_id"])
        current_question = load_manifest_question(project, question_id)
        if claim_managed:
            epistemic = claim_epistemic_readiness(
                live_ledger,
                semantic_gate_enabled=True,
                question=current_question,
            )
            if validate_claim_ledger(live_ledger) or not epistemic["passed"]:
                raise ValueError("Nature handoff Claim epistemics are not consumable")
        if semantic_managed:
            context = semantic_binding_context(project, question_id, current_question)
            freshness = semantic_binding_readiness(
                live_ledger,
                semantic_gate_enabled=True,
                current_semantic_contract_hash=context["semantic_contract_hash"],
                current_source_result_hash=context["result_hash"],
                current_evidence_hashes=context["evidence_hashes"],
            )
            if not freshness["passed"]:
                raise ValueError("Nature handoff Claim evidence is STALE")
    original_path = directory / "technical-draft.md"
    original = original_path.read_text(encoding="utf-8")
    revised = result_path.read_text(encoding="utf-8")
    limitations = _locked_lines(directory / "limitations.md")
    # H1-H6 remain locked external evidence.  Author drafts intentionally cite
    # those files instead of embedding raw transcripts, so a style revision is
    # required to preserve only views that were actually present in the source
    # draft; the complete external file is already protected by the lock hash.
    author_views = [
        view
        for view in _locked_lines(directory / "human-input.md")
        if view in original
    ]
    result = audit_revision(
        original,
        revised,
        locked_limitations=limitations,
        locked_author_views=author_views,
    )
    if claim_managed:
        semantic_findings = [
            {
                "code": code,
                "detail": "Revised prose exceeds the structured Claim ceiling.",
                "classification": "technical_change_rejected",
            }
            for code in prose_upgrade_findings(revised, claims)
        ]
        for claim in claims:
            contract = claim.get("epistemic_contract")
            if not isinstance(contract, dict):
                continue
            for phrase in contract.get("required_qualifiers", []):
                if (
                    isinstance(phrase, str)
                    and phrase in original
                    and phrase not in revised
                ):
                    semantic_findings.append(
                        {
                            "code": "EPISTEMIC_QUALIFIER_DELETED",
                            "detail": f"Required qualifier was deleted: {phrase}",
                            "classification": "technical_change_rejected",
                        }
                    )
        if semantic_findings:
            combined = tuple([*result.findings, *semantic_findings])
            result = RevisionAuditResult(
                accepted=False,
                classifications=tuple(
                    dict.fromkeys(item["classification"] for item in combined)
                ),
                findings=combined,
                safe_change_count=0,
                rejected_change_count=len(combined),
            )
    if additional_findings:
        combined = tuple([*result.findings, *additional_findings])
        result = RevisionAuditResult(accepted=False, classifications=tuple(dict.fromkeys(x["classification"] for x in combined)),
                                     findings=combined, safe_change_count=0, rejected_change_count=len(combined))
    imported_path = directory / "nature-result.md"
    atomic_write_text(imported_path, revised)
    diff_path = directory / "author-to-nature.diff"
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            revised.splitlines(keepends=True),
            fromfile="author",
            tofile="nature-result",
        )
    )
    atomic_write_text(diff_path, diff)
    audit_payload = {
        "schema_version": 1,
        "handoff_id": handoff_id,
        "question_id": request["question_id"],
        "audited_at": utc_now(),
        **result.to_dict(),
        "author_draft_overwritten": False,
        "revised_sha256": sha256_file(result_path),
        "epistemic_lock_hash": request.get("epistemic_lock_hash"),
        "claim_ledger_hash": request.get("claim_ledger_hash"),
    }
    audit_path = directory / "revision-audit.json"
    atomic_write_object(audit_path, audit_payload)
    refined_path: Path | None = None
    if result.accepted:
        question_id = str(request["question_id"])
        versioned = project / "paper" / "drafts" / f"{question_id}-refined-{handoff_id}.md"
        atomic_write_text(versioned, revised)
        canonical = project / "paper" / "drafts" / f"{question_id}-refined.md"
        if canonical.exists():
            canonical_text = canonical.read_text(encoding="utf-8")
            if canonical_text == original:
                atomic_write_text(canonical, revised)
            elif canonical_text != revised:
                raise FileExistsError(
                    "Refusing to replace a refined draft that is not the Author placeholder."
                )
        else:
            atomic_write_text(canonical, revised)
        canonical_diff = (
            project / "paper" / "drafts" / f"{question_id}-author-to-refined.diff"
        )
        atomic_write_text(canonical_diff, diff)
        refined_path = canonical
    request["status"] = "audit_passed" if result.accepted else "audit_rejected"
    request["audit_file"] = audit_path.relative_to(project).as_posix()
    atomic_write_object(directory / "request.json", request)
    atomic_write_object(
        project / "analysis" / f"{request['question_id']}-nature-status.json",
        {
            "schema_version": 1,
            "question_id": request["question_id"],
            "handoff_id": handoff_id,
            "status": request["status"],
            "audit_passed": result.accepted,
            "safe_change_count": result.safe_change_count,
            "rejected_change_count": result.rejected_change_count,
            "audit_file": audit_path.relative_to(project).as_posix(),
            "epistemic_lock_hash": request.get("epistemic_lock_hash"),
            "claim_ledger_hash": request.get("claim_ledger_hash"),
            "refined_sha256": sha256_file(refined_path) if refined_path else None,
        },
    )
    return audit_path, refined_path, result
