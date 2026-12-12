"""Dependency freshness and review receipts; these never execute experiments."""
from __future__ import annotations

from ..paper_strategy.result_status import INVALID_RESULTS

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from ..core.io import file_hash as _file_sha256


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def claim_context(pack: dict, claim_id: str) -> dict:
    traces = [r for r in pack.get("idea_argument_trace", []) if (r.get("claim_id") or r.get("paper_sentence_or_claim_id")) == claim_id]
    links = [r for r in pack.get("formula_implementation_trace", []) if r.get("claim_id") == claim_id]
    eq_ids = {r.get("equation_id") for r in links}
    for row in traces:
        eq_ids.update(row.get("equation_ids") or [])
        eq_ids.update(r.get("id") if isinstance(r, dict) else r for r in row.get("required_evidence") or [])
    exp_ids = {r.get(k) for r in traces for k in ("experiment_id", "ablation_id") if r.get(k)} | eq_ids
    # Editorial placement and author decisions are not scientific dependencies.
    editorial = {"paper_section", "paper_usage", "reason", "adoption_status", "author_confirmation",
                 "original_text", "original_text_sha256", "source", "verification_status", "evidence_status",
                 "derivation", "mechanism", "pain_point", "validation_plan", "implementation_cost", "interpretability", "proof_version", "realizations", "boundary_realizations", "selection_reason"}
    scientific = [{k: v for k, v in r.items() if k not in editorial} for r in traces]
    for row in scientific:
        if "required_evidence" in row:
            # Receipt content hashes are checked at resolution, not recursively
            # embedded in the context that the receipt itself hashes.
            row["required_evidence"] = [{k: v for k, v in ref.items() if k != "sha256"} if isinstance(ref, dict) else ref for ref in row["required_evidence"]]
    versions = {}
    for key in ("data_files", "code_files"):
        for item in pack.get(key, []):
            filename = item.get("path") if isinstance(item, dict) else item
            path = Path(str(filename))
            versions[str(filename)] = _file_sha256(path) if path.is_file() else "MISSING"
    from .project_pack import requirement_context
    facts = relevant_problem_facts(pack, traces)
    context = requirement_context(pack, facts)
    # A leaf dependency still depends on the cited requirement's original source.
    requirements = (pack.get("problem_facts") or {}).get("requirements", [])
    for pointer in sorted({p for t in traces for p in t.get("problem_fact_refs", [])}):
        parts = pointer.strip("/").split("/")
        if len(parts) > 2 and parts[0] == "requirements" and isinstance(requirements, list):
            try:
                linked = requirement_context(pack, {"requirements": [requirements[int(parts[1])]]})
            except (IndexError, ValueError):
                linked = []
            context.extend(row for row in linked if row not in context)
    return {
        **({"requirement_sources": context} if context else {}),
        "claims": scientific,
        "problem_facts": relevant_problem_facts(pack, traces),
        "symbols": [pack.get("symbols", []), (pack.get("formalization") or {}).get("symbols", [])],
        "problem_scope": {k: pack.get(k) for k in ("problem_type", "units", "comparators", "domain", "data_version", "implementation_version")},
        "file_versions": versions,
        "equations": [r for r in pack.get("equations", []) if r.get("id") in eq_ids],
        "formula_links": links,
        "assumptions": (pack.get("formalization") or {}).get("assumptions", []),
        "experiments": [r for r in pack.get("experiment_records", []) if r.get("experiment_id") in exp_ids or claim_id in r.get("claim_ids", [])],
        "counterevidence": [r for r in pack.get("counterevidence", []) if r.get("claim_id") == claim_id or claim_id in r.get("claim_ids", [])],
    }


def evidence_snapshot(pack: dict) -> dict:
    ids = {str(r.get("claim_id") or r.get("paper_sentence_or_claim_id")) for r in pack.get("idea_argument_trace", [])}
    return {cid: fingerprint(claim_context(pack, cid)) for cid in sorted(ids)}


def evidence_changes(pack: dict, baseline: dict) -> list[str]:
    current = evidence_snapshot(pack)
    return sorted(cid for cid in set(baseline) | set(current) if baseline.get(cid) != current.get(cid))


REVIEW_DIMENSIONS = ("object", "method", "numbers_units", "comparison", "scope",
                     "adverse_results", "causality", "coverage", "readability")


def abstract_host_receipt(run: Path | str, *, pack: dict | None = None) -> dict:
    """Verify on-disk abstract host adoption receipt and source hashes without executing writers."""
    run = Path(run)
    request = json.loads((run / "request.json").read_text(encoding="utf-8"))
    packet = request.get("packet") or {}
    for source_path, expected_hash in (packet.get("source_hashes") or {}).items():
        p = Path(source_path)
        if not p.is_file() or _file_sha256(p) != expected_hash:
            raise ValueError("ABSTRACT_INPUT_STALE")
    if fingerprint(packet) != request.get("input_digest"):
        raise ValueError("ABSTRACT_REQUEST_SOURCE_CHANGED")
    receipt = json.loads((run / "adoption.json").read_text(encoding="utf-8"))
    candidate = json.loads((run / "candidate.json").read_text(encoding="utf-8"))
    response_path = run / "review-response.json"
    if (not response_path.is_file()
            or _file_sha256(response_path) != receipt.get("review_response_hash")
            or json.loads(response_path.read_text(encoding="utf-8")) != receipt.get("review")):
        raise ValueError("ABSTRACT_REVIEW_RESPONSE_CHANGED")
    body = dict(candidate)
    identity = body.pop("candidate_digest", None)
    if (receipt.get("accepted") is not True or receipt.get("status") != "ADOPTED"
            or fingerprint(body) != identity or receipt.get("candidate_digest") != identity
            or receipt.get("input_digest") != request.get("input_digest")
            or candidate.get("input_digest") != request.get("input_digest")
            or candidate.get("writer_id") != request.get("writer_id")
            or receipt.get("writer_id") != request.get("writer_id")
            or receipt.get("reviewer_id") != request.get("reviewer_id")
            or candidate.get("source_sheet") != packet.get("sheet")):
        raise ValueError("CURRENT_ADOPTION_REQUIRED")
    if (run / "adopted.md").read_text(encoding="utf-8") != candidate.get("text"):
        raise ValueError("ADOPTED_TEXT_CHANGED")
    review = receipt.get("review") or {}
    actor = request.get("reviewer_id")
    if actor == candidate.get("writer_id") or review.get("reviewer_id") != actor:
        raise ValueError("INDEPENDENT_REVIEWER_REQUIRED")
    if review.get("input_digest") != request.get("input_digest") or review.get("candidate_digest") != identity:
        raise ValueError("ABSTRACT_REVIEW_STALE")
    dimensions = review.get("dimensions", {})
    if any(not isinstance(dimensions.get(k), dict) or not dimensions[k].get("evidence")
           or dimensions[k].get("decision") not in ("accept", "reject") for k in REVIEW_DIMENSIONS):
        raise ValueError("INCOMPLETE_SEMANTIC_REVIEW")
    if review.get("decision") != "accept" or not all(dimensions[k]["decision"] == "accept" for k in REVIEW_DIMENSIONS):
        raise ValueError("CURRENT_ADOPTION_REQUIRED")
    if pack is not None and fingerprint(pack) != fingerprint(packet.get("trace_pack")):
        raise ValueError("ABSTRACT_HOST_SOURCE_MISMATCH")
    return {"request": request, "candidate": candidate, "receipt": receipt}


def review_subject(root: Path, *, markdown: str | None = None, sections: dict | None = None) -> dict:
    root = Path(root)
    def read_json(rel):
        path = root / rel
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    if markdown is None:
        p = root / "paper/candidate.md"
        markdown = p.read_text(encoding="utf-8") if p.is_file() else None
    if sections is None:
        sections = read_json("paper/sections.json")
    files = {}
    for rel in ("inputs", "insight", "experiments", "claims", "figures", "literature"):
        folder = root / rel
        if folder.is_dir():
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    files[p.relative_to(root).as_posix()] = _file_sha256(p)
    for rel in ("paper/equation-registry.json", "paper/section-plan.json"):
        if (root / rel).is_file():
            files[rel] = _file_sha256(root / rel)
    subject = {"markdown": fingerprint(markdown), "sections": fingerprint(sections), "evidence_files": files}
    if (sections or {}).get("_abstract_host_run"):
        try:
            adoption = abstract_host_receipt(sections["_abstract_host_run"], pack=read_json("inputs/project-pack.json"))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            adoption = {"invalid": type(exc).__name__ + ":" + str(exc)}
        subject["abstract_host_adoption"] = fingerprint(adoption)
    return subject


def review_is_current(root: Path, review: dict) -> bool:
    receipt = review.get("subject_snapshot")
    return bool(receipt and receipt == review_subject(root))


SOURCES = frozenset({"OFFICIAL_PROBLEM", "USER_ORIGINAL", "USER_CHATGPT_FORMALIZATION",
    "AI_FORMALIZATION", "AI_SUPPLEMENT", "EXPERIMENT_RESULT", "VERIFIED_EVIDENCE", "LITERATURE_SUPPORTED"})
CHECK_TYPES = frozenset({"ANALYTIC_CHECK", "HAND_CALC_SMALL_CASE", "INDEPENDENT_IMPLEMENTATION",
    "LIMIT_CASE", "COUNTEREXAMPLE_SEARCH", "CONSERVATION_CHECK", "DIMENSION_CHECK",
    "CLOSED_FORM_VS_NUMERIC", "MONOTONICITY_CHECK", "KNOWN_BOUND_CHECK"})
ATTRIBUTION = re.compile(r"用户(?:提出|考虑|问|认为)|作者原始思路是|用户原话")
STRONG = re.compile(r"证明(?:该方法)?有效|显著提升|明显优于|普遍有效|数学证明")


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def bounded_proposal(text: str) -> str:
    if ATTRIBUTION.search(text):
        raise ValueError("UNSOURCED_USER_ATTRIBUTION: formalization is not USER_ORIGINAL")
    # Preserve the proposition (including negation and conditions); label its
    # epistemic role instead of rewriting individual words into a different claim.
    return text


class ContentLedger:
    def __init__(self, roots: dict[str, Any], original: str):
        self.roots, self.original, self.rows = roots, original, []

    def add(self, section: str, text: str, source: str, pointer: str, value: Any,
            *, exact_user_quote: bool = False) -> None:
        if source not in SOURCES:
            raise ValueError("UNKNOWN_CONTENT_SOURCE")
        if source != "USER_ORIGINAL" and ATTRIBUTION.search(text):
            raise ValueError("UNSOURCED_USER_ATTRIBUTION")
        current: Any = self.roots
        for part in pointer.split("/"):
            current = current[int(part)] if isinstance(current, list) else current[part]
        if current != value:
            raise ValueError("SOURCE_VALUE_MISMATCH")
        if source == "USER_ORIGINAL" and (not isinstance(value, str) or value not in self.original):
            raise ValueError("FABRICATED_USER_ATTRIBUTION")
        self.rows.append({"unit_id": f"S{len(self.rows)+1:04d}", "section": section,
            "source": source, "pointer": pointer, "source_sha256": digest(value),
            "text": text, "text_sha256": digest(text), "EXACT_USER_QUOTE": exact_user_quote})


def check_status(row: dict[str, Any]) -> str:
    """Missing metadata cannot promote a caller-supplied VERIFIED label."""
    if row.get("status") == "FAILED":
        return "FAILED"
    required = ("production_path", "verification_path", "inputs", "tolerance",
                "production_source_sha256", "verification_source_sha256", "receipt_sha256")
    if any(k not in row for k in required) or row.get("kind") not in CHECK_TYPES:
        return "NOT_EVALUATED"
    if not row.get("independent") or row["production_path"] == row["verification_path"]:
        return "NOT_EVALUATED"
    if row["receipt_sha256"] != digest({k: v for k, v in row.items() if k != "receipt_sha256"}):
        return "FAILED"
    if row.get("status") == "VERIFIED":
        try:
            a, b, tolerance = float(row["production_output"]), float(row["verification_output"]), float(row["tolerance"])
            if not all(map(math.isfinite, (a, b, tolerance))) or tolerance < 0 or not math.isclose(a, b, rel_tol=0, abs_tol=tolerance):
                return "FAILED"
        except (TypeError, ValueError, KeyError, IndexError):
            return "NOT_EVALUATED"
    for label in ("production", "verification"):
        path = Path(str(row.get(label + "_file") or ""))
        if not path.is_file() or _file_sha256(path) != row.get(label + "_file_sha256"):
            return "NOT_EVALUATED"
    return row.get("status") if row.get("status") in {"VERIFIED", "PARTIAL"} else "NOT_EVALUATED"


def claim_verification_status(pack: dict, claim_id: str) -> str:
    """Reuse current check receipts and their actual premise/evidence binding."""
    context = claim_context(pack, claim_id)
    traces = [t for t in pack.get("idea_argument_trace", []) if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == claim_id]
    if len(traces) == 1 and traces[0].get("claim_mode") == "PROOF":
        return "VERIFIED" if not context["counterevidence"] and proof_reviewed(pack, claim_id) else "NOT_EVALUATED"
    checks = [c for c in pack.get("scientific_checks", []) if c.get("claim_id") == claim_id and c.get("kind") not in REVIEW_KINDS]
    if "missing_dependency" in json.dumps(context.get("problem_facts", {}), ensure_ascii=False):
        return "NOT_EVALUATED"
    statuses = [check_status(c) for c in checks]
    if not checks or any(c.get("context_sha256") != fingerprint(context) for c in checks):
        return "NOT_EVALUATED"
    if context["counterevidence"] or any(r.get("supports_claim") is False for r in context["experiments"]):
        return "NOT_EVALUATED"
    not_run_set = INVALID_RESULTS
    if any(
        str(r.get("status") or r.get("verification_status") or "").strip().upper() in not_run_set
        for r in context["experiments"]
    ):
        return "NOT_EVALUATED"
    if "MISSING" in context["file_versions"].values():
        return "NOT_EVALUATED"
    if len(context["claims"]) != 1:
        return "NOT_EVALUATED"
    trace = context["claims"][0]
    if any(
        str(trace.get(k) or "").strip().upper() in not_run_set
        for k in ("status", "verification_status", "evidence_status")
    ):
        return "NOT_EVALUATED"
    # This executor compares scalars. A kind name cannot upgrade that operation
    # to a proof, derivation, causal identification or an optimality certificate.
    if trace.get("claim_mode") == "PROOF" or trace.get("generalization") == "UNIVERSAL":
        return "NOT_EVALUATED"
    if any(c.get("verification_scope") != "FINITE_NUMERICAL_CHECK" for c in checks):
        return "NOT_EVALUATED"
    def result_paths(value, path=()):
        if isinstance(value, dict):
            return {p for key, item in value.items() for p in result_paths(item, path + (key,))}
        if isinstance(value, list):
            return {p for i, item in enumerate(value) for p in result_paths(item, path + (i,))}
        return {path}
    required_paths = result_paths(trace.get("result"))
    if not required_paths or not required_paths.issubset({tuple(c.get("result_pointer", [])) for c in checks}):
        return "NOT_EVALUATED"
    for c in checks:
        try:
            value = trace.get("result")
            for key in c.get("result_pointer", []):
                value = value[key]
            if not math.isclose(float(value), float(c["production_output"]), rel_tol=0, abs_tol=c["tolerance"]):
                return "NOT_EVALUATED"
        except (TypeError, ValueError, KeyError, IndexError):
            return "NOT_EVALUATED"
    if "FAILED" in statuses:
        return "FAILED"
    return "VERIFIED" if all(s == "VERIFIED" for s in statuses) else "PARTIAL" if all(s in {"VERIFIED", "PARTIAL"} for s in statuses) else "NOT_EVALUATED"


def adoption_confirmed(trace: dict, *, pack: dict) -> bool:
    """Reuse an explicit author decision on this exact scientific proposition.

    This record is provenance, not an authentication service. Callers must obtain
    the response from the author; the writer never generates a confirmation.
    Unbound legacy decisions remain preserved, but cannot approve current evidence.
    Do not backfill context_sha256 without the original decision evidence.
    """
    confirmation = trace.get("author_confirmation") or {}
    subject = {k: trace.get(k) for k in ("claim_id", "claim", "formalization", "failure_or_limit", "adoption_status")}
    return (trace.get("adoption_status") in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}
            and confirmation.get("source") == "USER_ORIGINAL" and bool(confirmation.get("response"))
            and confirmation.get("confirmed") is True and confirmation.get("subject_sha256") == digest(subject)
            and confirmation.get("context_sha256") == fingerprint(claim_context(pack, str(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id")))))




REVIEW_KINDS = frozenset({"HUMAN_PROOF_REVIEW", "HUMAN_REWRITE_REVIEW"})


def relevant_problem_facts(pack: dict, traces: list[dict]) -> dict:
    """Scientific facts only. Explicit references select dependencies, never prose titles."""
    facts = pack.get("problem_facts") or {}
    refs = {p for t in traces for p in t.get("problem_fact_refs", [])}
    ids = {t.get("claim_id") or t.get("paper_sentence_or_claim_id") for t in traces}
    questions = {t.get("question_id") for t in traces if t.get("question_id")}
    if refs:
        selected = {}
        for pointer in sorted(refs):
            value = facts
            try:
                for part in pointer.strip("/").split("/"):
                    value = value[int(part)] if isinstance(value, list) else value[part]
            except (KeyError, IndexError, TypeError, ValueError):
                value = {"missing_dependency": pointer}
            selected[pointer] = value
        return selected
    selected = {}
    for key in ("conditions", "constraints", "units", "assumptions", "domain", "objectives", "objects", "variables", "requirements"):
        if key not in facts:
            continue
        value = facts[key]
        if isinstance(value, list):
            value = [r for r in value if not isinstance(r, dict) or
                     (not r.get("claim_ids") and not r.get("question_ids")) or
                     bool(ids.intersection(r.get("claim_ids", []))) or
                     bool(questions.intersection(r.get("question_ids", [])))]
        selected[key] = value
    return selected


def scientific_review_subject(pack: dict, claim_id: str, kind: str, unit: dict | None = None) -> dict:
    if kind not in REVIEW_KINDS:
        raise ValueError("UNSUPPORTED_REVIEW_KIND")
    traces = [t for t in pack.get("idea_argument_trace", []) if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == claim_id]
    if len(traces) != 1:
        raise ValueError("REVIEW_REQUIRES_UNIQUE_CLAIM")
    trace = traces[0]
    subject = {"schema_version": 1, "kind": kind, "claim_id": claim_id,
               "scientific_context": claim_context(pack, claim_id)}
    if kind == "HUMAN_PROOF_REVIEW":
        subject.update(proposition=trace.get("claim"), premises=trace.get("premises") or (pack.get("formalization") or {}).get("assumptions", []),
                       proof=trace.get("derivation") or (pack.get("formalization") or {}).get("derivation"),
                       proof_version=trace.get("proof_version", 1), domain=trace.get("scope") or trace.get("failure_or_limit"))
    else:
        if not unit or unit.get("claim_id") != claim_id:
            raise ValueError("REWRITE_REQUIRES_BOUND_UNIT")
        subject.update(original=trace.get("failure_or_limit" if unit.get("claim_role") == "boundary" else "claim"),
                       realization={k: unit.get(k) for k in ("section", "pointer", "source", "claim_role", "claim_text", "text", "source_sha256")})
    return subject


def reviewed_subject(pack: dict, claim_id: str, kind: str, unit: dict | None = None) -> bool:
    """Consume an attributed human review, not a self-reported VERIFIED or LLM vote.

    Receipt hashes establish identity; the documented human review supplies the
    judgment. This is local provenance, not reviewer identity authentication.
    """
    try:
        subject = scientific_review_subject(pack, claim_id, kind, unit)
        if "missing_dependency" in json.dumps(subject["scientific_context"].get("problem_facts", {}), ensure_ascii=False):
            return False
        if kind == "HUMAN_PROOF_REVIEW" and (not subject["proof"] or not subject["domain"] or not subject["premises"]):
            return False
        for row in pack.get("scientific_checks", []):
            if row.get("kind") != kind or row.get("claim_id") != claim_id or row.get("subject_sha256") != fingerprint(subject):
                continue
            path = Path(str(row.get("review_file") or ""))
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.get("review_file_sha256"):
                continue
            review = json.loads(path.read_text(encoding="utf-8"))
            who = review.get("reviewer") or {}
            required = {"premises", "steps", "domain", "counterexamples"} if kind == "HUMAN_PROOF_REVIEW" else {"meaning", "conditions", "comparison", "quantifiers", "causality", "significance", "optimality", "numbers_units_sources"}
            obligations = review.get("obligations", [])
            if (review.get("schema_version") == 1 and review.get("subject_sha256") == fingerprint(subject)
                    and review.get("method") == "HUMAN_REVIEW" and who.get("kind") == "HUMAN"
                    and who.get("identity") and who.get("source") and review.get("response")
                    and review.get("decision") == "ACCEPT" and review.get("unresolved") == []
                    and isinstance(obligations, list)
                    and required.issubset({o.get("id") for o in obligations if isinstance(o, dict) and o.get("passed") is True and o.get("reason")})):
                return True
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return False


def proof_reviewed(pack: dict, claim_id: str) -> bool:
    return reviewed_subject(pack, claim_id, "HUMAN_PROOF_REVIEW")


def rewrite_reviewed(pack: dict, trace: dict, unit: dict) -> bool:
    original = str(trace.get("failure_or_limit" if unit.get("claim_role") == "boundary" else "claim") or "")
    revised = str(unit.get("claim_text") or "")
    # Numeric, unit, formula and citation identities remain strict even after review.
    for pattern in (r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", r"[A-Za-z_][A-Za-z_0-9]*|[%℃°]", r"\$[^$]+\$|\[@[^\]]+\]"):
        if re.findall(pattern, original) != re.findall(pattern, revised):
            return False
    cid = str(trace.get("claim_id") or trace.get("paper_sentence_or_claim_id"))
    return reviewed_subject(pack, cid, "HUMAN_REWRITE_REVIEW", unit)


def resolved_robustness(pack: dict) -> dict:
    """Import executed records and scalar receipts; retain gaps, never run a simulation."""
    selection = pack.get("sensitivity") or {"selected": []}
    supplied = selection.get("rows") or []
    valid, rejected = [], []
    checks = {c.get("check_id"): c for c in pack.get("scientific_checks", []) if c.get("check_id")}
    experiments = {e.get("experiment_id"): e for e in pack.get("experiment_records", [])}
    for row in supplied:
        cid = str(row.get("claim_id") or "")
        exp = experiments.get(row.get("experiment_id"))
        receipts = [checks.get(i) for i in row.get("check_ids", [])]
        ok = bool(row.get("selection_id") in selection.get("selected", []) and exp
                  and exp.get("status") in {"COMPLETED", "completed", "SUCCESS"}
                  and row.get("result") == exp.get("result") and row.get("scope") == exp.get("scope")
                  and row.get("comparison") == exp.get("comparison")
                  and row.get("scope") and row.get("comparison")
                  and exp.get("inputs") == row.get("scenario_inputs")
                  and row.get("inputs_changed") is True and row.get("baseline_inputs") is not None
                  and row.get("scenario_inputs") is not None and row["baseline_inputs"] != row["scenario_inputs"]
                  and row.get("context_sha256") == fingerprint(claim_context(pack, cid))
                  and receipts and claim_verification_status(pack, cid) == "VERIFIED")
        ok = ok and all(c and c.get("claim_id") == cid and c.get("inputs") == row.get("scenario_inputs") and check_status(c) == "VERIFIED" for c in receipts)
        baseline = [checks.get(i) for i in row.get("baseline_check_ids", [])]
        ok = ok and bool(baseline) and all(c and c.get("inputs") == row.get("baseline_inputs") and check_status(c) == "VERIFIED"
                                         and c.get("context_sha256") == fingerprint(claim_context(pack, str(c.get("claim_id")))) for c in baseline)
        (valid if ok else rejected).append(row)
    covered = {r["selection_id"] for r in valid}
    missing = [s for s in selection.get("selected", []) if s not in covered]
    return {"schema_version": 1, "selection": selection, "rows": valid, "rejected_rows": rejected,
            "missing_selected": missing, "all_effective": True if valid and not missing and not rejected else None,
            "status": "VERIFIED" if valid and not missing and not rejected else "PARTIAL" if valid else "NOT_RUN" if not supplied else "INVALID_EVIDENCE"}


_LATEX_ESCAPE_MAP = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "~": r"\textasciitilde{}",
    "&": r"\&",
    "%": r"\%",
    "#": r"\#",
    "_": r"\_",
    "^": r"\textasciicircum{}",
}
_LATEX_ESCAPE_RE = re.compile(r"[\\{}$~&%#_^]")


def _escape_latex(value: Any) -> str:
    text = str(value if value is not None else "—")
    return _LATEX_ESCAPE_RE.sub(lambda m: _LATEX_ESCAPE_MAP[m.group(0)], text)


def render_ablation_table(
    pack: dict[str, Any], *, question_id: str | None = None, digits: int = 4
) -> dict[str, Any]:
    """Build same-protocol baseline/ablation comparison tables in Markdown and LaTeX booktabs."""
    records = list(pack.get("experiment_records") or [])
    if question_id is not None:
        records = [r for r in records if str(r.get("question_id") or "") == question_id]

    checks_by_claim: dict[str, list[dict[str, Any]]] = {}
    for ck in pack.get("scientific_checks") or []:
        cid = str(ck.get("claim_id") or "")
        if cid:
            checks_by_claim.setdefault(cid, []).append(ck)

    traces_by_exp: dict[str, dict[str, Any]] = {}
    for tr in pack.get("idea_argument_trace") or []:
        if tr.get("experiment_id"):
            traces_by_exp[str(tr["experiment_id"])] = tr

    def _norm(val: Any) -> Any:
        if val is None:
            return None
        if isinstance(val, str):
            s = val.strip()
            return s if s else None
        return val

    def _resolve(rec: dict[str, Any], key: str) -> Any:
        eid = str(rec.get("experiment_id") or "")
        tr = traces_by_exp.get(eid, {})
        val = rec.get(key)
        if _norm(val) is None:
            val = tr.get(key)
        return _norm(val)

    def metric_name(record):
        for key in ("primary_metric", "metric_name", "metric"):
            name = _resolve(record, key)
            if isinstance(name, str) and name:
                return name.casefold()
        return None

    def outcome(record):
        statuses = [str(record.get(key) or "").strip().upper()
                    for key in ("status", "verification_status", "evidence_status")]
        return next((v for v in statuses if v in INVALID_RESULTS), statuses[0])

    protocol_warnings: list[str] = []
    explicit_baselines = [
        r for r in records if r.get("role") == "baseline" or r.get("is_baseline") is True
    ]
    baselines_by_q: dict[str | None, list[dict[str, Any]]] = {}
    for b in explicit_baselines:
        baselines_by_q.setdefault(_resolve(b, "question_id"), []).append(b)

    seen_q_groups: list[str | None] = []
    for r in records:
        rq = _resolve(r, "question_id")
        if rq not in seen_q_groups:
            seen_q_groups.append(rq)

    checked_baselines: set[int] = set()
    for rq in seen_q_groups:
        q_bases = baselines_by_q.get(rq, [])
        suffix = f":{rq}" if rq is not None else ""
        if len(q_bases) == 0:
            protocol_warnings.append(f"BASELINE_NOT_DECLARED{suffix}")
        elif len(q_bases) > 1:
            protocol_warnings.append(f"AMBIGUOUS_MULTIPLE_BASELINES{suffix}")
        else:
            b_rec = q_bases[0]
            if id(b_rec) not in checked_baselines:
                checked_baselines.add(id(b_rec))
                base_eid = str(b_rec.get("experiment_id") or "BASELINE")
                if _resolve(b_rec, "scope") is None:
                    protocol_warnings.append(f"PROTOCOL_MISSING:{base_eid}:scope")
                if _resolve(b_rec, "comparison") is None:
                    protocol_warnings.append(f"PROTOCOL_MISSING:{base_eid}:comparison")

    rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        eid = str(rec.get("experiment_id") or f"EXP-{idx+1}")
        tr = traces_by_exp.get(eid, {})
        cid = str(tr.get("claim_id") or tr.get("paper_sentence_or_claim_id") or rec.get("claim_id") or "")
        model_label = str(rec.get("model_name") or rec.get("label") or tr.get("model_component_changed") or tr.get("formalization") or eid)
        rq = _resolve(rec, "question_id")
        q_bases = baselines_by_q.get(rq, [])
        baseline_rec = q_bases[0] if len(q_bases) == 1 else None

        base_val: float | None = None
        base_scope = _resolve(baseline_rec, "scope") if baseline_rec is not None else None
        base_comp = _resolve(baseline_rec, "comparison") if baseline_rec is not None else None

        def _extract_scalar(r_obj: dict[str, Any] | None) -> float | None:
            if r_obj is None:
                return None
            for cand_raw in (r_obj.get("metric_value"), r_obj.get("result")):
                if isinstance(cand_raw, dict):
                    pkey = r_obj.get("primary_metric")
                    if pkey and pkey in cand_raw:
                        cand_raw = cand_raw[pkey]
                    elif len(cand_raw) == 1:
                        cand_raw = next(iter(cand_raw.values()))
                    else:
                        continue
                try:
                    val = float(cand_raw)
                    if not isinstance(cand_raw, bool) and math.isfinite(val):
                        return val
                except (TypeError, ValueError):
                    continue
            return None

        not_run_set = {"NOT_RUN", "PLANNED", "DESIGNED_NOT_RUN"}
        if baseline_rec is not None:
            base_status = outcome(baseline_rec)
            base_val = None if base_status in INVALID_RESULTS else _extract_scalar(baseline_rec)

        if rec is baseline_rec or rec.get("role") == "baseline" or rec.get("is_baseline") is True:
            role = "baseline"
        else:
            role = str(rec.get("role") or ("ablation" if "ablation" in eid.lower() else "candidate"))
        scope = _resolve(rec, "scope")
        comp = _resolve(rec, "comparison")
        unit = _resolve(rec, "unit")

        same_protocol = baseline_rec is not None
        has_missing_protocol = False
        if scope is None:
            same_protocol = False
            has_missing_protocol = True
            if rec is not baseline_rec:
                protocol_warnings.append(f"PROTOCOL_MISSING:{eid}:scope")
        elif baseline_rec is not None and base_scope is not None and scope != base_scope:
            same_protocol = False
            protocol_warnings.append(f"PROTOCOL_MISMATCH:{eid}:scope ({scope} != {base_scope})")
        elif baseline_rec is not None and base_scope is None:
            same_protocol = False
            has_missing_protocol = True

        if comp is None:
            same_protocol = False
            has_missing_protocol = True
            if rec is not baseline_rec:
                protocol_warnings.append(f"PROTOCOL_MISSING:{eid}:comparison")
        elif baseline_rec is not None and base_comp is not None and comp != base_comp:
            same_protocol = False
            protocol_warnings.append(f"PROTOCOL_MISMATCH:{eid}:comparison ({comp} != {base_comp})")
        elif baseline_rec is not None and base_comp is None:
            same_protocol = False
            has_missing_protocol = True

        if baseline_rec is not None and rec is not baseline_rec:
            for key_name in ("unit", "question_id", "split_protocol", "sample_size", "data_version",
                             "dataset_id", "split_id", "direction", "metric_direction", "primary_metric"):
                expected = metric_name(baseline_rec) if key_name == "primary_metric" else _resolve(baseline_rec, key_name)
                actual = metric_name(rec) if key_name == "primary_metric" else _resolve(rec, key_name)
                if expected is None and actual is None:
                    continue
                if expected is None or actual is None:
                    same_protocol = False
                    has_missing_protocol = True
                    protocol_warnings.append(f"PROTOCOL_INCOMPLETE:{eid}:{key_name} ({actual} vs {expected})")
                elif expected != actual:
                    same_protocol = False
                    protocol_warnings.append(f"PROTOCOL_MISMATCH:{eid}:{key_name} ({actual} != {expected})")

        raw_status = outcome(rec)
        failed = raw_status in INVALID_RESULTS and raw_status not in not_run_set
        rec_status = "NOT_RUN" if raw_status in INVALID_RESULTS else raw_status
        raw_res = None if rec_status == "NOT_RUN" else rec.get("result")
        num_val: float | None = None if rec_status == "NOT_RUN" else _extract_scalar(rec)

        delta_str = "—"
        delta_val: float | None = None
        if baseline_rec is None:
            delta_str = "未声明唯一基线"
        elif rec is baseline_rec:
            if not same_protocol:
                delta_str = "基线口径缺失"
                delta_val = None
            elif base_val is None or rec_status == "NOT_RUN":
                delta_str = "基线 (待运行)"
                delta_val = None
            else:
                delta_str = "基线 (0.0)"
                delta_val = 0.0
        elif not same_protocol:
            delta_str = "口径缺失不可直比" if has_missing_protocol else "口径不同不可直比"
        elif num_val is None or base_val is None or rec_status == "NOT_RUN":
            delta_str = "待运行"
            delta_val = None
        else:
            delta_val = num_val - base_val
            pct = (delta_val / abs(base_val) * 100.0) if abs(base_val) > 1e-12 else None
            pct_str = f" ({pct:+.2f}%)" if pct is not None and math.isfinite(pct) else ""
            delta_str = f"{delta_val:+.{digits}g}{pct_str}"

        violation = None if rec_status == "NOT_RUN" else rec.get("max_violation")
        if rec_status != "NOT_RUN" and violation is None and isinstance(rec.get("constraint_violations"), (int, float)):
            violation = rec["constraint_violations"]
        viol_str = f"{float(violation):.{digits}g}" if isinstance(violation, (int, float)) and not isinstance(violation, bool) and math.isfinite(float(violation)) else "—"

        if rec_status == "NOT_RUN" or (num_val is None and raw_res is None):
            v_status = "NOT_RUN" if rec_status == "NOT_RUN" else "NOT_EVALUATED"
        elif cid:
            v_status = claim_verification_status(pack, cid)
            if v_status == "NOT_EVALUATED" and num_val is not None and checks_by_claim.get(cid) and all(check_status(c) == "VERIFIED" for c in checks_by_claim[cid]):
                traces_for_cid = [t for t in pack.get("idea_argument_trace") or [] if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == cid]
                if not traces_for_cid and all(
                    math.isclose(float(num_val), float(c["production_output"]), rel_tol=0, abs_tol=float(c.get("tolerance", 0)))
                    for c in checks_by_claim[cid]
                ):
                    v_status = "VERIFIED"
        else:
            v_status = "FAILED" if rec_status == "FAILED" else "NOT_EVALUATED"

        if failed:
            v_status = raw_status
            same_protocol = False
            delta_str, delta_val = "实验无有效结果", None
        elif baseline_rec is not None and base_status in INVALID_RESULTS - not_run_set:
            same_protocol = False
            delta_str, delta_val = "基线无有效结果", None

        if num_val is not None:
            val_str = f"{num_val:.{digits}g}"
            if unit:
                val_str = f"{val_str} {unit}"
        elif raw_res is not None:
            val_str = f"{raw_res} {unit}".strip() if unit else str(raw_res)
        else:
            val_str = raw_status if failed else "待运行" if rec_status == "NOT_RUN" else "—"

        rows.append({
            "experiment_id": eid,
            "question_id": rq,
            "claim_id": cid or None,
            "model": model_label,
            "role": role,
            "value_display": val_str,
            "numeric_value": num_val,
            "delta_display": delta_str,
            "delta_value": delta_val,
            "max_violation_display": viol_str,
            "same_protocol": same_protocol,
            "verification_status": v_status,
        })

    md_lines = [
        "| 实验编号 | 模型/消融方案 | 角色 | 同口径指标值 | 相对基线变化 | 最大约束违约 | 核验状态 |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for r in rows:
        md_lines.append(
            f"| {r['experiment_id']} | {r['model']} | {r['role']} | {r['value_display']} | {r['delta_display']} | {r['max_violation_display']} | {r['verification_status']} |"
        )
    if protocol_warnings:
        md_lines.append("")
        md_lines.append("> 口径警告：" + "；".join(protocol_warnings))

    tex_lines = [
        r"\begin{tabular}{llrrrll}",
        r"\toprule",
        r"实验编号 & 模型/消融方案 & 角色 & 同口径指标值 & 相对基线变化 & 最大约束违约 & 核验状态 \\",
        r"\midrule",
    ]
    for r in rows:
        tex_lines.append(
            " & ".join(
                _escape_latex(r[k])
                for k in ("experiment_id", "model", "role", "value_display", "delta_display", "max_violation_display", "verification_status")
            )
            + r" \\"
        )
    tex_lines.extend([r"\bottomrule", r"\end{tabular}"])

    return {
        "schema_version": 1,
        "question_id": question_id,
        "rows": rows,
        "protocol_warnings": protocol_warnings,
        "markdown": "\n".join(md_lines),
        "latex_booktabs": "\n".join(tex_lines),
    }


def diagnose_baseline_dominance(
    rows: list[dict[str, Any]],
    *,
    y_col: str = "sum_y",
    baseline_abs_err_col: str = "sum_abs_base",
    candidate_abs_err_col: str = "sum_abs_candidate",
    baseline_pred_col: str | None = None,
    candidate_pred_col: str | None = None,
    series_id_col: str | None = None,
    group_col: str | None = None,
    baseline_name: str = "simple_baseline",
    candidate_name: str = "complex_candidate",
) -> dict[str, Any]:
    """Decompose why a complex candidate model underperforms (or beats) a simple baseline."""
    if not rows:
        raise ValueError("RESIDUAL_DIAGNOSIS_REQUIRES_ROWS")

    parsed: list[dict[str, Any]] = []
    for idx, r in enumerate(rows):
        y_val = float(r[y_col])
        b_err = float(r[baseline_abs_err_col])
        c_err = float(r[candidate_abs_err_col])
        b_pred = (
            float(r[baseline_pred_col])
            if baseline_pred_col and r.get(baseline_pred_col) not in (None, "")
            else None
        )
        c_pred = (
            float(r[candidate_pred_col])
            if candidate_pred_col and r.get(candidate_pred_col) not in (None, "")
            else None
        )
        sid = str(r.get(series_id_col) if series_id_col and r.get(series_id_col) is not None else idx)
        grp = str(r.get(group_col)) if group_col and r.get(group_col) not in (None, "") else None
        parsed.append(
            {
                "series_id": sid,
                "group": grp,
                "y": y_val,
                "base_err": b_err,
                "cand_err": c_err,
                "err_diff": c_err - b_err,
                "base_pred": b_pred,
                "cand_pred": c_pred,
                "base_signed_bias": (b_pred - y_val) if b_pred is not None else None,
                "cand_signed_bias": (c_pred - y_val) if c_pred is not None else None,
            }
        )

    n = len(parsed)
    total_y = sum(abs(p["y"]) for p in parsed)
    total_base_err = sum(p["base_err"] for p in parsed)
    total_cand_err = sum(p["cand_err"] for p in parsed)
    base_wmape = total_base_err / total_y if total_y > 1e-12 else 0.0
    cand_wmape = total_cand_err / total_y if total_y > 1e-12 else 0.0
    wmape_delta = cand_wmape - base_wmape
    wmape_rel_delta_pct = ((cand_wmape - base_wmape) / base_wmape * 100.0) if base_wmape > 1e-12 else 0.0

    cand_wins = sum(1 for p in parsed if p["cand_err"] < p["base_err"] - 1e-9)
    base_wins = sum(1 for p in parsed if p["cand_err"] > p["base_err"] + 1e-9)
    ties = n - cand_wins - base_wins

    has_preds = all(p["base_signed_bias"] is not None and p["cand_signed_bias"] is not None for p in parsed)
    bias_decomposition: dict[str, Any] = {"available": has_preds}
    if has_preds:
        base_net_bias = sum(float(p["base_signed_bias"]) for p in parsed)
        cand_net_bias = sum(float(p["cand_signed_bias"]) for p in parsed)
        base_overshoot = sum(1 for p in parsed if float(p["base_signed_bias"]) > 1e-9) / n
        cand_overshoot = sum(1 for p in parsed if float(p["cand_signed_bias"]) > 1e-9) / n
        mean_b_err = total_base_err / n
        mean_c_err = total_cand_err / n
        std_b_err = math.sqrt(sum((p["base_err"] - mean_b_err) ** 2 for p in parsed) / n)
        std_c_err = math.sqrt(sum((p["cand_err"] - mean_c_err) ** 2 for p in parsed) / n)
        bias_decomposition.update(
            {
                "baseline_net_signed_bias": base_net_bias,
                "candidate_net_signed_bias": cand_net_bias,
                "baseline_abs_net_bias_share": abs(base_net_bias) / total_base_err if total_base_err > 1e-12 else 0.0,
                "candidate_abs_net_bias_share": abs(cand_net_bias) / total_cand_err if total_cand_err > 1e-12 else 0.0,
                "baseline_overshoot_rate": base_overshoot,
                "candidate_overshoot_rate": cand_overshoot,
                "baseline_undershoot_rate": sum(1 for p in parsed if float(p["base_signed_bias"]) < -1e-9) / n,
                "candidate_undershoot_rate": sum(1 for p in parsed if float(p["cand_signed_bias"]) < -1e-9) / n,
                "abs_error_dispersion_ratio": std_c_err / std_b_err if std_b_err > 1e-12 else 1.0,
            }
        )

    sorted_by_y = sorted(parsed, key=lambda p: p["y"])
    cut_tail = max(1, int(round(0.50 * n)))
    cut_mid = max(cut_tail + 1, int(round(0.80 * n))) if n >= 3 else n
    strata_defs = [
        ("tail_50pct", sorted_by_y[:cut_tail]),
        ("mid_30pct", sorted_by_y[cut_tail:cut_mid]),
        ("head_20pct", sorted_by_y[cut_mid:]),
    ]
    total_excess_err = total_cand_err - total_base_err
    strata_rows: list[dict[str, Any]] = []
    for s_name, s_items in strata_defs:
        if not s_items:
            continue
        s_y = sum(abs(p["y"]) for p in s_items)
        s_b = sum(p["base_err"] for p in s_items)
        s_c = sum(p["cand_err"] for p in s_items)
        s_diff = s_c - s_b
        s_b_wmape = s_b / s_y if s_y > 1e-12 else 0.0
        s_c_wmape = s_c / s_y if s_y > 1e-12 else 0.0
        strata_rows.append(
            {
                "stratum": s_name,
                "series_count": len(s_items),
                "volume_share": s_y / total_y if total_y > 1e-12 else 0.0,
                "baseline_wmape": s_b_wmape,
                "candidate_wmape": s_c_wmape,
                "wmape_delta": s_c_wmape - s_b_wmape,
                "excess_error": s_diff,
                "excess_error_share": (s_diff / total_excess_err) if abs(total_excess_err) > 1e-12 else 0.0,
                "candidate_win_rate": sum(1 for p in s_items if p["cand_err"] < p["base_err"] - 1e-9) / len(s_items),
                "winner": candidate_name if s_c < s_b - 1e-9 else baseline_name,
            }
        )

    oracle_err = sum(min(p["base_err"], p["cand_err"]) for p in parsed)
    oracle_wmape = oracle_err / total_y if total_y > 1e-12 else 0.0
    regime_err = sum(
        min(sum(p["base_err"] for p in s_items), sum(p["cand_err"] for p in s_items))
        for _, s_items in strata_defs
        if s_items
    )
    regime_wmape = regime_err / total_y if total_y > 1e-12 else 0.0

    failure_modes: list[str] = []
    recommendations: list[str] = []
    if cand_wmape <= base_wmape - 1e-9:
        failure_modes.append("CANDIDATE_DOMINATES")
        recommendations.append(
            f"候选模型 `{candidate_name}` 整体优于基线 `{baseline_name}`（WMAPE 改善 {-wmape_rel_delta_pct:.2f}%），"
            "可直接作为主模型，并补充各分层稳健性检验。"
        )
    else:
        tail_row = next((s for s in strata_rows if s["stratum"] == "tail_50pct"), None)
        head_row = next((s for s in strata_rows if s["stratum"] == "head_20pct"), None)
        if has_preds and (
            bias_decomposition.get("candidate_overshoot_rate", 0.0) >= 0.65
            and (
                bias_decomposition.get("candidate_abs_net_bias_share", 0.0) >= 0.20
                or bias_decomposition.get("baseline_undershoot_rate", 0.0) >= 0.65
            )
        ):
            failure_modes.append("PRIOR_SCALE_MISMATCH")
            recommendations.append(
                "【先验量纲/尺度失配修正】候选模型在大量序列上系统性高估（高估率 "
                f"{bias_decomposition['candidate_overshoot_rate']:.1%}，净偏差占比 "
                f"{bias_decomposition['candidate_abs_net_bias_share']:.1%}）。"
                "建议将‘加法型固定先验均值借用’改为‘无量纲归一化轮廓曲线 × 序列自身近期水平锚定’（Multiplicative Shape Prior），"
                "或引入基于首周销量的经验贝叶斯尺度校准系数。"
            )
        if tail_row is not None and tail_row["wmape_delta"] > max(0.05, wmape_delta * 1.3):
            failure_modes.append("TAIL_SHRINKAGE_POLLUTION")
            recommendations.append(
                "【长尾/零值序列收缩污染修正】低销量长尾层（tail_50pct）的候选 WMAPE 劣化最为显著"
                f"（+{tail_row['wmape_delta']:.4f} vs 整体 +{wmape_delta:.4f}），"
                "表明全局/品类均值向长尾序列施加了向上拉偏（Over-shrinkage to High-Volume Mean）。"
                "建议引入‘零膨胀门控（Hurdle / Zero-Inflated Gate）’或‘按销量分位分层的局部经验贝叶斯收缩’："
                "仅在同一量级层内收缩，对零均值/极低频序列保持独立基线。"
            )
        if has_preds and bias_decomposition.get("abs_error_dispersion_ratio", 1.0) > 1.15:
            failure_modes.append("VARIANCE_INFLATION")
            recommendations.append(
                "【自由度与方差膨胀修正】候选模型绝对误差离散度相对基线放大 "
                f"{bias_decomposition['abs_error_dispersion_ratio']:.2f} 倍。"
                "建议对高维效应项（如星期×品类交互）施加自适应信噪比阈值截断（Hard/Soft Thresholding），"
                "当样本内变异系数或有效样本量不足时自动退化为简单基线。"
            )
        if (
            any(s["winner"] == candidate_name for s in strata_rows)
            and any(s["winner"] == baseline_name for s in strata_rows)
        ) or (
            head_row is not None
            and tail_row is not None
            and head_row["candidate_win_rate"] > 0.50
            and tail_row["candidate_win_rate"] < 0.35
        ):
            failure_modes.append("SUBGROUP_HETEROGENEITY")
            recommendations.append(
                "【分层门控混合机制】候选模型并非全盘失效，在不同销量层级呈现结构性分化："
                f"若按层级门控切换，体制门控混合 WMAPE 可降至 {regime_wmape:.6f}"
                f"（序列级理想门控下界为 {oracle_wmape:.6f}）。建议将论文主模型从‘单一全局替换’升级为‘基于样本特征门控的分段混合预测器’。"
            )
        if not failure_modes:
            failure_modes.append("UNIFORM_NOISE_DOMINANCE")
            recommendations.append(
                "候选模型在各销量分位层均未显著跑赢简单基线，说明当前特征信号弱于评估窗口噪声。"
                f"建议诚实保留简单基线 `{baseline_name}` 作为主模型，将候选模型作为探索性对照写入消融与局限性分析。"
            )

    worst_degradations = sorted(parsed, key=lambda p: p["err_diff"], reverse=True)[:5]
    best_improvements = sorted(parsed, key=lambda p: p["err_diff"])[:5]

    summary = {
        "schema_version": 1,
        "series_count": n,
        "baseline_name": baseline_name,
        "candidate_name": candidate_name,
        "total_actual_volume": total_y,
        "baseline_total_abs_error": total_base_err,
        "candidate_total_abs_error": total_cand_err,
        "baseline_wmape": base_wmape,
        "candidate_wmape": cand_wmape,
        "wmape_delta": wmape_delta,
        "wmape_rel_delta_pct": wmape_rel_delta_pct,
        "candidate_win_count": cand_wins,
        "baseline_win_count": base_wins,
        "tie_count": ties,
        "candidate_win_rate": cand_wins / n,
        "selective_oracle_wmape": oracle_wmape,
        "regime_gated_wmape": regime_wmape,
        "bias_decomposition": bias_decomposition,
        "volume_strata": strata_rows,
        "failure_modes": failure_modes,
        "recommendations": recommendations,
        "worst_degradations": [
            {
                "series_id": p["series_id"],
                "y": p["y"],
                "baseline_err": p["base_err"],
                "candidate_err": p["cand_err"],
                "err_diff": p["err_diff"],
            }
            for p in worst_degradations
        ],
        "best_improvements": [
            {
                "series_id": p["series_id"],
                "y": p["y"],
                "baseline_err": p["base_err"],
                "candidate_err": p["cand_err"],
                "err_diff": p["err_diff"],
            }
            for p in best_improvements
        ],
    }
    summary["markdown_report"] = render_residual_diagnosis_markdown(summary)
    return summary


def render_residual_diagnosis_markdown(diagnosis: dict[str, Any]) -> str:
    """Format a paper-ready Markdown diagnostic table and structural attribution prose."""
    b_name = diagnosis["baseline_name"]
    c_name = diagnosis["candidate_name"]
    lines = [
        f"### 复杂候选模型 `{c_name}` 对基线 `{b_name}` 残差归因与结构诊断",
        "",
        f"- **评估序列总数**：{diagnosis['series_count']}（总真实量 {diagnosis['total_actual_volume']:.4g}）",
        f"- **整体 WMAPE**：基线 `{b_name}` = `{diagnosis['baseline_wmape']:.6f}`，候选 `{c_name}` = `{diagnosis['candidate_wmape']:.6f}`"
        f"（绝对差 `{diagnosis['wmape_delta']:+.6f}`，相对变化 `{diagnosis['wmape_rel_delta_pct']:+.2f}%`）",
        f"- **序列级胜负比**：候选胜 {diagnosis['candidate_win_count']} / 基线胜 {diagnosis['baseline_win_count']} / 平局 {diagnosis['tie_count']}"
        f"（候选胜率 `{diagnosis['candidate_win_rate']:.1%}`）",
        f"- **门控混合潜力界**：按量级分层门控 WMAPE = `{diagnosis['regime_gated_wmape']:.6f}`，序列级 Oracle 下界 = `{diagnosis['selective_oracle_wmape']:.6f}`",
        f"- **识别机制模式**：`{', '.join(diagnosis['failure_modes'])}`",
        "",
        "#### 按真实量级分层的误差分解表",
        "",
        "| 分层 | 序列数 | 真实量占比 | 基线 WMAPE | 候选 WMAPE | WMAPE 变化 | 候选胜率 | 占优模型 |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in diagnosis.get("volume_strata", []):
        lines.append(
            f"| `{row['stratum']}` | {row['series_count']} | {row['volume_share']:.1%} "
            f"| {row['baseline_wmape']:.6f} | {row['candidate_wmape']:.6f} "
            f"| {row['wmape_delta']:+.6f} | {row['candidate_win_rate']:.1%} | `{row['winner']}` |"
        )
    bias = diagnosis.get("bias_decomposition") or {}
    if bias.get("available"):
        lines.extend(
            [
                "",
                "#### 偏差与离散度分解（Bias vs. Dispersion）",
                "",
                f"- 基线净偏差占比：`{bias['baseline_abs_net_bias_share']:.1%}`（高估率 `{bias['baseline_overshoot_rate']:.1%}`，低估率 `{bias['baseline_undershoot_rate']:.1%}`）",
                f"- 候选净偏差占比：`{bias['candidate_abs_net_bias_share']:.1%}`（高估率 `{bias['candidate_overshoot_rate']:.1%}`，低估率 `{bias['candidate_undershoot_rate']:.1%}`）",
                f"- 绝对误差标准差放大比（候选/基线）：`{bias['abs_error_dispersion_ratio']:.3f}`",
            ]
        )
    lines.extend(["", "#### 模型结构改进与论文成稿建议", ""])
    for rec in diagnosis.get("recommendations", []):
        lines.append(f"- {rec}")
    return "\n".join(lines)
