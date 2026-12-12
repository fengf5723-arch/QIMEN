"""Six-category review and bounded revision (max 3 rounds)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..paper_strategy.number_lint import lint_text_numbers
from ..paper_strategy.abstract_factsheet import lint_abstract_numbers
from .consistency import write_consistency_report
from .io import write_json, write_text
from .longform import abstract_consistency_check, assemble_longform
from .writers import write_markdown

MAX_REVISION_ROUNDS = 3


# Disposition describes an action, not the severity or truth of a finding.
AUTHOR_DECISIONS = frozenset({
    "OPTIMALITY_OVERCLAIM", "COUNTEREVIDENCE_REQUIRES_REVIEW",
    "DERIVATION_REVIEW_REQUIRED", "SOURCE_REALIZATION_REVIEW_REQUIRED",
    "UNADOPTED_IDEA_PROMOTED", "TOO_MANY_CORE_CONTRIBUTIONS",
})
EVIDENCE_PROBLEMS = frozenset({
    "CLAIM_EVIDENCE_STALE", "SCIENTIFIC_CHECK_CONTEXT_UNBOUND",
    "EVIDENCE_ID_UNRESOLVED", "EVIDENCE_IDENTITY_MISMATCH", "EVIDENCE_SCOPE_MISMATCH",
    "SOURCE_BINDING_MISMATCH", "CONTENT_PROVENANCE_MISMATCH",
    "CONTENT_PROVENANCE_NOT_EVALUATED", "FORMULA_IMPLEMENTATION_UNBOUND",
    "INDEPENDENT_CHECK_REQUIRED", "CORE_CHECK_FAILED", "SUPPORTING_CHECK_FAILED",
    "CRITICAL_VERIFICATION_FAILED", "ROBUSTNESS_NOT_RUN", "SCENARIO_NOOP",
    "PROBLEM_SOURCE_NOT_VERIFIED", "UNVERIFIED_DOI_IN_PAPER", "UNCERTIFIED_IN_PROSE", "DUPLICATE_EVIDENCE_ID",
    "DUPLICATE_CLAIM_ID", "DUPLICATE_IDEA_ID", "IDEA_LEDGER_CONFLICT",
    "USER_ORIGINAL_HASH_CHANGED", "FABRICATED_USER_ATTRIBUTION", "RAW_USER_LEDGER_INCOMPLETE",
    "INVALID_ADOPTION_STATUS", "ASSUMPTION_SCOPE_UNCHECKED",
})


def finding_disposition(finding: dict[str, Any]) -> str:
    code = finding["code"]
    if finding.get("severity") == "info":
        return "INFO"
    if code in AUTHOR_DECISIONS:
        return "AUTHOR_DECISION"
    if code == "ARGUMENT_TRACE_INCOMPLETE":
        fields = str(finding.get("detail", "")).partition(":")[2].split(",")
        return "AUTHOR_DECISION" if "author_confirmation" in fields else "EVIDENCE_REQUIRED"
    if code in EVIDENCE_PROBLEMS:
        return "EVIDENCE_REQUIRED"
    if code in {"ABSTRACT_MISSING_NUMBER", "PAPER_SECTION_ASSEMBLY_MISMATCH"}:
        return "DETERMINISTIC_REPAIR"
    return "NO_IMPLEMENTED_REPAIR"


def restorable_boundary(pack: dict, sections: dict[str, str]) -> tuple[str, str, str, str] | None:
    """Restore one empty section from intact, currently verified source units.

    This copies already bound boundary text; it never drafts a scientific claim,
    changes provenance, or overwrites an author's nonempty paragraph.
    """
    import json
    from .evidence_freshness import adoption_confirmed, claim_context, fingerprint
    from .fidelity import argument_report, digest, claim_verification_status
    try:
        units = json.loads(sections.get("_content_provenance", "[]"))
        for unit in units:
            section = unit.get("section")
            if section != "limitations" or sections.get(section, "").strip() or unit.get("claim_role") != "boundary":
                continue
            # Multiple source units cannot be reconstructed from only one unit.
            if sum(u.get("section") == section for u in units) != 1:
                continue
            cid = unit.get("claim_id")
            trace = next(t for t in pack.get("idea_argument_trace", []) if (t.get("claim_id") or t.get("paper_sentence_or_claim_id")) == cid)
            value = {"pack": pack}
            for part in unit["pointer"].split("/"):
                value = value[int(part)] if isinstance(value, list) else value[part]
            if (digest(value) != unit["source_sha256"] or digest(unit["text"]) != unit["text_sha256"]
                    or unit["claim_context_sha256"] != fingerprint(claim_context(pack, cid))
                    or not adoption_confirmed(trace, pack=pack) or claim_verification_status(pack, cid) != "VERIFIED"):
                continue
            candidate = {**sections, section: unit["text"]}
            checked = argument_report(pack, original=str(pack.get("user_insight") or ""), sections=candidate)
            if checked["ARGUMENT_READY"]:
                return section, unit["text"], cid, unit["unit_id"]
    except (KeyError, IndexError, TypeError, ValueError, StopIteration):
        pass
    return None


def available_revision_repairs(run_dir: Path, sections: dict, review: dict, numbers: dict, pack: dict) -> list[str]:
    codes = {f["code"] for f in review.get("findings", [])}
    repairs = []
    if "PAPER_SECTION_ASSEMBLY_MISMATCH" in codes:
        repairs.append("PAPER_SECTION_ASSEMBLY_MISMATCH")
    if restorable_boundary(pack, sections):
        repairs.append("RESTORE_BOUND_BOUNDARY")
    if ("ABSTRACT_MISSING_NUMBER" in codes and numbers.get("q3_seed0_pooled_sec_per_source") is not None
            and not (Path(run_dir) / "paper/abstract-final.md").is_file()
            and "_abstract_review" not in sections and "_section_contract" not in sections):
        repairs.append("ABSTRACT_MISSING_NUMBER")
    return repairs


def review_paper(
    run_dir: Path,
    *,
    markdown: str,
    sections: dict[str, str],
    numbers: dict[str, Any],
    insight: dict[str, Any],
    equations: dict[str, Any] | None = None,
    literature: dict[str, Any] | None = None,
    robustness: dict[str, Any] | None = None,
    formal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def add(category: str, code: str, severity: str, detail: str) -> None:
        findings.append({"category": category, "code": code, "severity": severity, "detail": detail})

    generic = "_section_contract" in sections
    original = str(insight.get("raw_user_insight") or "")
    if not generic and original and original.strip() not in markdown:
        add("R3", "INSIGHT_NOT_IN_PAPER", "high", "frozen original sentence missing")

    eq_count = len((equations or {}).get("equations") or [])
    if eq_count and (equations or {}).get("uncited"):
        add("R1", "EQUATION_UNCITED", "medium", str((equations or {}).get("uncited")))
    if "eq:clear" in markdown or "C_{20}" in markdown or "C_20" in markdown:
        pass
    elif eq_count and not generic:
        add("R1", "EQUATION_NOT_IN_PROSE", "medium", "clearance equation not visible in markdown")

    abstract = sections.get("abstract", "")
    ledger_path = Path(run_dir) / "claims" / "claim-ledger.json"
    ledger = {}
    if ledger_path.is_file():
        ledger = __import__("json").loads(ledger_path.read_text(encoding="utf-8"))
    number_lint = lint_text_numbers(markdown, ledger)
    abstract_lint = lint_abstract_numbers(abstract, ledger)
    for scope, report in (("body", number_lint), ("abstract", abstract_lint)):
        for item in report["findings"]:
            if item["status"] in {"UNTRACED_NUMBER", "ENTITY_VALUE_MISMATCH"}:
                add("R2", item["status"], "high", scope + ":" + item["token"])
    abs_check = {"findings": []} if generic else abstract_consistency_check(sections, numbers, ledger)
    for item in abs_check["findings"]:
        if item.startswith("UNTRACED_NUMBER:"):
            continue
        add("R4", item, "high" if "UNCERTIFIED" in item or "OVERCLAIM" in item else "medium", item)
    if numbers.get("q3_seed0_pooled_sec_per_source") is not None:
        source = float(numbers["q3_seed0_pooled_sec_per_source"])
        expected = {"claims": [{"number_evidence": [
            {"source_value": source, "display_value": f"{source:.{digits}f}",
             "rounding_rule": rule, "unit": unit}
            for digits, rule in ((3, "three_decimals"), (6, "six_decimals"))
            for unit in ("", "s")]}]}
        if not lint_text_numbers(markdown, expected)["traced_count"]:
            add("R2", "NUMBER_MISSING_IN_BODY", "high", "offline pooled time missing")
        if not lint_abstract_numbers(abstract, expected)["traced_count"]:
            add("R2", "ABSTRACT_MISSING_NUMBER", "medium", "offline pooled time not in abstract")

    if not generic and "SKIPPED" in markdown and "PASS" in markdown:
        add("R3", "SKIPPED_AS_PASS", "high", "SKIPPED/PASS juxtaposition")
    if not generic and "NOT_EVALUATED" in markdown and "已验证" in markdown:
        add("R3", "NOT_EVALUATED_AS_VERIFIED", "high", "unevaluated written as verified")
    # Specific affirmative assertions require evidence; a disclaimer elsewhere
    # cannot cancel them. Generic assertions are checked against Claim units.
    if not generic:
        import re
        for sentence in re.split(r"[，,。！？；;\n]|但是|然而", markdown):
            for match in re.finditer("最优", sentence):
                prefix = sentence[max(0, match.start() - 24):match.start()]
                if not re.search(r"不能|不保证|不得|未证明|不声称|不是|禁止|没有|不回答|不支撑|不支持", prefix):
                    add("R1", "OPTIMALITY_OVERCLAIM", "high", sentence)
                    break

    input_index_path = Path(run_dir) / "inputs/INPUT_INDEX.json"
    if not generic and input_index_path.is_file():
        catalog = __import__("json").loads(input_index_path.read_text(encoding="utf-8")).get("catalog", [])
        if any(str(row.get("dest", "")).endswith("structured-facts.json") and row.get("classification") == "uncertified_result" for row in catalog):
            add("R3", "PROBLEM_SOURCE_NOT_VERIFIED", "high", "embedded B template is not a verified current statement")
    for claim in ledger.get("claims") or []:
        if claim.get("status") == "UNCERTIFIED" and claim.get("claim_id") in {"Q1-C04", "Q3-C-OFFLINE", "Q3-C-PRACTICE"}:
            add("R3", "UNCERTIFIED_IN_PROSE", "high", claim["claim_id"] + ": legacy imported result has no current independent verification")
        if claim.get("status") == "UNCERTIFIED" and claim.get("claim_id") in markdown and "未认证" not in markdown:
            add("R3", "UNCERTIFIED_IN_PROSE", "high", claim["claim_id"])

    fig_index = Path(run_dir) / "figures" / "figure-index.json"
    if fig_index.is_file():
        figures = __import__("json").loads(fig_index.read_text(encoding="utf-8")).get("figures") or []
        fig_notes = sections.get("figure_notes", "")
        for item in figures:
            ident = str(item.get("id") or "")
            if (
                ident
                and ident not in markdown
                and "图" not in fig_notes
                and "Figure" not in fig_notes
                and "Fig." not in fig_notes
            ):
                add("R5", "FIGURE_UNCITED", "medium", ident)

    if generic and robustness and (robustness.get("selection") or {}).get("selected") and (not robustness.get("rows") or robustness.get("missing_selected") or robustness.get("rejected_rows")):
        add("R2", "ROBUSTNESS_NOT_RUN", "high", "Selected sensitivity checks have no executed results")
    if robustness and robustness.get("all_effective") is False:
        add("R2", "SCENARIO_NOOP", "high", "a robustness row did not change input")

    live = literature or {}
    if live.get("unverified_count") and any(
        str((item or {}).get("doi")) in markdown for item in live.get("unverified") or []
    ):
        add("R3", "UNVERIFIED_DOI_IN_PAPER", "high", "unverified DOI cited")

    from .longform_generic import is_english_mode
    pack_path = Path(run_dir) / "inputs" / "project-pack.json"
    current_pack = __import__("json").loads(pack_path.read_text(encoding="utf-8")) if pack_path.is_file() else {}
    if is_english_mode(current_pack, language=sections.get("_language")):
        required_groups = (
            [("Introduction", "Problem Restatement"), ("Analysis", "Problem Analysis"), ("Results",), ("Conclusions", "Conclusion")]
            if generic
            else [
                ("Introduction", "Problem Restatement"),
                ("Analysis", "Problem Analysis"),
                ("Assumptions",),
                ("Notations", "Notation", "Symbols"),
                ("Results",),
                ("Conclusions", "Conclusion"),
                ("References",),
            ]
        )
        missing_heads = [
            group[0]
            for group in required_groups
            if not any(label.casefold() in markdown.casefold() for label in group)
        ]
    else:
        required = ["问题重述", "问题分析", "结果", "结论"] if generic else ["问题重述", "问题分析", "模型假设", "符号", "结果", "结论", "参考文献"]
        missing_heads = [name for name in required if name not in markdown]
    if missing_heads:
        add("R6", "SECTION_MISSING", "high", ",".join(missing_heads))
    generic = "_section_contract" in sections
    if not generic and len(markdown) < 4000:
        add("R6", "PAPER_TOO_SHORT", "high", f"chars={len(markdown)}")
    elif not generic and len(markdown) < 8000:
        add("R6", "PAPER_TOO_SHORT", "medium", f"chars={len(markdown)}")

    if original and not generic:
        if original.strip() not in markdown:
            add("R7", "INSIGHT_MUTATED", "high", "frozen original sentence missing")
        else:
            add("R7", "INSIGHT_PRESERVED", "info", "raw user insight present verbatim")

    from .material import load_figures
    figures = load_figures(Path(run_dir))
    consistency = write_consistency_report(
        run_dir,
        markdown=markdown,
        sections=sections,
        equations=equations or {},
        figures=figures,
    )
    for item in (consistency.get("equation") or {}).get("findings") or []:
        add("R1", item.get("code", "EQ"), item.get("severity", "medium"), item.get("detail", ""))
    for item in (consistency.get("figure_table") or {}).get("findings") or []:
        add("R5", item.get("code", "FIG"), item.get("severity", "medium"), item.get("detail", ""))

    from .fidelity import argument_report
    pack_path = Path(run_dir) / "inputs" / "project-pack.json"
    current_pack = __import__("json").loads(pack_path.read_text(encoding="utf-8")) if pack_path.is_file() else {}
    if "_section_contract" in sections:
        expected_markdown = assemble_longform(sections, figures=figures, pack=current_pack)
        if markdown != expected_markdown:
            add("R8", "PAPER_SECTION_ASSEMBLY_MISMATCH", "high", "Reviewed prose differs from the contracted sections")
    # Persist the current scientific verdict in review.json without overwriting content artifacts.
    formal_path = Path(run_dir) / "insight" / "formalization.json"
    resolved_formal = (
        formal
        if formal is not None
        else (
            __import__("json").loads(formal_path.read_text(encoding="utf-8"))
            if formal_path.is_file()
            else (current_pack.get("formalization") or {})
        )
    )
    source_roots = {
        "insight": insight,
        "formal": resolved_formal,
        "numbers": numbers,
        "literature": literature or {},
        "robustness": robustness or {},
    }
    fidelity = argument_report(
        pack=current_pack,
        original=original,
        sections=sections,
        figures=figures,
        engineering_ready=not any(f["severity"] == "high" for f in findings),
        source_roots=source_roots,
    )
    for finding in fidelity["findings"]:
        add("R8", finding["code"], "high" if finding["priority"] == "P0" or ("_section_contract" in sections and finding["priority"] == "P1") else "medium", finding["detail"])

    by_cat = {key: 0 for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    for item in findings:
        by_cat[item["category"]] = by_cat.get(item["category"], 0) + 1
    blockers = [item for item in findings if item["severity"] == "high"]
    result = {
        "schema_version": 1,
        "scientific_review": fidelity,
        "ENGINEERING_READY": fidelity["ENGINEERING_READY"],
        "ARGUMENT_READY": fidelity["ARGUMENT_READY"],
        "PAPER_READY": fidelity["PAPER_READY"],
        "findings": findings,
        "by_category": by_cat,
        "high": len(blockers),
        "medium": sum(1 for item in findings if item["severity"] == "medium"),
        "passed": not blockers,
        "math_ok": all(item["severity"] != "high" for item in findings if item["category"] == "R1"),
        "number_lint": number_lint,
        "abstract_number_lint": abstract_lint,
        "numeric_ok": all(item["severity"] != "high" for item in findings if item["category"] == "R2"),
        "evidence_ok": all(item["severity"] != "high" for item in findings if item["category"] == "R3"),
        "insight_ok": all(item["severity"] != "high" for item in findings if item["category"] == "R7"),
        "EQUATION_CONSISTENCY": consistency.get("EQUATION_CONSISTENCY"),
        "FIGURE_TABLE_CONSISTENCY": consistency.get("FIGURE_TABLE_CONSISTENCY"),
    }
    from .evidence_freshness import review_subject
    result["subject_snapshot"] = review_subject(run_dir, markdown=markdown, sections=sections)
    result["review_provenance"] = {
        "kind": "AUTHOR_SELF_CHECK", "reviewer": "qimen.paper_agent.review",
        "author": "NOT_RECORDED", "participated_in_authoring": "UNKNOWN",
        "independent_peer_review": "NOT_EVALUATED",
        "scientific_check_scope": "Separate program entry points are not a separate reviewer.",
        "evidence": sorted(result["subject_snapshot"]["evidence_files"]),
    }
    write_json(Path(run_dir) / "reviews" / "review.json", result)
    return result


def revise_bounded(
    run_dir: Path,
    *,
    sections: dict[str, str],
    review: dict[str, Any],
    numbers: dict[str, Any],
    insight: dict[str, Any],
    formal: dict[str, Any],
    figures: list[dict[str, Any]],
    equations: Any,
    literature: dict[str, Any] | None = None,
    robustness: dict[str, Any] | None = None,
    generated: dict[str, Any] | None = None,
    round_index: int | None = None,
) -> dict[str, Any]:
    revisions = Path(run_dir) / "revisions"
    recorded = [int(path.stem[1:]) for path in revisions.glob("r*.json") if path.stem[1:].isdigit()]
    if round_index is None:
        round_index = max(recorded, default=0) + 1
    if round_index in recorded:
        raise FileExistsError(f"Revision {round_index} already exists")
    original_sections = dict(sections)
    sections = dict(sections)
    if round_index > MAX_REVISION_ROUNDS:
        report = {"changed": False, "notes": ["REVISION_BUDGET"], "needs_human": [], "stop_reason": "REVISION_BUDGET", "round": round_index}
        write_json(Path(run_dir) / "revisions" / f"r{round_index:04d}.json", report)
        markdown = sections.get("abstract") or ""
        return {"sections": sections, "markdown": markdown, "report": report}

    frozen_abstract = Path(run_dir) / "paper" / "abstract-final.md"
    pack_path = Path(run_dir) / "inputs/project-pack.json"
    pack = __import__("json").loads(pack_path.read_text(encoding="utf-8")) if pack_path.is_file() else {}
    before_path = Path(run_dir) / "paper/candidate.md"
    before_markdown = before_path.read_text(encoding="utf-8") if before_path.is_file() else None
    assembly_only = any(f["code"] == "PAPER_SECTION_ASSEMBLY_MISMATCH" for f in review.get("findings", []))
    restored = None if assembly_only else restorable_boundary(pack, sections)
    if restored:
        sections[restored[0]] = restored[1]
    notes: list[str] = []
    log: list[dict[str, Any]] = []
    for finding in review.get("findings") or []:
        code = finding["code"]
        entry = {
            "finding": code, "severity": finding["severity"], "change": "none",
            "reason": finding.get("detail"), "affected_claim": None,
            "affected_section": None, "verification": "pending_review",
            "disposition": finding_disposition(finding),
        }
        log.append(entry)
        if assembly_only:
            if code == "PAPER_SECTION_ASSEMBLY_MISMATCH":
                entry.update(change="applied", affected_section="assembled_candidate")
            continue
        if restored and ((code == "SECTION_OBLIGATION_MISSING" and str(finding.get("detail", "")).startswith(restored[0] + ":"))
                or (code == "SECTION_CLAIM_BINDING_INVALID" and finding.get("detail") == restored[2])
                or (code == "CONTENT_PROVENANCE_MISMATCH" and finding.get("detail") == restored[3])):
            entry.update(change="applied", affected_section=restored[0], affected_claim=restored[2],
                         affected_unit=restored[3], disposition="DETERMINISTIC_REPAIR")
            continue
        if code == "ABSTRACT_MISSING_NUMBER" and numbers.get("q3_seed0_pooled_sec_per_source") is not None:
            if frozen_abstract.is_file() or "_abstract_review" in sections or "_section_contract" in sections:
                notes.append("Frozen abstract retained; missing number requires abstract review")
                continue
            token = f"{float(numbers['q3_seed0_pooled_sec_per_source']):.6f}"
            sections["abstract"] = sections["abstract"].rstrip() + f" 认证离线pooled时间为{token} s/源。"
            notes.append("attempt pooled time insertion; see per-finding result")
            entry.update(change="applied", affected_claim="Q3-C-OFFLINE", affected_section="abstract")
        elif code == "OPTIMALITY_OVERCLAIM":
            notes.append("NEEDS_HUMAN:OPTIMALITY_OVERCLAIM")
        elif code == "PAPER_TOO_SHORT":
            notes.append("Scientific content cannot be inferred from a length target")
        elif code in {"EQUATION_UNCITED", "EQUATION_ORPHAN", "FIGURE_UNCITED"}:
            notes.append("consistency finding recorded; rewrite uses bound registry")
        elif entry["disposition"] == "AUTHOR_DECISION":
            notes.append("NEEDS_HUMAN:" + code)
        elif entry["disposition"] == "EVIDENCE_REQUIRED":
            notes.append("EVIDENCE_REQUIRED:" + code)
        elif finding.get("severity") != "info":
            notes.append("NO_IMPLEMENTED_REPAIR:" + code)

    pack = None
    pack_path = Path(run_dir) / "inputs" / "project-pack.json"
    if pack_path.is_file():
        pack = __import__("json").loads(pack_path.read_text(encoding="utf-8"))
    markdown = assemble_longform(sections, figures=figures, pack=pack)
    write_markdown(run_dir, markdown)
    write_text(Path(run_dir) / "revisions" / f"r{round_index:04d}.md", markdown)
    changed = sections != original_sections or (assembly_only and before_markdown != markdown)
    affected_claims = sorted({entry["affected_claim"] for entry in log if entry["affected_claim"]})
    needs = [item for item in notes if item.startswith("NEEDS_HUMAN")]
    report = {
        "changed": changed,
        "notes": notes,
        "needs_human": needs,
        "round": round_index,
        "affected_claims": affected_claims,
        "changed_sections": sorted(key for key in original_sections.keys() | sections.keys() if original_sections.get(key) != sections.get(key)),
        "affected_figures": [],
        "max_rounds": MAX_REVISION_ROUNDS,
        "log": log,
    }
    write_json(Path(run_dir) / "revisions" / f"r{round_index:04d}.json", report)
    return {"sections": sections, "markdown": markdown, "report": report}


def revise_low_risk(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Phase 5 name kept; Phase 6 bounded reviser is the implementation."""

    kwargs.setdefault("round_index", 1)
    if "equations" not in kwargs:
        from .equations import default_b_task_registry

        kwargs["equations"] = default_b_task_registry()
    return revise_bounded(*args, **kwargs)
