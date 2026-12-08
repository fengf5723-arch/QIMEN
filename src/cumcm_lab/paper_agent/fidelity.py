"""Source-bound paper argument contracts; never a general mathematical prover."""
from __future__ import annotations

import hashlib
import inspect
import json
import math
from pathlib import Path
from typing import Any, Callable

from .evidence_freshness import (
    SOURCES,
    CHECK_TYPES,
    REVIEW_KINDS,
    digest,
    fingerprint,
    bounded_proposal,
    ContentLedger,
    check_status,
    claim_context,
    claim_verification_status,
    evidence_changes,
    adoption_confirmed,
    proof_reviewed,
    rewrite_reviewed,
    render_ablation_table,
    diagnose_baseline_dominance,
    render_residual_diagnosis_markdown,
)
from .strategy_advisor import (
    profile_project_datasets,
    recommend_modeling_strategy,
    render_modeling_strategy_markdown,
)

from ._fidelity_audit import (
    ADOPTION_STATUSES,
    TRACE_FIELDS,
    evidence_reference_findings,
    argument_report,
    write_argument_report,
)
from ._fidelity_tables import (
    summarize_claim_tiers,
    refresh_pack_receipts,
    scaffold_paper_pack,
)


def run_independent_check(*, claim_id: str, kind: str, production: Callable,
                          verifier: Callable, inputs: dict[str, Any], tolerance: float = 1e-9,
                          scientific_context: dict[str, Any] | None = None,
                          result_pointer: list[str | int] | None = None, check_id: str | None = None) -> dict[str, Any]:
    """Execute a bounded scalar check using explicitly supplied separate implementations.

    Independence here covers entry points/source, not an automatic proof that
    arbitrary transitive dependencies are independent. Verifier source must be
    inspectable and cannot reference the production entry point.
    """
    if kind not in CHECK_TYPES or not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("INVALID_SCIENTIFIC_CHECK")
    pp = f"{production.__module__}:{production.__qualname__}"
    vp = f"{verifier.__module__}:{verifier.__qualname__}"
    try:
        ps, vs = inspect.getsource(production), inspect.getsource(verifier)
        independent = (production is not verifier and pp != vp and ps != vs
                       and production.__name__ not in verifier.__code__.co_names)
    except (OSError, TypeError, AttributeError):
        ps = vs = ""
        independent = False
    row = {"claim_id": claim_id, "kind": kind, "verification_scope": "FINITE_NUMERICAL_CHECK", "production_path": pp,
           "verification_path": vp, "independent": independent, "inputs": inputs,
           "tolerance": tolerance, "production_source_sha256": digest(ps),
           "verification_source_sha256": digest(vs), "independence_scope": "distinct inspectable entry points; dependency review required",
           "production_output": None, "verification_output": None, "status": "NOT_EVALUATED"}
    row["result_pointer"] = list(result_pointer or [])
    if check_id:
        row["check_id"] = check_id
    for label, function in (("production", production), ("verification", verifier)):
        filename = inspect.getsourcefile(function)
        row[label + "_file"] = filename
        row[label + "_file_sha256"] = hashlib.sha256(Path(filename).read_bytes()).hexdigest() if filename and Path(filename).is_file() else None
    if scientific_context is not None:
        row["context_sha256"] = fingerprint(scientific_context)
    if not independent:
        return row
    try:
        a, b = production(**inputs), verifier(**inputs)
        row.update(production_output=a, verification_output=b)
        ok = math.isfinite(float(a)) and math.isfinite(float(b)) and math.isclose(float(a), float(b), rel_tol=0, abs_tol=tolerance)
        row["status"] = "VERIFIED" if ok else "FAILED"
    except Exception as exc:
        row.update(status="FAILED", error=type(exc).__name__ + ": " + str(exc))
    row["receipt_sha256"] = digest({k: v for k, v in row.items() if k != "receipt_sha256"})
    return row


def run_mechanism_verification_suite(
    *,
    claim_id: str,
    production: Callable,
    verifier: Callable,
    cases: list[dict[str, Any]],
    tolerance: float = 1e-9,
    conservation_fn: Callable | None = None,
    constraint_fn: Callable | None = None,
    baseline_fn: Callable | None = None,
    scientific_context: dict[str, Any] | None = None,
    check_id_prefix: str | None = None,
) -> dict[str, Any]:
    """Execute multi-case independent verification for ODE/geometric/simulation models.

    Produces standard ``scientific_checks`` receipts plus optional conservation,
    hard-constraint violation, and same-input simple-baseline comparisons.
    """
    if not cases:
        raise ValueError("MECHANISM_SUITE_REQUIRES_CASES")
    checks: list[dict[str, Any]] = []
    conservation_records: list[dict[str, Any]] = []
    constraint_records: list[dict[str, Any]] = []
    baseline_records: list[dict[str, Any]] = []

    for idx, case in enumerate(cases):
        inputs = dict(case.get("inputs") or {})
        kind = str(case.get("kind") or "HAND_CALC_SMALL_CASE")
        pointer = case.get("result_pointer")
        cid_check = case.get("check_id") or (f"{check_id_prefix}-{idx+1}" if check_id_prefix else f"CHK-{claim_id}-{idx+1}")
        receipt = run_independent_check(
            claim_id=claim_id,
            kind=kind,
            production=production,
            verifier=verifier,
            inputs=inputs,
            tolerance=float(case.get("tolerance", tolerance)),
            scientific_context=scientific_context,
            result_pointer=pointer,
            check_id=cid_check,
        )
        checks.append(receipt)
        prod_out = receipt.get("production_output")

        if conservation_fn is not None:
            if prod_out is None:
                conservation_records.append({"case_index": idx, "residual": None, "passed": False, "error": "PRODUCTION_OUTPUT_MISSING"})
            else:
                try:
                    residual = float(conservation_fn(inputs, prod_out))
                    ok = math.isfinite(residual) and abs(residual) <= float(case.get("tolerance", tolerance))
                    conservation_records.append({"case_index": idx, "residual": residual, "passed": ok})
                except Exception as exc:
                    conservation_records.append({"case_index": idx, "residual": None, "passed": False, "error": str(exc)})

        if constraint_fn is not None:
            if prod_out is None:
                constraint_records.append({"case_index": idx, "max_violation": None, "passed": False, "error": "PRODUCTION_OUTPUT_MISSING"})
            else:
                try:
                    max_viol = float(constraint_fn(inputs, prod_out))
                    ok = math.isfinite(max_viol) and max_viol <= float(case.get("tolerance", tolerance))
                    constraint_records.append({"case_index": idx, "max_violation": max_viol, "passed": ok})
                except Exception as exc:
                    constraint_records.append({"case_index": idx, "max_violation": None, "passed": False, "error": str(exc)})

        if baseline_fn is not None and prod_out is not None:
            try:
                base_out = float(baseline_fn(**inputs))
                prod_val = float(prod_out)
                delta = prod_val - base_out if math.isfinite(base_out) and math.isfinite(prod_val) else None
                baseline_records.append({
                    "case_index": idx,
                    "baseline_output": base_out,
                    "production_output": prod_val,
                    "delta": delta,
                })
            except Exception as exc:
                baseline_records.append({"case_index": idx, "baseline_output": None, "error": str(exc)})

    all_checks_ok = all(check_status(c) == "VERIFIED" for c in checks)
    cons_ok = (len(conservation_records) == len(cases) and all(r["passed"] for r in conservation_records)) if conservation_fn is not None else True
    constr_ok = (len(constraint_records) == len(cases) and all(r["passed"] for r in constraint_records)) if constraint_fn is not None else True
    overall = "VERIFIED" if (all_checks_ok and cons_ok and constr_ok) else "FAILED"

    return {
        "schema_version": 1,
        "claim_id": claim_id,
        "status": overall,
        "checks": checks,
        "conservation_ok": cons_ok,
        "conservation_records": conservation_records,
        "constraints_ok": constr_ok,
        "constraint_records": constraint_records,
        "baseline_comparisons": baseline_records,
    }


def apply_section_realizations(
    pack: dict[str, Any],
    sections: dict[str, str],
    realizations: dict[str, dict[str, str]] | None = None,
    *,
    boundary_realizations: dict[str, dict[str, str]] | None = None,
    source_roots: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply verified host-authored section realizations onto an existing sections dict.

    Validates each proposed claim or boundary realization via ``realization_findings``.
    If any proposed text alters numbers, symbols/units, comparators, scope/quantifiers,
    or claim strength without a ``HUMAN_REWRITE_REVIEW`` receipt, ``sections`` is left
    unchanged and the blocking findings are returned. When all realizations pass, updates
    ``sections``, ``_content_provenance`` (including aliases), and refreshes
    ``_abstract_review`` if ``abstract`` was modified.
    """
    from .section_contracts import realization_findings
    from ..paper_strategy.abstract_factsheet import (
        check_abstract_against_fact_sheet,
        lint_abstract_numbers,
        select_trace_abstract,
        trace_abstract_fact_sheet,
    )
    from ..paper_strategy.number_lint import source_number_ledger

    units: list[dict[str, Any]] = [dict(u) for u in json.loads(sections.get("_content_provenance", "[]"))]
    next_sections = dict(sections)
    thesis = (pack or {}).get("system") == "thesis"
    traces_by_cid = {
        str(t.get("claim_id") or t.get("paper_sentence_or_claim_id")): t
        for t in (pack or {}).get("idea_argument_trace") or []
        if t.get("claim_id") or t.get("paper_sentence_or_claim_id")
    }

    findings: list[dict[str, Any]] = []
    applied_count = 0
    modified_sections: set[str] = set()

    for unit in units:
        cid = str(unit.get("claim_id") or "")
        trace = traces_by_cid.get(cid)
        role = unit.get("claim_role")
        if not trace or role not in {"claim", "boundary"}:
            continue
        sec = str(unit.get("section") or "")
        if role == "boundary":
            revised = ((boundary_realizations or {}).get(cid) or {}).get(sec)
            if not revised:
                revised = (trace.get("boundary_realizations") or {}).get(sec)
            if not revised and sec == "limitations" and trace.get("paper_section") != "limitations":
                revised = ((realizations or {}).get(cid) or {}).get("limitations") or (trace.get("realizations") or {}).get("limitations")
        else:
            revised = ((realizations or {}).get(cid) or {}).get(sec)
            if not revised:
                revised = (trace.get("realizations") or {}).get(sec)
        if not revised:
            continue
        old_claim_text = str(unit.get("claim_text") or "")
        clean_revised = revised.rstrip("。") if not old_claim_text.endswith("。") else revised
        q = str(trace.get("question_id") or "")
        lead = f"对于{q}，" if q and not thesis else ""
        if lead and str(unit.get("text") or "").startswith(lead) and clean_revised.startswith(lead):
            clean_revised = clean_revised[len(lead):].lstrip()
        if not clean_revised or clean_revised == old_claim_text:
            continue
        proposal_unit = dict(
            unit,
            claim_text=clean_revised,
            text=str(unit.get("text") or "").replace(old_claim_text, clean_revised, 1),
        )
        proposal_unit["text_sha256"] = digest(proposal_unit["text"])
        codes = realization_findings(trace, proposal_unit, pack)
        if codes:
            findings.append({"claim_id": cid, "section": sec, "role": role, "codes": codes})
            continue
        next_sections[sec] = next_sections.get(sec, "").replace(unit["text"], proposal_unit["text"], 1)
        unit.update(proposal_unit)
        for alias in units:
            if alias is not unit and alias.get("section") == sec and alias.get("text") == old_claim_text:
                alias["text"] = clean_revised
                alias["text_sha256"] = digest(clean_revised)
        applied_count += 1
        modified_sections.add(sec)

    if findings:
        return {"status": "BLOCKED", "applied_count": 0, "modified_sections": [], "findings": findings}

    if applied_count > 0:
        next_sections["_content_provenance"] = json.dumps(units, ensure_ascii=False)
        if "abstract" in modified_sections and "_abstract_selection" in next_sections:
            abstract_selection = select_trace_abstract(pack)
            abstract_ids = set(abstract_selection["selected_claim_ids"])
            abstract_rows = [row for row in units if row.get("section") == "abstract"]
            prev_review = json.loads(next_sections.get("_abstract_review", "{}"))
            abstract_diagnostics = list(prev_review.get("diagnostic_messages") or [])
            abstract_sheet = trace_abstract_fact_sheet(abstract_rows, abstract_selection, abstract_diagnostics)
            abstract_review = check_abstract_against_fact_sheet(next_sections["abstract"], abstract_sheet)
            original = str((pack or {}).get("user_insight") or "")
            roots = {
                "pack": pack,
                "insight": {"raw_user_insight": original},
                "formal": (pack or {}).get("formalization") or {},
                "numbers": (pack or {}).get("numbers") or {},
                "literature": {},
                "robustness": {},
                **(source_roots or {}),
            }
            abstract_review["number_lint"] = lint_abstract_numbers(
                next_sections["abstract"], source_number_ledger(roots)
            )
            for item in abstract_review["number_lint"]["findings"]:
                if item["status"] == "UNTRACED_NUMBER":
                    abstract_review["issues"].append(
                        {"code": "UNTRACED_NUMBER", "fact_id": None, "location": "abstract/number/" + str(item["offset"])}
                    )
                    abstract_review["findings"].append("UNTRACED_NUMBER:" + item["token"])
            realized_ids = {
                row.get("claim_id")
                for row in abstract_rows
                if row.get("source") == "VERIFIED_EVIDENCE" and row.get("claim_role") == "claim"
            }
            for m_cid in sorted(abstract_ids - realized_ids):
                issue = {
                    "code": "SELECTED_ANSWER_NOT_REALIZED",
                    "fact_id": m_cid,
                    "location": "abstract/selection/" + m_cid,
                }
                abstract_review["issues"].append(issue)
                abstract_review["findings"].append(": ".join(issue.values()))
            abstract_review["passed"] = not abstract_review["issues"]
            abstract_review["coverage_status"] = "CURRENT_SELECTED_TRACES_COMPARED"
            abstract_review["diagnostic_messages"] = abstract_diagnostics
            if not abstract_review["passed"]:
                return {
                    "status": "BLOCKED",
                    "applied_count": 0,
                    "modified_sections": [],
                    "findings": [
                        {
                            "claim_id": None,
                            "section": "abstract",
                            "role": "abstract_review",
                            "codes": abstract_review["findings"],
                        }
                    ],
                }
            next_sections["_abstract_selection"] = json.dumps(abstract_selection, ensure_ascii=False)
            next_sections["_abstract_review"] = json.dumps(abstract_review, ensure_ascii=False)
        sections.update(next_sections)

    return {
        "status": "APPLIED" if applied_count > 0 else "NO_CHANGES",
        "applied_count": applied_count,
        "modified_sections": sorted(modified_sections),
        "findings": [],
    }
