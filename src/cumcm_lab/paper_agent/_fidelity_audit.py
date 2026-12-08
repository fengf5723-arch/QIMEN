"""Argument link, formula trace, and content provenance auditing for paper fidelity."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .evidence_freshness import (
    REVIEW_KINDS,
    SOURCES,
    adoption_confirmed,
    check_status,
    claim_context,
    claim_verification_status,
    digest,
    evidence_changes,
    fingerprint,
    proof_reviewed,
    rewrite_reviewed,
)

ADOPTION_STATUSES = frozenset({"ADOPTED_CORE", "ADOPTED_SUPPORTING", "TESTED_REJECTED", "NOT_ADOPTED", "NOT_EVALUATED"})
TRACE_FIELDS = ("idea_id", "source", "original_text", "formalization", "model_component_changed",
    "claim", "mechanism", "required_evidence", "experiment_id", "ablation_id", "result",
    "failure_or_limit", "paper_section", "paper_sentence_or_claim_id", "verification_status")


def evidence_reference_findings(pack: dict, trace: dict) -> list[str]:
    """Close references by unique typed identity; hashes do not prove truth."""
    objects = []
    for collection, field in (("experiment_records", "experiment_id"), ("equations", "id"), ("scientific_checks", "check_id")):
        objects.extend((r.get(field), collection, r) for r in pack.get(collection, []) if r.get(field))
    issues = []
    for ref in trace.get("required_evidence") or []:
        ident = ref.get("id") if isinstance(ref, dict) else ref
        matches = [(kind, row) for key, kind, row in objects if key == ident]
        if len(matches) != 1:
            issues.append("EVIDENCE_ID_UNRESOLVED:" + str(ident)); continue
        kind, row = matches[0]
        if isinstance(ref, dict) and (ref.get("type", kind) != kind or ref.get("sha256", digest(row)) != digest(row)):
            issues.append("EVIDENCE_IDENTITY_MISMATCH:" + str(ident))
        if row.get("claim_id") and row["claim_id"] != (trace.get("claim_id") or trace.get("paper_sentence_or_claim_id")):
            issues.append("EVIDENCE_SCOPE_MISMATCH:" + str(ident))
        if row.get("claim_ids") and trace.get("claim_id") not in row["claim_ids"]:
            issues.append("EVIDENCE_SCOPE_MISMATCH:" + str(ident))
        for key in ("scope", "comparison", "unit", "data_version", "implementation_version"):
            if trace.get(key) is not None and row.get(key) != trace[key]:
                issues.append("EVIDENCE_SCOPE_MISMATCH:" + str(ident) + ":" + key)
    return issues


def argument_report(pack: dict[str, Any], *, original: str, sections: dict[str, str],
                    figures: list[dict[str, Any]] | None = None, engineering_ready: bool = False,
                    source_roots: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve argument links against current records. Never infer missing results."""
    findings: list[dict[str, str]] = []
    def issue(priority: str, code: str, detail: str, category: str = "conclusion") -> None:
        findings.append(dict(priority=priority, code=code, detail=detail, category=category))
    from .section_contracts import check_sections, claim_present
    contract = json.loads(sections.get("_section_contract", "null"))
    stale_claims = set()
    if "_content_provenance" in sections and contract is None:
        issue("P1", "SECTION_CONTRACT_MISSING", "Regenerate the pre-draft contract before review")
    if contract is not None:
        for finding in check_sections(contract, sections, pack):
            issue("P1", finding["code"], finding["detail"])
        stale_claims = set(evidence_changes(pack, contract.get("evidence_snapshot", {})))
        for cid in sorted(stale_claims):
            issue("P0", "CLAIM_EVIDENCE_STALE", cid)
    experiments = {str(r.get("experiment_id")): r for r in pack.get("experiment_records", [])}
    checks = list(pack.get("scientific_checks") or [])
    for collection, key in (("experiment_records", "experiment_id"), ("scientific_checks", "check_id"), ("idea_argument_trace", "claim_id")):
        ids = [r.get(key) for r in pack.get(collection, []) if r.get(key)]
        if len(ids) != len(set(ids)):
            issue("P0", "DUPLICATE_EVIDENCE_ID", collection)
    declared = [dict(r) for r in pack.get("idea_argument_trace") or []]
    ledger = list(pack.get("user_idea_ledger") or [])
    if ledger:
        indexed = {r.get("idea_id"): r for r in declared}
        if len(indexed) != len(declared) or len({r.get("idea_id") for r in ledger}) != len(ledger):
            issue("P0", "DUPLICATE_IDEA_ID", "Idea identifiers must be unique", "innovation")
        for idea in ledger:
            current = indexed.get(idea.get("idea_id"))
            if current is None:
                declared.append(dict(idea))
            else:
                for field in ("source", "original_text", "adoption_status"):
                    if field in current and current[field] != idea.get(field):
                        issue("P0", "IDEA_LEDGER_CONFLICT", str(idea.get("idea_id")), "innovation")
                current.update({k: idea[k] for k in ("source", "original_text", "adoption_status", "reason", "paper_usage", "evidence_status") if k in idea})
        preserved = "\n".join(str(r.get("original_text") or "") for r in ledger if r.get("source") == "USER_ORIGINAL")
        if preserved != original:
            issue("P0", "RAW_USER_LEDGER_INCOMPLETE", "All original text must remain in original order", "innovation")
    if not declared and original:
        declared = [{"idea_id": "I-01", "source": "USER_ORIGINAL", "original_text": original}]
    traces = []
    seen_claims = set()
    for spec in declared:
        row = {key: spec.get(key) for key in TRACE_FIELDS}
        explicit_adoption = "adoption_status" in spec
        adoption = spec.get("adoption_status", "NOT_EVALUATED")
        row.update(adoption_status=adoption, reason=spec.get("reason"), paper_usage=spec.get("paper_usage"),
                   evidence_status=spec.get("evidence_status"))
        row["claim_id"] = spec.get("claim_id") or spec.get("paper_sentence_or_claim_id")
        row["core"] = adoption == "ADOPTED_CORE"
        adopted = adoption in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}
        if adoption not in ADOPTION_STATUSES:
            issue("P0", "INVALID_ADOPTION_STATUS", str(row["idea_id"]), "innovation")
        missing = []
        if row["source"] not in SOURCES:
            missing.append("source")
        if adopted:
            missing.extend(k for k in ("reason", "paper_usage", "evidence_status") if not row.get(k))
        if row["source"] == "USER_ORIGINAL":
            quote = row.get("original_text")
            if not quote or quote not in original:
                issue("P0", "FABRICATED_USER_ATTRIBUTION", str(row["idea_id"]), "innovation")
                missing.append("original_text")
            row["EXACT_USER_QUOTE"] = bool(quote and quote in original)
            row["original_text_sha256"] = hashlib.sha256(str(quote or "").encode()).hexdigest()
            if spec.get("original_text_sha256") and spec["original_text_sha256"] != row["original_text_sha256"]:
                issue("P0", "USER_ORIGINAL_HASH_CHANGED", str(row["idea_id"]), "innovation")
        experiment = experiments.get(str(row["experiment_id"]))
        status = claim_verification_status(pack, str(row["claim_id"]))
        context = claim_context(pack, str(row["claim_id"]))
        for c in checks:
            if adopted and c.get("claim_id") == row["claim_id"] and c.get("kind") not in REVIEW_KINDS:
                if c.get("context_sha256") != fingerprint(context):
                    issue("P1", "SCIENTIFIC_CHECK_CONTEXT_UNBOUND", str(row["claim_id"]), "derivation")
        # Counterevidence must be assessed before reasserting the claim. Merely
        # regenerating prose cannot erase this unresolved evidence dependency.
        if context["counterevidence"] or any(r.get("supports_claim") is False for r in context["experiments"]):
            issue("P1", "COUNTEREVIDENCE_REQUIRES_REVIEW", str(row["claim_id"]))
            stale_claims.add(row["claim_id"])
        if row["claim_id"] in stale_claims:
            status = "NOT_EVALUATED"
        row["verification_status"] = status
        row["freshness"] = "STALE" if row["claim_id"] in stale_claims else "CURRENT"
        row["contribution_explanation"] = {
            "problem": spec.get("pain_point"), "model_change": row.get("model_component_changed"),
            "evidence": row.get("required_evidence"), "cost": spec.get("implementation_cost"),
            "interpretability": spec.get("interpretability"), "failure": row.get("failure_or_limit"),
            "note": "Descriptive fields are not evidence or an innovation acceptance test."}

        if adopted:
            if not adoption_confirmed(spec, pack=pack):
                missing.append("author_confirmation")
            for problem in evidence_reference_findings(pack, spec):
                issue("P1", problem.split(":")[0], problem)
            if spec.get("derivation") and not proof_reviewed(pack, str(row["claim_id"])):
                issue("P1", "DERIVATION_REVIEW_REQUIRED", str(row["claim_id"]), "derivation")
            fields = ("formalization", "claim", "required_evidence", "failure_or_limit", "paper_section", "paper_sentence_or_claim_id")
            if spec.get("claim_mode") != "PROOF":
                fields += ("model_component_changed", "mechanism")
            for field in fields:
                if not row.get(field):
                    missing.append(field)
            if row["claim_id"] in seen_claims:
                issue("P0", "DUPLICATE_CLAIM_ID", str(row["claim_id"]))
            seen_claims.add(row["claim_id"])
            if not row.get("claim") or not claim_present(spec, sections, pack):
                missing.append("paper_location")
            theoretical = spec.get("claim_mode") == "PROOF" and spec.get("evidence_mode") == "ANALYTIC"
            exp_has_result = (
                experiment is not None
                and experiment.get("result") is not None
                and str(experiment.get("status") or "").upper() != "NOT_RUN"
                and experiment.get("result") == row.get("result")
            )
            if row["core"] and not theoretical and not exp_has_result:
                missing.append("experiment_result_binding")
            if row["ablation_id"] and str(row["ablation_id"]) not in experiments:
                missing.append("ablation_binding")
            if status == "FAILED":
                issue("P0", "CORE_CHECK_FAILED" if row["core"] else "SUPPORTING_CHECK_FAILED", str(row["claim_id"]), "derivation")
            elif row["core"] and status != "VERIFIED":
                issue("P1", "INDEPENDENT_CHECK_REQUIRED", str(row["claim_id"]), "derivation")
            elif not row["core"] and status != "VERIFIED":
                if status != "PARTIAL" or spec.get("claim_strength") not in {"CONDITIONAL", "DESIGN_ONLY"}:
                    issue("P1", "SUPPORTING_EVIDENCE_BOUNDARY_REQUIRED", str(row["claim_id"]), "derivation")
                else:
                    issue("P2", "SUPPORTING_CHECK_PARTIAL", str(row["claim_id"]), "derivation")
        else:
            # Preserved ideas do not force adoption. Rejected ideas may be discussed
            # in a failure-analysis section, never as achieved core contributions.
            for section_id in ("abstract", "advantages", "conclusion"):
                text = sections.get(section_id, "")
                forbidden_units = [row.get("claim"), row.get("claim_id")] + ([row.get("original_text")] if explicit_adoption else [])
                if any(isinstance(v, str) and v and v in text for v in forbidden_units):
                    issue("P0", "UNADOPTED_IDEA_PROMOTED", f"{row['idea_id']}:{section_id}", "innovation")
            if adoption == "TESTED_REJECTED" and (
                not experiment
                or experiment.get("result") is None
                or str(experiment.get("status") or "").upper() == "NOT_RUN"
                or experiment.get("result") != row.get("result")
            ):
                missing.append("rejection_experiment_binding")
        if missing:
            issue("P1", "ARGUMENT_TRACE_INCOMPLETE", str(row["idea_id"]) + ":" + ",".join(missing), "innovation")
        row["missing"] = sorted(set(missing))
        row["contribution_ready"] = row["core"] and not missing and status == "VERIFIED"
        row["allowed_strength"] = "BOUNDED_RESULT" if row["contribution_ready"] else "CONDITIONAL_SUPPORT" if adopted and not row["core"] else "FAILURE_ANALYSIS_ONLY" if adoption == "TESTED_REJECTED" else "LEDGER_ONLY" if not adopted else "PROPOSAL_ONLY"
        from ..reviewer_trust import ReviewerTrustUnit, EvidenceLevel, audit_unit
        # Failed rejected experiments are retained as negative evidence, not promoted.
        trust = audit_unit(ReviewerTrustUnit(str(row.get("claim") or ""),
            (str(row.get("result")),) if experiment else (str(spec.get("derivation") or "reviewed proof"),) if proof_reviewed(pack, str(row["claim_id"])) else (), EvidenceLevel.A_EXACT if proof_reviewed(pack, str(row["claim_id"])) else EvidenceLevel.C_INDEPENDENT_EMPIRICAL,
            boundary=row.get("failure_or_limit"), scientific_verification=status)) if adopted else []
        row["trust_findings"] = [f.code for f in trust]
        if any(f.code in {"OVERCLAIM", "SCIENTIFIC_CHECK_FAILED", "SCIENTIFIC_CHECK_REQUIRED"} for f in trust):
            row["contribution_ready"] = False
            if row["core"]:
                row["allowed_strength"] = "PROPOSAL_ONLY"
        if adopted and spec.get("claim_mode") == "PROOF" and not proof_reviewed(pack, str(row["claim_id"])):
            issue("P0", "NUMERIC_IS_NOT_PROOF", str(row["claim_id"]), "derivation")
        if adopted and experiment and spec.get("generalization") == "UNIVERSAL":
            issue("P1", "EXPERIMENT_SCOPE_EXCEEDED", str(row["claim_id"]))
        if adopted and experiment and spec.get("stability_claim") and len(set(experiment.get("seeds") or [])) < 2:
            issue("P1", "FIXED_SEED_IS_NOT_STABILITY", str(row["claim_id"]))
        if adopted and experiment and spec.get("official_result") and experiment.get("scope") != "OFFICIAL":
            issue("P0", "OFFLINE_IS_NOT_OFFICIAL", str(row["claim_id"]))
        traces.append(row)
    for c in checks:
        if c.get("critical") and check_status(c) == "FAILED":
            issue("P0", "CRITICAL_VERIFICATION_FAILED", str(c.get("claim_id")), "derivation")
    core = [r for r in traces if r["core"]]
    if not core:
        issue("P1", "CORE_CONTRIBUTION_MISSING", "No core contribution declared", "innovation")
    if len(core) > 3 and pack.get("system") != "thesis":
        issue("P1", "TOO_MANY_CORE_CONTRIBUTIONS", "Select 1-3 principal contributions", "innovation")
    selected = [r["claim_id"] for r in sorted(traces, key=lambda r: not r["core"]) if r["claim_id"] and r["adoption_status"] in {"ADOPTED_CORE", "ADOPTED_SUPPORTING"}][:8]
    from .equations import registry_from_pack
    from ..innovation_structure.derivation import geometry_physics, strategy_boundary
    math_equations = registry_from_pack(pack)
    math_registry = math_equations.to_dict()
    derivation_blocked = geometry_physics(pack) and not math_registry["complete"]
    boundary = strategy_boundary(pack)
    if boundary["status"] not in {"READY", "NOT_APPLICABLE"}:
        issue("P1", boundary.get("reason", "AUTHOR_STRATEGY_REQUIRED"),
              json.dumps(boundary, ensure_ascii=False), "derivation")
    for gap in math_registry["missing"]:
        if geometry_physics(pack) or pack.get("equations") or pack.get("symbols") or (pack.get("formalization") or {}).get("symbols"):
            issue("P1", "MATHEMATICAL_INFORMATION_MISSING", gap["item"] + ":" + gap["detail"], "derivation")
    known_equations = {e.get("id") for e in pack.get("equations", [])}
    for link in pack.get("formula_implementation_trace", []):
        if link.get("equation_id") not in known_equations:
            issue("P1", "MATHEMATICAL_INFORMATION_MISSING", str(link.get("equation_id")) + ":公式未提供", "derivation")
    formula_rows = []
    for eq in pack.get("equations", []):
        matches = [r for r in pack.get("formula_implementation_trace", []) if r.get("equation_id") == eq.get("id")]
        row = dict(matches[0]) if len(matches) == 1 else {"equation_id": eq.get("id")}
        theoretical = any(r.get("claim_id") == row.get("claim_id") and r.get("claim_mode") == "PROOF" and r.get("evidence_mode") == "ANALYTIC" for r in declared)
        fields = ("claim_id", "paper_section") if theoretical else ("data_fields", "implementation_function", "test", "claim_id", "paper_section")
        if not theoretical:
            fields += ("experiment_id",)
        missing = [k for k in fields if not row.get(k)]
        if not theoretical and str(row.get("experiment_id")) not in experiments:
            missing.append("experiment_binding")
        if row.get("claim_id") not in [r["claim_id"] for r in traces]:
            missing.append("claim_binding")
        if row.get("paper_section") not in sections:
            missing.append("paper_section_binding")
        bound_checks = [c for c in checks if c.get("claim_id") == row.get("claim_id")]
        if not theoretical and not any(c.get("production_path") == row.get("implementation_function") and c.get("verification_path") == row.get("test") and check_status(c) == "VERIFIED" for c in bound_checks):
            missing.append("implementation_test_reference")
        if theoretical and not proof_reviewed(pack, str(row.get("claim_id"))):
            missing.append("proof_review")
        row.update(missing=sorted(set(missing)), status="PARTIAL" if missing else "BOUND")
        if missing:
            issue("P1", "FORMULA_IMPLEMENTATION_UNBOUND", str(eq.get("id")), "derivation")
        formula_rows.append(row)
    for a in (pack.get("formalization") or {}).get("assumptions") or []:
        if not isinstance(a, dict) or not a.get("source") or not a.get("impact") or not a.get("scope"):
            issue("P1", "ASSUMPTION_SCOPE_UNCHECKED", str(a), "assumptions")
    aligned = []
    for figure in figures or []:
        row = {k: figure.get(k) for k in ("figure_id", "supports_claim", "supports_idea", "why_needed", "data_source", "paper_section")}
        row["figure_id"] = row["figure_id"] or figure.get("id")
        ok = (all(row.values()) and row["supports_claim"] in [r["claim_id"] for r in core]
              and row["supports_idea"] in [r["idea_id"] for r in core] and row["paper_section"] in sections
              and row["supports_claim"] not in stale_claims)
        row["placement"] = "MAIN" if ok else "DECORATIVE / OPTIONAL"
        aligned.append(row)
    units = json.loads(sections.get("_content_provenance", "[]"))
    if not units:
        issue("P1", "CONTENT_PROVENANCE_NOT_EVALUATED", "No source-bound content units")
    roots = {"pack": pack, "insight": {"raw_user_insight": original},
             "formal": pack.get("formalization") or {}, "numbers": pack.get("numbers") or {},
             "literature": {}, "robustness": {}, **(source_roots or {})}
    from .longform_generic import build_generic_longform
    from .section_contracts import editorial_key
    expected_units = []
    if not derivation_blocked:
        expected_sections = build_generic_longform(insight=roots["insight"], formal=roots["formal"], numbers=roots["numbers"],
            equations=math_equations, literature=roots["literature"], robustness=roots["robustness"], pack=pack)
        expected_units = json.loads(expected_sections["_content_provenance"])
    for unit in units:
        if not isinstance(unit, dict):
            issue("P0", "CONTENT_PROVENANCE_MISMATCH", str(unit))
            continue
        unit_text = unit.get("text")
        unit_text_str = unit_text if isinstance(unit_text, str) else ""
        candidates = [u for u in expected_units if u["pointer"] == unit.get("pointer") and u["section"] == unit.get("section")]
        faithful = isinstance(unit_text, str) and any(editorial_key(u["text"]) == editorial_key(unit_text_str) and
            all(u.get(k) == unit.get(k) for k in ("source", "claim_id", "claim_context_sha256")) for u in candidates)
        trace = next((t for t in declared if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == unit.get("claim_id")), None)
        if not faithful and isinstance(unit_text, str) and trace and candidates and all(any(u.get(k) == unit.get(k) for u in candidates) for k in ("source", "claim_id", "claim_context_sha256")):
            faithful = rewrite_reviewed(pack, trace, unit)
        if not faithful and isinstance(unit_text, str) and not unit.get("claim_id") and candidates:
            faithful = any(
                peer.get("section") == unit.get("section")
                and isinstance(peer.get("claim_text"), str)
                and peer.get("claim_text") == unit_text
                and any(
                    (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == peer.get("claim_id")
                    and rewrite_reviewed(pack, t, peer)
                    for t in declared
                )
                for peer in units
                if isinstance(peer, dict) and peer.get("claim_id")
            )
        if not faithful:
            issue("P1", "SOURCE_REALIZATION_REVIEW_REQUIRED", str(unit.get("unit_id")))
        try:
            pointer = unit.get("pointer")
            if not isinstance(pointer, str) or not pointer or not isinstance(unit_text, str):
                raise ValueError("invalid pointer or text")
            value = roots
            for part in pointer.split("/"):
                value = value[int(part)] if isinstance(value, list) else value[part]
            if digest(value) != unit.get("source_sha256") or digest(unit_text) != unit.get("text_sha256"):
                raise ValueError("hash mismatch")
            if unit.get("source") == "USER_ORIGINAL" and (not isinstance(value, str) or value not in original):
                raise ValueError("user quote mismatch")
        except (KeyError, IndexError, ValueError, TypeError):
            issue("P0", "SOURCE_BINDING_MISMATCH", str(unit.get("unit_id")))
        section_key = unit.get("section")
        section_body = sections.get(section_key, "") if isinstance(section_key, str) else ""
        if (
            unit.get("source") not in SOURCES
            or not isinstance(unit_text, str)
            or not unit_text
            or not isinstance(section_body, str)
            or unit_text not in section_body
        ):
            issue("P0", "CONTENT_PROVENANCE_MISMATCH", str(unit.get("unit_id")))
    ready = bool(core) and all(r["contribution_ready"] for r in core) and not any(f["priority"] in {"P0", "P1"} for f in findings)
    return {"schema_version": 1, "label": "论文完备度检查 / Paper Readiness / Completeness",
        "disclaimer": "Not a judge score, award probability, research quality or innovation-depth score.",
        "IDEA_ARGUMENT_TRACE": traces, "USER_IDEA_LEDGER": [r for r in traces if r["source"] == "USER_ORIGINAL"],
        "INDEPENDENT_SCIENTIFIC_CHECKS": "PASS" if core and all(r["verification_status"] == "VERIFIED" for r in core) and not any(f["code"] in {"CRITICAL_VERIFICATION_FAILED", "CORE_CHECK_FAILED"} for f in findings) else "FAIL",
        "FORMULA_IMPLEMENTATION_TRACE": formula_rows,
        "stale_claims": sorted(stale_claims),
        "stale_artifacts": sorted({"review", "abstract"} | {"claim:" + str(c) for c in stale_claims} | {"section:" + str(r.get("paper_section")) for r in traces if r.get("claim_id") in stale_claims} | {"figure:" + str(f.get("figure_id") or f.get("id")) for f in figures or [] if f.get("supports_claim") in stale_claims}) if stale_claims else [],
        "scientific_checks": checks, "selected_claims": selected, "figure_alignment": aligned,
        "content_provenance": units, "findings": findings,
        "ENGINEERING_READY": engineering_ready, "ARGUMENT_READY": ready,
        "PAPER_READY": engineering_ready and ready}


def write_argument_report(run_dir: Path, **kwargs: Any) -> dict[str, Any]:
    from .io import write_json
    report = argument_report(**kwargs)
    for name, value in (("paper-fidelity", report), ("IDEA_ARGUMENT_TRACE", report["IDEA_ARGUMENT_TRACE"]),
                        ("FORMULA_IMPLEMENTATION_TRACE", report["FORMULA_IMPLEMENTATION_TRACE"])):
        write_json(Path(run_dir) / "paper" / (name + ".json"), value)
    return report
