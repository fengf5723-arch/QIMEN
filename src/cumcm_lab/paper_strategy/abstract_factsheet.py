"""Abstract Fact Sheet: the only fact source for a candidate abstract.

Reviewer language passes may compress sentences. They may not change digits,
add experiments, or upgrade claim strength.
"""

from __future__ import annotations

from .result_status import INVALID_RESULTS

import re
import copy
import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from ..figures.consistency import extract_numbers
from .number_lint import lint_text_numbers, NUMBER_PATTERN, NUMBER_TRANSLATION, _normalized_number

FORBIDDEN_UPGRADES = (
    ("证明", "数值实验不得写成证明"),
    ("普遍适用", "有限测试不得写成普遍适用"),
    ("因果", "相关不得写成因果"),
    ("全局最优", "无证明不得写全局最优"),
    ("显著优于", "无对照不得写显著优于"),
    ("实际部署", "无工程验证不得写部署能力"),
    ("计算效率最优", "无复杂度分析不得写效率最优"),
)

EMPTY_PRAISE = ("效果良好", "精度较高", "性能优异", "鲁棒性较强", "具有较好推广价值")


def build_abstract_fact_sheet(
    *,
    problem: str,
    core_methods: str,
    questions: Mapping[str, Mapping[str, Any]],
    key_innovations: list[str],
    key_metrics: Mapping[str, Any],
    validated_strengths: list[str],
    limitations: list[str],
    forbidden_claims: list[str],
    metric_sources: Mapping[str, str] | None = None,
    innovation_confirmed: bool = False,
) -> dict[str, Any]:
    sheet = {
        "schema_version": 1,
        "problem": problem.strip(),
        "core_methods": core_methods.strip(),
        "questions": {},
        "key_innovations": [item for item in key_innovations if item.strip()],
        "key_metrics": dict(key_metrics),
        "metric_sources": dict(metric_sources or {}),
        "validated_strengths": list(validated_strengths),
        "limitations": list(limitations),
        "forbidden_claims": list(forbidden_claims),
        "innovation_confirmed": bool(innovation_confirmed),
    }
    for qid, payload in questions.items():
        sheet["questions"][str(qid)] = {
            **copy.deepcopy(dict(payload)),
            "method": str(payload.get("method") or "").strip(),
            "result": payload.get("result"),
            "result_source": str(payload.get("result_source") or ""),
            "status": str(payload.get("status") or "formal"),
        }
    return sheet


def _format_metric(value: Any, digits: int = 3) -> str:
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


NOT_RUN = {
    *INVALID_RESULTS,
    "planned",
    "not_run",
    "NOT_RUN",
    "DESIGNED_NOT_RUN",
    "PLANNED",
    "pending",
    "PENDING",
    "skipped",
    "SKIPPED",
    "failed",
    "FAILED",
    "unverified",
    "UNVERIFIED",
    "unsupported",
    "UNSUPPORTED",
    "unvalidated",
    "UNVALIDATED",
}
_VALID_EPISTEMIC_STATUSES = {
    "EMPIRICAL",
    "VALIDATED",
    "CERTIFIED",
    "PROVEN",
    "VERIFIED",
}


def _question_not_run(question: Mapping[str, Any] | None) -> bool:
    if not isinstance(question, Mapping):
        return False
    for key in ("status", "validation_status", "verification_status"):
        token = str(question.get(key) or "").strip()
        if token in NOT_RUN or token.lower() in {
            "not_run",
            "pending",
            "planned",
            "designed_not_run",
            "skipped",
            "failed",
            "unverified",
            "unsupported",
            "unvalidated",
        }:
            return True
    return False


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def _owner(claim):
    cid = str(claim.get("claim_id") or "")
    return claim.get("question_id") or (cid.split("-", 1)[0] if re.match(r"Q[0-9]+-", cid) else None)


def _local(claim: Mapping[str, Any], question_id: str | None) -> bool:
    cid = str(claim.get("claim_id") or "")
    owner = claim.get("question_id") or (cid.split("-", 1)[0] if "-" in cid and not cid.startswith("legacy-") else None)
    return question_id is None or owner in {None, question_id}


def _current(claim: Mapping[str, Any]) -> bool:
    ec = claim.get("epistemic_contract")
    if isinstance(ec, Mapping):
        ec_status = str(ec.get("validation_status") or "").strip().upper()
        if ec_status and ec_status not in _VALID_EPISTEMIC_STATUSES:
            return False
    return (
        claim.get("verification_status") == "verified"
        and claim.get("binding_status") in {None, "CURRENT"}
        and claim.get("status") not in NOT_RUN
    )


def select_abstract_material(
    facts: list[dict[str, Any]], *, question_id: str | None = None,
    contribution_synthesis: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Derived selection, never evidence or author approval.

    Existing confirmed role links determine priority. Unranked multiple answers
    remain ambiguous rather than being ranked by value, count or input order.
    Conservatively keep local limitations when no narrower dependency is known.
    """
    from .contribution_synthesis import abstract_contribution_claims, abstract_confirmation_current
    local_ids = {c["claim_id"] for c in facts if _local(c, question_id)}
    eligible = [c for c in facts if _current(c) and (_local(c, question_id) or
        bool(set(c.get("applies_to_claim_ids") or []) & local_ids))]
    by_id = {c["claim_id"]: c for c in eligible}
    selected: list[str] = []
    reasons: dict[str, str] = {}
    gaps: list[str] = []
    roles: dict[str, list[str]] = {}
    confirmed = False
    if contribution_synthesis is not None:
        # Global projection preserves author priority across question boundaries;
        # local projection filters that same order without consuming other Claims.
        selected_views = abstract_contribution_claims(
            dict(contribution_synthesis), question_id, eligible_claims=eligible)
        selected = list(dict.fromkeys(v["claim_id"] for v in selected_views))
        receipt_current = abstract_confirmation_current(dict(contribution_synthesis))
        confirmed = contribution_synthesis.get("contribution_confirmation", {}).get("status") == "CONFIRMED" and receipt_current is True
        if receipt_current is None:
            gaps.append("AUTHOR_CONFIRMATION_SOURCE_NOT_RECHECKABLE")
        elif receipt_current is False:
            gaps.append("AUTHOR_CONFIRMATION_SOURCE_STALE")
        for contribution in contribution_synthesis.get("formal_contributions", []):
            links = contribution.get("evidence_links", [])
            if not links or not all(link.get("claim", {}).get("claim_id") in selected for link in links):
                continue
            for link in links:
                roles.setdefault(link["claim"]["claim_id"], []).extend(link.get("roles", []))
        reasons.update({cid: ("current confirmed contribution evidence / supporting answer" if confirmed else
                                 "source-backed candidate organization; author confirmation not currently established") for cid in selected})
    else:
        answers = [c for c in eligible if c.get("claim_type") in {"numerical_result", "comparison", "fact"}]
        # A sole answer needs no numerical ranking; multiple answers need an
        # explicit existing contribution selection, not an arbitrary top-N.
        if len(answers) == 1:
            selected = [answers[0]["claim_id"]]
            reasons[selected[0]] = "sole current answer; limited candidate without contribution confirmation"
        elif answers:
            gaps.append("ANSWER_PRIORITY_UNRESOLVED")
    if not confirmed:
        gaps.append("CONTRIBUTION_CONFIRMATION_REQUIRED")
    for role, gap in (("WHY", "CORE_DIFFICULTY_SOURCE_MISSING"),
                      ("WHY_VALID", "ADOPTION_REASON_SOURCE_MISSING")):
        if not any(role in value for value in roles.values()):
            gaps.append(gap)
    if not any(by_id[c].get("claim_type") in {"numerical_result", "comparison", "fact", "innovation"} for c in selected):
        gaps.append("KEY_ANSWER_MISSING")
    # Required evidence is a graph. Answer-changing boundaries create reverse
    # dependencies too: an answer cannot survive an unavailable applicable limit.
    seeds = list(selected)
    required_by = {cid: list(c.get("required_claim_ids", [])) for cid, c in by_id.items()}
    for boundary in facts:
        owners = boundary.get("applies_to_claim_ids") or []
        if boundary.get("claim_type") == "limitation" and not owners:
            owner_question = _owner(boundary)
            if owner_question is None:
                gaps.append("LIMITATION_SCOPE_UNKNOWN:" + boundary["claim_id"])
                continue
            owners = [cid for cid, c in by_id.items() if c.get("claim_type") != "limitation"
                      and _owner(c) == owner_question]
        for owner in owners:
            if owner in required_by and boundary["claim_id"] != owner:
                required_by[owner].append(boundary["claim_id"])
    blocked = set()
    for cid in selected:
        for required in required_by[cid]:
            if required not in by_id:
                gaps.append("REQUIRED_EVIDENCE_UNAVAILABLE:" + str(required))
                blocked.add(cid)
            elif required not in selected:
                selected.append(required)
                reasons[required] = "required evidence or answer-changing boundary for " + cid
    changed = True
    while changed:
        newly_blocked = {cid for cid in selected if set(required_by[cid]) & blocked} - blocked
        changed = bool(newly_blocked)
        blocked.update(newly_blocked)
    # Discard orphan supports of withheld answers; never reinsert a blocked limit.
    reachable = [cid for cid in seeds if cid not in blocked]
    for cid in reachable:
        for required in required_by[cid]:
            if required not in blocked and required not in reachable:
                reachable.append(required)
    selected = [cid for cid in selected if cid in reachable]
    for cid in sorted(blocked):
        gaps.append("REQUIRED_EVIDENCE_BLOCKED:" + cid)
    if not any(by_id[c].get("claim_type") in {"numerical_result", "comparison", "fact", "innovation"} for c in selected):
        gaps.append("KEY_ANSWER_MISSING")
    omitted = {}
    for c in facts:
        cid = c["claim_id"]
        if cid not in selected:
            omitted[cid] = ("outside question scope" if not _local(c, question_id) else
                            "not current verified evidence" if not _current(c) else
                            "not linked to selected answer; retained in complete facts")
    return {"authority": "DERIVED_SELECTION_NOT_EVIDENCE", "question_ids": [question_id] if question_id else list(dict.fromkeys(
                str(by_id[cid].get("question_id") or cid.split("-", 1)[0]) for cid in selected)),
            "selected_claim_ids": selected, "selection_reasons": reasons, "roles": roles,
            "omitted": omitted, "missing_evidence": sorted(set(gaps)),
            "confirmation": copy.deepcopy((contribution_synthesis or {}).get("contribution_confirmation")),
            "quality": {"status": "PARTIAL" if gaps else "REQUIRES_READING_REVIEW",
                        "scope": "source-backed organization only; no automatic literary-quality PASS"}}


def select_trace_abstract(pack: Mapping[str, Any]) -> dict[str, Any]:
    from ..paper_agent.evidence_freshness import adoption_confirmed, claim_verification_status, proof_reviewed, claim_context
    traces = pack.get("idea_argument_trace") or []
    current = []
    for trace in traces:
        cid = str(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id") or "")
        empirical = any(
            r.get("experiment_id") == trace.get("experiment_id")
            and r.get("result") is not None
            and str(r.get("status") or r.get("verification_status") or "").strip().upper()
            not in INVALID_RESULTS
            and r.get("result") == trace.get("result")
            for r in pack.get("experiment_records", [])
        )
        if adoption_confirmed(trace, pack=pack) and claim_verification_status(pack, cid) == "VERIFIED" and (empirical or proof_reviewed(pack, cid)):
            current.append(trace)
    core = sorted((t for t in current if t.get("adoption_status") == "ADOPTED_CORE"),
                  key=lambda t: str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")))
    selected = [str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")) for t in core]
    # Unranked supporting results do not become headlines merely by existing.
    if not selected and len(current) == 1:
        selected = [str(current[0].get("claim_id") or current[0].get("paper_sentence_or_claim_id"))]
    required = {ref if isinstance(ref, str) else ref.get("id") for t in core for ref in t.get("required_evidence", [])}
    selected.extend(str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")) for t in current
                    if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) in required
                    and (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) not in selected)
    return {"authority": "DERIVED_SELECTION_NOT_EVIDENCE", "selected_claim_ids": selected,
            "omitted": {str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")): "not a current adopted core or required support; complete trace retained"
                        for t in traces if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) not in selected},
            "quality": {"status": "REQUIRES_READING_REVIEW" if selected else "PARTIAL"},
            "source_fingerprint": _fingerprint({"pack": pack, "current_contexts": {
                str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")): claim_context(pack, str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")))
                for t in traces}})}


def trace_abstract_fact_sheet(rows, selection, diagnostics):
    """Project existing trace provenance into the shared abstract checker input."""
    return {"problem": "", "core_methods": "", "questions": {
        str(i): {"statement": row["text"], "result": row["text"], "result_source": row["pointer"], "status": "formal"}
        for i, row in enumerate(rows)}, "selection": selection,
        "source_fingerprint": selection["source_fingerprint"],
        "validated_strengths": diagnostics}


def _legacy_units(sheet: Mapping[str, Any], digits: int) -> list[dict[str, Any]]:
    units = []
    problem = str(sheet.get("problem") or "").strip().rstrip("。")
    methods = str(sheet.get("core_methods") or "").strip().rstrip("。")
    if problem:
        units.append({"fact_id": "problem", "text": "针对" + problem + "。", "source": "problem"})
    if methods:
        units.append({"fact_id": "method", "text": "采用" + methods + "。", "source": "core_methods"})
    for cid, payload in sorted((sheet.get("questions") or {}).items()):
        if payload.get("abstract_role") == "validation_scope" or payload.get("status") in NOT_RUN or payload.get("result") in (None, ""):
            continue
        # The adapter must supply a complete relation when known. A scalar
        # legacy input is visibly limited and cannot earn semantic verification.
        text = payload.get("statement")
        if not text:
            method = str(payload.get("method") or "")
            text = (method + "的登记结果为 " if method else "登记结果为 ") + _format_metric(payload["result"], digits)
        units.append({"fact_id": cid, "text": str(text).rstrip("。") + "。",
                      "source": payload.get("result_source"), "number_evidence": []})
    for kind in ("validated_strengths", "limitations"):
        for i, text in enumerate(sheet.get(kind) or []):
            units.append({"fact_id": f"{kind}/{i}", "text": str(text).rstrip("。") + "。", "source": kind})
    return units


def _story_units(sheet: Mapping[str, Any], selected: list[str]) -> list[dict[str, Any]]:
    from pathlib import Path
    from .insight_story import build_primary_insight_story
    synthesis = sheet.get("contribution_synthesis") or {}
    project = synthesis.get("abstract_story_project")
    story = synthesis.get("primary_insight_story") or {}
    if not project or story.get("status") != "READY" or not set(story.get("matched_claim_ids", [])) <= set(selected):
        return []
    current = build_primary_insight_story(Path(project), synthesis, {"claims": sheet["complete_facts"]})
    if current != story:
        return []
    # Attribute analysis to its actual source and preserve its explicit domain;
    # it is not promoted to a new verified Claim or an author original.
    units = []
    for field, lead in (("TENSION", "已有分析指出，"), ("KEY_LEAP", "据已有分析，")):
        if story.get(field):
            units.append({"fact_id": "story/" + field, "text": lead + str(story[field]).rstrip("。") + "。",
                          "source": story["source_artifact"], "number_evidence": []})
    for i, step in enumerate(story.get("BEARING_DERIVATION") or []):
        if step.get("valid_domain"):
            units.append({"fact_id": f"story/domain/{i}", "text": "该分析的成立范围为" + str(step["valid_domain"]).rstrip("。") + "。",
                          "source": story["source_artifact"], "number_evidence": []})
    return units


def abstract_units(sheet: Mapping[str, Any], *, digits: int = 3) -> list[dict[str, Any]]:
    if "complete_facts" not in sheet:
        return _legacy_units(sheet, digits)
    # Recompute the derived record: an edited list must not authorize itself.
    selection = select_abstract_material(sheet["complete_facts"], question_id=sheet.get("question_id"),
                                        contribution_synthesis=sheet.get("contribution_synthesis"))
    by_id = {c["claim_id"]: c for c in sheet["complete_facts"]}
    return _story_units(sheet, selection["selected_claim_ids"]) + [{"fact_id": cid, "text": str(by_id[cid]["claim_text"]).rstrip("。") + "。",
             "source": {k: by_id[cid].get(k) for k in ("source_experiment", "source_artifact", "source_table", "question_id")},
             "number_evidence": by_id[cid].get("number_evidence", [])}
            for cid in selection["selected_claim_ids"]]


def compose_abstract(sheet: Mapping[str, Any], *, digits: int = 3, technical: bool = False) -> str:
    units = abstract_units(sheet, digits=digits)
    return "".join((f"[{u['fact_id']}] " if technical else "") + u["text"] for u in units)


def fact_sheet_from_ledger(
    *, problem: str, ledger: Mapping[str, Any], question: Mapping[str, Any] | None = None,
    question_id: str | None = None, contribution_synthesis: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    facts = copy.deepcopy([c for c in ledger.get("claims", []) if isinstance(c, dict)])
    question_unverified = _question_not_run(question)
    for c in facts:
        c.setdefault("claim_id", "legacy-" + _fingerprint(c)[:16])
        if question_unverified and c.get("claim_type") != "limitation" and _local(c, question_id):
            c["verification_status"] = "unsupported"
    selection = select_abstract_material(facts, question_id=question_id, contribution_synthesis=contribution_synthesis)
    sheet = build_abstract_fact_sheet(problem=problem, core_methods=str((question or {}).get("selected_model") or ""),
        questions={c["claim_id"]: {"result": c.get("claim_text"), "result_source": c.get("source_experiment"),
                                  "status": c.get("verification_status") if _current(c) else "unsupported"} for c in facts},
        key_innovations=[], key_metrics={}, validated_strengths=[],
        limitations=[c.get("claim_text", "") for c in facts if c.get("claim_type") == "limitation"],
        forbidden_claims=[], innovation_confirmed=False)
    sheet.update(complete_facts=facts, selection=selection, question_id=question_id,
                 contribution_synthesis=copy.deepcopy(contribution_synthesis),
                 source_fingerprint=_fingerprint({"ledger": ledger, "question": question,
                                                 "synthesis": contribution_synthesis}))
    sheet["realizations"] = abstract_units(sheet)
    return sheet


def _close(left: float, right: float, digits: int = 3) -> bool:
    tol = 0.51 * 10 ** (-digits)
    return abs(left - right) <= max(tol, abs(right) * 5e-5, 1e-12)


def allowed_fact_numbers(fact_sheet: Mapping[str, Any], extra_text: str = "") -> list[float]:
    allowed: list[float] = []
    for payload in (fact_sheet.get("questions") or {}).values():
        if payload.get("status") in NOT_RUN or str(payload.get("status") or "").strip().upper() in INVALID_RESULTS:
            continue
        result = payload.get("result")
        if isinstance(result, (int, float)) and not isinstance(result, bool):
            allowed.append(float(result))
    for value in (fact_sheet.get("key_metrics") or {}).values():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            allowed.append(float(value))
    blob = " ".join(
        [
            str(fact_sheet.get("problem") or ""),
            str(fact_sheet.get("core_methods") or ""),
            extra_text,
            *[str(item) for item in fact_sheet.get("limitations") or []],
            *[str(item) for item in fact_sheet.get("validated_strengths") or []],
        ]
    )
    allowed.extend(extract_numbers(blob, skip_figure_indexes=False))
    return allowed


def reviewer_polish_abstract(draft: str, fact_sheet: Mapping[str, Any]) -> str:
    polished = draft
    for phrase in EMPTY_PRAISE:
        polished = polished.replace(phrase, "")
    report = check_abstract_against_fact_sheet(polished, fact_sheet)
    if not report["passed"]:
        raise ValueError("REVIEWER_MUST_NOT_CHANGE_FACTS:" + ",".join(report["findings"]))
    return polished


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[。！？\n]+|(?<!\d)\.(?!\d)", text) if s.strip()]


def _normal(text: str) -> str:
    normalized = re.sub(r"[\s，,；;：:。!！？?]+|(?<!\d)\.(?!\d)", "", text)
    return re.sub(r"是(?=[+-]?\d|<N>)", "为", normalized)


def _equivalent(actual: str, expected: str, evidence: list[dict[str, Any]]) -> bool:
    # Only declared, per-value decimal displays are equivalent. No relative
    # tolerance and no reassignment of values to different objects or units.
    actual, expected = actual.translate(NUMBER_TRANSLATION), expected.translate(NUMBER_TRANSLATION)
    pattern = NUMBER_PATTERN
    left, right = list(pattern.finditer(actual)), list(pattern.finditer(expected))
    if len(left) != len(right):
        return False
    # Numeric separators carry meaning even when values remain distinct. Permit
    # width/spacing changes, but not lists becoming ratios or token boundaries
    # disappearing. Non-numeric prose punctuation remains freely normalized.
    def separators(text, matches):
        result = []
        for first, second in zip(matches, matches[1:]):
            gap = text[first.end():second.start()]
            if not re.search(r"[^\s，,、；;：:/／%％=＝<>≤≥～~—–-]", gap):
                gap = re.sub(r"\s+", "", gap).translate(str.maketrans("，；：／％＝", ",;:/%="))
                result.append(gap or "<SPACE>")
            else:
                result.append(None)
        return result
    if separators(actual, left) != separators(expected, right):
        return False
    if _normal(re.sub(pattern, "<N>", actual)) != _normal(re.sub(pattern, "<N>", expected)):
        return False
    for a, b in zip(left, right):
        av, bv = _normalized_number(a.group()), _normalized_number(b.group())
        if av is None or bv is None:
            return False
        if av == bv:
            continue
        accepted = False
        for item in evidence:
            precision = item.get("display_precision")
            if not isinstance(precision, int) or isinstance(precision, bool) or precision < 0:
                continue
            try:
                value = Decimal(str(item.get("source_value")))
                places = precision + (2 if a.group().endswith("%") else 0)
                quantum = Decimal(1).scaleb(-places)
                accepted |= value == bv and av == value.quantize(quantum) and -av.as_tuple().exponent == places
            except InvalidOperation:
                continue
        if not accepted:
            return False
    return True


def check_abstract_against_fact_sheet(
    text: str, fact_sheet: Mapping[str, Any], *, ledger: Mapping[str, Any] | None = None,
    question: Mapping[str, Any] | None = None, question_id: str | None = None,
    contribution_synthesis: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    issues = []
    def issue(code, fact_id, location):
        issues.append({"code": code, "fact_id": fact_id, "location": location})
    if ledger is not None:
        expected = fact_sheet_from_ledger(problem=str(fact_sheet.get("problem") or ""), ledger=ledger,
            question=question, question_id=question_id, contribution_synthesis=contribution_synthesis)
        if expected != fact_sheet:
            issue("FACT_SHEET_SOURCE_MISMATCH", "fact_sheet", "fact_sheet/current_ledger")
    if "complete_facts" in fact_sheet:
        current = select_abstract_material(fact_sheet["complete_facts"], question_id=fact_sheet.get("question_id"),
                                          contribution_synthesis=fact_sheet.get("contribution_synthesis"))
        if current != fact_sheet.get("selection"):
            issue("SELECTION_SOURCE_MISMATCH", "selection", "fact_sheet/selection")
    units = abstract_units(fact_sheet)
    actual = _sentences(text)
    consumed = set()
    realizations = []
    for unit in units:
        for expected_sentence in _sentences(unit["text"]):
            match = None
            for i, sentence in enumerate(actual):
                candidate = sentence.removeprefix(f"[{unit['fact_id']}] ")
                if _equivalent(candidate, expected_sentence, unit.get("number_evidence", [])):
                    match = i; break
            if match is None:
                issue("FACT_RELATION_MISMATCH", unit["fact_id"], "abstract/expected/" + unit["fact_id"])
            else:
                consumed.add(match)
                realizations.append({"fact_id": unit["fact_id"], "sentence_index": match,
                                     "text": actual[match], "source": unit.get("source")})
    for i, sentence in enumerate(actual):
        if i not in consumed:
            issue("UNSUPPORTED_SENTENCE", None, f"abstract/sentence/{i}")
    return {"passed": not issues, "findings": [f"{i['code']}:{i['fact_id']}:{i['location']}" for i in issues],
            "issues": issues, "realizations": realizations,
            "source_fingerprint": fact_sheet.get("source_fingerprint", _fingerprint(fact_sheet)),
            "text_fingerprint": _fingerprint(text),
            "source_status": "CURRENT_LEDGER_COMPARED" if ledger is not None else "INPUT_ONLY_NOT_INDEPENDENTLY_VERIFIED",
            "quality": fact_sheet.get("selection", {}).get("quality", {"status": "PARTIAL", "missing": "legacy input has no contribution/source verification"})}


def lint_abstract_numbers(text: str, ledger: Mapping[str, Any]) -> dict[str, Any]:
    return lint_text_numbers(text, dict(ledger))
